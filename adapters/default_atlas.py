"""Adaptador padrão pass-through integrado ao CodeSteer Atlas MCP."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from adapters.base import DetectionResult, LegacyScreenItem, NormalizedArtifacts

# Diretórios ignorados durante inspeção estritamente read-only do repositório alvo.
IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        ".reforge",
        "dist",
        "build",
        "__pycache__",
        ".code-index",
        ".pytest_cache",
        ".mypy_cache",
        ".next",
        ".nuxt",
        "coverage",
    }
)

# Mapa de extensões modernas indexadas diretamente pelo CodeSteer Atlas.
EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".py": "python",
    ".java": "java",
    ".cs": "csharp",
    ".go": "go",
    ".sql": "sql",
    ".vue": "vue",
    ".svelte": "svelte",
}

# Extensões típicas de arquivos de interface de usuário em stacks modernas.
UI_EXTENSIONS: frozenset[str] = frozenset({".tsx", ".jsx", ".vue", ".svelte", ".html", ".htm"})

# Nomes de diretórios que indicam camadas de interface/rotas/telas.
UI_DIR_HINTS: frozenset[str] = frozenset(
    {
        "pages",
        "screens",
        "views",
        "ui",
        "forms",
        "components",
        "routes",
        "modals",
        "dialogs",
        "templates",
    }
)

# Padrões de nome de arquivo que sugerem telas, formulários ou modais.
UI_FILENAME_PATTERN: re.Pattern[str] = re.compile(
    r"(modal|screen|page|form|view|dialog|window|panel|workspace|dashboard|wizard|drawer)",
    re.IGNORECASE,
)

# Arquivos de teste ou storybook que não representam telas reais de produção.
NON_SCREEN_FILE_PATTERN: re.Pattern[str] = re.compile(
    r"(\.test\.|\.spec\.|\.stories\.|_test\.|test_)",
    re.IGNORECASE,
)

# Controles HTML/JSX e componentes PascalCase usados para estimar densidade visual.
UI_CONTROL_TAG_PATTERN: re.Pattern[str] = re.compile(
    r"<(?i:input|button|select|textarea|form|table|dialog|a|label|fieldset|option)\b"
    r"|<([A-Z][A-Za-z0-9_.]*)\b"
)

# Event handlers comuns em React/JSX, Vue, Svelte e HTML/DOM.
EVENT_HANDLER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(on[A-Z][A-Za-z0-9_]*)\s*="),
    re.compile(r"\b(on(?:click|submit|change|blur|focus|input|keydown|keyup))\s*=", re.IGNORECASE),
    re.compile(r"(@[a-zA-Z][a-zA-Z0-9_.:-]*)\s*="),
    re.compile(r"\b(v-on:[a-zA-Z][a-zA-Z0-9_.:-]*)\s*="),
    re.compile(r"\b(on:[a-zA-Z][a-zA-Z0-9_|-]*)\s*="),
    re.compile(r"addEventListener\(\s*['\"]([a-zA-Z0-9_:-]+)['\"]"),
)

# Referências a tabelas SQL e endpoints REST comuns dentro de telas (Smart UI).
SQL_TABLE_PATTERN: re.Pattern[str] = re.compile(
    r"\b(?:FROM|JOIN|INTO|UPDATE)\s+[`\"'\[]?([a-zA-Z_][a-zA-Z0-9_.]*)[`\"'\]]?",
    re.IGNORECASE,
)
API_ENDPOINT_PATTERN: re.Pattern[str] = re.compile(
    r"['\"`](/api/(?:v\d+/)?[a-zA-Z0-9_/-]+)['\"`]"
)
# Literais de string contendo comandos SQL embutidos em código-fonte.
EMBEDDED_SQL_LITERAL_PATTERN: re.Pattern[str] = re.compile(
    r"""(?P<quote>["'`])(?P<body>(?:SELECT\s+.+?\s+FROM\s+|INSERT\s+INTO\s+|UPDATE\s+[A-Za-z_][A-Za-z0-9_.]*\s+SET\s+|DELETE\s+FROM\s+|EXEC(?:UTE)?\s+)[^{}\n]*?)(?P=quote)""",
    re.IGNORECASE,
)
# Extensões de código-fonte inspecionadas para consultas SQL embutidas.
CODE_SQL_SCAN_EXTENSIONS: frozenset[str] = frozenset(
    {".ts", ".tsx", ".js", ".jsx", ".py", ".java", ".cs", ".go", ".vue", ".svelte"}
)

# Palavras reservadas SQL que não devem ser confundidas com nomes de tabelas.
SQL_STOPWORDS: frozenset[str] = frozenset(
    {
        "select",
        "where",
        "values",
        "set",
        "inner",
        "left",
        "right",
        "outer",
        "cross",
        "on",
        "as",
        "and",
        "or",
        "not",
        "null",
        "true",
        "false",
        "dual",
        "lateral",
        "unnest",
        "the",
        "this",
        "that",
    }
)

# Padrões para inferir título legível da tela sem depender de LLM.
HTML_TITLE_PATTERN: re.Pattern[str] = re.compile(
    r"<(?:title|h1|h2)\b[^>]*>([^<>{}\n]{2,120})</(?:title|h1|h2)>",
    re.IGNORECASE,
)
COMPONENT_DECL_PATTERN: re.Pattern[str] = re.compile(
    r"(?:export\s+default\s+function|export\s+function|export\s+const|function|class)\s+([A-Z][A-Za-z0-9_]*)\b"
)


class DefaultAtlasAdapter:
    """Adaptador universal pass-through para stacks suportadas pelo CodeSteer Atlas."""

    name: str = "default_atlas"

    def detect(self, repo_path: Path) -> DetectionResult:
        """Inspeciona o repositório em modo read-only e verifica disponibilidade do índice Atlas."""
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

        detected_languages: set[str] = set()
        for current_root, dirnames, filenames in os.walk(resolved):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            for filename in sorted(filenames):
                suffix = Path(filename).suffix.lower()
                language = EXTENSION_LANGUAGE_MAP.get(suffix)
                if language is not None:
                    detected_languages.add(language)

        atlas_index_exists = (resolved / ".code-index").is_dir()
        warnings: list[str] = []
        if not atlas_index_exists:
            warnings.append(
                "Índice opcional do CodeSteer Atlas (.code-index) não encontrado. "
                "O Reforge opera normalmente em modo autônomo (Atlas não é mandatório); "
                "para bases médias/grandes, sugere-se executar 'atlas-index --workspace .' "
                "para consultas estruturais com menor consumo de contexto."
            )

        if detected_languages and atlas_index_exists:
            confidence = 0.9
        elif detected_languages:
            confidence = 0.75
        else:
            confidence = 0.5

        return DetectionResult(
            adapter_name=self.name,
            matched=True,
            confidence=confidence,
            detected_languages=sorted(detected_languages),
            requires_staging=False,
            warnings=warnings,
        )

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Executa pass-through estritamente read-only sem criar nem modificar arquivos."""
        _ = staging_dir
        return NormalizedArtifacts(
            working_root=repo_path.resolve(),
            converted_files={},
            unreadable_binaries=[],
        )

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Escaneia deterministicamente arquivos de UI e gera inventário ordenado de telas."""
        resolved_root = working_root.resolve()
        if not resolved_root.exists() or not resolved_root.is_dir():
            return []

        candidate_files: list[Path] = []
        for current_root, dirnames, filenames in os.walk(resolved_root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            root_path = Path(current_root)
            for filename in sorted(filenames):
                file_path = root_path / filename
                rel_path = file_path.relative_to(resolved_root)
                if self._is_ui_candidate(rel_path):
                    candidate_files.append(file_path)

        # Garante ordenação estável por caminho POSIX independente do sistema de arquivos.
        candidate_files.sort(key=lambda path: path.relative_to(resolved_root).as_posix())

        items: list[LegacyScreenItem] = []
        for index, file_path in enumerate(candidate_files, start=1):
            rel_posix = file_path.relative_to(resolved_root).as_posix()
            content = self._read_text_safe(file_path)
            if content is None:
                continue

            title = self._extract_title(content, file_path)
            component_count = self._count_ui_components(content)
            event_handlers = self._extract_event_handlers(content)
            referenced_tables = self._extract_referenced_tables(content)

            items.append(
                LegacyScreenItem(
                    screen_id=f"SCR-{index:03d}",
                    title=title,
                    source_path=rel_posix,
                    component_count=component_count,
                    event_handlers=event_handlers,
                    referenced_tables=referenced_tables,
                )
            )

        return items

    def _is_ui_candidate(self, rel_path: Path) -> bool:
        """Verifica se o caminho relativo corresponde a um arquivo de tela/view/modal."""
        if rel_path.suffix.lower() not in UI_EXTENSIONS:
            return False
        if NON_SCREEN_FILE_PATTERN.search(rel_path.name):
            return False

        parent_parts = {part.lower() for part in rel_path.parts[:-1]}
        if parent_parts & UI_DIR_HINTS:
            return True
        if UI_FILENAME_PATTERN.search(rel_path.stem):
            return True
        return rel_path.suffix.lower() in {".vue", ".svelte", ".html", ".htm"}

    def _read_text_safe(self, file_path: Path) -> str | None:
        """Lê o arquivo em UTF-8 com fallback tolerante sem alterar o arquivo original."""
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                return file_path.read_text(encoding="latin-1")
            except OSError:
                return None
        except OSError:
            return None

    def _extract_title(self, content: str, file_path: Path) -> str:
        """Infere um título legível a partir de heading HTML, componente ou nome do arquivo."""
        html_match = HTML_TITLE_PATTERN.search(content)
        if html_match:
            cleaned = " ".join(html_match.group(1).split())
            if cleaned:
                return cleaned

        comp_match = COMPONENT_DECL_PATTERN.search(content)
        if comp_match:
            return comp_match.group(1)

        # Converte nome do arquivo (snake/kebab) em título legível.
        stem = file_path.stem.replace("_", " ").replace("-", " ").strip()
        return stem or file_path.name

    def _count_ui_components(self, content: str) -> int:
        """Conta aproximadamente controles interativos e componentes JSX/HTML no arquivo."""
        return sum(1 for _ in UI_CONTROL_TAG_PATTERN.finditer(content))

    def _extract_event_handlers(self, content: str) -> list[str]:
        """Extrai e ordena event handlers de interface encontrados no código."""
        handlers: set[str] = set()
        for pattern in EVENT_HANDLER_PATTERNS:
            for match in pattern.finditer(content):
                handler = match.group(1).strip()
                if handler:
                    handlers.add(handler)
        return sorted(handlers)

    def _extract_sql_table_references(self, content: str) -> list[str]:
        """Extrai apenas nomes de tabelas SQL válidos, excluindo endpoints REST (`/api/...`)."""
        tables: set[str] = set()
        for match in SQL_TABLE_PATTERN.finditer(content):
            table = match.group(1).strip()
            if (
                table
                and not table.startswith("/")
                and "://" not in table
                and table.lower() not in SQL_STOPWORDS
            ):
                tables.add(table)
        return sorted(tables)

    def _extract_referenced_tables(self, content: str) -> list[str]:
        """Extrai referências a tabelas SQL e endpoints REST presentes no arquivo de UI."""
        references: set[str] = set(self._extract_sql_table_references(content))
        for match in API_ENDPOINT_PATTERN.finditer(content):
            endpoint = match.group(1).strip()
            if endpoint:
                references.add(endpoint)
        return sorted(references)

    def _extract_embedded_sql_queries(
        self,
        content: str,
        rel_posix: str,
    ) -> list[dict[str, Any]]:
        """Coleta consultas SQL embutidas em código-fonte sem contaminar com endpoints REST."""
        queries: list[dict[str, Any]] = []
        for match in EMBEDDED_SQL_LITERAL_PATTERN.finditer(content):
            snippet = " ".join(match.group("body").split())
            tables = self._extract_sql_table_references(snippet)
            if not tables:
                continue
            line_no = content[: match.start()].count("\n") + 1
            upper = snippet.upper()
            if upper.startswith("SELECT"):
                kind = "select"
            elif upper.startswith("INSERT"):
                kind = "insert"
            elif upper.startswith("UPDATE"):
                kind = "update"
            elif upper.startswith("DELETE"):
                kind = "delete"
            elif upper.startswith("EXEC"):
                kind = "exec"
            else:
                kind = "unknown"
            queries.append(
                {
                    "id": f"QRY-{len(queries) + 1:03d}",
                    "origin": {
                        "source": "embedded_sql",
                        "location": f"{rel_posix}:{line_no}",
                    },
                    "kind": kind,
                    "tables": tables,
                    "sql_snippet": snippet,
                }
            )
        return queries

    def extract_data_inventory(
        self,
        working_root: Path,
        project: str = "",
    ) -> dict[str, Any]:
        """Extrai catálogo determinístico As-Is combinando DDL/ORM estático e SQL embutido."""
        resolved_root = working_root.resolve()
        extra_tables: list[dict[str, Any]] = []
        extra_queries: list[dict[str, Any]] = []

        if resolved_root.exists() and resolved_root.is_dir():
            seen_inferred: set[str] = set()
            for current_root, dirnames, filenames in os.walk(resolved_root):
                dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
                root_path = Path(current_root)
                for filename in sorted(filenames):
                    file_path = root_path / filename
                    rel_path = file_path.relative_to(resolved_root)
                    if rel_path.suffix.lower() not in CODE_SQL_SCAN_EXTENSIONS:
                        continue
                    if NON_SCREEN_FILE_PATTERN.search(rel_path.name):
                        continue
                    content = self._read_text_safe(file_path)
                    if not content:
                        continue
                    rel_posix = rel_path.as_posix()
                    file_queries = self._extract_embedded_sql_queries(content, rel_posix)
                    extra_queries.extend(file_queries)
                    for query in file_queries:
                        for table_name in query["tables"]:
                            if table_name.lower() not in seen_inferred:
                                seen_inferred.add(table_name.lower())
                                extra_tables.append(
                                    {
                                        "name": table_name,
                                        "origin": dict(query["origin"]),
                                        "confidence": "INFERRED",
                                        "columns": [],
                                    }
                                )

        from scripts.data_extractor import extract_static_data_catalog

        return extract_static_data_catalog(
            working_root=resolved_root,
            project=project or resolved_root.name,
            adapter_name=self.name,
            extra_tables=extra_tables,
            extra_queries=extra_queries,
        )
