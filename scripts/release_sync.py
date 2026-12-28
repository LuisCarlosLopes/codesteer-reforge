#!/usr/bin/env python3
"""Utilitário determinístico de sincronização, validação e publicação do Semantic Release.

Mantém alinhados os arquivos de versão do CodeSteer Reforge (`pyproject.toml`,
`codesteer_reforge/__init__.py`, manifestos de plugins e `uv.lock`), detecta
commits de release mergeados na `main`, extrai release notes do `CHANGELOG.md`,
gera checksums SHA-256 de artefatos e valida títulos de PR em Conventional Commits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

def _configure_utf8_stdio() -> None:
    """Garante stdout/stderr em UTF-8 seguro em Linux, Windows e macOS sem dependências externas."""
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        encoding = getattr(stream, "encoding", None)
        if isinstance(encoding, str) and encoding.lower().replace("-", "") == "utf8":
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


PACKAGE_NAME: str = "codesteer-reforge"
PLUGIN_MANIFEST_PATHS: tuple[str, ...] = (
    ".claude-plugin/plugin.json",
    ".codex-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
)
INIT_FILE_REL: str = "codesteer_reforge/__init__.py"
PYPROJECT_REL: str = "pyproject.toml"
UV_LOCK_REL: str = "uv.lock"

CONVENTIONAL_TYPES: tuple[str, ...] = (
    "feat",
    "fix",
    "perf",
    "build",
    "chore",
    "ci",
    "docs",
    "style",
    "refactor",
    "test",
    "revert",
)

_SEMVER_RE: re.Pattern[str] = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<prerelease>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+(?P<build>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
_PYPROJECT_VERSION_RE: re.Pattern[str] = re.compile(
    r'^(?P<prefix>\s*version\s*=\s*["\'])(?P<version>[^"\']+)(?P<suffix>["\']\s*)$',
    re.MULTILINE,
)
_INIT_VERSION_RE: re.Pattern[str] = re.compile(
    r'^(?P<prefix>\s*__version__\s*=\s*["\'])(?P<version>[^"\']+)(?P<suffix>["\']\s*)$',
    re.MULTILINE,
)
_UV_LOCK_PACKAGE_RE: re.Pattern[str] = re.compile(
    r'name\s*=\s*"codesteer-reforge"\r?\nversion\s*=\s*"([^"]+)"'
)
_CONVENTIONAL_TITLE_RE: re.Pattern[str] = re.compile(
    r"^(?P<type>" + "|".join(CONVENTIONAL_TYPES) + r")"
    r"(?:\((?P<scope>[a-zA-Z0-9._/-]+)\))?"
    r"(?P<breaking>!)?: (?P<description>\S.*)$"
)
_CHANGELOG_HEADING_RE: re.Pattern[str] = re.compile(
    r"^##\s+(?:\[)?v?(?P<version>\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(?:\]\([^)]*\))?(?:\s+\([^)]*\))?\s*$"
)


def validate_semver(version: str) -> str:
    """Valida e normaliza uma string SemVer removendo prefixo `v`/`V` opcional."""
    cleaned = version.strip().lstrip("vV")
    if not _SEMVER_RE.match(cleaned):
        raise ValueError(f"Versão SemVer inválida: '{version}'")
    return cleaned


def _split_project_section(pyproject_text: str) -> tuple[str, str, str]:
    """Divide o `pyproject.toml` em (antes de [project], corpo de [project], restante)."""
    header_match = re.search(r"^\[project\]\s*$", pyproject_text, re.MULTILINE)
    if header_match is None:
        raise ValueError("Seção [project] não encontrada em pyproject.toml.")
    before = pyproject_text[: header_match.end()]
    after_header = pyproject_text[header_match.end() :]
    next_section = re.search(r"^\[[^\]]+\]\s*$", after_header, re.MULTILINE)
    if next_section is None:
        return before, after_header, ""
    return before, after_header[: next_section.start()], after_header[next_section.start() :]


def read_pyproject_version(repo_root: Path) -> str:
    """Lê a versão declarada na seção `[project]` do `pyproject.toml`."""
    pyproject_path = repo_root / PYPROJECT_REL
    content = pyproject_path.read_text(encoding="utf-8")
    _, project_body, _ = _split_project_section(content)
    match = _PYPROJECT_VERSION_RE.search(project_body)
    if match is None:
        raise ValueError(f"Campo 'version' não encontrado em {pyproject_path}.")
    return validate_semver(match.group("version"))


def write_pyproject_version(repo_root: Path, version: str) -> bool:
    """Atualiza `[project].version` no `pyproject.toml` preservando formatação e comentários."""
    normalized = validate_semver(version)
    pyproject_path = repo_root / PYPROJECT_REL
    original = pyproject_path.read_text(encoding="utf-8")
    before, project_body, after = _split_project_section(original)
    match = _PYPROJECT_VERSION_RE.search(project_body)
    if match is None:
        raise ValueError(f"Campo 'version' não encontrado em {pyproject_path}.")
    updated_body = (
        project_body[: match.start()]
        + f"{match.group('prefix')}{normalized}{match.group('suffix')}"
        + project_body[match.end() :]
    )
    updated = before + updated_body + after
    if updated == original:
        return False
    pyproject_path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def read_init_version(repo_root: Path) -> str:
    """Lê `__version__` em `codesteer_reforge/__init__.py`."""
    init_path = repo_root / INIT_FILE_REL
    content = init_path.read_text(encoding="utf-8")
    match = _INIT_VERSION_RE.search(content)
    if match is None:
        raise ValueError(f"Constante '__version__' não encontrada em {init_path}.")
    return validate_semver(match.group("version"))


def write_init_version(repo_root: Path, version: str) -> bool:
    """Atualiza `__version__` em `codesteer_reforge/__init__.py`."""
    normalized = validate_semver(version)
    init_path = repo_root / INIT_FILE_REL
    original = init_path.read_text(encoding="utf-8")
    match = _INIT_VERSION_RE.search(original)
    if match is None:
        raise ValueError(f"Constante '__version__' não encontrada em {init_path}.")
    updated = (
        original[: match.start()]
        + f"{match.group('prefix')}{normalized}{match.group('suffix')}"
        + original[match.end() :]
    )
    if updated == original:
        return False
    init_path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def read_plugin_version(manifest_path: Path) -> str:
    """Lê o campo `version` de um manifesto JSON de plugin."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("version"), str):
        raise ValueError(f"Campo 'version' ausente ou inválido em {manifest_path}.")
    return validate_semver(data["version"])


def write_plugin_version(manifest_path: Path, version: str) -> bool:
    """Atualiza o campo `version` em um manifesto JSON de plugin preservando UTF-8 e `\n`."""
    normalized = validate_semver(version)
    original = manifest_path.read_text(encoding="utf-8")
    data = json.loads(original)
    if not isinstance(data, dict):
        raise ValueError(f"Manifesto JSON inválido em {manifest_path}.")
    if data.get("version") == normalized:
        return False
    data["version"] = normalized
    rendered = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    manifest_path.write_text(rendered, encoding="utf-8", newline="\n")
    return True


def read_uv_lock_version(repo_root: Path) -> str | None:
    """Lê a versão do pacote local registrada em `uv.lock`, se o arquivo existir."""
    lock_path = repo_root / UV_LOCK_REL
    if not lock_path.is_file():
        return None
    content = lock_path.read_text(encoding="utf-8")
    match = _UV_LOCK_PACKAGE_RE.search(content)
    if match is None:
        return None
    return validate_semver(match.group(1))


def refresh_uv_lock(repo_root: Path) -> bool:
    """Atualiza `uv.lock` de forma segura após alteração de versão em `pyproject.toml`."""
    lock_path = repo_root / UV_LOCK_REL
    if not lock_path.is_file():
        return False
    uv_bin = shutil.which("uv")
    if uv_bin is None:
        raise RuntimeError("Executável 'uv' não encontrado no PATH para atualizar uv.lock.")
    before = lock_path.read_text(encoding="utf-8")
    completed = subprocess.run(  # noqa: S603 — executável uv resolvido via shutil.which, shell=False
        [uv_bin, "lock"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Falha ao executar 'uv lock' (exit={completed.returncode}): {completed.stderr.strip()}"
        )
    after = lock_path.read_text(encoding="utf-8")
    return after != before


def sync_versions(
    repo_root: Path,
    version: str | None = None,
    *,
    skip_uv_lock: bool = False,
) -> dict[str, Any]:
    """Sincroniza todos os arquivos de versão do repositório para a versão alvo."""
    target_raw = version or os.environ.get("NEW_VERSION")
    target = validate_semver(target_raw) if target_raw else read_pyproject_version(repo_root)

    changed_files: list[str] = []
    if write_pyproject_version(repo_root, target):
        changed_files.append(PYPROJECT_REL)
    if write_init_version(repo_root, target):
        changed_files.append(INIT_FILE_REL)

    for rel_path in PLUGIN_MANIFEST_PATHS:
        manifest_path = repo_root / rel_path
        if manifest_path.is_file() and write_plugin_version(manifest_path, target):
            changed_files.append(rel_path)

    if not skip_uv_lock and (repo_root / UV_LOCK_REL).is_file():
        if refresh_uv_lock(repo_root):
            changed_files.append(UV_LOCK_REL)

    return {
        "version": target,
        "tag": f"v{target}",
        "changed_files": changed_files,
    }


def verify_versions(
    repo_root: Path,
    *,
    expected_version: str | None = None,
) -> dict[str, Any]:
    """Verifica se todos os arquivos versionados do repositório estão estritamente alinhados."""
    versions: dict[str, str] = {
        PYPROJECT_REL: read_pyproject_version(repo_root),
        INIT_FILE_REL: read_init_version(repo_root),
    }
    for rel_path in PLUGIN_MANIFEST_PATHS:
        manifest_path = repo_root / rel_path
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Manifesto de plugin obrigatório ausente: {manifest_path}")
        versions[rel_path] = read_plugin_version(manifest_path)

    uv_lock_version = read_uv_lock_version(repo_root)
    if uv_lock_version is not None:
        versions[UV_LOCK_REL] = uv_lock_version

    reference = validate_semver(expected_version) if expected_version else versions[PYPROJECT_REL]
    mismatches = {
        path: found for path, found in versions.items() if found != reference
    }
    return {
        "ok": len(mismatches) == 0,
        "expected_version": reference,
        "versions": versions,
        "mismatches": mismatches,
    }


def extract_release_notes(
    changelog_path: Path,
    version: str,
) -> str | None:
    """Extrai o bloco Markdown correspondente à versão alvo no `CHANGELOG.md`."""
    target = validate_semver(version)
    if not changelog_path.is_file():
        return None

    lines = changelog_path.read_text(encoding="utf-8").splitlines()
    collecting = False
    collected: list[str] = []

    for line in lines:
        heading_match = _CHANGELOG_HEADING_RE.match(line.strip())
        if heading_match is not None:
            found_version = heading_match.group("version")
            if collecting:
                break
            if found_version == target:
                collecting = True
                continue
        if collecting:
            collected.append(line)

    if not collecting:
        return None
    body = "\n".join(collected).strip()
    return body if body else None


def _run_git_readonly(repo_root: Path, args: list[str]) -> tuple[int, str]:
    """Executa um subcomando git somente-leitura com executável resolvido."""
    git_bin = shutil.which("git")
    if git_bin is None:
        raise RuntimeError("Executável 'git' não encontrado no PATH.")
    completed = subprocess.run(  # noqa: S603 — executável git resolvido via shutil.which, shell=False
        [git_bin, "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    return completed.returncode, completed.stdout.strip()


def _matches_release_commit_text(text: str, version: str) -> bool:
    """Verifica se um título/mensagem de commit corresponde à release `v<version>`."""
    escaped = re.escape(version)
    pattern = re.compile(
        rf"(?:^|\n)\s*chore\(release\):\s*v?{escaped}(?:\s+\(#\d+\))?(?:\s|$)",
        re.IGNORECASE,
    )
    return pattern.search(text) is not None


def detect_release_publish(repo_root: Path) -> dict[str, Any]:
    """Determina se o HEAD atual corresponde a um Release PR recém-mergeado pronto para publicação."""
    verification = verify_versions(repo_root)
    version = verification["expected_version"]
    tag = f"v{version}"

    if not verification["ok"]:
        return {
            "should_publish": False,
            "reason": "version_mismatch",
            "version": version,
            "tag": tag,
            "mismatches": verification["mismatches"],
        }

    tag_rc, _ = _run_git_readonly(repo_root, ["rev-parse", "-q", "--verify", f"refs/tags/{tag}"])
    if tag_rc == 0:
        return {
            "should_publish": False,
            "reason": "tag_already_exists",
            "version": version,
            "tag": tag,
        }

    # Inspeciona o commit HEAD (squash/rebase/merge) e o segundo pai em caso de merge commit.
    candidates: list[str] = []
    rc_head, head_msg = _run_git_readonly(repo_root, ["log", "-1", "--pretty=%B", "HEAD"])
    if rc_head == 0 and head_msg:
        candidates.append(head_msg)

    rc_parent2, parent2_msg = _run_git_readonly(repo_root, ["log", "-1", "--pretty=%B", "HEAD^2"])
    if rc_parent2 == 0 and parent2_msg:
        candidates.append(parent2_msg)

    matched = any(_matches_release_commit_text(msg, version) for msg in candidates)
    if not matched:
        return {
            "should_publish": False,
            "reason": "not_a_release_commit",
            "version": version,
            "tag": tag,
        }

    return {
        "should_publish": True,
        "reason": "release_commit_ready",
        "version": version,
        "tag": tag,
    }


def validate_pr_title(title: str) -> dict[str, Any]:
    """Valida se o título de um Pull Request segue o padrão Conventional Commits."""
    cleaned = title.strip()
    match = _CONVENTIONAL_TITLE_RE.match(cleaned)
    if match is None:
        return {
            "ok": False,
            "title": cleaned,
            "allowed_types": list(CONVENTIONAL_TYPES),
            "error": (
                "Título de PR fora do padrão Conventional Commits. "
                "Formato esperado: '<tipo>(<escopo opcional>)<! opcional>: <descrição>' "
                f"(tipos válidos: {', '.join(CONVENTIONAL_TYPES)})."
            ),
        }
    return {
        "ok": True,
        "title": cleaned,
        "type": match.group("type"),
        "scope": match.group("scope"),
        "breaking": bool(match.group("breaking")),
        "description": match.group("description"),
    }


def generate_sha256_checksums(dist_dir: Path, output_path: Path) -> list[str]:
    """Gera arquivo `SHA256SUMS.txt` determinístico para os artefatos de distribuição."""
    if not dist_dir.is_dir():
        raise FileNotFoundError(f"Diretório de artefatos não encontrado: {dist_dir}")
    resolved_output = output_path.resolve()
    artifacts = sorted(
        path
        for path in dist_dir.iterdir()
        if path.is_file()
        and path.resolve() != resolved_output
        and (path.suffix == ".whl" or path.name.endswith(".tar.gz"))
    )
    if not artifacts:
        raise ValueError(f"Nenhum artefato .whl ou .tar.gz encontrado em {dist_dir}.")

    lines: list[str] = []
    for artifact in artifacts:
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        lines.append(f"{digest}  {artifact.name}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return lines


def _build_parser() -> argparse.ArgumentParser:
    """Constrói o parser CLI determinístico para automação de releases."""
    parser = argparse.ArgumentParser(
        prog="release_sync.py",
        description="Sincronização e validação determinística do fluxo de Semantic Release.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    sync_cmd = subparsers.add_parser("sync", help="Sincroniza todos os arquivos de versão.")
    sync_cmd.add_argument("--repo", default=".", help="Raiz do repositório alvo.")
    sync_cmd.add_argument("--version", default=None, help="Versão SemVer alvo (fallback: NEW_VERSION ou pyproject.toml).")
    sync_cmd.add_argument("--skip-uv-lock", action="store_true", help="Não executa 'uv lock'.")
    sync_cmd.add_argument("--json", action="store_true", dest="as_json", help="Imprime saída em JSON.")

    verify_cmd = subparsers.add_parser("verify", help="Valida alinhamento de versões no repositório.")
    verify_cmd.add_argument("--repo", default=".", help="Raiz do repositório alvo.")
    verify_cmd.add_argument("--expected-version", default=None, help="Versão esperada opcional.")
    verify_cmd.add_argument("--json", action="store_true", dest="as_json", help="Imprime saída em JSON.")

    notes_cmd = subparsers.add_parser("release-notes", help="Extrai notas de release do CHANGELOG.md.")
    notes_cmd.add_argument("--changelog", default="CHANGELOG.md", help="Caminho do CHANGELOG.md.")
    notes_cmd.add_argument("--version", required=True, help="Versão SemVer a extrair.")
    notes_cmd.add_argument("--output", default=None, help="Arquivo de destino opcional.")
    notes_cmd.add_argument("--strict", action="store_true", help="Falha se a seção não existir no changelog.")

    detect_cmd = subparsers.add_parser("detect-release", help="Detecta se HEAD é um Release PR pronto para tag.")
    detect_cmd.add_argument("--repo", default=".", help="Raiz do repositório alvo.")
    detect_cmd.add_argument("--json", action="store_true", dest="as_json", help="Imprime saída em JSON.")

    title_cmd = subparsers.add_parser("check-pr-title", help="Valida título de PR em Conventional Commits.")
    title_cmd.add_argument("--title", default=None, help="Título do PR (fallback: env PR_TITLE).")
    title_cmd.add_argument("--json", action="store_true", dest="as_json", help="Imprime saída em JSON.")

    sums_cmd = subparsers.add_parser("checksums", help="Gera SHA256SUMS.txt para artefatos em dist/.")
    sums_cmd.add_argument("--dist-dir", default="dist", help="Diretório contendo .whl e .tar.gz.")
    sums_cmd.add_argument("--output", default="dist/SHA256SUMS.txt", help="Arquivo de saída.")

    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI do utilitário de Semantic Release."""
    _configure_utf8_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "sync":
        result = sync_versions(
            Path(args.repo).resolve(),
            args.version,
            skip_uv_lock=bool(args.skip_uv_lock),
        )
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            changed = ", ".join(result["changed_files"]) if result["changed_files"] else "nenhum arquivo alterado"
            print(f"Versão sincronizada para {result['version']} ({changed}).")
        return 0

    if args.command == "verify":
        result = verify_versions(
            Path(args.repo).resolve(),
            expected_version=args.expected_version,
        )
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif result["ok"]:
            print(f"Todas as versões estão alinhadas em {result['expected_version']}.")
        else:
            print(
                f"Divergência de versões detectada (esperado {result['expected_version']}): "
                f"{result['mismatches']}",
                file=sys.stderr,
            )
        return 0 if result["ok"] else 1

    if args.command == "release-notes":
        target = validate_semver(args.version)
        notes = extract_release_notes(Path(args.changelog), target)
        if notes is None:
            if args.strict:
                print(
                    f"Seção de release para v{target} não encontrada em {args.changelog}.",
                    file=sys.stderr,
                )
                return 1
            notes = f"Release `v{target}` publicada automaticamente via Semantic Release."
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(notes.rstrip() + "\n", encoding="utf-8", newline="\n")
        else:
            print(notes)
        return 0

    if args.command == "detect-release":
        result = detect_release_publish(Path(args.repo).resolve())
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(
                f"should_publish={result['should_publish']} "
                f"tag={result['tag']} reason={result['reason']}"
            )
        return 0

    if args.command == "check-pr-title":
        raw_title = args.title if args.title is not None else os.environ.get("PR_TITLE", "")
        result = validate_pr_title(raw_title)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif result["ok"]:
            print(f"Título de PR válido: {result['title']}")
        else:
            print(result["error"], file=sys.stderr)
        return 0 if result["ok"] else 1

    if args.command == "checksums":
        lines = generate_sha256_checksums(Path(args.dist_dir), Path(args.output))
        for line in lines:
            print(line)
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
