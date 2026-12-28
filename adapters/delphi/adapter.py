"""Adaptador determinístico SourceAdapter para repositórios legados Delphi (VCL e FireMonkey)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from adapters.base import DetectionResult, LegacyScreenItem, NormalizedArtifacts
from adapters.delphi.dfm_parser import (
    binary_dfm_to_text,
    decode_delphi_bytes,
    extract_sql_tables,
    is_binary_dfm,
    parse_text_dfm,
)
from adapters.delphi.pas_linker import link_dfm_and_pas, parse_pas_unit

# Diretórios ignorados durante inspeção estritamente read-only do repositório alvo.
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

# Extensões textuais e formulários Delphi normalizados para UTF-8 em staging.
DELPHI_SOURCE_EXTENSIONS: frozenset[str] = frozenset(
    {".dpr", ".dpk", ".pas", ".inc", ".dfm", ".fmx", ".sql"}
)

# Extensões compiladas/binárias sem código-fonte que geram alertas GAP automaticamente.
UNREADABLE_BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {".bpl", ".dcu", ".dcp", ".dll", ".exe", ".res", ".dcr", ".obj"}
)

# Assinatura de cabeçalho Pascal/Delphi para confirmar que arquivos .pas pertencem à stack.
_DELPHI_PAS_SIGNATURE_RE: re.Pattern[str] = re.compile(
    r"(?:^|\n)\s*(?:unit|program|library|package)\s+[A-Za-z_][A-Za-z0-9_.]*\s*;",
    re.IGNORECASE,
)


def _iter_repo_files(root: Path) -> list[Path]:
    """Lista deterministicamente todos os arquivos sob root, ignorando IGNORED_DIRS."""
    collected: list[Path] = []
    for current_root, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        base = Path(current_root)
        for filename in sorted(filenames):
            collected.append(base / filename)
    collected.sort(key=lambda path: path.relative_to(root).as_posix())
    return collected


def _has_delphi_pas_signature(file_path: Path) -> bool:
    """Verifica em modo read-only se um arquivo .pas contém cabeçalho unit/program/library/package."""
    try:
        # Lê os primeiros 8 KB para pular cabeçalhos de licença ou comentários extensos.
        with file_path.open("rb") as handle:
            head = handle.read(8192)
    except OSError:
        return False

    text, _ = decode_delphi_bytes(head)
    # Remove comentários simples antes de checar a assinatura de cabeçalho.
    stripped = re.sub(r"\{[^}]*\}|\(\*.*?\*\)|//[^\n]*", "", text, flags=re.DOTALL)
    return _DELPHI_PAS_SIGNATURE_RE.search(stripped) is not None


def _find_companion_pas(form_path: Path) -> Path | None:
    """Localiza o arquivo .pas homônimo ao .dfm/.fmx no mesmo diretório (case-insensitive)."""
    target_stem_lower = form_path.stem.lower()
    parent = form_path.parent
    try:
        entries = sorted(parent.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return None

    for candidate in entries:
        if (
            candidate.is_file()
            and candidate.suffix.lower() == ".pas"
            and candidate.stem.lower() == target_stem_lower
        ):
            return candidate
    return None


class DelphiAdapter:
    """SourceAdapter especializado em projetos Delphi VCL (.dfm) e FireMonkey (.fmx)."""

    name: str = "delphi"

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta projetos Delphi em modo estritamente read-only sem alterar o repositório."""
        resolved = repo_path.resolve()
        if not resolved.exists() or not resolved.is_dir():
            return DetectionResult(
                adapter_name=self.name,
                matched=False,
                confidence=0.0,
                detected_languages=[],
                requires_staging=False,
                warnings=[f"Diretório do repositório não encontrado ou inválido: {repo_path}"],
            )

        dpr_count = 0
        dpk_count = 0
        dfm_count = 0
        fmx_count = 0
        binary_dfm_count = 0
        pas_valid_count = 0
        sql_count = 0
        unreadable_count = 0
        non_utf8_count = 0

        for file_path in _iter_repo_files(resolved):
            suffix = file_path.suffix.lower()
            if suffix in UNREADABLE_BINARY_EXTENSIONS:
                unreadable_count += 1
                continue

            if suffix == ".dpr":
                dpr_count += 1
            elif suffix == ".dpk":
                dpk_count += 1
            elif suffix == ".fmx":
                fmx_count += 1
            elif suffix == ".sql":
                sql_count += 1
            elif suffix == ".dfm":
                dfm_count += 1
                try:
                    raw = file_path.read_bytes()
                except OSError:
                    continue
                if is_binary_dfm(raw):
                    binary_dfm_count += 1
                else:
                    _, enc = decode_delphi_bytes(raw)
                    if enc not in ("utf-8", "utf-8-sig"):
                        non_utf8_count += 1
                continue
            elif suffix == ".pas":
                if _has_delphi_pas_signature(file_path):
                    pas_valid_count += 1
            else:
                continue

            if suffix in {".dpr", ".dpk", ".pas", ".inc", ".fmx", ".sql"}:
                try:
                    raw = file_path.read_bytes()
                    _, enc = decode_delphi_bytes(raw)
                    if enc not in ("utf-8", "utf-8-sig"):
                        non_utf8_count += 1
                except OSError:
                    pass

        form_count = dfm_count + fmx_count
        has_delphi = (dpr_count > 0) or (dpk_count > 0) or (form_count > 0) or (pas_valid_count > 0)
        if not has_delphi:
            return DetectionResult(
                adapter_name=self.name,
                matched=False,
                confidence=0.0,
                detected_languages=[],
                requires_staging=False,
                warnings=[],
            )

        if dpr_count > 0 and (pas_valid_count > 0 or form_count > 0):
            confidence = 0.95
        elif form_count > 0 and pas_valid_count > 0:
            confidence = 0.92
        elif dpr_count > 0 or dpk_count > 0 or form_count > 0:
            confidence = 0.90
        else:
            confidence = 0.85

        detected_languages: list[str] = ["delphi"]
        if sql_count > 0:
            detected_languages.append("sql")

        warnings: list[str] = []
        if binary_dfm_count > 0:
            warnings.append(
                f"Detectados {binary_dfm_count} arquivo(s) .dfm em formato binário (TPF0); "
                "serão convertidos para texto UTF-8 canônico em .reforge/staging/."
            )
        if unreadable_count > 0:
            warnings.append(
                f"Detectados {unreadable_count} arquivo(s) binário(s) compilado(s) sem fonte "
                "(.bpl/.dcu/.dcp/.dll/.exe/.res/.dcr/.obj); serão registrados como GAP."
            )
        if non_utf8_count > 0:
            warnings.append(
                f"Normalização de encoding cp1252/ISO-8859-1 -> UTF-8 será aplicada em "
                f".reforge/staging/ ({non_utf8_count} arquivo(s) fora de UTF-8) preservando números de linha."
            )
        else:
            warnings.append(
                "Normalização preventiva de encoding cp1252/ISO-8859-1 -> UTF-8 será aplicada "
                "em .reforge/staging/ mantendo o repositório original imutável."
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
        """Normaliza fontes Delphi e converte .dfm binários (TPF0) para UTF-8 em staging_dir.

        Garante imutabilidade absoluta de repo_path (estritamente read-only).
        """
        resolved_repo = repo_path.resolve()
        resolved_staging = staging_dir.resolve()

        if resolved_staging == resolved_repo:
            raise ValueError(
                "staging_dir não pode coincidir com repo_path: o repositório legado é estritamente read-only."
            )

        if not resolved_repo.exists() or not resolved_repo.is_dir():
            raise FileNotFoundError(
                f"Diretório do repositório legado não encontrado: {repo_path}"
            )

        resolved_staging.mkdir(parents=True, exist_ok=True)

        converted_files: dict[str, str] = {}
        unreadable_binaries: list[str] = []

        for file_path in _iter_repo_files(resolved_repo):
            rel_path = file_path.relative_to(resolved_repo)
            rel_posix = rel_path.as_posix()
            suffix = file_path.suffix.lower()

            if suffix in UNREADABLE_BINARY_EXTENSIONS:
                unreadable_binaries.append(rel_posix)
                continue

            if suffix not in DELPHI_SOURCE_EXTENSIONS:
                continue

            try:
                raw = file_path.read_bytes()
            except OSError:
                unreadable_binaries.append(rel_posix)
                continue

            dest_path = (resolved_staging / rel_path).resolve()
            # Proteção contra traversal: toda escrita fica estritamente confinada a staging_dir.
            if not dest_path.is_relative_to(resolved_staging):
                raise ValueError(
                    f"Caminho de destino inválido fora de staging_dir: {dest_path}"
                )

            if suffix == ".dfm" and is_binary_dfm(raw):
                try:
                    converted_text = binary_dfm_to_text(raw)
                except ValueError:
                    # DFM binário corrompido/truncado entra como GAP sem interromper o pipeline.
                    unreadable_binaries.append(rel_posix)
                    continue
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with dest_path.open("w", encoding="utf-8", newline="") as handle:
                    handle.write(converted_text)
                converted_files[rel_posix] = str(dest_path)
                continue

            decoded_text, _ = decode_delphi_bytes(raw)
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            # Preserva exatamente as quebras e números de linha originais ao salvar em UTF-8.
            with dest_path.open("w", encoding="utf-8", newline="") as handle:
                handle.write(decoded_text)
            converted_files[rel_posix] = str(dest_path)

        return NormalizedArtifacts(
            working_root=resolved_staging,
            converted_files=converted_files,
            unreadable_binaries=sorted(set(unreadable_binaries)),
        )

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Extrai inventário determinístico de telas Delphi combinando .dfm/.fmx e .pas homônimo."""
        resolved_root = working_root.resolve()
        if not resolved_root.exists() or not resolved_root.is_dir():
            return []

        form_files: list[Path] = [
            file_path
            for file_path in _iter_repo_files(resolved_root)
            if file_path.suffix.lower() in {".dfm", ".fmx"}
        ]

        items: list[LegacyScreenItem] = []
        screen_seq = 0

        for form_path in form_files:
            rel_posix = form_path.relative_to(resolved_root).as_posix()
            try:
                raw = form_path.read_bytes()
            except OSError:
                continue

            if form_path.suffix.lower() == ".dfm" and is_binary_dfm(raw):
                try:
                    form_text = binary_dfm_to_text(raw)
                except ValueError:
                    continue
            else:
                form_text, _ = decode_delphi_bytes(raw)

            dfm_obj = parse_text_dfm(form_text)
            if dfm_obj is None:
                continue

            pas_info = None
            companion_pas = _find_companion_pas(form_path)
            if companion_pas is not None:
                try:
                    pas_raw = companion_pas.read_bytes()
                    pas_text, _ = decode_delphi_bytes(pas_raw)
                    pas_info = parse_pas_unit(pas_text)
                except OSError:
                    pas_info = None

            linked = link_dfm_and_pas(dfm_obj, pas_info)
            screen_seq += 1
            items.append(
                LegacyScreenItem(
                    screen_id=f"SCR-{screen_seq:03d}",
                    title=linked["title"],
                    source_path=rel_posix,
                    component_count=linked["component_count"],
                    event_handlers=linked["event_handlers"],
                    referenced_tables=linked["referenced_tables"],
                )
            )

        return items

    def extract_data_inventory(
        self,
        working_root: Path,
        project: str = "",
    ) -> dict[str, Any]:
        """Extrai catálogo As-Is de todos os .dfm/.fmx (incl. TDataModule), todas as units .pas e .sql."""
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
                    "foreign_keys": [],
                }
            return extra_tables_map[key]

        if resolved_root.exists() and resolved_root.is_dir():
            all_files = _iter_repo_files(resolved_root)

            # 1. Todos os .dfm e .fmx (incluindo TDataModule, TFrame e TForm).
            for form_path in all_files:
                if form_path.suffix.lower() not in {".dfm", ".fmx"}:
                    continue
                rel_posix = form_path.relative_to(resolved_root).as_posix()
                try:
                    raw = form_path.read_bytes()
                except OSError:
                    continue
                if form_path.suffix.lower() == ".dfm" and is_binary_dfm(raw):
                    try:
                        form_text = binary_dfm_to_text(raw)
                    except ValueError:
                        continue
                else:
                    form_text, _ = decode_delphi_bytes(raw)

                dfm_obj = parse_text_dfm(form_text)
                if dfm_obj is None:
                    continue

                # Coleta fragmentos SQL (SQL.Strings, CommandText, StoredProcName).
                sql_entries = dfm_obj.extract_sql_entries()
                for entry in sql_entries:
                    sql_snippet = " ".join(str(entry["sql"]).split())
                    entry_tables = list(entry.get("tables") or [])
                    if entry.get("is_stored_proc") and entry_tables:
                        proc_name = entry_tables[0]
                        discovered_procs.setdefault(proc_name.lower(), f"{proc_name}|{rel_posix}")
                    else:
                        for tbl in entry_tables:
                            _ensure_inferred_table(tbl, rel_posix)

                    extra_queries.append(
                        {
                            "id": f"QRY-{len(extra_queries) + 1:03d}",
                            "origin": {
                                "source": "source_adapter",
                                "location": f"{rel_posix}:{entry['component']}",
                            },
                            "kind": _classify_delphi_sql_kind(sql_snippet),
                            "tables": entry_tables,
                            "sql_snippet": sql_snippet,
                        }
                    )

                # Garante também tabelas declaradas via TableName sem SQL.Strings.
                for tbl in dfm_obj.extract_referenced_tables():
                    if tbl.lower() not in discovered_procs:
                        _ensure_inferred_table(tbl, rel_posix)

                # Extrai definições tipadas de TField persistentes (Size, Precision, Required, LookupDataSet).
                for field_def in dfm_obj.extract_persistent_fields():
                    tbl_name = field_def.get("table")
                    if not tbl_name:
                        continue
                    tbl_entry = _ensure_inferred_table(
                        str(tbl_name), rel_posix, source="ui_binding"
                    )

                    field_cls = str(field_def["field_class"])
                    raw_type = _format_delphi_field_raw_type(field_def)
                    notes_parts = [f"Dataset={field_def['dataset_name']}"]
                    if field_def.get("lookup_dataset"):
                        notes_parts.append(f"LookupDataSet={field_def['lookup_dataset']}")
                    if field_def.get("key_fields"):
                        notes_parts.append(f"KeyFields={field_def['key_fields']}")

                    fk_target: str | None = None
                    if (
                        field_def.get("lookup_table")
                        and field_def.get("key_fields")
                        and field_def.get("lookup_key_fields")
                    ):
                        key_col = str(field_def["key_fields"]).split(";")[0].strip()
                        ref_col = str(field_def["lookup_key_fields"]).split(";")[0].strip()
                        if key_col and ref_col:
                            tbl_entry["foreign_keys"].append(
                                {
                                    "columns": [key_col],
                                    "ref_table": str(field_def["lookup_table"]),
                                    "ref_columns": [ref_col],
                                }
                            )
                            if key_col.lower() == str(field_def["field_name"]).lower():
                                fk_target = f"{field_def['lookup_table']}.{ref_col}"

                    tbl_entry["columns"].append(
                        {
                            "name": str(field_def["field_name"]),
                            "raw_type": raw_type or field_cls,
                            "canonical_type": str(field_def["canonical_type"]),
                            "length": field_def.get("length"),
                            "precision": field_def.get("precision"),
                            "scale": field_def.get("scale"),
                            "nullable": not bool(field_def.get("required", False)),
                            "default": None,
                            "is_pk": False,
                            "fk_target": fk_target,
                            "notes": ", ".join(notes_parts),
                        }
                    )

            # 2. Todas as units .pas (inclusive units de negócio/DAO sem .dfm homônimo).
            for pas_path in all_files:
                if pas_path.suffix.lower() != ".pas":
                    continue
                rel_posix = pas_path.relative_to(resolved_root).as_posix()
                try:
                    pas_raw = pas_path.read_bytes()
                except OSError:
                    continue
                pas_text, _ = decode_delphi_bytes(pas_raw)
                pas_info = parse_pas_unit(pas_text)

                for frag in pas_info.get("sql_fragments", []):
                    sql_snippet = " ".join(str(frag.get("sql") or "").split())
                    if not sql_snippet:
                        continue
                    frag_tables = list(frag.get("tables") or extract_sql_tables(sql_snippet))
                    kind = _classify_delphi_sql_kind(sql_snippet)
                    if kind == "exec" and frag_tables:
                        for proc_name in frag_tables:
                            discovered_procs.setdefault(
                                proc_name.lower(), f"{proc_name}|{rel_posix}:{frag.get('line', 1)}"
                            )
                    else:
                        for tbl in frag_tables:
                            _ensure_inferred_table(tbl, f"{rel_posix}:{frag.get('line', 1)}")

                    extra_queries.append(
                        {
                            "id": f"QRY-{len(extra_queries) + 1:03d}",
                            "origin": {
                                "source": "source_adapter",
                                "location": f"{rel_posix}:{frag.get('line', 1)}",
                            },
                            "kind": kind,
                            "tables": frag_tables,
                            "sql_snippet": sql_snippet,
                        }
                    )

                for tbl in pas_info.get("referenced_tables", []):
                    if tbl.lower() not in discovered_procs:
                        _ensure_inferred_table(tbl, rel_posix)

        from scripts.data_extractor import extract_static_data_catalog

        catalog = extract_static_data_catalog(
            working_root=resolved_root,
            project=project or resolved_root.name,
            adapter_name=self.name,
            extra_tables=list(extra_tables_map.values()),
            extra_queries=extra_queries,
        )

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
                    "summary": f"Stored procedure '{proc_name}' invocada em artefato Delphi.",
                }
            )
        catalog["programmables"].sort(key=lambda p: (p["kind"], p["name"].lower()))
        return catalog


def _classify_delphi_sql_kind(sql_text: str) -> str:
    """Classifica o verbo SQL principal de uma consulta extraída de DFM ou unit .pas."""
    upper = sql_text.strip().upper()
    if upper.startswith("SELECT"):
        return "select"
    if upper.startswith("INSERT"):
        return "insert"
    if upper.startswith("UPDATE"):
        return "update"
    if upper.startswith("DELETE"):
        return "delete"
    if upper.startswith(("EXEC ", "EXECUTE ")):
        return "exec"
    return "unknown"


def _format_delphi_field_raw_type(field_def: dict[str, Any]) -> str:
    """Monta assinatura legível de tipo bruto para um TField persistente (ex.: TBCDField(14,2))."""
    field_cls = str(field_def["field_class"])
    if field_def.get("precision") is not None:
        if field_def.get("scale") is not None:
            return f"{field_cls}({field_def['precision']},{field_def['scale']})"
        return f"{field_cls}({field_def['precision']})"
    if field_def.get("length") is not None:
        return f"{field_cls}({field_def['length']})"
    return field_cls
