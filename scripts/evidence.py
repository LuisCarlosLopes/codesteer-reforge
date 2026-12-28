"""Motor determinístico de evidências autenticadas, importação estruturada e paginação por orçamento."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

# Permite execução direta via `python scripts/evidence.py` sem alterar PYTHONPATH.
if __package__ in {None, ""}:
    _ROOT_DIR = Path(__file__).resolve().parent.parent
    if str(_ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(_ROOT_DIR))

from scripts._platform import configure_utf8_stdio, resolve_user_path

# Orçamento padrão de entrega inline para agentes (32 KiB, evitando estouro de contexto).
DEFAULT_DELIVERY_BUDGET_BYTES: int = 32_768
MIN_DELIVERY_BUDGET_BYTES: int = 512

EVIDENCE_BUNDLE_REL_PATH: Path = Path("discovery") / "evidence-bundle.yaml"
EVIDENCE_SCHEMA_NAME: str = "evidence-bundle.schema.json"

VALID_AUTHORITIES: tuple[str, ...] = ("observed", "derived", "inferred")
VALID_SOURCE_KINDS: tuple[str, ...] = (
    "code",
    "sql_static",
    "screenshot",
    "shadow_it",
    "interview",
    "external_evidence",
)
VALID_INSPECT_VIEWS: tuple[str, ...] = (
    "summary",
    "rules",
    "unknowns",
    "screens",
    "data",
    "parity",
    "evidence",
)


def _utc_now_iso() -> str:
    """Retorna timestamp UTC real do sistema em formato ISO-8601."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def compute_bytes_sha256(content: bytes) -> str:
    """Calcula digest SHA-256 canônico prefixado ('sha256:<hex>') de bytes."""
    return f"sha256:{hashlib.sha256(content).hexdigest()}"


def compute_file_sha256(file_path: Path) -> str:
    """Calcula digest SHA-256 de um arquivo em modo estritamente read-only."""
    resolved = resolve_user_path(file_path)
    if not resolved.is_file():
        raise FileNotFoundError(f"Arquivo de evidência não encontrado: {file_path}")
    hasher = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            hasher.update(chunk)
    return f"sha256:{hasher.hexdigest()}"


def compute_evidence_id(
    *,
    source_kind: str,
    location: str,
    artifact_digest: str,
    authority: str,
    summary: str,
    provider: str = "local",
    upstream_evidence_id: str | None = None,
) -> str:
    """Gera identificador determinístico autenticado (`ev_<16 hex>`) a partir dos campos canônicos."""
    canonical_payload = {
        "source_kind": source_kind,
        "location": location,
        "artifact_digest": artifact_digest,
        "authority": authority,
        "summary": summary,
        "provider": provider,
        "upstream_evidence_id": upstream_evidence_id or "",
    }
    serialized = json.dumps(
        canonical_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"ev_{hashlib.sha256(serialized).hexdigest()[:16]}"


def _resolve_evidence_schema_path(schemas_dir: Path | None = None) -> Path:
    """Localiza schemas/evidence-bundle.schema.json no repositório ou no pacote instalado."""
    from scripts.ledger_check import resolve_schemas_dir

    resolved_dir = resolve_schemas_dir(schemas_dir)
    schema_path = resolved_dir / EVIDENCE_SCHEMA_NAME
    if not schema_path.is_file():
        raise FileNotFoundError(f"Schema de evidências não encontrado: {schema_path}")
    return schema_path


def verify_evidence_record(record: dict[str, Any]) -> list[str]:
    """Verifica a autenticidade criptográfica de um registro individual de evidência."""
    issues: list[str] = []
    evidence_id = record.get("evidence_id")
    if not isinstance(evidence_id, str) or not evidence_id.startswith("ev_"):
        issues.append("Campo evidence_id ausente ou fora do padrão ev_<hex>.")
        return issues

    required = ("source_kind", "location", "artifact_digest", "authority", "summary", "provider")
    missing = [key for key in required if not isinstance(record.get(key), str) or not record[key]]
    if missing:
        issues.append(f"Campos obrigatórios ausentes no registro {evidence_id}: {', '.join(missing)}.")
        return issues

    expected_id = compute_evidence_id(
        source_kind=str(record["source_kind"]),
        location=str(record["location"]),
        artifact_digest=str(record["artifact_digest"]),
        authority=str(record["authority"]),
        summary=str(record["summary"]),
        provider=str(record["provider"]),
        upstream_evidence_id=(
            str(record["upstream_evidence_id"])
            if isinstance(record.get("upstream_evidence_id"), str)
            and record["upstream_evidence_id"]
            else None
        ),
    )
    if evidence_id != expected_id:
        issues.append(
            f"evidence_id adulterado ou inconsistente: declarado '{evidence_id}', "
            f"esperado '{expected_id}'."
        )
    return issues


def load_evidence_bundle(
    reforge_dir: Path,
    schemas_dir: Path | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Carrega e valida discovery/evidence-bundle.yaml (retorna None se ausente)."""
    resolved = resolve_user_path(reforge_dir)
    bundle_path = resolved / EVIDENCE_BUNDLE_REL_PATH
    if not bundle_path.is_file():
        return None, []

    issues: list[dict[str, Any]] = []
    try:
        raw_text = bundle_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError) as exc:
        issues.append(
            {
                "code": "EVIDENCE_PARSE_ERROR",
                "file": EVIDENCE_BUNDLE_REL_PATH.as_posix(),
                "message": f"Falha ao ler evidence-bundle.yaml: {exc}",
            }
        )
        return None, issues

    if not isinstance(data, dict):
        issues.append(
            {
                "code": "EVIDENCE_SCHEMA_ERROR",
                "file": EVIDENCE_BUNDLE_REL_PATH.as_posix(),
                "message": "O documento raiz de evidence-bundle.yaml deve ser um objeto YAML.",
            }
        )
        return None, issues

    schema = json.loads(_resolve_evidence_schema_path(schemas_dir).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    for err in sorted(
        validator.iter_errors(data),
        key=lambda e: ([str(p) for p in e.absolute_path], e.message),
    ):
        path_str = ".".join(str(p) for p in err.absolute_path) or "$"
        issues.append(
            {
                "code": "EVIDENCE_SCHEMA_ERROR",
                "file": EVIDENCE_BUNDLE_REL_PATH.as_posix(),
                "path": path_str,
                "message": f"[{path_str}] {err.message}",
            }
        )

    seen_ids: set[str] = set()
    for idx, record in enumerate(data.get("records") or []):
        if not isinstance(record, dict):
            continue
        ev_id = record.get("evidence_id")
        if isinstance(ev_id, str):
            if ev_id in seen_ids:
                issues.append(
                    {
                        "code": "DUPLICATE_EVIDENCE_ID",
                        "file": EVIDENCE_BUNDLE_REL_PATH.as_posix(),
                        "path": f"records[{idx}].evidence_id",
                        "message": f"evidence_id duplicado no bundle: {ev_id}",
                    }
                )
            seen_ids.add(ev_id)
        for msg in verify_evidence_record(record):
            issues.append(
                {
                    "code": "INVALID_EVIDENCE_DIGEST",
                    "file": EVIDENCE_BUNDLE_REL_PATH.as_posix(),
                    "path": f"records[{idx}]",
                    "evidence_id": ev_id,
                    "message": msg,
                }
            )

    return data, issues


def verify_evidence_bundle(
    reforge_dir: Path,
    schemas_dir: Path | None = None,
) -> dict[str, Any]:
    """Executa auditoria determinística completa de discovery/evidence-bundle.yaml."""
    resolved = resolve_user_path(reforge_dir)
    bundle_path = resolved / EVIDENCE_BUNDLE_REL_PATH
    if not bundle_path.is_file():
        return {
            "exists": False,
            "valid": True,
            "bundle_path": str(bundle_path),
            "records_count": 0,
            "issues": [],
        }

    data, issues = load_evidence_bundle(resolved, schemas_dir=schemas_dir)
    records = data.get("records", []) if isinstance(data, dict) else []
    return {
        "exists": True,
        "valid": len(issues) == 0,
        "bundle_path": str(bundle_path),
        "records_count": len(records) if isinstance(records, list) else 0,
        "issues": issues,
    }


def _looks_like_external_evidence_payload(payload: Any) -> bool:
    """Detecta se um objeto JSON segue o envelope estruturado de evidência externa."""
    if not isinstance(payload, dict):
        return False
    if isinstance(payload.get("evidence_id"), str) and (
        "normalized_result" in payload or "analysis_profile" in payload or "raw_result" in payload
    ):
        return True
    if isinstance(payload.get("summary"), dict) and "delivery" in payload:
        return isinstance(payload["summary"].get("evidence_id"), str)
    return False


def _map_external_authority(payload: dict[str, Any]) -> str:
    """Mapeia confiança/fonte de um payload JSON externo para a escala de autoridade do Reforge."""
    raw_conf = str(payload.get("confidence") or payload.get("authority") or "").strip().lower()
    if raw_conf in {"observed", "derived", "inferred"}:
        return raw_conf
    normalized = payload.get("normalized_result")
    if isinstance(normalized, dict):
        nested_conf = str(
            normalized.get("confidence") or normalized.get("authority") or ""
        ).strip().lower()
        if nested_conf in {"observed", "derived", "inferred"}:
            return nested_conf
    # Sem declaração explícita, assume 'derived' se houver resultado normalizado de análise estática.
    return "derived" if isinstance(normalized, dict) else "inferred"


def _extract_external_limitations(payload: dict[str, Any]) -> list[str]:
    """Extrai limitações explícitas declaradas em registros estruturados de evidência externa."""
    limitations: list[str] = []
    for container in (payload, payload.get("normalized_result")):
        if not isinstance(container, dict):
            continue
        raw = container.get("limitations")
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    limitations.append(item.strip())
                elif isinstance(item, dict):
                    desc = item.get("message") or item.get("reason") or item.get("code")
                    if isinstance(desc, str) and desc.strip():
                        limitations.append(desc.strip())
    return list(dict.fromkeys(limitations))


def parse_external_evidence_json(
    raw_payload: dict[str, Any],
    *,
    artifact_digest: str,
    default_location: str,
    provider_name: str = "external_inspector",
    override_authority: str | None = None,
    override_location: str | None = None,
    override_summary: str | None = None,
    rule_ids: list[str] | None = None,
    extra_limitations: list[str] | None = None,
) -> dict[str, Any]:
    """Converte um JSON estruturado de evidência externa em registro autenticado do CodeSteer Reforge."""
    # Trata envelope com resumo e metadados de entrega: {"summary": {...}, "delivery": {...}}.
    effective = (
        raw_payload["summary"]
        if isinstance(raw_payload.get("summary"), dict) and "delivery" in raw_payload
        else raw_payload
    )

    upstream_id = str(effective.get("evidence_id") or "").strip() or None
    authority = override_authority or _map_external_authority(effective)
    if authority not in VALID_AUTHORITIES:
        raise ValueError(
            f"Autoridade inválida '{authority}'. Use uma de: {', '.join(VALID_AUTHORITIES)}."
        )

    normalized = effective.get("normalized_result")
    inferred_location = default_location
    if isinstance(normalized, dict):
        for key in ("target", "target_path", "path", "binary_path", "artifact_path"):
            val = normalized.get(key)
            if isinstance(val, str) and val.strip():
                inferred_location = val.strip()
                break

    location = (override_location or inferred_location).strip()

    tool_name = (
        str(
            effective.get("tool")
            or effective.get("operation")
            or effective.get("kind")
            or provider_name
        ).strip()
    )
    if override_summary:
        summary = override_summary.strip()
    else:
        parent_id = (
            normalized.get("parent_evidence_id")
            if isinstance(normalized, dict)
            else None
        )
        if isinstance(parent_id, str) and parent_id:
            summary = (
                f"Evidência externa ({tool_name}) resumida com referência retida "
                f"parent_evidence_id={parent_id}."
            )
        else:
            summary = f"Evidência externa importada ({tool_name}) para {location}."

    limitations = _extract_external_limitations(effective)
    if extra_limitations:
        limitations.extend(item.strip() for item in extra_limitations if item.strip())
    limitations = list(dict.fromkeys(limitations))

    source_kind = "external_evidence"
    provider = provider_name
    evidence_id = compute_evidence_id(
        source_kind=source_kind,
        location=location,
        artifact_digest=artifact_digest,
        authority=authority,
        summary=summary,
        provider=provider,
        upstream_evidence_id=upstream_id,
    )

    metadata: dict[str, Any] = {"external_tool": tool_name}
    if "analysis_profile" in effective:
        metadata["analysis_profile"] = effective.get("analysis_profile")
    if isinstance(raw_payload.get("delivery"), dict):
        metadata["external_delivery"] = raw_payload["delivery"]
    if isinstance(normalized, dict) and isinstance(normalized.get("parent_evidence_id"), str):
        metadata["parent_evidence_id"] = normalized["parent_evidence_id"]

    record: dict[str, Any] = {
        "evidence_id": evidence_id,
        "source_kind": source_kind,
        "authority": authority,
        "provider": provider,
        "location": location,
        "artifact_digest": artifact_digest,
        "summary": summary,
        "recorded_at": _utc_now_iso(),
        "metadata": metadata,
    }
    if upstream_id:
        record["upstream_evidence_id"] = upstream_id
    if rule_ids:
        record["rule_ids"] = sorted(set(rule_ids))
    if limitations:
        record["limitations"] = limitations
    return record


def import_evidence_to_bundle(
    reforge_dir: Path,
    input_file: Path,
    *,
    project: str | None = None,
    source_kind: str | None = None,
    authority: str | None = None,
    location: str | None = None,
    summary: str | None = None,
    provider: str = "auto",
    rule_ids: list[str] | None = None,
    limitations: list[str] | None = None,
    schemas_dir: Path | None = None,
) -> dict[str, Any]:
    """Importa evidência local ou JSON estruturado externo para discovery/evidence-bundle.yaml de forma idempotente."""
    resolved_reforge = resolve_user_path(reforge_dir)
    resolved_input = resolve_user_path(input_file)
    if not resolved_input.is_file():
        raise FileNotFoundError(f"Arquivo de entrada para evidência não encontrado: {input_file}")

    artifact_digest = compute_file_sha256(resolved_input)
    default_location = resolved_input.name

    parsed_json: Any = None
    if resolved_input.suffix.lower() == ".json":
        try:
            parsed_json = json.loads(resolved_input.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            parsed_json = None

    use_external_json = provider == "external_inspector" or (
        provider == "auto" and _looks_like_external_evidence_payload(parsed_json)
    )

    if use_external_json:
        if not isinstance(parsed_json, dict):
            raise ValueError(
                f"Arquivo '{input_file}' não contém um objeto JSON estruturado válido de evidência externa."
            )
        record = parse_external_evidence_json(
            parsed_json,
            artifact_digest=artifact_digest,
            default_location=default_location,
            provider_name="external_inspector" if provider == "auto" else provider,
            override_authority=authority,
            override_location=location,
            override_summary=summary,
            rule_ids=rule_ids,
            extra_limitations=limitations,
        )
    else:
        effective_source = source_kind or "code"
        if effective_source not in VALID_SOURCE_KINDS:
            raise ValueError(
                f"source_kind inválido '{effective_source}'. "
                f"Use um de: {', '.join(VALID_SOURCE_KINDS)}."
            )
        effective_authority = authority or "observed"
        if effective_authority not in VALID_AUTHORITIES:
            raise ValueError(
                f"Autoridade inválida '{effective_authority}'. "
                f"Use uma de: {', '.join(VALID_AUTHORITIES)}."
            )
        effective_provider = "local" if provider == "auto" else provider.strip()
        if not effective_provider:
            raise ValueError("O campo provider não pode ser vazio.")
        effective_location = (location or default_location).strip()
        effective_summary = (
            summary.strip()
            if summary and summary.strip()
            else f"Evidência local ({effective_source}) registrada para {effective_location}."
        )
        evidence_id = compute_evidence_id(
            source_kind=effective_source,
            location=effective_location,
            artifact_digest=artifact_digest,
            authority=effective_authority,
            summary=effective_summary,
            provider=effective_provider,
        )
        record = {
            "evidence_id": evidence_id,
            "source_kind": effective_source,
            "authority": effective_authority,
            "provider": effective_provider,
            "location": effective_location,
            "artifact_digest": artifact_digest,
            "summary": effective_summary,
            "recorded_at": _utc_now_iso(),
        }
        if rule_ids:
            record["rule_ids"] = sorted(set(rule_ids))
        if limitations:
            clean_lim = [item.strip() for item in limitations if item.strip()]
            if clean_lim:
                record["limitations"] = list(dict.fromkeys(clean_lim))

    bundle_path = (resolved_reforge / EVIDENCE_BUNDLE_REL_PATH).resolve()
    if not bundle_path.is_relative_to(resolved_reforge):
        raise ValueError(f"Caminho de bundle inválido fora de .reforge/: {bundle_path}")

    existing_data: dict[str, Any]
    if bundle_path.is_file():
        loaded = yaml.safe_load(bundle_path.read_text(encoding="utf-8"))
        existing_data = loaded if isinstance(loaded, dict) else {}
    else:
        existing_data = {}

    project_name = project or existing_data.get("project")
    if not project_name:
        ledger_path = resolved_reforge / "discovery" / "rule-ledger.yaml"
        if ledger_path.is_file():
            ledger_data = yaml.safe_load(ledger_path.read_text(encoding="utf-8"))
            if isinstance(ledger_data, dict) and isinstance(ledger_data.get("project"), str):
                project_name = ledger_data["project"]
    if not project_name:
        project_name = resolved_reforge.parent.name or resolved_reforge.name

    records: list[dict[str, Any]] = list(existing_data.get("records") or [])
    status = "added"
    for idx, current in enumerate(records):
        if isinstance(current, dict) and current.get("evidence_id") == record["evidence_id"]:
            # Mescla rule_ids e limitations sem perder rastreabilidade já registrada.
            merged_rules = sorted(
                set(current.get("rule_ids") or []) | set(record.get("rule_ids") or [])
            )
            merged_lim = list(
                dict.fromkeys(
                    list(current.get("limitations") or []) + list(record.get("limitations") or [])
                )
            )
            updated = dict(record)
            if merged_rules:
                updated["rule_ids"] = merged_rules
            if merged_lim:
                updated["limitations"] = merged_lim
            records[idx] = updated
            record = updated
            status = "updated"
            break
    else:
        records.append(record)

    bundle_payload = {
        "version": 1,
        "project": str(project_name),
        "records": records,
    }

    # Valida contra JSON Schema antes de gravar em disco.
    schema = json.loads(_resolve_evidence_schema_path(schemas_dir).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    schema_errors = list(validator.iter_errors(bundle_payload))
    if schema_errors:
        first = schema_errors[0]
        raise ValueError(f"Registro de evidência inválido contra o schema: {first.message}")

    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_text(
        yaml.safe_dump(bundle_payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
        newline="\n",
    )

    return {
        "status": status,
        "bundle_path": str(bundle_path),
        "records_total": len(records),
        "record": record,
    }


def _safe_load_yaml(path: Path) -> dict[str, Any] | None:
    """Lê um arquivo YAML de forma tolerante (retorna None se ausente ou inválido)."""
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, yaml.YAMLError):
        return None


def _paginate_with_budget(
    items: list[dict[str, Any]],
    *,
    base_envelope: dict[str, Any],
    offset: int,
    limit: int,
    budget_bytes: int,
) -> dict[str, Any]:
    """Aplica paginação determinística respeitando o orçamento de entrega (delivery budget) em bytes UTF-8."""
    total_items = len(items)
    sliced = items[offset : offset + limit]

    selected: list[dict[str, Any]] = []
    truncated_by_budget = False

    for item in sliced:
        candidate_list = selected + [item]
        probe = dict(base_envelope)
        probe["items"] = candidate_list
        probe["delivery"] = {
            "budget_bytes": budget_bytes,
            "returned_bytes": 0,
            "truncated": False,
            "total_items": total_items,
            "returned_items": len(candidate_list),
            "offset": offset,
            "limit": limit,
            "has_more": (offset + len(candidate_list)) < total_items,
            "next_offset": (
                offset + len(candidate_list) if (offset + len(candidate_list)) < total_items else None
            ),
        }
        encoded_size = len(json.dumps(probe, ensure_ascii=False).encode("utf-8"))
        if encoded_size > budget_bytes and selected:
            truncated_by_budget = True
            break
        selected = candidate_list
        if encoded_size > budget_bytes and not selected:
            truncated_by_budget = True
            break

    has_more = (offset + len(selected)) < total_items
    next_offset = (offset + len(selected)) if has_more else None
    result = dict(base_envelope)
    result["items"] = selected
    result["delivery"] = {
        "budget_bytes": budget_bytes,
        "returned_bytes": 0,
        "truncated": truncated_by_budget,
        "total_items": total_items,
        "returned_items": len(selected),
        "offset": offset,
        "limit": limit,
        "has_more": has_more,
        "next_offset": next_offset,
    }
    final_size = len(json.dumps(result, ensure_ascii=False).encode("utf-8"))
    result["delivery"]["returned_bytes"] = final_size
    return result


def inspect_reforge_view(
    reforge_dir: Path,
    *,
    view: str = "summary",
    offset: int = 0,
    limit: int = 20,
    budget_bytes: int = DEFAULT_DELIVERY_BUDGET_BYTES,
    confidence: str | None = None,
    domain: str | None = None,
) -> dict[str, Any]:
    """Projeta visões compactas e paginadas de .reforge/ respeitando o orçamento de contexto."""
    if view not in VALID_INSPECT_VIEWS:
        raise ValueError(f"Visão inválida '{view}'. Use uma de: {', '.join(VALID_INSPECT_VIEWS)}.")
    if offset < 0:
        raise ValueError("--offset deve ser maior ou igual a 0.")
    if limit < 1:
        raise ValueError("--limit deve ser maior ou igual a 1.")
    if budget_bytes < MIN_DELIVERY_BUDGET_BYTES:
        raise ValueError(f"--budget-bytes deve ser >= {MIN_DELIVERY_BUDGET_BYTES}.")

    resolved = resolve_user_path(reforge_dir)
    if not resolved.exists() or not resolved.is_dir():
        raise FileNotFoundError(f"Diretório Reforge não encontrado: {reforge_dir}")

    ledger = _safe_load_yaml(resolved / "discovery" / "rule-ledger.yaml") or {}
    decisions = _safe_load_yaml(resolved / "reimagine" / "rule-decisions.yaml") or {}
    screens_doc = _safe_load_yaml(resolved / "discovery" / "legacy-screens.yaml") or {}
    data_catalog_doc = _safe_load_yaml(resolved / "discovery" / "data-catalog.yaml") or {}
    ux_doc = _safe_load_yaml(resolved / "reimagine" / "ux-consolidation-map.yaml") or {}
    parity_doc = _safe_load_yaml(resolved / "verification" / "parity-matrix.yaml") or {}
    evidence_doc = _safe_load_yaml(resolved / EVIDENCE_BUNDLE_REL_PATH) or {}
    binary_gaps_doc = _safe_load_yaml(resolved / "discovery" / "unreadable-binaries-gaps.yaml") or {}

    rules = [r for r in (ledger.get("rules") or []) if isinstance(r, dict)]
    decision_map = {
        str(d["rule_id"]): d
        for d in (decisions.get("decisions") or [])
        if isinstance(d, dict) and isinstance(d.get("rule_id"), str)
    }

    if view == "summary":
        conf_counts = {"CONFIRMED": 0, "INFERRED": 0, "GAP": 0}
        unknown_open_count = 0
        domains: dict[str, int] = {}
        for rule in rules:
            conf = str(rule.get("confidence") or "")
            if conf in conf_counts:
                conf_counts[conf] += 1
            dom = str(rule.get("domain") or "unknown")
            domains[dom] = domains.get(dom, 0) + 1
            ul = rule.get("unknown_lifecycle")
            if isinstance(ul, dict) and ul.get("status") in {"open", "reopened"}:
                unknown_open_count += 1

        verdict_counts: dict[str, int] = {}
        for dec in decision_map.values():
            verdict = str(dec.get("verdict") or "UNKNOWN")
            verdict_counts[verdict] = verdict_counts.get(verdict, 0) + 1

        unreadable_binaries = list(screens_doc.get("unreadable_binaries") or [])
        binary_gap_rules = list(binary_gaps_doc.get("rules") or [])

        payload: dict[str, Any] = {
            "view": "summary",
            "reforge_dir": str(resolved),
            "project": ledger.get("project") or screens_doc.get("project") or resolved.name,
            "counts": {
                "rules_total": len(rules),
                "confidence": conf_counts,
                "active_unknown_lifecycle": unknown_open_count,
                "decisions_total": len(decision_map),
                "verdicts": verdict_counts,
                "legacy_screens_total": len(screens_doc.get("screens") or []),
                "data_tables_total": len(data_catalog_doc.get("tables") or []),
                "unreadable_binaries_total": len(unreadable_binaries),
                "binary_gap_drafts_total": len(binary_gap_rules),
                "workspaces_total": len(ux_doc.get("workspaces") or []),
                "parity_entries_total": len(parity_doc.get("coverage") or []),
                "evidence_records_total": len(evidence_doc.get("records") or []),
            },
            "domains": dict(sorted(domains.items())),
            "available_views": list(VALID_INSPECT_VIEWS),
        }
        if unreadable_binaries:
            payload["binary_gap_hint"] = (
                "Existem artefatos binários sem código-fonte. Faça triagem humana no Gate 1 ou "
                "importe evidência estática externa autenticada com "
                "'codesteer-reforge evidence import <arquivo.json>'."
            )
        encoded_size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        payload["delivery"] = {
            "budget_bytes": budget_bytes,
            "returned_bytes": encoded_size,
            "truncated": encoded_size > budget_bytes,
        }
        return payload

    if view == "rules":
        filtered: list[dict[str, Any]] = []
        for rule in rules:
            if confidence and str(rule.get("confidence") or "").upper() != confidence.upper():
                continue
            if domain and str(rule.get("domain") or "").lower() != domain.lower():
                continue
            rule_id = str(rule.get("id") or "")
            dec = decision_map.get(rule_id)
            enriched = dict(rule)
            if dec is not None:
                enriched["verdict"] = dec.get("verdict")
                if dec.get("intended_divergence_id"):
                    enriched["intended_divergence_id"] = dec.get("intended_divergence_id")
            filtered.append(enriched)
        return _paginate_with_budget(
            filtered,
            base_envelope={
                "view": "rules",
                "reforge_dir": str(resolved),
                "filters": {"confidence": confidence, "domain": domain},
            },
            offset=offset,
            limit=limit,
            budget_bytes=budget_bytes,
        )

    if view == "unknowns":
        unknowns: list[dict[str, Any]] = []
        for rule in rules:
            conf = str(rule.get("confidence") or "")
            ul = rule.get("unknown_lifecycle")
            ul_status = ul.get("status") if isinstance(ul, dict) else None
            if conf in {"GAP", "INFERRED"} or ul_status in {"open", "reopened"}:
                rule_id = str(rule.get("id") or "")
                dec = decision_map.get(rule_id)
                unknowns.append(
                    {
                        "id": rule_id,
                        "domain": rule.get("domain"),
                        "title": rule.get("title"),
                        "confidence": conf,
                        "unknown_lifecycle": ul,
                        "origin": rule.get("origin"),
                        "verdict": dec.get("verdict") if dec else None,
                        "source_artifact": "discovery/rule-ledger.yaml",
                    }
                )
        for draft in binary_gaps_doc.get("rules") or []:
            if not isinstance(draft, dict):
                continue
            unknowns.append(
                {
                    "id": draft.get("id"),
                    "domain": draft.get("domain"),
                    "title": draft.get("title"),
                    "confidence": draft.get("confidence", "GAP"),
                    "origin": draft.get("origin"),
                    "source_artifact": "discovery/unreadable-binaries-gaps.yaml",
                }
            )
        return _paginate_with_budget(
            unknowns,
            base_envelope={"view": "unknowns", "reforge_dir": str(resolved)},
            offset=offset,
            limit=limit,
            budget_bytes=budget_bytes,
        )

    if view == "screens":
        screens = [s for s in (screens_doc.get("screens") or []) if isinstance(s, dict)]
        return _paginate_with_budget(
            screens,
            base_envelope={
                "view": "screens",
                "reforge_dir": str(resolved),
                "adapter": screens_doc.get("adapter"),
                "unreadable_binaries": list(screens_doc.get("unreadable_binaries") or []),
            },
            offset=offset,
            limit=limit,
            budget_bytes=budget_bytes,
        )

    if view == "data":
        data_items: list[dict[str, Any]] = []
        for tbl in data_catalog_doc.get("tables") or []:
            if not isinstance(tbl, dict):
                continue
            if confidence and str(tbl.get("confidence") or "").upper() != confidence.upper():
                continue
            columns = tbl.get("columns") if isinstance(tbl.get("columns"), list) else []
            item: dict[str, Any] = {
                "kind": "table",
                "name": tbl.get("name"),
                "column_count": len(columns),
                "confidence": tbl.get("confidence"),
                "origin": tbl.get("origin"),
            }
            if tbl.get("schema"):
                item["schema"] = tbl.get("schema")
            if isinstance(tbl.get("primary_key"), list) and tbl["primary_key"]:
                item["primary_key"] = list(tbl["primary_key"])
            data_items.append(item)

        for vw in data_catalog_doc.get("views") or []:
            if not isinstance(vw, dict):
                continue
            if confidence and str(vw.get("confidence") or "").upper() != confidence.upper():
                continue
            view_item: dict[str, Any] = {
                "kind": "view",
                "name": vw.get("name"),
                "confidence": vw.get("confidence"),
                "origin": vw.get("origin"),
            }
            if isinstance(vw.get("referenced_tables"), list):
                view_item["referenced_tables"] = list(vw["referenced_tables"])
            data_items.append(view_item)

        for prog in data_catalog_doc.get("programmables") or []:
            if not isinstance(prog, dict):
                continue
            if confidence and str(prog.get("confidence") or "").upper() != confidence.upper():
                continue
            prog_kind = str(prog.get("kind") or "procedure").strip().lower()
            if prog_kind not in {"procedure", "function", "trigger"}:
                prog_kind = "procedure"
            prog_item: dict[str, Any] = {
                "kind": prog_kind,
                "name": prog.get("name"),
                "confidence": prog.get("confidence"),
                "origin": prog.get("origin"),
            }
            if isinstance(prog.get("tables_read"), list):
                prog_item["tables_read"] = list(prog["tables_read"])
            if isinstance(prog.get("tables_written"), list):
                prog_item["tables_written"] = list(prog["tables_written"])
            if prog.get("summary"):
                prog_item["summary"] = prog.get("summary")
            data_items.append(prog_item)

        return _paginate_with_budget(
            data_items,
            base_envelope={
                "view": "data",
                "reforge_dir": str(resolved),
                "catalog_exists": (resolved / "discovery" / "data-catalog.yaml").is_file(),
                "sql_dialect": data_catalog_doc.get("sql_dialect"),
                "source_adapter": data_catalog_doc.get("source_adapter"),
            },
            offset=offset,
            limit=limit,
            budget_bytes=budget_bytes,
        )

    if view == "parity":
        entries = [e for e in (parity_doc.get("coverage") or []) if isinstance(e, dict)]
        return _paginate_with_budget(
            entries,
            base_envelope={"view": "parity", "reforge_dir": str(resolved)},
            offset=offset,
            limit=limit,
            budget_bytes=budget_bytes,
        )

    # view == "evidence"
    records = [r for r in (evidence_doc.get("records") or []) if isinstance(r, dict)]
    return _paginate_with_budget(
        records,
        base_envelope={
            "view": "evidence",
            "reforge_dir": str(resolved),
            "bundle_exists": (resolved / EVIDENCE_BUNDLE_REL_PATH).is_file(),
        },
        offset=offset,
        limit=limit,
        budget_bytes=budget_bytes,
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    """Constrói parser CLI standalone para scripts/evidence.py."""
    parser = argparse.ArgumentParser(
        description="Inspeciona artefatos Reforge com orçamento de entrega e gerencia evidências autenticadas."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    inspect_p = sub.add_parser("inspect", help="Projeta visão paginada de .reforge/.")
    inspect_p.add_argument("reforge_dir", type=Path)
    inspect_p.add_argument("--view", choices=VALID_INSPECT_VIEWS, default="summary")
    inspect_p.add_argument("--offset", type=int, default=0)
    inspect_p.add_argument("--limit", type=int, default=20)
    inspect_p.add_argument("--budget-bytes", type=int, default=DEFAULT_DELIVERY_BUDGET_BYTES)
    inspect_p.add_argument("--confidence", default=None)
    inspect_p.add_argument("--domain", default=None)

    verify_p = sub.add_parser("verify", help="Valida integridade de discovery/evidence-bundle.yaml.")
    verify_p.add_argument("reforge_dir", type=Path)

    import_p = sub.add_parser("import", help="Importa evidência local ou JSON estruturado externo.")
    import_p.add_argument("reforge_dir", type=Path)
    import_p.add_argument("input_file", type=Path)
    import_p.add_argument("--provider", default="auto")
    import_p.add_argument("--source-kind", choices=VALID_SOURCE_KINDS, default=None)
    import_p.add_argument("--authority", choices=VALID_AUTHORITIES, default=None)
    import_p.add_argument("--location", default=None)
    import_p.add_argument("--summary", default=None)
    import_p.add_argument("--rule-id", action="append", dest="rule_ids", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI standalone de scripts/evidence.py."""
    configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "inspect":
            result = inspect_reforge_view(
                args.reforge_dir,
                view=args.view,
                offset=args.offset,
                limit=args.limit,
                budget_bytes=args.budget_bytes,
                confidence=args.confidence,
                domain=args.domain,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "verify":
            result = verify_evidence_bundle(args.reforge_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["valid"] else 1

        if args.command == "import":
            result = import_evidence_to_bundle(
                args.reforge_dir,
                args.input_file,
                provider=args.provider,
                source_kind=args.source_kind,
                authority=args.authority,
                location=args.location,
                summary=args.summary,
                rule_ids=args.rule_ids,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
