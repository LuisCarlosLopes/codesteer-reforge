"""Testes unitários e de integração do fluxo de Semantic Release (scripts/release_sync.py)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import release_sync

REPO_ROOT = Path(__file__).resolve().parent.parent


def _create_mock_repo(tmp_path: Path, version: str = "0.1.0") -> Path:
    """Cria um repositório mínimo contendo todos os arquivos versionados do projeto."""
    repo = tmp_path / "repo"
    (repo / "codesteer_reforge").mkdir(parents=True)
    (repo / ".claude-plugin").mkdir(parents=True)
    (repo / ".codex-plugin").mkdir(parents=True)
    (repo / ".cursor-plugin").mkdir(parents=True)

    (repo / "pyproject.toml").write_text(
        (
            "[build-system]\n"
            'requires = ["hatchling"]\n\n'
            "[project]\n"
            'name = "codesteer-reforge"\n'
            f'version = "{version}"\n'
            'description = "Teste"\n\n'
            "[tool.semantic_release]\n"
            'tag_format = "v{version}"\n'
        ),
        encoding="utf-8",
        newline="\n",
    )
    (repo / "codesteer_reforge" / "__init__.py").write_text(
        f'"""Pacote teste."""\n\n__version__ = "{version}"\n',
        encoding="utf-8",
        newline="\n",
    )
    for rel in release_sync.PLUGIN_MANIFEST_PATHS:
        (repo / rel).write_text(
            json.dumps({"name": "codesteer-reforge", "version": version}, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return repo


def _git(repo: Path, *args: str) -> str:
    """Executa git no repositório temporário de testes."""
    git_bin = shutil.which("git")
    assert git_bin is not None
    completed = subprocess.run(  # noqa: S603 — executável git resolvido em teste isolado
        [git_bin, "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout.strip()


def _init_git_repo(repo: Path) -> None:
    """Inicializa um repositório git local isolado com identidade de teste."""
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "feat: commit inicial")


def test_validate_semver_accepts_valid_and_rejects_invalid() -> None:
    assert release_sync.validate_semver("0.1.0") == "0.1.0"
    assert release_sync.validate_semver("v1.2.3") == "1.2.3"
    assert release_sync.validate_semver("V2.0.0-rc.1+build.4") == "2.0.0-rc.1+build.4"

    for invalid in ("", "1.2", "abc", "01.0.0", "1.2.3.4"):
        with pytest.raises(ValueError):
            release_sync.validate_semver(invalid)


def test_real_repository_versions_are_aligned() -> None:
    """Garante que pyproject.toml, __init__.py, 3 plugin.json e uv.lock estão sincronizados."""
    result = release_sync.verify_versions(REPO_ROOT)
    assert result["ok"] is True, f"Versões divergentes no repositório: {result}"
    assert set(result["versions"].keys()) >= {
        "pyproject.toml",
        "codesteer_reforge/__init__.py",
        ".claude-plugin/plugin.json",
        ".codex-plugin/plugin.json",
        ".cursor-plugin/plugin.json",
        "uv.lock",
    }


def test_sync_and_verify_versions_across_all_manifests(tmp_path: Path) -> None:
    repo = _create_mock_repo(tmp_path, version="0.1.0")
    report = release_sync.sync_versions(repo, "0.2.0", skip_uv_lock=True)

    assert report["version"] == "0.2.0"
    assert report["tag"] == "v0.2.0"
    assert set(report["changed_files"]) == {
        "pyproject.toml",
        "codesteer_reforge/__init__.py",
        ".claude-plugin/plugin.json",
        ".codex-plugin/plugin.json",
        ".cursor-plugin/plugin.json",
    }

    verification = release_sync.verify_versions(repo, expected_version="0.2.0")
    assert verification["ok"] is True

    # Introduz divergência em um manifesto e garante detecção imediata.
    cursor_manifest = repo / ".cursor-plugin" / "plugin.json"
    data = json.loads(cursor_manifest.read_text(encoding="utf-8"))
    data["version"] = "0.1.0"
    cursor_manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    mismatch = release_sync.verify_versions(repo)
    assert mismatch["ok"] is False
    assert ".cursor-plugin/plugin.json" in mismatch["mismatches"]


def test_sync_uses_new_version_env_variable_when_flag_omitted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _create_mock_repo(tmp_path, version="0.1.0")
    monkeypatch.setenv("NEW_VERSION", "0.3.0")

    rc = release_sync.main(["sync", "--repo", str(repo), "--skip-uv-lock"])
    assert rc == 0
    assert release_sync.verify_versions(repo, expected_version="0.3.0")["ok"] is True


def test_extract_release_notes_supports_standard_and_linked_headings(tmp_path: Path) -> None:
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        (
            "# CHANGELOG\n\n"
            "<!-- version list -->\n\n"
            "## [v0.2.0](https://example.com/compare/v0.1.0...v0.2.0) (2026-12-28)\n\n"
            "### Features\n\n"
            "- **cli**: Novo comando incrível\n\n"
            "## v0.1.0 (2026-12-20)\n\n"
            "### Bug Fixes\n\n"
            "- **ci**: Corrige pipeline inicial\n"
        ),
        encoding="utf-8",
        newline="\n",
    )

    notes_020 = release_sync.extract_release_notes(changelog, "0.2.0")
    assert notes_020 is not None
    assert "Novo comando incrível" in notes_020
    assert "Corrige pipeline inicial" not in notes_020

    notes_010 = release_sync.extract_release_notes(changelog, "v0.1.0")
    assert notes_010 is not None
    assert "Corrige pipeline inicial" in notes_010
    assert "Novo comando incrível" not in notes_010

    assert release_sync.extract_release_notes(changelog, "9.9.9") is None


def test_detect_release_publish_for_squash_merge_and_existing_tag(tmp_path: Path) -> None:
    repo = _create_mock_repo(tmp_path, version="0.1.0")
    _init_git_repo(repo)

    # Commit normal não deve disparar publicação.
    normal = release_sync.detect_release_publish(repo)
    assert normal["should_publish"] is False
    assert normal["reason"] == "not_a_release_commit"

    # Squash merge de Release PR sem tag ainda -> pronto para publicar.
    release_sync.sync_versions(repo, "0.2.0", skip_uv_lock=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "chore(release): v0.2.0 (#42)")

    ready = release_sync.detect_release_publish(repo)
    assert ready["should_publish"] is True
    assert ready["reason"] == "release_commit_ready"
    assert ready["version"] == "0.2.0"
    assert ready["tag"] == "v0.2.0"

    # Depois que a tag existe -> não publica novamente.
    _git(repo, "tag", "v0.2.0")
    already_tagged = release_sync.detect_release_publish(repo)
    assert already_tagged["should_publish"] is False
    assert already_tagged["reason"] == "tag_already_exists"


def test_detect_release_publish_supports_regular_merge_commit(tmp_path: Path) -> None:
    repo = _create_mock_repo(tmp_path, version="0.1.0")
    _init_git_repo(repo)

    _git(repo, "checkout", "-b", "release/next")
    release_sync.sync_versions(repo, "0.2.0", skip_uv_lock=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "chore(release): v0.2.0")

    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", "release/next", "-m", "Merge pull request #15 from user/release/next")

    ready = release_sync.detect_release_publish(repo)
    assert ready["should_publish"] is True
    assert ready["tag"] == "v0.2.0"


def test_validate_pr_title_conventional_commits() -> None:
    valid_titles = [
        "feat(cli): adiciona comando de release",
        "fix: corrige parsing de YAML",
        "feat(v2)!: altera formato do manifesto",
        "chore(deps): bump the python-minor-and-patch group with 2 updates",
        "chore(release): v0.2.0",
        "docs(readme): atualiza instruções de instalação",
    ]
    for title in valid_titles:
        result = release_sync.validate_pr_title(title)
        assert result["ok"] is True, f"Título válido rejeitado: {title}"

    invalid_titles = [
        "",
        "Atualiza README",
        "feature: tipo não permitido",
        "feat:sem espaço após dois pontos",
        "fix(): escopo vazio",
    ]
    for title in invalid_titles:
        result = release_sync.validate_pr_title(title)
        assert result["ok"] is False, f"Título inválido aceito: {title}"


def test_generate_sha256_checksums(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "codesteer_reforge-0.2.0-py3-none-any.whl").write_bytes(b"wheel-bytes")
    (dist_dir / "codesteer_reforge-0.2.0.tar.gz").write_bytes(b"sdist-bytes")
    (dist_dir / "ignore.txt").write_text("ignored", encoding="utf-8")

    output_path = dist_dir / "SHA256SUMS.txt"
    lines = release_sync.generate_sha256_checksums(dist_dir, output_path)

    assert len(lines) == 2
    assert output_path.is_file()
    content = output_path.read_text(encoding="utf-8")
    assert "codesteer_reforge-0.2.0-py3-none-any.whl" in content
    assert "codesteer_reforge-0.2.0.tar.gz" in content
    assert "ignore.txt" not in content
    for line in lines:
        digest, filename = line.split("  ", 1)
        assert len(digest) == 64
        assert filename.endswith((".whl", ".tar.gz"))


def test_release_workflows_and_pyproject_config_follow_security_contracts() -> None:
    """Verifica configuração [tool.semantic_release] e pinagem SHA nos workflows de release."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.semantic_release]" in pyproject_text
    assert 'tag_format = "v{version}"' in pyproject_text
    assert 'build_command = "python scripts/release_sync.py sync"' in pyproject_text

    uses_pattern = re.compile(r"uses:\s+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@([^\s]+)")
    sha_pattern = re.compile(r"^[0-9a-f]{40}$")

    for wf_rel in (".github/workflows/release.yml", ".github/workflows/conventional-pr.yml"):
        wf_path = REPO_ROOT / wf_rel
        assert wf_path.is_file(), f"Workflow ausente: {wf_rel}"
        wf_text = wf_path.read_text(encoding="utf-8")
        assert "persist-credentials: false" in wf_text
        for action, ref in uses_pattern.findall(wf_text):
            assert sha_pattern.match(ref), (
                f"Action '{action}' em {wf_rel} não está pinada por SHA de 40 caracteres: '{ref}'"
            )
