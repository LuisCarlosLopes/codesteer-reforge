"""Verificação automática e atualização multiplataforma da CLI do CodeSteer Reforge."""

from __future__ import annotations

import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codesteer_reforge import __version__
from codesteer_reforge.paths import get_repo_root

PACKAGE_NAME: str = "codesteer-reforge"
DEFAULT_GITHUB_REPO: str = "LuisCarlosLopes/codesteer-reforge"
DEFAULT_BRANCH: str = "main"
DEFAULT_CHECK_TTL_SECONDS: int = 24 * 60 * 60
ERROR_COOLDOWN_SECONDS: int = 60 * 60
AUTO_CHECK_TIMEOUT_SECONDS: float = 2.0
EXPLICIT_CHECK_TIMEOUT_SECONDS: float = 10.0

ENV_NO_UPDATE_CHECK: str = "CODESTEER_REFORGE_NO_UPDATE_CHECK"
ENV_UPDATE_REPO: str = "CODESTEER_REFORGE_UPDATE_REPO"
ENV_CACHE_DIR: str = "CODESTEER_REFORGE_CACHE_DIR"

VALID_UPDATE_METHODS: tuple[str, ...] = ("auto", "uv", "pip", "git")
ALLOWED_UPDATE_HOSTS: frozenset[str] = frozenset({"api.github.com", "raw.githubusercontent.com"})

_TRUTHY_ENV_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_VERSION_NUMERIC_RE: re.Pattern[str] = re.compile(
    r"^\s*v?(?P<core>\d+(?:\.\d+)*)(?P<suffix>[-+._a-zA-Z0-9]*)?\s*$"
)
_PYPROJECT_VERSION_RE: re.Pattern[str] = re.compile(
    r'^\s*version\s*=\s*["\']([^"\']+)["\']',
    re.MULTILINE,
)
_GITHUB_REPO_SLUG_RE: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_GIT_BRANCH_RE: re.Pattern[str] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_GIT_COMMIT_SHA_RE: re.Pattern[str] = re.compile(r"^[0-9a-fA-F]{7,40}$")


@dataclass(frozen=True)
class InstallInfo:
    """Metadados detectados sobre a instalação local da CLI."""

    installed_version: str
    installed_commit: str | None
    install_method: str  # "uv_tool" | "git_clone" | "pip" | "unknown"
    source_url: str | None = None
    repo_dir: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa os metadados de instalação para dicionário compatível com JSON."""
        return {
            "installed_version": self.installed_version,
            "installed_commit": self.installed_commit,
            "install_method": self.install_method,
            "source_url": self.source_url,
            "repo_dir": str(self.repo_dir) if self.repo_dir is not None else None,
        }


@dataclass(frozen=True)
class RemoteReleaseInfo:
    """Informações remotas obtidas do GitHub (release, pyproject.toml e/ou último commit)."""

    repo: str
    branch: str
    latest_version: str | None = None
    latest_commit: str | None = None
    release_url: str | None = None
    source: str = "github"


@dataclass(frozen=True)
class UpdateCheckResult:
    """Resultado consolidado de uma verificação de atualização."""

    checked: bool
    update_available: bool
    installed_version: str
    installed_commit: str | None
    latest_version: str | None
    latest_commit: str | None
    install_method: str
    reason: str  # "up_to_date" | "new_version" | "new_commit" | "check_failed" | "skipped"
    from_cache: bool = False
    release_url: str | None = None
    repo: str = DEFAULT_GITHUB_REPO
    branch: str = DEFAULT_BRANCH
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o resultado da checagem para JSON."""
        return asdict(self)


@dataclass
class UpdateExecutionReport:
    """Relatório completo da execução do comando `codesteer-reforge update`."""

    updated: bool
    dry_run: bool
    check_only: bool
    method: str
    commands: list[list[str]] = field(default_factory=list)
    check_result: UpdateCheckResult | None = None
    message: str = ""
    stdout: str = ""
    stderr: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatório da atualização para JSON."""
        return {
            "updated": self.updated,
            "dry_run": self.dry_run,
            "check_only": self.check_only,
            "method": self.method,
            "commands": self.commands,
            "check": self.check_result.to_dict() if self.check_result is not None else None,
            "message": self.message,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "error": self.error,
        }


def _utc_now() -> datetime:
    """Retorna o instante UTC atual."""
    return datetime.now(timezone.utc)


def _is_truthy_env(var_name: str) -> bool:
    """Retorna True quando uma variável de ambiente está configurada com valor verdadeiro."""
    raw = os.environ.get(var_name, "").strip().lower()
    return raw in _TRUTHY_ENV_VALUES


def should_skip_auto_update_check() -> bool:
    """Indica se a verificação automática deve ser ignorada neste ambiente (opt-out, CI ou testes)."""
    if _is_truthy_env(ENV_NO_UPDATE_CHECK):
        return True
    if _is_truthy_env("CI") or os.environ.get("GITHUB_ACTIONS"):
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    return False


def get_update_cache_path() -> Path:
    """Retorna o caminho portátil do cache de verificação de updates (Linux, Windows e macOS)."""
    custom_cache = os.environ.get(ENV_CACHE_DIR, "").strip()
    if custom_cache:
        return Path(custom_cache).expanduser() / "update-check.json"

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        base_dir = (
            Path(local_app_data)
            if local_app_data
            else (Path.home() / "AppData" / "Local")
        )
        return base_dir / PACKAGE_NAME / "update-check.json"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / PACKAGE_NAME / "update-check.json"

    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    base_dir = Path(xdg_cache).expanduser() if xdg_cache else (Path.home() / ".cache")
    return base_dir / PACKAGE_NAME / "update-check.json"


def _read_cache(cache_path: Path) -> dict[str, Any] | None:
    """Lê o arquivo de cache JSON tolerando ausência ou corrupção sem falhar."""
    if not cache_path.is_file():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _write_cache(cache_path: Path, payload: dict[str, Any]) -> None:
    """Grava o arquivo de cache em UTF-8 com LF fixo, ignorando falhas de E/S silenciosamente."""
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    except OSError:
        pass


def clear_update_cache(cache_path: Path | None = None) -> None:
    """Remove o cache de verificação para forçar revalidação após uma atualização."""
    target = cache_path or get_update_cache_path()
    try:
        if target.is_file():
            target.unlink()
    except OSError:
        pass


def parse_version(version_str: str) -> tuple[tuple[int, ...], bool, str] | None:
    """Converte uma string SemVer/PEP 440 simples em tupla comparável.

    Retorna `(partes_numericas, is_final, sufixo)` onde `is_final=True` tem precedência sobre pré-releases
    com o mesmo núcleo numérico (ex.: `0.2.0` > `0.2.0rc1`).
    """
    match = _VERSION_NUMERIC_RE.match(version_str or "")
    if match is None:
        return None
    core_parts = tuple(int(part) for part in match.group("core").split("."))
    suffix = (match.group("suffix") or "").strip().lower()
    # Sufixo vazio ou apenas metadados de build (+...) representa versão final.
    is_final = suffix == "" or suffix.startswith("+")
    return (core_parts, is_final, suffix)


def is_newer_version(latest: str | None, current: str | None) -> bool:
    """Retorna True se `latest` for estritamente mais nova do que `current`."""
    if not latest or not current:
        return False
    parsed_latest = parse_version(latest)
    parsed_current = parse_version(current)
    if parsed_latest is None or parsed_current is None:
        return False

    latest_core, latest_final, latest_suffix = parsed_latest
    current_core, current_final, current_suffix = parsed_current

    max_len = max(len(latest_core), len(current_core))
    padded_latest = latest_core + (0,) * (max_len - len(latest_core))
    padded_current = current_core + (0,) * (max_len - len(current_core))

    if padded_latest != padded_current:
        return padded_latest > padded_current
    if latest_final != current_final:
        return latest_final and not current_final
    if not latest_final and not current_final:
        return latest_suffix > current_suffix
    return False


def _read_direct_url_metadata() -> dict[str, Any] | None:
    """Lê direct_url.json (PEP 610) dos metadados do pacote instalado, se presente."""
    try:
        dist = importlib.metadata.distribution(PACKAGE_NAME)
        # Distribution.read_text(filename) não aceita `encoding` e já lê internamente em UTF-8.
        raw = dist.read_text("direct_url.json")
        if not raw:
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except (importlib.metadata.PackageNotFoundError, OSError, ValueError, TypeError):
        return None


def validate_repo_slug(repo: str) -> str:
    """Valida o identificador GitHub `owner/repo` contra travessia de caminho e injeção."""
    cleaned = repo.strip()
    if not _GITHUB_REPO_SLUG_RE.match(cleaned) or ".." in cleaned:
        raise ValueError(
            f"Repositório GitHub inválido '{repo}'. Use o formato 'owner/repo' apenas com caracteres seguros."
        )
    return cleaned


def validate_branch_name(branch: str) -> str:
    """Valida o nome da branch Git remota contra travessia e injeção de opções."""
    cleaned = branch.strip()
    if not _GIT_BRANCH_RE.match(cleaned) or ".." in cleaned:
        raise ValueError(
            f"Nome de branch inválido '{branch}'. Use apenas caracteres alfanuméricos, '.', '_', '-' ou '/'."
        )
    return cleaned


def _validate_https_url(url: str) -> str:
    """Garante esquema HTTPS estrito e host pertencente à allowlist oficial do GitHub."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in ALLOWED_UPDATE_HOSTS:
        raise ValueError(
            f"URL bloqueada por política de segurança (esquema/host não permitido): {url}"
        )
    return url


def _run_git_capture(repo_dir: Path, args: list[str], timeout: float = 5.0) -> str | None:
    """Executa um comando git read-only em `repo_dir` com executável resolvido e retorna stdout limpo."""
    git_bin = shutil.which("git")
    if git_bin is None:
        return None
    try:
        completed = subprocess.run(  # noqa: S603 — executável git resolvido via shutil.which, shell=False
            [git_bin, "-C", str(repo_dir), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def _is_git_commit_ancestor(repo_dir: Path, commit_sha: str) -> bool:
    """Retorna True se `commit_sha` já faz parte do histórico do HEAD local no clone git."""
    git_bin = shutil.which("git")
    if git_bin is None or not _GIT_COMMIT_SHA_RE.match(commit_sha):
        return False
    try:
        completed = subprocess.run(  # noqa: S603 — executável git resolvido e commit_sha validado em hex
            [git_bin, "-C", str(repo_dir), "merge-base", "--is-ancestor", commit_sha, "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            check=False,
        )
        return completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _is_uv_tool_environment(prefix: Path | None = None) -> bool:
    """Detecta se o ambiente Python atual corresponde a uma instalação `uv tool install`."""
    resolved_prefix = (prefix or Path(sys.prefix)).resolve()
    if (resolved_prefix / "uv-receipt.toml").is_file():
        return True
    lowered_parts = [part.lower() for part in resolved_prefix.parts]
    for index in range(len(lowered_parts) - 1):
        if lowered_parts[index] == "uv" and lowered_parts[index + 1] == "tools":
            return True
    return False


def detect_install_info() -> InstallInfo:
    """Detecta versão instalada, commit de origem e método de instalação da CLI."""
    installed_version = __version__
    try:
        dist_version = importlib.metadata.version(PACKAGE_NAME)
        if dist_version:
            installed_version = dist_version
    except importlib.metadata.PackageNotFoundError:
        pass

    direct_url = _read_direct_url_metadata()
    source_url: str | None = None
    installed_commit: str | None = None

    if direct_url:
        raw_url = direct_url.get("url")
        if isinstance(raw_url, str) and raw_url.strip():
            source_url = raw_url.strip()
        vcs_info = direct_url.get("vcs_info")
        if isinstance(vcs_info, dict):
            commit_id = vcs_info.get("commit_id")
            if isinstance(commit_id, str) and commit_id.strip():
                installed_commit = commit_id.strip()

    # Verifica se está executando a partir de um clone git local (modo desenvolvimento/editable).
    candidate_repo = get_repo_root()
    is_editable = bool(
        isinstance(direct_url, dict)
        and isinstance(direct_url.get("dir_info"), dict)
        and direct_url["dir_info"].get("editable") is True
    )
    if (candidate_repo / ".git").exists() and (candidate_repo / "pyproject.toml").is_file():
        if is_editable or not _is_uv_tool_environment():
            git_head = _run_git_capture(candidate_repo, ["rev-parse", "HEAD"])
            git_remote = _run_git_capture(candidate_repo, ["remote", "get-url", "origin"])
            return InstallInfo(
                installed_version=installed_version,
                installed_commit=git_head or installed_commit,
                install_method="git_clone",
                source_url=git_remote or source_url,
                repo_dir=candidate_repo.resolve(),
            )

    if _is_uv_tool_environment():
        return InstallInfo(
            installed_version=installed_version,
            installed_commit=installed_commit,
            install_method="uv_tool",
            source_url=source_url,
            repo_dir=None,
        )

    return InstallInfo(
        installed_version=installed_version,
        installed_commit=installed_commit,
        install_method="pip",
        source_url=source_url,
        repo_dir=None,
    )


def _http_get_text(url: str, timeout: float, accept: str = "application/vnd.github+json") -> tuple[int, str]:
    """Executa uma requisição HTTPS GET validada contra hosts GitHub permitidos."""
    safe_url = _validate_https_url(url)
    headers = {
        "User-Agent": f"{PACKAGE_NAME}/{__version__}",
        "Accept": accept,
    }
    request = urllib.request.Request(  # noqa: S310 — esquema HTTPS e host GitHub validados acima
        safe_url,
        headers=headers,
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310  # nosec B310
            status_code = int(getattr(response, "status", 200))
            body = response.read().decode("utf-8", errors="replace")
            return status_code, body
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except OSError:
            pass
        return int(exc.code), body


def _extract_version_from_pyproject(pyproject_text: str) -> str | None:
    """Extrai o campo `version` da seção `[project]` de um pyproject.toml remoto."""
    project_section = pyproject_text
    if "[project]" in pyproject_text:
        after_project = pyproject_text.split("[project]", 1)[1]
        next_header = re.search(r"^\s*\[", after_project, re.MULTILINE)
        project_section = after_project[: next_header.start()] if next_header else after_project
    match = _PYPROJECT_VERSION_RE.search(project_section)
    if match is None:
        return None
    return match.group(1).strip()


def fetch_remote_release_info(
    repo: str = DEFAULT_GITHUB_REPO,
    branch: str = DEFAULT_BRANCH,
    timeout: float = AUTO_CHECK_TIMEOUT_SECONDS,
) -> RemoteReleaseInfo:
    """Consulta a última release e/ou commit da branch padrão no GitHub."""
    repo = validate_repo_slug(repo)
    branch = validate_branch_name(branch)
    latest_version: str | None = None
    latest_commit: str | None = None
    release_url: str | None = None
    source = "github_release"

    # 1. Tenta GitHub Releases (latest).
    release_api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    status_code, body = _http_get_text(release_api_url, timeout=timeout)
    if status_code == 200:
        data = json.loads(body)
        if isinstance(data, dict):
            raw_tag = str(data.get("tag_name") or "").strip()
            if raw_tag:
                latest_version = raw_tag.lstrip("vV")
            html_url = data.get("html_url")
            if isinstance(html_url, str) and html_url.strip():
                release_url = html_url.strip()
    elif status_code != 404:
        # Se a API estiver com rate limit (403) ou indisponível, ainda tentamos raw pyproject.toml.
        source = "github_raw"

    # 2. Consulta último commit da branch principal para detectar atualizações em instalações via git+.
    commit_api_url = f"https://api.github.com/repos/{repo}/commits/{branch}"
    try:
        commit_status, commit_body = _http_get_text(commit_api_url, timeout=timeout)
        if commit_status == 200:
            commit_data = json.loads(commit_body)
            if isinstance(commit_data, dict):
                sha = commit_data.get("sha")
                if isinstance(sha, str) and sha.strip():
                    latest_commit = sha.strip()
                if release_url is None:
                    html_url = commit_data.get("html_url")
                    if isinstance(html_url, str) and html_url.strip():
                        release_url = html_url.strip()
                if latest_version is None:
                    source = "github_branch"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        pass

    # 3. Se não houve release publicada, lê a versão declarada em pyproject.toml na branch.
    if latest_version is None:
        raw_pyproject_url = f"https://raw.githubusercontent.com/{repo}/{branch}/pyproject.toml"
        try:
            raw_status, raw_body = _http_get_text(
                raw_pyproject_url,
                timeout=timeout,
                accept="text/plain",
            )
            if raw_status == 200:
                latest_version = _extract_version_from_pyproject(raw_body)
                if release_url is None:
                    release_url = f"https://github.com/{repo}/tree/{branch}"
        except (urllib.error.URLError, TimeoutError, OSError):
            pass

    if latest_version is None and latest_commit is None:
        raise RuntimeError(
            f"Não foi possível consultar a versão remota de '{repo}' (branch '{branch}')."
        )

    return RemoteReleaseInfo(
        repo=repo,
        branch=branch,
        latest_version=latest_version,
        latest_commit=latest_commit,
        release_url=release_url,
        source=source,
    )


def _evaluate_update_status(
    install_info: InstallInfo,
    remote: RemoteReleaseInfo,
    from_cache: bool,
) -> UpdateCheckResult:
    """Compara a instalação local contra as informações remotas e decide se há atualização."""
    if is_newer_version(remote.latest_version, install_info.installed_version):
        return UpdateCheckResult(
            checked=True,
            update_available=True,
            installed_version=install_info.installed_version,
            installed_commit=install_info.installed_commit,
            latest_version=remote.latest_version,
            latest_commit=remote.latest_commit,
            install_method=install_info.install_method,
            reason="new_version",
            from_cache=from_cache,
            release_url=remote.release_url,
            repo=remote.repo,
            branch=remote.branch,
        )

    # Sem bump de versão, compara commit SHA quando conhecido (instalações via git+ ou clone).
    if install_info.installed_commit and remote.latest_commit:
        local_sha = install_info.installed_commit.lower()
        remote_sha = remote.latest_commit.lower()
        same_commit = local_sha.startswith(remote_sha) or remote_sha.startswith(local_sha)
        if not same_commit:
            # Em clone git local, não sinaliza update se o commit remoto já for ancestral do HEAD local.
            if (
                install_info.install_method == "git_clone"
                and install_info.repo_dir is not None
                and _is_git_commit_ancestor(install_info.repo_dir, remote.latest_commit)
            ):
                same_commit = True

        if not same_commit:
            return UpdateCheckResult(
                checked=True,
                update_available=True,
                installed_version=install_info.installed_version,
                installed_commit=install_info.installed_commit,
                latest_version=remote.latest_version or install_info.installed_version,
                latest_commit=remote.latest_commit,
                install_method=install_info.install_method,
                reason="new_commit",
                from_cache=from_cache,
                release_url=remote.release_url,
                repo=remote.repo,
                branch=remote.branch,
            )

    return UpdateCheckResult(
        checked=True,
        update_available=False,
        installed_version=install_info.installed_version,
        installed_commit=install_info.installed_commit,
        latest_version=remote.latest_version or install_info.installed_version,
        latest_commit=remote.latest_commit,
        install_method=install_info.install_method,
        reason="up_to_date",
        from_cache=from_cache,
        release_url=remote.release_url,
        repo=remote.repo,
        branch=remote.branch,
    )


def _is_timestamp_fresh(iso_timestamp: str | None, ttl_seconds: int, now: datetime) -> bool:
    """Verifica se um timestamp ISO-8601 ainda está dentro da janela TTL."""
    if not iso_timestamp:
        return False
    try:
        parsed = datetime.fromisoformat(iso_timestamp)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        elapsed = (now - parsed).total_seconds()
        return 0 <= elapsed < ttl_seconds
    except ValueError:
        return False


def check_for_updates(
    *,
    force: bool = False,
    repo: str | None = None,
    branch: str = DEFAULT_BRANCH,
    ttl_seconds: int = DEFAULT_CHECK_TTL_SECONDS,
    timeout: float = AUTO_CHECK_TIMEOUT_SECONDS,
    cache_path: Path | None = None,
    install_info: InstallInfo | None = None,
) -> UpdateCheckResult:
    """Verifica se há versão ou commit mais recente do CodeSteer Reforge (com cache TTL)."""
    effective_repo = (repo or os.environ.get(ENV_UPDATE_REPO) or DEFAULT_GITHUB_REPO).strip()
    resolved_install = install_info or detect_install_info()
    resolved_cache = cache_path or get_update_cache_path()
    now = _utc_now()

    if not force:
        cached = _read_cache(resolved_cache)
        if (
            cached is not None
            and cached.get("repo") == effective_repo
            and cached.get("branch") == branch
        ):
            if _is_timestamp_fresh(cached.get("checked_at"), ttl_seconds, now):
                remote = RemoteReleaseInfo(
                    repo=effective_repo,
                    branch=branch,
                    latest_version=cached.get("latest_version"),
                    latest_commit=cached.get("latest_commit"),
                    release_url=cached.get("release_url"),
                    source=str(cached.get("source") or "cache"),
                )
                return _evaluate_update_status(resolved_install, remote, from_cache=True)

            # Evita repetir timeouts consecutivos em ambientes offline durante o cooldown de erro.
            if _is_timestamp_fresh(cached.get("last_error_at"), ERROR_COOLDOWN_SECONDS, now):
                return UpdateCheckResult(
                    checked=False,
                    update_available=False,
                    installed_version=resolved_install.installed_version,
                    installed_commit=resolved_install.installed_commit,
                    latest_version=None,
                    latest_commit=None,
                    install_method=resolved_install.install_method,
                    reason="check_failed",
                    from_cache=True,
                    repo=effective_repo,
                    branch=branch,
                    error=str(cached.get("last_error") or "Falha recente ao consultar atualizações."),
                )

    try:
        remote = fetch_remote_release_info(
            repo=effective_repo,
            branch=branch,
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001 — qualquer erro de rede/parse deve degradar graciosamente.
        if not force:
            _write_cache(
                resolved_cache,
                {
                    "repo": effective_repo,
                    "branch": branch,
                    "last_error_at": now.isoformat(),
                    "last_error": str(exc),
                },
            )
        return UpdateCheckResult(
            checked=False,
            update_available=False,
            installed_version=resolved_install.installed_version,
            installed_commit=resolved_install.installed_commit,
            latest_version=None,
            latest_commit=None,
            install_method=resolved_install.install_method,
            reason="check_failed",
            from_cache=False,
            repo=effective_repo,
            branch=branch,
            error=str(exc),
        )

    _write_cache(
        resolved_cache,
        {
            "repo": effective_repo,
            "branch": branch,
            "checked_at": now.isoformat(),
            "latest_version": remote.latest_version,
            "latest_commit": remote.latest_commit,
            "release_url": remote.release_url,
            "source": remote.source,
        },
    )
    return _evaluate_update_status(resolved_install, remote, from_cache=False)


def format_update_notice(result: UpdateCheckResult) -> str:
    """Formata uma mensagem curta e informativa sobre atualização disponível para exibição em stderr."""
    if result.reason == "new_version" and result.latest_version:
        detail = f"{result.installed_version} → {result.latest_version}"
    elif result.reason == "new_commit" and result.latest_commit:
        short_local = (result.installed_commit or "local")[:7]
        short_remote = result.latest_commit[:7]
        detail = f"{result.installed_version} ({short_local} → {short_remote} em {result.branch})"
    else:
        detail = result.latest_version or result.branch
    return (
        f"Atualização disponível para codesteer-reforge: {detail}. "
        "Execute 'codesteer-reforge update' para atualizar "
        f"(ou defina {ENV_NO_UPDATE_CHECK}=1 para silenciar)."
    )


def build_update_commands(
    install_info: InstallInfo,
    *,
    method: str = "auto",
    repo: str = DEFAULT_GITHUB_REPO,
    branch: str = DEFAULT_BRANCH,
) -> tuple[str, list[list[str]]]:
    """Monta os comandos multiplataforma (sem shell POSIX) para atualizar a CLI."""
    normalized_method = method.strip().lower()
    if normalized_method not in VALID_UPDATE_METHODS:
        raise ValueError(
            f"Método de atualização inválido '{method}'. Use um de: {', '.join(VALID_UPDATE_METHODS)}."
        )

    safe_repo = validate_repo_slug(repo)
    safe_branch = validate_branch_name(branch)

    if normalized_method == "auto":
        if install_info.install_method == "git_clone" and install_info.repo_dir is not None:
            resolved_method = "git"
        elif install_info.install_method == "uv_tool" or (
            install_info.install_method != "pip" and shutil.which("uv") is not None
        ):
            resolved_method = "uv"
        else:
            resolved_method = "pip"
    else:
        resolved_method = normalized_method

    git_spec = f"git+https://github.com/{safe_repo}.git@{safe_branch}"

    if resolved_method == "uv":
        uv_bin = shutil.which("uv") or "uv"
        return (
            "uv",
            [[uv_bin, "tool", "install", "--reinstall", git_spec]],
        )

    if resolved_method == "git":
        repo_dir = install_info.repo_dir
        if repo_dir is None or not (repo_dir / ".git").exists():
            raise ValueError(
                "Método 'git' requer execução a partir de um clone git local do repositório codesteer-reforge."
            )
        git_bin = shutil.which("git") or "git"
        commands: list[list[str]] = [[git_bin, "-C", str(repo_dir), "pull", "--ff-only"]]
        uv_bin = shutil.which("uv")
        if uv_bin is not None:
            commands.append([uv_bin, "sync", "--directory", str(repo_dir)])
        else:
            commands.append([sys.executable, "-m", "pip", "install", "-e", str(repo_dir)])
        return ("git", commands)

    # Método pip (compatível com venvs padrão no Linux, Windows e macOS).
    return (
        "pip",
        [[sys.executable, "-m", "pip", "install", "--upgrade", git_spec]],
    )


def perform_update(
    *,
    check_only: bool = False,
    dry_run: bool = False,
    force: bool = False,
    method: str = "auto",
    repo: str | None = None,
    branch: str = DEFAULT_BRANCH,
    timeout: float = EXPLICIT_CHECK_TIMEOUT_SECONDS,
    cache_path: Path | None = None,
    install_info: InstallInfo | None = None,
) -> UpdateExecutionReport:
    """Executa a verificação explícita e, quando aplicável, atualiza a CLI com segurança."""
    effective_repo = (repo or os.environ.get(ENV_UPDATE_REPO) or DEFAULT_GITHUB_REPO).strip()
    resolved_install = install_info or detect_install_info()
    resolved_cache = cache_path or get_update_cache_path()

    check_result = check_for_updates(
        force=True,
        repo=effective_repo,
        branch=branch,
        timeout=timeout,
        cache_path=resolved_cache,
        install_info=resolved_install,
    )

    resolved_method, commands = build_update_commands(
        resolved_install,
        method=method,
        repo=effective_repo,
        branch=branch,
    )

    if check_only:
        if not check_result.checked:
            return UpdateExecutionReport(
                updated=False,
                dry_run=dry_run,
                check_only=True,
                method=resolved_method,
                commands=commands,
                check_result=check_result,
                message="Não foi possível verificar atualizações remotas.",
                error=check_result.error,
            )
        message = (
            format_update_notice(check_result)
            if check_result.update_available
            else f"codesteer-reforge já está atualizado ({check_result.installed_version})."
        )
        return UpdateExecutionReport(
            updated=False,
            dry_run=dry_run,
            check_only=True,
            method=resolved_method,
            commands=commands,
            check_result=check_result,
            message=message,
        )

    if not check_result.checked and not force:
        return UpdateExecutionReport(
            updated=False,
            dry_run=dry_run,
            check_only=False,
            method=resolved_method,
            commands=commands,
            check_result=check_result,
            message="Verificação remota falhou; use --force para tentar atualizar mesmo assim.",
            error=check_result.error,
        )

    if check_result.checked and not check_result.update_available and not force:
        return UpdateExecutionReport(
            updated=False,
            dry_run=dry_run,
            check_only=False,
            method=resolved_method,
            commands=commands,
            check_result=check_result,
            message=f"codesteer-reforge já está na versão mais recente ({check_result.installed_version}).",
        )

    # Em clone git local, recusa pull se houver alterações locais não commitadas.
    if resolved_method == "git" and resolved_install.repo_dir is not None and not dry_run:
        dirty_status = _run_git_capture(resolved_install.repo_dir, ["status", "--porcelain"])
        if dirty_status:
            return UpdateExecutionReport(
                updated=False,
                dry_run=False,
                check_only=False,
                method=resolved_method,
                commands=commands,
                check_result=check_result,
                message="Atualização bloqueada: existem alterações locais não commitadas no clone git.",
                error=(
                    f"Working tree suja em {resolved_install.repo_dir}. "
                    "Faça commit ou stash antes de executar 'codesteer-reforge update'."
                ),
            )

    if dry_run:
        return UpdateExecutionReport(
            updated=False,
            dry_run=True,
            check_only=False,
            method=resolved_method,
            commands=commands,
            check_result=check_result,
            message="Simulação (dry-run): nenhum comando foi executado.",
        )

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []
    for cmd in commands:
        try:
            completed = subprocess.run(  # noqa: S603 — comandos validados por build_update_commands, shell=False
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            return UpdateExecutionReport(
                updated=False,
                dry_run=False,
                check_only=False,
                method=resolved_method,
                commands=commands,
                check_result=check_result,
                message=f"Falha ao iniciar o comando de atualização: {cmd[0]}",
                stdout="\n".join(stdout_parts).strip(),
                stderr="\n".join(stderr_parts).strip(),
                error=str(exc),
            )

        if completed.stdout.strip():
            stdout_parts.append(completed.stdout.strip())
        if completed.stderr.strip():
            stderr_parts.append(completed.stderr.strip())

        if completed.returncode != 0:
            return UpdateExecutionReport(
                updated=False,
                dry_run=False,
                check_only=False,
                method=resolved_method,
                commands=commands,
                check_result=check_result,
                message=f"Comando de atualização falhou (exit code {completed.returncode}).",
                stdout="\n".join(stdout_parts).strip(),
                stderr="\n".join(stderr_parts).strip(),
                error=completed.stderr.strip() or f"Falha ao executar: {' '.join(cmd)}",
            )

    clear_update_cache(resolved_cache)
    return UpdateExecutionReport(
        updated=True,
        dry_run=False,
        check_only=False,
        method=resolved_method,
        commands=commands,
        check_result=check_result,
        message="CodeSteer Reforge atualizado com sucesso.",
        stdout="\n".join(stdout_parts).strip(),
        stderr="\n".join(stderr_parts).strip(),
    )
