"""Testes unitários e de CLI para verificação automática e atualização do CodeSteer Reforge."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codesteer_reforge import cli, updater

runner = CliRunner()


def test_is_newer_version_handles_semver_prefixes_and_prereleases() -> None:
    """Valida comparação de versões SemVer com prefixo 'v', tamanhos diferentes e pré-releases."""
    assert updater.is_newer_version("0.2.0", "0.1.0") is True
    assert updater.is_newer_version("v1.0.0", "0.9.9") is True
    assert updater.is_newer_version("0.1.0", "0.1.0") is False
    assert updater.is_newer_version("0.1.0", "0.2.0") is False
    assert updater.is_newer_version("0.2.0", "0.2.0rc1") is True
    assert updater.is_newer_version("0.2.0rc1", "0.2.0") is False
    assert updater.is_newer_version("0.2", "0.1.9") is True
    assert updater.is_newer_version(None, "0.1.0") is False


def test_get_update_cache_path_respects_env_and_platform(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida resolução portátil do arquivo de cache em Linux, Windows, macOS e env customizada."""
    monkeypatch.setenv(updater.ENV_CACHE_DIR, str(tmp_path / "custom-cache"))
    assert updater.get_update_cache_path() == (tmp_path / "custom-cache" / "update-check.json")

    monkeypatch.delenv(updater.ENV_CACHE_DIR, raising=False)
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    assert updater.get_update_cache_path() == (
        tmp_path / "LocalAppData" / "codesteer-reforge" / "update-check.json"
    )

    monkeypatch.setattr(updater.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert updater.get_update_cache_path() == (
        tmp_path / "xdg" / "codesteer-reforge" / "update-check.json"
    )


def test_check_for_updates_uses_ttl_cache_and_recomputes_against_current_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante uso do cache TTL sem chamadas de rede extras e recálculo após atualização local."""
    cache_path = tmp_path / "update-check.json"
    calls = 0

    def _fake_fetch(repo: str, branch: str, timeout: float) -> updater.RemoteReleaseInfo:
        nonlocal calls
        calls += 1
        return updater.RemoteReleaseInfo(
            repo=repo,
            branch=branch,
            latest_version="0.2.0",
            latest_commit="bbbbbbb111111111111111111111111111111111",
            release_url="https://github.com/LuisCarlosLopes/codesteer-reforge/releases/tag/v0.2.0",
            source="github_release",
        )

    monkeypatch.setattr(updater, "fetch_remote_release_info", _fake_fetch)

    old_install = updater.InstallInfo(
        installed_version="0.1.0",
        installed_commit="aaaaaaa000000000000000000000000000000000",
        install_method="uv_tool",
    )

    first = updater.check_for_updates(
        force=False,
        cache_path=cache_path,
        install_info=old_install,
    )
    assert first.checked is True
    assert first.update_available is True
    assert first.reason == "new_version"
    assert first.from_cache is False
    assert calls == 1
    assert cache_path.is_file()

    # Segunda chamada dentro do TTL usa o cache sem nova requisição HTTP.
    second = updater.check_for_updates(
        force=False,
        cache_path=cache_path,
        install_info=old_install,
    )
    assert second.from_cache is True
    assert second.update_available is True
    assert calls == 1

    # Após a CLI ser atualizada localmente para 0.2.0, o mesmo cache já reconhece como atualizada.
    new_install = updater.InstallInfo(
        installed_version="0.2.0",
        installed_commit="bbbbbbb111111111111111111111111111111111",
        install_method="uv_tool",
    )
    third = updater.check_for_updates(
        force=False,
        cache_path=cache_path,
        install_info=new_install,
    )
    assert third.from_cache is True
    assert third.update_available is False
    assert third.reason == "up_to_date"
    assert calls == 1


def test_check_for_updates_detects_new_commit_on_git_tool_install_and_respects_error_cooldown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detecta novo commit em instalação `uv tool install git+...` e aplica cooldown em falha de rede."""
    cache_path = tmp_path / "update-check.json"
    install_info = updater.InstallInfo(
        installed_version="0.1.0",
        installed_commit="1111111aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        install_method="uv_tool",
    )

    monkeypatch.setattr(
        updater,
        "fetch_remote_release_info",
        lambda **_kwargs: updater.RemoteReleaseInfo(
            repo=updater.DEFAULT_GITHUB_REPO,
            branch="main",
            latest_version="0.1.0",
            latest_commit="2222222bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            release_url="https://github.com/LuisCarlosLopes/codesteer-reforge/commit/2222222",
            source="github_branch",
        ),
    )

    result = updater.check_for_updates(
        force=True,
        cache_path=cache_path,
        install_info=install_info,
    )
    assert result.update_available is True
    assert result.reason == "new_commit"
    assert "1111111 → 2222222" in updater.format_update_notice(result)

    # Em ambiente offline, grava cooldown de erro para não repetir timeouts a cada comando.
    offline_cache = tmp_path / "offline-cache.json"
    attempts = 0

    def _fail_fetch(**_kwargs: object) -> updater.RemoteReleaseInfo:
        nonlocal attempts
        attempts += 1
        raise OSError("sem acesso à rede")

    monkeypatch.setattr(updater, "fetch_remote_release_info", _fail_fetch)

    first_fail = updater.check_for_updates(
        force=False,
        cache_path=offline_cache,
        install_info=install_info,
    )
    assert first_fail.checked is False
    assert first_fail.update_available is False
    assert first_fail.reason == "check_failed"
    assert attempts == 1

    second_fail = updater.check_for_updates(
        force=False,
        cache_path=offline_cache,
        install_info=install_info,
    )
    assert second_fail.checked is False
    assert second_fail.from_cache is True
    assert attempts == 1


def test_check_for_updates_does_not_flag_ahead_local_git_clone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Evita falso positivo em clones git locais que já contêm o commit remoto no histórico."""
    repo_dir = tmp_path / "repo"
    (repo_dir / ".git").mkdir(parents=True)
    install_info = updater.InstallInfo(
        installed_version="0.1.0",
        installed_commit="deadbeef00000000000000000000000000000000",
        install_method="git_clone",
        repo_dir=repo_dir,
    )
    monkeypatch.setattr(
        updater,
        "fetch_remote_release_info",
        lambda **_kwargs: updater.RemoteReleaseInfo(
            repo=updater.DEFAULT_GITHUB_REPO,
            branch="main",
            latest_version="0.1.0",
            latest_commit="cafebabe11111111111111111111111111111111",
        ),
    )
    monkeypatch.setattr(updater, "_is_git_commit_ancestor", lambda _repo, _sha: True)

    result = updater.check_for_updates(
        force=True,
        cache_path=tmp_path / "cache.json",
        install_info=install_info,
    )
    assert result.checked is True
    assert result.update_available is False
    assert result.reason == "up_to_date"


def test_build_update_commands_for_uv_git_and_pip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida geração de comandos portáteis (sem shell POSIX) para uv, git e pip."""
    monkeypatch.setattr(updater.shutil, "which", lambda name: f"/usr/bin/{name}")

    uv_install = updater.InstallInfo("0.1.0", None, "uv_tool")
    method_uv, cmds_uv = updater.build_update_commands(uv_install, method="auto")
    assert method_uv == "uv"
    assert cmds_uv == [
        [
            "/usr/bin/uv",
            "tool",
            "install",
            "--reinstall",
            "git+https://github.com/LuisCarlosLopes/codesteer-reforge.git@main",
        ]
    ]

    repo_dir = tmp_path / "clone"
    (repo_dir / ".git").mkdir(parents=True)
    git_install = updater.InstallInfo("0.1.0", None, "git_clone", repo_dir=repo_dir)
    method_git, cmds_git = updater.build_update_commands(git_install, method="auto")
    assert method_git == "git"
    assert cmds_git[0] == ["/usr/bin/git", "-C", str(repo_dir), "pull", "--ff-only"]
    assert cmds_git[1] == ["/usr/bin/uv", "sync", "--directory", str(repo_dir)]

    pip_install = updater.InstallInfo("0.1.0", None, "pip")
    method_pip, cmds_pip = updater.build_update_commands(pip_install, method="auto")
    assert method_pip == "pip"
    assert cmds_pip[0][1:5] == ["-m", "pip", "install", "--upgrade"]

    with pytest.raises(ValueError, match="Método de atualização inválido"):
        updater.build_update_commands(uv_install, method="brew")


def test_perform_update_blocks_dirty_git_clone_and_executes_clean_update(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bloqueia git pull em working tree suja e conclui atualização limpa invalidando cache."""
    repo_dir = tmp_path / "clone"
    (repo_dir / ".git").mkdir(parents=True)
    cache_path = tmp_path / "cache.json"
    install_info = updater.InstallInfo(
        installed_version="0.1.0",
        installed_commit="1111111",
        install_method="git_clone",
        repo_dir=repo_dir,
    )

    monkeypatch.setattr(
        updater,
        "fetch_remote_release_info",
        lambda **_kwargs: updater.RemoteReleaseInfo(
            repo=updater.DEFAULT_GITHUB_REPO,
            branch="main",
            latest_version="0.2.0",
            latest_commit="2222222",
        ),
    )
    monkeypatch.setattr(updater.shutil, "which", lambda name: f"/usr/bin/{name}")

    # 1. Working tree suja -> bloqueado antes de rodar git pull.
    monkeypatch.setattr(updater, "_run_git_capture", lambda _dir, _args: " M README.md")
    blocked = updater.perform_update(
        cache_path=cache_path,
        install_info=install_info,
    )
    assert blocked.updated is False
    assert blocked.error is not None
    assert "Working tree suja" in blocked.error

    # 2. Working tree limpa -> executa pull + sync e limpa cache.
    executed_cmds: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        executed_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(updater, "_run_git_capture", lambda _dir, _args: "")
    monkeypatch.setattr(updater.subprocess, "run", _fake_run)

    ok_report = updater.perform_update(
        cache_path=cache_path,
        install_info=install_info,
    )
    assert ok_report.updated is True
    assert ok_report.error is None
    assert len(executed_cmds) == 2
    assert not cache_path.exists()


def test_cli_update_check_dry_run_and_json_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida o comando `codesteer-reforge update` nos modos --check, --dry-run e --json."""
    monkeypatch.setenv(updater.ENV_CACHE_DIR, str(tmp_path / "cache"))
    monkeypatch.setattr(
        updater,
        "detect_install_info",
        lambda: updater.InstallInfo("0.1.0", "1111111", "uv_tool"),
    )
    monkeypatch.setattr(
        updater,
        "fetch_remote_release_info",
        lambda **_kwargs: updater.RemoteReleaseInfo(
            repo=updater.DEFAULT_GITHUB_REPO,
            branch="main",
            latest_version="0.2.0",
            latest_commit="2222222",
            release_url="https://github.com/LuisCarlosLopes/codesteer-reforge/releases/tag/v0.2.0",
        ),
    )

    res_check = runner.invoke(cli.app, ["update", "--check", "--json"])
    assert res_check.exit_code == 0, res_check.output
    payload = json.loads(res_check.stdout)
    assert payload["check_only"] is True
    assert payload["updated"] is False
    assert payload["check"]["update_available"] is True
    assert payload["check"]["latest_version"] == "0.2.0"

    res_dry = runner.invoke(cli.app, ["update", "--dry-run"])
    assert res_dry.exit_code == 0, res_dry.output
    assert "DRY-RUN" in res_dry.stdout
    assert "uv" in res_dry.stdout


def test_cli_auto_update_notice_triggers_on_normal_commands_and_respects_opt_outs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida aviso automático discreto em comandos normais e supressão com --no-update-check, env e --json."""
    fake_result = updater.UpdateCheckResult(
        checked=True,
        update_available=True,
        installed_version="0.1.0",
        installed_commit="1111111",
        latest_version="0.2.0",
        latest_commit="2222222",
        install_method="uv_tool",
        reason="new_version",
        from_cache=True,
    )

    # Habilita o hook automático dentro do pytest removendo o bloqueio de ambiente de teste.
    monkeypatch.setattr(cli, "should_skip_auto_update_check", lambda: False)
    monkeypatch.setattr(cli, "check_for_updates", lambda **_kwargs: fake_result)

    # 1. Comando normal (sem --json): exibe aviso de atualização disponível.
    res_normal = runner.invoke(cli.app, ["status", "--repo", str(tmp_path)])
    assert "Atualização disponível para codesteer-reforge: 0.1.0 → 0.2.0" in res_normal.output

    # 2. Com --no-update-check: aviso não deve aparecer.
    res_optout = runner.invoke(cli.app, ["--no-update-check", "status", "--repo", str(tmp_path)])
    assert "Atualização disponível" not in res_optout.output

    # 3. Com --json: saída JSON pura nunca é poluída pelo aviso de atualização.
    res_json = runner.invoke(cli.app, ["status", "--repo", str(tmp_path), "--json"])
    parsed = json.loads(res_json.stdout)
    assert parsed["initialized"] is False
    assert "Atualização disponível" not in res_json.output

    # 4. Com CODESTEER_REFORGE_NO_UPDATE_CHECK=1: should_skip_auto_update_check retorna True.
    monkeypatch.setenv(updater.ENV_NO_UPDATE_CHECK, "1")
    assert updater.should_skip_auto_update_check() is True


def test_expired_cache_triggers_fresh_fetch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que cache expirado (além do TTL) dispara nova consulta remota."""
    cache_path = tmp_path / "expired-cache.json"
    expired_time = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    cache_path.write_text(
        json.dumps(
            {
                "repo": updater.DEFAULT_GITHUB_REPO,
                "branch": "main",
                "checked_at": expired_time,
                "latest_version": "0.1.0",
                "latest_commit": "1111111",
            }
        ),
        encoding="utf-8",
    )

    called = False

    def _fresh_fetch(**_kwargs: object) -> updater.RemoteReleaseInfo:
        nonlocal called
        called = True
        return updater.RemoteReleaseInfo(
            repo=updater.DEFAULT_GITHUB_REPO,
            branch="main",
            latest_version="0.3.0",
            latest_commit="3333333",
        )

    monkeypatch.setattr(updater, "fetch_remote_release_info", _fresh_fetch)

    result = updater.check_for_updates(
        force=False,
        cache_path=cache_path,
        install_info=updater.InstallInfo("0.1.0", "1111111", "uv_tool"),
    )
    assert called is True
    assert result.from_cache is False
    assert result.update_available is True
    assert result.latest_version == "0.3.0"


def test_security_validators_reject_unsafe_urls_repos_and_branches() -> None:
    """Garante bloqueio de esquemas não-HTTPS, hosts fora da allowlist e injeção em repo/branch."""
    for bad_url in (
        "file:///etc/passwd",
        "http://api.github.com/repos/LuisCarlosLopes/codesteer-reforge/releases/latest",
        "https://evil.example.com/repos/foo/bar",
    ):
        with pytest.raises(ValueError, match="URL bloqueada"):
            updater._http_get_text(bad_url, timeout=1.0)

    for bad_repo in ("../evil/repo", "owner/repo;rm", "only-owner", "owner/repo/extra"):
        with pytest.raises(ValueError, match="Repositório GitHub inválido"):
            updater.validate_repo_slug(bad_repo)

    for bad_branch in ("--upload-pack=evil", "main..other", "branch with space"):
        with pytest.raises(ValueError, match="Nome de branch inválido"):
            updater.validate_branch_name(bad_branch)

