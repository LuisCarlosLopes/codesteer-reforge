# Contrato de Retrocompatibilidade — *Source Adapters*

O núcleo do **CodeSteer Reforge** e todos os seus schemas (`rule-ledger`, `rule-decisions`, `ux-consolidation-map`, `klm-budget`, `parity-matrix`) são **100% agnósticos de linguagem**.

Isso permite validar o MVP rapidamente sobre **stacks modernas** já indexadas pelo **CodeSteer Atlas** (TypeScript, JavaScript, Python, Java, C#, Go, SQL), mantendo retrocompatibilidade limpa para plugar stacks legadas clássicas como **VB6** e **Delphi** no futuro (Marco M4), sem alterar nenhum agente do núcleo.

---

## 1. Arquitetura Plugável de Adaptadores

```mermaid
flowchart LR
    subgraph Repos["Repositorios de Entrada"]
        R1["MVP M0-M3 - TS, JS, Python, Java, C#, Go, SQL"]
        R2["Futuro M4 - VB6 .frm, .bas, .cls, .vbp"]
        R3["Futuro M4 - Delphi .pas, .dfm binario/texto, .dpr"]
    end

    subgraph Adapters["Camada adapters/"]
        A0["DefaultAtlasAdapter - Pass-through direto para CodeSteer Atlas"]
        A1["VB6Adapter - CP1252 para UTF-8 + parser de controles Begin VB.*"]
        A2["DelphiAdapter - DFM binario para texto em staging + extracao TForm"]
    end

    Core["Nucleo Reforge - Normalizado em legacy-screens.yaml + Atlas"]

    R1 --> A0
    R2 -. "Plugavel no M4" .-> A1
    R3 -. "Plugavel no M4" .-> A2

    A0 --> Core
    A1 --> Core
    A2 --> Core
```

---

## 2. Contrato Python (`adapters/base.py`)

Todos os identificadores e assinaturas ficam em inglês, com comentários explicativos em português:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class DetectionResult:
    """Resultado da deteccao automatica de stack no repositorio legado."""

    adapter_name: str
    matched: bool
    confidence: float  # 0.0 a 1.0
    detected_languages: list[str] = field(default_factory=list)
    requires_staging: bool = False  # True se houver conversao de encoding/binario
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class NormalizedArtifacts:
    """Caminhos de artefatos normalizados em staging (nunca altera o legado)."""

    working_root: Path
    converted_files: dict[str, str] = field(default_factory=dict)  # origem -> staging
    unreadable_binaries: list[str] = field(default_factory=list)  # vira GAP automaticamente


@dataclass(frozen=True)
class LegacyScreenItem:
    """Unidade visual extraida de forma deterministica do codigo legado."""

    screen_id: str
    title: str
    source_path: str
    component_count: int
    event_handlers: list[str] = field(default_factory=list)
    referenced_tables: list[str] = field(default_factory=list)


class SourceAdapter(Protocol):
    """Contrato obrigatorio para qualquer adaptador de linguagem ou plataforma."""

    name: str

    def detect(self, repo_path: Path) -> DetectionResult:
        """Detecta se o repositorio possui assinaturas da stack alvo."""
        ...

    def preprocess(self, repo_path: Path, staging_dir: Path) -> NormalizedArtifacts:
        """Normaliza arquivos em staging_dir sem modificar repo_path."""
        ...

    def extract_ui_inventory(self, working_root: Path) -> list[LegacyScreenItem]:
        """Extrai inventario deterministico de telas/formularios para o discovery."""
        ...
```

---

## 3. Comportamento por Marco

### MVP (Marcos M0–M3): `DefaultAtlasAdapter`
- `detect()`: ativo como fallback universal quando nenhum adaptador especializado é necessário.
- `preprocess()`: *no-op* (aponta diretamente para `repo_path`, zero cópia desnecessária).
- `extract_ui_inventory()`: consulta metadados básicos e rotas/componentes retornados pelo **CodeSteer Atlas** para compor o rascunho inicial de `.reforge/discovery/legacy-screens.yaml`.

### Retrocompatibilidade Implementada (Marco M4): `VB6Adapter` e `DelphiAdapter`

Os dois adaptadores desktop clássicos estão implementados em `adapters/vb6/` e `adapters/delphi/` seguindo exatamente o contrato `SourceAdapter`, registrados polimorficamente em `create_default_registry()` sem tocar nos agentes nem no núcleo:

#### A. Implementação do `VB6Adapter` (`adapters/vb6/`)
- **Detecção:** arquivos `.vbp`, `.frm`, `.bas`, `.cls`.
- **Pré-processamento em `.reforge/staging/` (read-only no original):**
  - Converte arquivos salvos em `Windows-1252` (`cp1252`) para `UTF-8` preservando números de linha.
  - Registra arquivos binários associados (`.frx`, `.ocx`, `.dll` compiladas, referências ActiveX e relatórios Crystal `.rpt`) em `unreadable_binaries` para gerar alertas 🔴 `GAP` explícitos (`discovery/unreadable-binaries-gaps.yaml`).
- **Extração de UI:** lê cabeçalhos `Begin VB.Form`/`Begin VB.MDIForm` e árvore de controles (`TextBox`, `CommandButton`, `MSFlexGrid`, menus) + eventos (`_Click`, `_LostFocus`, `_Validate`) e referências SQL para popular `legacy-screens.yaml`.

#### B. Implementação do `DelphiAdapter` (`adapters/delphi/`)
- **Detecção:** arquivos `.dpr`, `.pas`, `.dfm` (VCL) ou `.fmx` (FireMonkey).
- **Pré-processamento em `.reforge/staging/` (read-only no original):**
  - Detecta `.dfm` salvos em **formato binário** (header `TPF0`) e converte para representação textual equivalente dentro de `.reforge/staging/` usando parser Python puro (`adapters/delphi/dfm_parser.py`, sem depender de Delphi/Windows instalado no macOS/Linux).
  - Normaliza encoding `cp1252` / `ISO-8859-1` → `UTF-8` preservando números de linha.
  - Registra `.bpl`/`.dcu` sem fonte (e `.dfm` binários corrompidos) em `unreadable_binaries` como 🔴 `GAP`.
- **Extração de UI:** lê hierarquia `object FormX: TForm` dos `.dfm`/`.fmx` e liga cada controle visual aos event handlers declarados no `.pas` correspondente (`OnClick`, `OnExit`, `BeforePost` de `TDataSet`) via `adapters/delphi/pas_linker.py`.

---

## 4. Garantia de Imutabilidade

Independentemente do adaptador:
1. O `repo_path` original é sempre tratado como **somente leitura**.
2. Toda normalização (encoding ou conversão `.dfm`) grava apenas em `.reforge/staging/`.
3. Qualquer arquivo compilado/binário sem código-fonte **nunca** é adivinhado pelo LLM: entra automaticamente na lista de `unreadable_binaries` para triagem humana no Gate 1.
