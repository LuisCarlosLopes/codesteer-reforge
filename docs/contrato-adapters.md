# Contrato de Retrocompatibilidade e Extração Estática — *Source Adapters* (v2)

O núcleo do **CodeSteer Reforge v2** e todos os seus **9 JSON Schemas** são **100% agnósticos de linguagem, banco de dados, modelo LLM e harness**.

Toda particularidade de stack legada entra exclusivamente pela camada plugável `adapters/` — agora cobrindo tanto o **inventário determinístico de telas (`legacy-screens.yaml`)** quanto o **catálogo estático completo de banco de dados (`discovery/data-catalog.yaml`)** via `scripts/data_extractor.py` e `extract_data_inventory(...)`.

---

## 1. Arquitetura Plugável de Adaptadores e Extração de Dados

```mermaid
flowchart LR
    subgraph Repos["Repositorios Legados (Read-Only)"]
        R1["Stacks Modernas - TS/JS, Python, Java, C#, Go, SQL, Prisma, SQLAlchemy, Django, TypeORM"]
        R2["VB6 - .vbp, .frm, .ctl, .bas, .cls, .dsr, .sql (+ GAPs .frx/.ocx/.rpt)"]
        R3["Delphi VCL/FMX - .dpr, .pas, .dfm binario/texto, .fmx, TDataModule, .sql"]
    end

    subgraph Adapters["Camada adapters/ + scripts/data_extractor.py"]
        A0["DefaultAtlasAdapter - UI + SQL embutido + DDL/Migrations/ORM"]
        A1["VB6Adapter - CP1252->UTF-8, controles VB.*, DataField/MaxLength, SQL em .bas/.cls/.dsr"]
        A2["DelphiAdapter - DFM TPF0->texto, TField, extract_sql_fragments e todas units .pas"]
        DE["scripts/data_extractor.py - Parser DDL SQL, Migrations e ORMs (Python puro)"]
    end

    Core["Nucleo Reforge v2 - discovery/legacy-screens.yaml + discovery/data-catalog.yaml"]

    R1 --> A0
    R2 --> A1
    R3 --> A2
    A0 --> DE
    A1 --> DE
    A2 --> DE
    DE --> Core
```

---

## 2. Contrato Python (`adapters/base.py`)

Todos os identificadores e assinaturas seguem em inglês, com comentários e docstrings em português:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class DetectionResult:
    """Resultado da detecção automática de stack no repositório legado."""

    adapter_name: str
    matched: bool
    confidence: float  # Intervalo esperado: 0.0 a 1.0
    detected_languages: list[str] = field(default_factory=list)
    requires_staging: bool = False  # True quando houver conversão de encoding/binário
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class NormalizedArtifacts:
    """Caminhos de artefatos normalizados em staging (nunca altera o legado)."""

    working_root: Path
    converted_files: dict[str, str] = field(default_factory=dict)  # origem -> staging
    unreadable_binaries: list[str] = field(default_factory=list)  # vira GAP automaticamente


@dataclass(frozen=True)
class LegacyScreenItem:
    """Unidade visual extraída de forma determinística do código legado."""

    screen_id: str
    title: str
    source_path: str
    component_count: int
    event_handlers: list[str] = field(default_factory=list)
    referenced_tables: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LegacyDataInventory:
    """Inventário determinístico de banco de dados extraído de um repositório legado (As-Is)."""

    project: str
    source_adapter: str
    sql_dialect: str = "ansi_sql"
    tables: list[dict[str, Any]] = field(default_factory=list)
    views: list[dict[str, Any]] = field(default_factory=list)
    programmables: list[dict[str, Any]] = field(default_factory=list)
    embedded_queries: list[dict[str, Any]] = field(default_factory=list)


@runtime_checkable
class SourceAdapter(Protocol):
    """Contrato obrigatório para qualquer adaptador de linguagem ou plataforma.

    Adaptadores concretos podem opcionalmente implementar
    `extract_data_inventory(working_root: Path, project: str = "") -> LegacyDataInventory | dict[str, Any]`
    para enriquecer `discovery/data-catalog.yaml`; o método é opcional no Protocol
    para manter retrocompatibilidade com adaptadores customizados.
    """

    name: str

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta se o repositório possui assinaturas da stack alvo."""
        ...

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Normaliza arquivos em staging_dir sem modificar repo_path."""
        ...

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Extrai inventário determinístico de telas/formulários para o discovery."""
        ...
```

O helper `to_data_catalog_dict(inventory, project=None, adapter_name=None)` normaliza tanto `LegacyDataInventory` quanto dicionários para o contrato exato de `schemas/data-catalog.schema.json`.

---

## 3. Extrator Estático de Dados (`scripts/data_extractor.py`)

O módulo `scripts/data_extractor.py` (invocável via `codesteer-reforge extract-data --repo <legado> --write` ou standalone `python scripts/data_extractor.py --repo <legado> --json`) opera em Python puro, 100% offline e *read-only*, realizando duas funções complementares:

### 3.1 Extração As-Is (`extract_static_data_catalog`) → `discovery/data-catalog.yaml`
Captura e consolida automaticamente, mesclando metadados sem perder precisão ou constraints:
1. **Scripts `.sql` e migrations:** `CREATE TABLE`, `ALTER TABLE` (colunas, PK, FK, `UNIQUE`, `CHECK`), `CREATE [UNIQUE] INDEX`, `CREATE [MATERIALIZED] VIEW`, `CREATE PROCEDURE` / `FUNCTION` / `TRIGGER`, detectando dialeto SQL (`postgresql`, `mysql`, `sqlserver`, `oracle`, `firebird`, `sqlite`, `ansi_sql`) e normalizando tipos (`canonical_type`, `length`, `precision`, `scale`, `nullable`, `default`).
2. **Modelos ORM estáticos:**
   - **Prisma** (`*.prisma` — modelos, tipos, relações e ações referenciais);
   - **Python ORM** (SQLAlchemy `Column(...)` / Django `models.Model`);
   - **TypeORM** (`@Entity`, `@Column`, `@PrimaryGeneratedColumn`, relações).
3. **Consultas SQL embutidas e tabelas extras de adaptadores (`extra_tables`, `extra_queries`):** mescla evidências coletadas por `DefaultAtlasAdapter`, `VB6Adapter` e `DelphiAdapter` com prioridade para definições explícitas de DDL (`CONFIRMED`) e marcação transparente de inferências (`INFERRED`).

### 3.2 Geração To-Be a partir de `reimagine/target-data-model.yaml`
Consumido pelo `codesteer_reforge/slice_exporter.py` no `codesteer-reforge export`:
- Gera **`blueprint/database/schema.sql`** (e `slices/<id>/db-delta.sql` filtrado por `owned_tables`) respeitando a ordem topológica de chaves estrangeiras;
- Renderiza **`blueprint/database/data-dictionary.md`** (`render_data_dictionary_markdown`);
- Renderiza **`blueprint/database/data-lineage.md`** (`render_data_lineage_markdown`) com o rastreamento completo `As-Is → To-Be`.

---

## 4. Comportamento dos 3 Adaptadores Oficiais

### 4.1 `DefaultAtlasAdapter` (`adapters/default_atlas.py`)
- **Detecção:** fallback universal para TypeScript, JavaScript, Python, Java, C#, Go, Vue, Svelte e SQL (com ou sem índice `.code-index/` do CodeSteer Atlas).
- **Pré-processamento:** *no-op* (`requires_staging = False`, zero cópia desnecessária).
- **UI + Dados:** inventaria telas/componentes modernos (`legacy-screens.yaml`), coleta consultas SQL literais embutidas em código (`CODE_SQL_SCAN_EXTENSIONS`) e integra integralmente com `extract_static_data_catalog(...)` para capturar `.sql`, migrations e ORMs em `discovery/data-catalog.yaml`.

### 4.2 `VB6Adapter` (`adapters/vb6/`)
- **Detecção:** arquivos `.vbp`, `.frm`, `.bas`, `.cls` (com verificação de assinatura VB6 `Attribute VB_Name` / `VERSION`).
- **Pré-processamento em `.reforge/staging/` (read-only no original):**
  - Normaliza arquivos de texto VB6 (`.vbp`, `.frm`, `.bas`, `.cls`, `.ctl`, `.dsr`, `.pag`, `.vbg`) e scripts `.sql` auxiliares de `Windows-1252` (`cp1252`) para `UTF-8` preservando números de linha;
  - Registra binários sem código-fonte (`.frx`, `.ocx`, `.dll`, `.exe`, `.rpt`, `.ctx`, `.tlb`, `.vbx`, `.dca`, `.dsx`) em `unreadable_binaries` gerando alertas 🔴 `GAP` em `discovery/unreadable-binaries-gaps.yaml`.
- **Extração de UI (`extract_ui_inventory`):** lê formulários `.frm`/`.ctl`, controles `Begin VB.*`, handlers (`_Click`, `_LostFocus`, `_Validate`) e tabelas referenciadas.
- **Extração de Dados (`extract_data_inventory`):**
  - Varre **`.frm`, `.ctl`, `.bas`, `.cls`, `.dsr` e `.sql`**;
  - Captura *data bindings* visuais (`DataField`, `MaxLength`, `DataFormat` e tipo do controle VB6) inferindo colunas e tipos canônicos (`ui_binding`);
  - Executa `extract_vb6_sql_queries` em módulos `.bas`/`.cls`/`.dsr` (desdobrando concatenações de string VB6 com mapa de linha), registra consultas embutidas e *stored procedures* invocadas via `EXEC`/`ADODB.Command`, mesclando tudo com `extract_static_data_catalog(...)`.

### 4.3 `DelphiAdapter` (`adapters/delphi/`)
- **Detecção:** arquivos `.dpr`, `.dpk`, `.pas` (com assinatura `unit`/`program`/`library`/`package`), `.dfm` (VCL) ou `.fmx` (FireMonkey).
- **Pré-processamento em `.reforge/staging/` (read-only no original):**
  - Detecta `.dfm` binários (cabeçalho `TPF0`) e converte para texto equivalente via parser Python puro (`adapters/delphi/dfm_parser.py`, sem precisar de Delphi ou Windows);
  - Normaliza `.dpr`, `.dpk`, `.pas`, `.inc`, `.dfm`, `.fmx` e `.sql` de `cp1252`/`ISO-8859-1` para `UTF-8` preservando linhas;
  - Registra `.bpl`, `.dcu`, `.dcp`, `.dll`, `.exe`, `.res`, `.dcr`, `.obj` e `.dfm` corrompidos em `unreadable_binaries` como 🔴 `GAP`.
- **Extração de UI (`extract_ui_inventory`):** lê hierarquias `object FormX: TForm` nos `.dfm`/`.fmx` e vincula eventos (`OnClick`, `OnExit`, `BeforePost`) às implementações na unit `.pas` correspondente via `link_dfm_and_pas`.
- **Extração de Dados (`extract_data_inventory`):**
  - Percorre **todos os `.dfm`/`.fmx`** (incluindo **`TDataModule`**, `TFrame` e `TForm`), coletando fragmentos SQL (`extract_sql_fragments` / `extract_sql_entries` em `SQL.Strings`, `CommandText`, `StoredProcName` e `TableName`);
  - Extrai **campos persistentes `TField`** (`extract_persistent_fields`: `TStringField`, `TBCDField`, `TFMTBCDField`, `TIntegerField`, etc., capturando `Size`, `Precision`, `Scale`, `Required` e relacionamentos `LookupDataSet`/`KeyFields`/`LookupKeyFields` convertidos em FKs inferidas);
  - Percorre **todas as units `.pas` do repositório** (inclusive units puras de negócio/DAO sem `.dfm` homônimo) via `parse_pas_unit` / `_extract_pas_sql_fragments`, mesclando todas as tabelas, queries e *stored procedures* com os scripts `.sql` via `extract_static_data_catalog(...)`.

---

## 5. Garantia de Imutabilidade e Portabilidade (P3 e P8)

Independentemente do adaptador:
1. O `repo_path` original é sempre tratado como **estritamente somente leitura**;
2. Toda conversão de encoding (`cp1252`) ou de `.dfm` binário grava apenas em `.reforge/staging/` (ou `.reforge/modules/<slug>/staging/`);
3. Todo arquivo compilado/binário sem fonte nunca é adivinhado pelo LLM: vira alerta 🔴 `GAP` para triagem humana no Gate 1 ou importação de evidência autenticada (`codesteer-reforge evidence import`);
4. Todos os adaptadores e o `data_extractor.py` operam em Python 3.11+ puro, com `pathlib.Path`, `encoding="utf-8"` e `newline="\n"`, executando de forma idêntica em Linux, Windows e macOS.
