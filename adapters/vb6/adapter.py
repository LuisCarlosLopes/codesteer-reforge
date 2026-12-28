"""Source Adapter determinístico para repositórios legados Visual Basic 6."""

from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from adapters.base import DetectionResult, LegacyScreenItem, NormalizedArtifacts
from adapters.vb6.parser import (
    decode_vb6_bytes,
    extract_vb6_sql_queries,
    normalize_vb6_text,
    parse_frm_file,
    parse_vbp_file,
)

# Diretórios ignorados durante a inspeção estritamente read-only do repositório alvo.
IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        ".reforge",
        ".code-index",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
    }
)

# Extensões de texto VB6 normalizadas para UTF-8 em staging.
VB6_TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".vbp",
        ".frm",
        ".bas",
        ".cls",
        ".ctl",
        ".dsr",
        ".pag",
        ".vbg",
    }
)

# Extensões auxiliares de texto (DDL/SQL estático) também normalizadas para UTF-8 em staging.
EXTRA_STAGING_TEXT_EXTENSIONS: frozenset[str] = frozenset({".sql"})

# Extensões binárias ou compiladas que entram automaticamente como GAP (unreadable_binaries).
VB6_BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".frx",
        ".ocx",
        ".dll",
        ".exe",
        ".rpt",
        ".ctx",
        ".tlb",
        ".vbx",
        ".dca",
        ".dsx",
    }
)

# Extensões de formulários e controles visuais inventariados em legacy-screens.yaml.
VB6_UI_EXTENSIONS: frozenset[str] = frozenset({".frm", ".ctl"})

# Assinaturas textuais características de arquivos .bas e .cls do Visual Basic 6.
_VB6_SIGNATURE_PATTERN: re.Pattern[str] = re.compile(
    r"^\s*(?:Attribute\s+VB_Name\s*=|VERSION\s+\d+\.\d+\b)",
    re.IGNORECASE | re.MULTILINE,
)


class VB6Adapter:
    """Adaptador plugável para leitura, normalização em staging e inventário UI de projetos VB6."""

    name: str = "vb6"

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta assinaturas de projetos VB6 em modo estritamente read-only."""
        resolved_repo = repo_path.resolve()
        if not resolved_repo.exists() or not resolved_repo.is_dir():
            return DetectionResult(
                adapter_name=self.name,
                matched=False,
                confidence=0.0,
                detected_languages=[],
                requires_staging=False,
                warnings=[f"Diretório do repositório não encontrado ou inválido: {repo_path}"],
            )

        vbp_count = 0
        frm_count = 0
        bas_or_cls_count = 0
        signed_bas_or_cls_count = 0
        sql_count = 0
        cp1252_or_legacy_count = 0
        binary_ext_counts: Counter[str] = Counter()

        for current_root, dirnames, filenames in os.walk(resolved_repo):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            root_path = Path(current_root)
            for filename in sorted(filenames):
                file_path = root_path / filename
                suffix = file_path.suffix.lower()

                if suffix == ".vbp":
                    vbp_count += 1
                elif suffix == ".frm":
                    frm_count += 1
                elif suffix in {".bas", ".cls"}:
                    bas_or_cls_count += 1
                    text_and_encoding = self._read_vb6_safe(file_path)
                    if text_and_encoding is not None:
                        decoded, encoding = text_and_encoding
                        if encoding in {"cp1252", "latin-1"}:
                            cp1252_or_legacy_count += 1
                        if _VB6_SIGNATURE_PATTERN.search(decoded):
                            signed_bas_or_cls_count += 1
                    continue
                elif suffix == ".sql":
                    sql_count += 1
                elif suffix in VB6_BINARY_EXTENSIONS:
                    binary_ext_counts[suffix] += 1
                    continue

                if suffix in VB6_TEXT_EXTENSIONS or suffix in EXTRA_STAGING_TEXT_EXTENSIONS:
                    text_and_encoding = self._read_vb6_safe(file_path)
                    if text_and_encoding is not None:
                        _, encoding = text_and_encoding
                        if encoding in {"cp1252", "latin-1"}:
                            cp1252_or_legacy_count += 1

        has_vbp = vbp_count > 0
        has_frm = frm_count > 0
        has_signed_bas_or_cls = signed_bas_or_cls_count > 0

        if has_vbp and (has_frm or bas_or_cls_count > 0):
            confidence = 0.95
        elif has_frm or has_vbp:
            confidence = 0.90
        elif has_signed_bas_or_cls:
            confidence = 0.80
        else:
            return DetectionResult(
                adapter_name=self.name,
                matched=False,
                confidence=0.0,
                detected_languages=[],
                requires_staging=False,
                warnings=[],
            )

        detected_languages = ["vb6"]
        if sql_count > 0:
            detected_languages.append("sql")

        warnings: list[str] = []
        total_binaries = sum(binary_ext_counts.values())
        if total_binaries > 0:
            breakdown = ", ".join(
                f"{ext}: {count}" for ext, count in sorted(binary_ext_counts.items())
            )
            warnings.append(
                f"Detectados {total_binaries} arquivo(s) binário(s)/compilado(s) ({breakdown}); "
                "serão registrados em unreadable_binaries como 🔴 GAP para triagem no Gate 1."
            )

        if cp1252_or_legacy_count > 0:
            warnings.append(
                f"Detectados {cp1252_or_legacy_count} arquivo(s) em encoding cp1252/legado; "
                "todos os arquivos de texto serão normalizados para UTF-8 em .reforge/staging/ "
                "preservando números de linha e mantendo o repositório original imutável."
            )
        else:
            warnings.append(
                "Arquivos VB6 (incluindo eventuais arquivos cp1252) serão normalizados para UTF-8 "
                "em .reforge/staging/ preservando números de linha e mantendo o repositório original imutável."
            )

        return DetectionResult(
            adapter_name=self.name,
            matched=True,
            confidence=confidence,
            detected_languages=detected_languages,
            requires_staging=True,
            warnings=warnings,
        )

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Normaliza fontes VB6 para UTF-8 em staging_dir sem modificar repo_path."""
        resolved_repo = repo_path.resolve()
        if not resolved_repo.exists() or not resolved_repo.is_dir():
            raise FileNotFoundError(
                f"Diretório do repositório legado não encontrado ou inválido: {repo_path}"
            )

        resolved_staging = staging_dir.resolve()
        # Garantia inviolável de imutabilidade (P3): nunca usar a própria raiz do legado como staging.
        if resolved_staging == resolved_repo:
            raise ValueError(
                "O diretório de staging não pode coincidir com o repositório legado (P3)."
            )

        resolved_staging.mkdir(parents=True, exist_ok=True)

        converted_files: dict[str, str] = {}
        physical_binaries: set[str] = set()
        declared_ocx_refs: list[str] = []

        text_extensions = VB6_TEXT_EXTENSIONS | EXTRA_STAGING_TEXT_EXTENSIONS

        for current_root, dirnames, filenames in os.walk(resolved_repo):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            root_path = Path(current_root)
            for filename in sorted(filenames):
                source_path = root_path / filename
                rel_path = source_path.relative_to(resolved_repo)
                rel_posix = rel_path.as_posix()
                suffix = source_path.suffix.lower()

                if suffix in VB6_BINARY_EXTENSIONS:
                    physical_binaries.add(rel_posix)
                    continue

                if suffix not in text_extensions:
                    continue

                raw_bytes = source_path.read_bytes()
                decoded_text, _ = decode_vb6_bytes(raw_bytes)
                normalized_text = normalize_vb6_text(decoded_text)

                dest_path = (resolved_staging / rel_path).resolve()
                # Proteção contra traversal: toda escrita fica estritamente confinada a staging_dir.
                if not dest_path.is_relative_to(resolved_staging):
                    raise ValueError(
                        f"Caminho de destino inválido fora de staging_dir: {dest_path}"
                    )

                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with dest_path.open("w", encoding="utf-8", newline="\n") as handle:
                    handle.write(normalized_text)

                converted_files[rel_posix] = str(dest_path)

                if suffix == ".vbp":
                    vbp_info = parse_vbp_file(normalized_text)
                    for ocx_name in vbp_info.get("object_references", []):
                        declared_ocx_refs.append(ocx_name)
                elif suffix in VB6_UI_EXTENSIONS:
                    frm_info = parse_frm_file(normalized_text, rel_posix)
                    for ocx_name in frm_info.get("activex_references", []):
                        declared_ocx_refs.append(ocx_name)

        physical_binary_names_lower = {Path(rel).name.lower() for rel in physical_binaries}
        external_ocx_entries: dict[str, str] = {}
        for ocx_name in declared_ocx_refs:
            cleaned_name = Path(ocx_name.replace("\\", "/")).name.strip()
            if not cleaned_name:
                continue
            lower_name = cleaned_name.lower()
            # Se o binário físico já existir no repositório, evita duplicata em unreadable_binaries.
            if lower_name in physical_binary_names_lower:
                continue
            if lower_name not in external_ocx_entries:
                external_ocx_entries[lower_name] = f"ocx:{cleaned_name}"

        unreadable_binaries = sorted(physical_binaries | set(external_ocx_entries.values()))

        return NormalizedArtifacts(
            working_root=resolved_staging,
            converted_files=dict(sorted(converted_files.items())),
            unreadable_binaries=unreadable_binaries,
        )

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Percorre .frm/.ctl normalizados em working_root e gera inventário ordenado de telas."""
        resolved_root = working_root.resolve()
        if not resolved_root.exists() or not resolved_root.is_dir():
            return []

        candidate_files: list[Path] = []
        for current_root, dirnames, filenames in os.walk(resolved_root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            root_path = Path(current_root)
            for filename in sorted(filenames):
                file_path = root_path / filename
                if file_path.suffix.lower() in VB6_UI_EXTENSIONS:
                    candidate_files.append(file_path)

        # Garante ordenação estável por caminho relativo POSIX independente do SO.
        candidate_files.sort(key=lambda path: path.relative_to(resolved_root).as_posix())

        items: list[LegacyScreenItem] = []
        for index, file_path in enumerate(candidate_files, start=1):
            rel_posix = file_path.relative_to(resolved_root).as_posix()
            text_and_encoding = self._read_vb6_safe(file_path)
            if text_and_encoding is None:
                continue

            content, _ = text_and_encoding
            parsed = parse_frm_file(content, rel_posix)

            items.append(
                LegacyScreenItem(
                    screen_id=f"SCR-{index:03d}",
                    title=str(parsed["title"]),
                    source_path=rel_posix,
                    component_count=int(parsed["component_count"]),
                    event_handlers=list(parsed["event_handlers"]),
                    referenced_tables=list(parsed["referenced_tables"]),
                )
            )

        return items

    def extract_data_inventory(
        self,
        working_root: Path,
        project: str = "",
    ) -> dict[str, Any]:
        """Extrai catálogo de dados As-Is de .frm/.ctl/.bas/.cls/.dsr e mescla com DDL .sql."""
        resolved_root = working_root.resolve()
        extra_tables_map: dict[str, dict[str, Any]] = {}
        extra_queries: list[dict[str, Any]] = []
        discovered_procs: dict[str, str] = {}

        def _ensure_inferred_table(
            table_name: str,
            location: str,
            source: str = "source_adapter",
        ) -> dict[str, Any]:
            key = table_name.lower()
            if key not in extra_tables_map:
                extra_tables_map[key] = {
                    "name": table_name,
                    "origin": {"source": source, "location": location},
                    "confidence": "INFERRED",
                    "columns": [],
                }
            return extra_tables_map[key]

        if resolved_root.exists() and resolved_root.is_dir():
            vb6_files: list[Path] = []
            for current_root, dirnames, filenames in os.walk(resolved_root):
                dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
                root_path = Path(current_root)
                for filename in sorted(filenames):
                    file_path = root_path / filename
                    if file_path.suffix.lower() in {".frm", ".ctl", ".bas", ".cls", ".dsr"}:
                        vb6_files.append(file_path)
            vb6_files.sort(key=lambda path: path.relative_to(resolved_root).as_posix())

            for file_path in vb6_files:
                rel_posix = file_path.relative_to(resolved_root).as_posix()
                text_and_encoding = self._read_vb6_safe(file_path)
                if text_and_encoding is None:
                    continue
                content, _ = text_and_encoding
                suffix = file_path.suffix.lower()

                if suffix in VB6_UI_EXTENSIONS:
                    parsed = parse_frm_file(content, rel_posix)
                    proc_set_lower = {p.lower() for p in parsed.get("procedures", [])}
                    for proc_name in parsed.get("procedures", []):
                        discovered_procs.setdefault(proc_name.lower(), f"{proc_name}|{rel_posix}")

                    for tbl in parsed.get("referenced_tables", []):
                        if tbl.lower() not in proc_set_lower:
                            _ensure_inferred_table(tbl, rel_posix)

                    for binding in parsed.get("data_bindings", []):
                        tbl_name = binding.get("table")
                        if not tbl_name:
                            continue
                        tbl_entry = _ensure_inferred_table(
                            str(tbl_name), rel_posix, source="ui_binding"
                        )
                        max_len = binding.get("max_length")
                        data_fmt = binding.get("data_format")
                        ctrl_type = str(binding.get("control_type") or "VB.Control")
                        raw_type = (
                            f"{ctrl_type}(MaxLength={max_len})" if max_len else ctrl_type
                        )
                        canonical_type = _infer_vb6_binding_canonical_type(ctrl_type, data_fmt)
                        notes_parts = [
                            f"Control={binding['control_name']}",
                            f"DataField={binding['data_field']}",
                        ]
                        if max_len:
                            notes_parts.append(f"MaxLength={max_len}")
                        if data_fmt:
                            notes_parts.append(f"DataFormat={data_fmt}")
                        tbl_entry["columns"].append(
                            {
                                "name": str(binding["data_field"]),
                                "raw_type": raw_type,
                                "canonical_type": canonical_type,
                                "length": int(max_len) if isinstance(max_len, int) and max_len >= 1 else None,
                                "precision": None,
                                "scale": None,
                                "nullable": True,
                                "default": None,
                                "is_pk": False,
                                "fk_target": None,
                                "notes": ", ".join(notes_parts),
                            }
                        )

                    extra_queries.extend(parsed.get("embedded_queries", []))
                else:
                    # .bas, .cls, .dsr
                    sql_info = extract_vb6_sql_queries(content, rel_posix)
                    for tbl in sql_info["tables"]:
                        _ensure_inferred_table(tbl, rel_posix)
                    for proc_name in sql_info["procedures"]:
                        discovered_procs.setdefault(proc_name.lower(), f"{proc_name}|{rel_posix}")
                    extra_queries.extend(sql_info["queries"])

        from scripts.data_extractor import extract_static_data_catalog

        catalog = extract_static_data_catalog(
            working_root=resolved_root,
            project=project or resolved_root.name,
            adapter_name=self.name,
            extra_tables=list(extra_tables_map.values()),
            extra_queries=extra_queries,
        )

        # Registra stored procedures invocadas por EXEC/ADODB.Command que não possuam DDL local.
        existing_progs = {p["name"].lower() for p in catalog.get("programmables", [])}
        for proc_key, packed in sorted(discovered_procs.items()):
            if proc_key in existing_progs:
                continue
            proc_name, loc = packed.split("|", 1)
            catalog["programmables"].append(
                {
                    "name": proc_name,
                    "kind": "procedure",
                    "origin": {"source": "source_adapter", "location": loc},
                    "confidence": "INFERRED",
                    "parameters": [],
                    "tables_read": [],
                    "tables_written": [],
                    "summary": f"Stored procedure '{proc_name}' invocada em código VB6.",
                }
            )

        catalog["programmables"].sort(key=lambda p: (p["kind"], p["name"].lower()))
        return catalog

    def _read_vb6_safe(self, file_path: Path) -> tuple[str, str] | None:
        """Lê e decodifica um arquivo VB6 em modo read-only sem falhar em erros de I/O."""
        try:
            raw = file_path.read_bytes()
        except OSError:
            return None
        return decode_vb6_bytes(raw)


def _infer_vb6_binding_canonical_type(ctrl_type: str, data_format: str | None) -> str:
    """Infere tipo canônico aproximado a partir do controle VB6 e sua propriedade DataFormat."""
    ctrl_lower = ctrl_type.lower()
    if "checkbox" in ctrl_lower:
        return "boolean"
    if "dtpicker" in ctrl_lower or "monthview" in ctrl_lower:
        return "date"
    if data_format:
        fmt_lower = data_format.lower()
        if any(tok in fmt_lower for tok in ("dd", "mm/yyyy", "yyyy")):
            return "date"
        if any(tok in fmt_lower for tok in ("#,#", "0.00", "currency", "r$")):
            return "decimal"
    return "string"
