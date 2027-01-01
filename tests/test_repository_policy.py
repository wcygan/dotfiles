import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.config_checks import validate

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_root_agent_instructions_use_live_progressive_disclosure() -> None:
    agents = REPO_ROOT.joinpath("AGENTS.md").read_text()
    operations = REPO_ROOT.joinpath(
        ".agents/skills/dotfiles-operations/SKILL.md"
    ).read_text()
    migrations = REPO_ROOT.joinpath(
        ".agents/skills/dotfiles-operations/references/migrations.md"
    )

    assert "$dotfiles-operations" in agents
    assert "$agent-skills-integration" in agents
    assert "$config-change" in agents
    assert "$fish-shell-config" in agents
    assert "$nix-manager" in agents
    assert "fish-aliases-policy" not in agents
    assert "nix-direnv-perf" not in agents
    assert migrations.is_file()
    assert "references/migrations.md" in operations
    assert "## Migrations" not in agents


def test_local_guides_resolve_without_harness_discovery() -> None:
    skills = REPO_ROOT / ".agents/skills"
    assert (REPO_ROOT / ".claude/skills").samefile(skills)
    root = REPO_ROOT / "AGENTS.md"
    for name in re.findall(r"`\$([a-z][a-z0-9-]*)`", root.read_text()):
        assert (skills / name / "SKILL.md").is_file(), name

    for entry in skills.glob("*/SKILL.md"):
        text = entry.read_text()
        header = text.split("\n---", 1)[0]
        assert f"name: {entry.parent.name}" in header.splitlines(), entry
        assert re.search(r"^description: +\S", header, re.M), entry
        # Follow local Markdown links, excluding examples in code blocks.
        prose = re.sub(r"^```.*?^``` *$", "", text, flags=re.M | re.S)
        for link in re.findall(r"\]\(([^#:)\s]+)(?:#[^)]*)?\)", prose):
            target = (entry.parent / link).resolve()
            assert target.is_relative_to(REPO_ROOT) and target.exists(), (entry, link)


def test_agents_md_is_the_only_project_instruction_file() -> None:
    # Claude Code 2.1.277+ loads AGENTS.md itself, but only while no CLAUDE.md
    # exists anywhere in the project; one would also hide docs/AGENTS.md.
    tracked = [*REPO_ROOT.glob("CLAUDE.md"), *REPO_ROOT.glob("*/CLAUDE.md")]

    assert tracked == []
    assert REPO_ROOT.joinpath("AGENTS.md").is_file()
    assert not REPO_ROOT.joinpath("AGENTS.md").is_symlink()


def test_bootstrap_is_the_only_root_setup_shell_entrypoint() -> None:
    automation_scripts = sorted(
        [
            *REPO_ROOT.glob("*.sh"),
            *REPO_ROOT.glob("scripts/**/*.sh"),
            *REPO_ROOT.glob("tests/**/*.sh"),
        ]
    )

    assert automation_scripts == [REPO_ROOT / "bootstrap.sh"]


def test_shell_compatibility_config_remains_declarative() -> None:
    shell_config = REPO_ROOT / "config" / "shell-nix.sh"

    assert shell_config.is_file()
    assert "Shell configuration for Nix package manager" in shell_config.read_text()


def test_tracked_git_config_holds_no_machine_local_values() -> None:
    config = "".join(
        REPO_ROOT.joinpath("config/git", filename).read_text()
        for filename in ("config", "config.shared")
    )

    assert "path = config.local" in config
    assert "[user]" not in config
    assert "[credential" not in config
    assert "/Users/" not in config and "/home/" not in config


def test_tracked_opencode_config_holds_no_host_specific_paths() -> None:
    configs = [REPO_ROOT / "config/opencode/opencode.jsonc"]
    local = REPO_ROOT / ".opencode/opencode.jsonc"
    if local.is_file():
        configs.append(local)
    for path in configs:
        config = path.read_text()
        assert "/Users/" not in config and "/home/" not in config, path


def test_muse_glimmer_preset_only_adds_local_providers(monkeypatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    path = Path("config/opencode/presets/muse-glimmer.json")
    validate(path)
    preset = json.loads(path.read_text())
    assert set(preset) == {"$schema", "providers"}
    defaults = Path("config/opencode/opencode.jsonc").read_text()
    expected = {
        "mlx-local": (19854, "glimmer"),
        "muse-inference": (18088, "glimmer_1_5"),
        "splash": (18087, "glimmer"),
    }
    assert preset["providers"].keys() == expected.keys()
    for name, (port, model) in expected.items():
        assert f'"{name}"' not in defaults
        provider = preset["providers"][name]
        assert provider["settings"] == {"baseURL": f"http://127.0.0.1:{port}/v1"}
        assert model in provider["models"]


def test_opencode_agents_and_commands_follow_frontmatter_policy(monkeypatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    for root in (Path("config/opencode"), Path(".opencode")):
        for folder in ("agents", "commands"):
            for path in (root / folder).glob("*.md"):
                validate(path)


@pytest.mark.parametrize("name", ["config/opencode/opencode.jsonc", ".opencode/other.jsonc"])
def test_opencode_rejects_host_paths_in_jsonc_comments(monkeypatch, tmp_path, name) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path(name)
    path.parent.mkdir(parents=True)
    path.write_text("// /home/example\n{}")
    with pytest.raises(ValueError, match="host-specific"):
        validate(path)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("description: Test\n---\nBody", "frontmatter"),
        ("---\ndescription: Test\nBody", "frontmatter"),
        ("---\ndescription: Test\n---\n  ", "body"),
        ("---\ndescription: ''\n---\nBody", "description"),
        ("---\ndescription: Test\nsubtask: true\n---\nBody", "subtask"),
        ("---\ndescription: Test\npermission:\n  read: allow\n---\nBody", "permission"),
        ("---\ndescription: Test\nmaxSteps: 3\n---\nBody", "maxSteps"),
        ("---\ndescription: Test\n---\nRead /Users/example", "host-specific"),
        ("---\ndescription: Read /home/example\n---\nBody", "host-specific"),
    ],
)
def test_opencode_rejects_invalid_commands(monkeypatch, tmp_path, text, error) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path(".opencode/commands/test.md")
    path.parent.mkdir(parents=True)
    path.write_text(text)
    with pytest.raises(ValueError, match=error):
        validate(path)


def test_opencode_checks_agent_mode_and_ignores_nested_keys(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path("config/opencode/agents/test.md")
    path.parent.mkdir(parents=True)
    header = "---\ndescription: Test\nrequest:\n  body:\n    temperature: 0.1\n"
    path.write_text(header + "mode: subagent\n---\nBody")
    validate(path)
    for mode in ("", "mode: unknown\n"):
        path.write_text(header + mode + "---\nBody")
        with pytest.raises(ValueError, match="mode"):
            validate(path)


def test_zed_install_task_uses_bootstrap_entrypoint() -> None:
    tasks = json.loads(REPO_ROOT.joinpath(".zed", "tasks.json").read_text())

    install_task = next(task for task in tasks if task["label"] == "Install Dotfiles")
    assert install_task["command"] == "./bootstrap.sh install"


def test_operational_python_is_exactly_3_13() -> None:
    assert sys.version_info[:2] == (3, 13)

    flake = REPO_ROOT.joinpath("flake.nix").read_text()
    assert "python313" in flake
    assert "\n                python3\n" not in flake


def test_nix_consumers_do_not_write_the_committed_lock() -> None:
    bootstrap = REPO_ROOT.joinpath("bootstrap.sh").read_text()
    makefile = REPO_ROOT.joinpath("Makefile").read_text()
    profile = REPO_ROOT.joinpath("src/dotfiles_setup/nix_profile.py").read_text()

    assert 'develop --no-write-lock-file ".#$dev_shell"' in bootstrap
    assert "print-dev-env --no-write-lock-file" in bootstrap
    # Make enters the dev environment only through bootstrap.sh.
    assert 'NIX_DEV := DOTFILES_DEV_SHELL="$(DOTFILES_DEV_SHELL)" $(BOOTSTRAP) --run\n' in makefile
    assert "DOTFILES_DEV_SHELL ?= checks\n" in makefile
    assert " develop " not in makefile
    assert profile.count('"--no-write-lock-file"') == 2
    assert "flake update --refresh" in makefile
    update_recipe = makefile.split("update:", 1)[1].split("\n\n", 1)[0]
    assert "--no-write-lock-file" not in update_recipe

    for path in REPO_ROOT.joinpath(".github/workflows").glob("*.yml"):
        for line in path.read_text().splitlines():
            if "nix develop" in line:
                assert "--no-write-lock-file" in line, f"mutable Nix consumer in {path}"


def test_github_actions_are_pinned_to_full_release_shas() -> None:
    action = re.compile(r"uses:\s+[^@\s]+@([0-9a-f]{40})\s+#\s+v\S+$")

    for path in REPO_ROOT.joinpath(".github/workflows").glob("*.yml"):
        uses = [
            line.strip()
            for line in path.read_text().splitlines()
            # An action in this repository is fixed by the commit that runs it.
            if "uses:" in line and "uses: ./.github/actions/" not in line
        ]
        assert uses, f"workflow has no actions: {path}"
        assert all(action.search(line) for line in uses), (
            f"mutable or undocumented action in {path}"
        )


def test_reproducible_dockerfiles_pin_manifest_digests() -> None:
    pinned = re.compile(r"^FROM\s+\S+:\S+@sha256:[0-9a-f]{64}(?:\s+AS\s+\S+)?$")
    # A stage may also start from an earlier stage of the same file.
    stage = re.compile(r"^FROM\s+(base|acceptance|\$\{INSTALL_BASE\})\s+AS\s+\S+$")

    for path in sorted(REPO_ROOT.glob("Dockerfile.*")):
        from_lines = [line for line in path.read_text().splitlines() if line.startswith("FROM ")]
        assert sum(1 for line in from_lines if pinned.fullmatch(line)) == 2
        assert all(pinned.fullmatch(line) or stage.fullmatch(line) for line in from_lines), (
            f"unpinned image in {path}"
        )


def test_floating_images_are_confined_to_freshness_workflow() -> None:
    ci = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()
    makefile = REPO_ROOT.joinpath("Makefile").read_text()
    driver = REPO_ROOT.joinpath("tests/docker_matrix.py").read_text()
    freshness = REPO_ROOT.joinpath(".github/workflows/freshness.yml").read_text()

    assert "--pull" not in ci
    assert "docker build --pull" not in makefile
    assert "--pull" not in driver
    assert "schedule:" in freshness
    assert "workflow_dispatch:" in freshness
    assert "docker build --pull" in freshness
    # The scheduled build also installs with nothing fetched ahead.
    assert "--build-arg INSTALL_BASE=base --target acceptance" in freshness
    assert "s/@sha256:[0-9a-f]{64}//g" in freshness
    assert "docker run --rm" in freshness
    assert "git diff --exit-code" in freshness


def test_dependency_automation_requires_human_review() -> None:
    dependabot = REPO_ROOT.joinpath(".github/dependabot.yml").read_text()

    assert "package-ecosystem: github-actions" in dependabot
    assert "package-ecosystem: docker" in dependabot
    assert "interval: weekly" in dependabot
    workflows = "\n".join(
        path.read_text() for path in REPO_ROOT.joinpath(".github/workflows").glob("*.yml")
    )
    assert "auto-merge" not in workflows.lower()
    assert "automerge" not in workflows.lower()


def test_workflows_use_explicit_runners_least_privilege_and_timeouts() -> None:
    workflows = sorted(REPO_ROOT.joinpath(".github/workflows").glob("*.yml"))

    for path in workflows:
        contents = path.read_text()
        assert "permissions:\n  contents: read" in contents
        assert "ubuntu-latest" not in contents
        assert "macos-latest" not in contents
        job_count = len(re.findall(r"^    runs-on:", contents, re.MULTILINE))
        timeout_count = len(re.findall(r"^    timeout-minutes:", contents, re.MULTILINE))
        assert timeout_count == job_count, f"every job needs a timeout in {path}"


def test_ci_uses_canonical_commands_reports_and_strict_summary() -> None:
    ci = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()

    for command in ("make test-pre", "make test-syntax", "make test-eval", "make test-docker"):
        assert command in ci
    assert "--junitxml=reports/pytest.xml" in ci
    assert any(
        "uses: actions/upload-artifact@" in step
        and "if: always()" in step
        and "path: reports/pytest.xml" in step
        for step in ci.split("\n      - ")
    ), "CI must upload the pytest report even when tests fail"
    for step in ("doctor", "install", "install", "verify"):
        assert f"          ./bootstrap.sh {step}\n" in ci
    # The summary requires every job, so a job cannot be added and forgotten.
    jobs = re.findall(r"^  ([a-z-]+):$", ci.split("\njobs:\n", 1)[1], re.MULTILINE)
    assert jobs == ["quality", "bootstrap", "docker-matrix", "summary"]
    assert f"needs: [{', '.join(jobs[:-1])}]" in ci
    for job in jobs[:-1]:
        assert f'test "${{{{ needs.{job}.result }}}}" = success' in ci
    assert "make docs-build" in ci
    assert ci.count("git diff --exit-code") == len(jobs) - 1
    # CI enters the dev environment only through make and bootstrap.sh.
    assert "nix develop" not in ci


def test_docs_audit_runs_even_when_quality_and_docs_build_are_skipped() -> None:
    ci = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()
    quality = ci.split("  quality:\n", 1)[1].split("\n  bootstrap:\n", 1)[0]
    steps = quality.split("\n      - ")
    setup = next(step for step in steps if "uses: actions/setup-node@" in step)
    audit = next(step for step in steps if "run: make docs-audit" in step)
    build = next(step for step in steps if "run: make docs-build" in step)

    assert steps.index(setup) < steps.index(audit) < steps.index(build)
    assert "if:" not in setup
    assert re.findall(r"if: (.+)", audit) == ["inputs.shadow_head == ''"]
    assert "continue-on-error" not in audit
    assert "if: steps.inputs.outputs.docs == 'true'" in build


def test_docs_audit_checks_the_lockfile_online_and_propagates_failure(tmp_path, monkeypatch):
    npm = tmp_path / "npm"
    npm.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > arguments\nexit 1\n')
    npm.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    # A file with the same name must never suppress an advisory check.
    (tmp_path / "docs-audit").touch()
    result = subprocess.run(
        ["make", "-f", REPO_ROOT / "Makefile", "docs-audit"], cwd=tmp_path, check=False
    )

    assert result.returncode != 0
    args = (tmp_path / "arguments").read_text().splitlines()
    assert args[:3] == ["--prefix", "docs", "audit"]
    assert set(args[3:]) == {
        "--offline=false",
        "--package-lock-only",
        "--ignore-scripts",
        "--audit-level=low",
        "--include=dev",
        "--include=optional",
        "--include=peer",
    }


def test_docs_build_on_pull_requests_and_deploy_only_from_main_push() -> None:
    workflow = REPO_ROOT.joinpath(".github/workflows/deploy-docs.yml").read_text()

    ci = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()
    assert "pull_request:" in ci and "make docs-build" in ci
    assert "pull_request:" not in workflow
    for path in ("docs/**", "README.md", "AGENTS.md", "Makefile"):
        assert path in workflow
    assert "make docs-build" in workflow
    deploy_guard = "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    assert workflow.count(deploy_guard) == 2
    assert "pages: write" in workflow
    assert "id-token: write" in workflow


def test_shadow_includes_documentation_only_changes() -> None:
    ci = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()

    assert "paths-ignore:" not in ci


def test_all_system_evaluation_and_macos_acceptance_are_explicit() -> None:
    flake = REPO_ROOT.joinpath("flake.nix").read_text()
    makefile = REPO_ROOT.joinpath("Makefile").read_text()
    macos = REPO_ROOT.joinpath(".github/workflows/macos.yml").read_text()

    systems = re.search(r"allSystems = \[(.*?)\];", flake, re.DOTALL)
    assert systems is not None
    assert sorted(re.findall(r'"([^"]+)"', systems[1])) == sorted(
        ("x86_64-linux", "aarch64-linux", "aarch64-darwin")
    )
    assert "flake check --all-systems --no-build --no-write-lock-file" in makefile
    assert "runs-on: macos-15" in macos
    assert "macos-15-intel" not in macos
    assert "schedule:" in macos and "workflow_dispatch:" in macos
    assert macos.count("make test-macos") == 1
    assert '["./bootstrap.sh", "verify"]' in REPO_ROOT.joinpath("tests/macos_e2e.py").read_text()
    assert "git diff --exit-code" in macos


def test_reproducible_docker_acceptance_shares_only_the_ubuntu_archive() -> None:
    driver = REPO_ROOT.joinpath("tests/docker_matrix.py").read_text()
    makefile = REPO_ROOT.joinpath("Makefile").read_text()
    dockerignore = REPO_ROOT.joinpath(".dockerignore").read_text()
    ci = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()

    acceptance_sources = [
        *REPO_ROOT.glob("Dockerfile.*"),
        REPO_ROOT / "Makefile",
        REPO_ROOT / "tests/docker_matrix.py",
        *REPO_ROOT.joinpath(".github/workflows").glob("*.yml"),
    ]
    assert all("docker-test-commands.fish" not in path.read_text() for path in acceptance_sources)
    assert '"type=cacheonly"' in driver
    assert "type=gha" not in driver
    assert (
        "SEED_DOCKER_CACHE: ${{ matrix.distro == 'ubuntu' && "
        "github.ref == format('refs/heads/{0}', github.event.repository.default_branch) }}"
    ) in ci
    restore = ci.split("Restore Ubuntu's locked-input layers", 1)[1].split("- name:", 1)[0]
    assert "if: steps.inputs.outputs.skip != 'true' && matrix.distro == 'ubuntu'" in restore
    assert "actions/cache/restore@" in restore
    assert (
        "DOCKER_LAYER_CACHE: ${{ (steps.layers.outputs.cache-hit == 'true' "
        "|| env.SEED_DOCKER_CACHE == 'true') && format('{0}/docker-layers', runner.temp) || '' }}"
    ) in ci
    assert 'if [[ -z "$DOCKER_LAYER_CACHE" ]]; then\n            export DOCKER_SKIP_PREWARM=1' in ci
    save = ci.split("Save Ubuntu's locked-input layers", 1)[1].split("\n  summary:", 1)[0]
    assert (
        "if: steps.inputs.outputs.skip != 'true' && env.SEED_DOCKER_CACHE == 'true' "
        "&& steps.layers.outputs.cache-hit != 'true'"
    ) in save
    assert "actions/cache/save@" in save
    assert "key: ${{ steps.layers.outputs.cache-primary-key }}" in save
    assert "python3 tests/docker_matrix.py" in makefile
    assert "python3 tests/docker_matrix.py --target tests" in makefile
    assert dockerignore.startswith("**\n")
    for path in sorted(REPO_ROOT.glob("Dockerfile.*")):
        contents = path.read_text()
        assert "hostname" in contents
        for locked_input in ("flake.lock", "uv.lock", "rust-toolchain.toml"):
            assert locked_input in contents


def _dockerfile_stages(path: Path) -> dict[str, str]:
    stages: dict[str, str] = {}
    name = ""
    for line in path.read_text().splitlines():
        if line.startswith("FROM "):
            name = line.rsplit(" AS ", 1)[1]
        stages[name] = stages.get(name, "") + line + "\n"
    return stages


def test_docker_heavy_layers_depend_only_on_locked_inputs() -> None:
    for path in sorted(REPO_ROOT.glob("Dockerfile.*")):
        stages = _dockerfile_stages(path)
        assert list(stages) == ["", "nix-fixture", "base", "prewarm", "acceptance", "tests"]

        # Nothing from the checkout reaches the image before the prewarm stage.
        assert "COPY --chown" not in stages["base"]
        copies = [line for line in stages["prewarm"].splitlines() if line.startswith("COPY ")]
        assert copies == ["COPY --chown=tester:tester flake.nix flake.lock rust-toolchain.toml ./"]
        assert "bootstrap.sh" not in stages["prewarm"]
        assert "--no-write-lock-file .#minimal .#server .#workstation .#setup" in stages["prewarm"]
        assert "rustup toolchain install" not in stages["prewarm"]


def test_docker_acceptance_proves_install_reinstall_and_the_installed_result() -> None:
    for path in sorted(REPO_ROOT.glob("Dockerfile.*")):
        stages = _dockerfile_stages(path)
        acceptance = stages["acceptance"]

        assert stages[""].count("ARG INSTALL_BASE=prewarm") == 1
        assert acceptance.startswith("FROM ${INSTALL_BASE} AS acceptance\n")
        runs = [line for line in acceptance.splitlines() if line.startswith("RUN ")]
        assert runs[:2] == [
            'RUN NIX_CONFIG="${ACCEPTANCE_NIX_CONFIG:-${NIX_CONFIG:-}}" ./bootstrap.sh install',
            "RUN ./bootstrap.sh install && ./bootstrap.sh profile"
            " && ./bootstrap.sh doctor && ./bootstrap.sh verify",
        ]
        smoke = acceptance.split("RUN <<'SMOKE'\n", 1)[1].split("\nSMOKE\n", 1)[0]
        assert smoke.startswith("#!/bin/bash -l\nset -eu\n")
        for check in (
            'test "$(id -un)" = tester',
            "bash -n bootstrap.sh",
            "./bootstrap.sh verify",
            "command -v fish",
            "command -v rg",
            "command -v nvim",
            "__direnv_export_eval",
            '"$current/bin/python3" tests/interactive_git.py',
        ):
            assert check in smoke
        for installer in ("install.determinate.systems", "curl --proto", "| sh"):
            assert installer not in path.read_text()
        assert "COPY --chown=tester:tester . ." not in acceptance
        assert stages["tests"].rstrip().endswith("RUN make test-syntax test-pre")


def test_distro_dockerfiles_differ_only_in_the_base_packages() -> None:
    marker = "# Shared with the other distro's Dockerfile from here on.\n"
    ubuntu = REPO_ROOT.joinpath("Dockerfile.ubuntu").read_text()
    fedora = REPO_ROOT.joinpath("Dockerfile.fedora").read_text()

    assert ubuntu.count(marker) == fedora.count(marker) == 1
    assert ubuntu.split(marker)[1] == fedora.split(marker)[1]
    assert ubuntu.split("FROM ubuntu:")[0] == fedora.split("FROM fedora:")[0]


def test_manual_runs_force_reference_checks_and_reused_results_cannot_seed_receipts() -> None:
    workflow = REPO_ROOT.joinpath(".github/workflows/ci.yml").read_text()
    assert "github.event_name == 'workflow_dispatch' || vars.CI_FORCE_FULL == 'true'" in workflow
    assert workflow.count("Compare install evidence") == 3
    assert workflow.count("if: success() && steps.inputs.outputs.skip != 'true'") == 3
    assert workflow.count("uses: ./.github/actions/prepare-shadow") == 3
    # A historical checkout may remove local actions before GitHub runs their post hooks.
    assert workflow.count("uses: DeterminateSystems/nix-installer-action@") == 2
    for title in ("Run canonical syntax and quality checks", "Prove native bootstrap idempotency",
                  "Build and run canonical distro acceptance"):
        assert f"- name: {title}\n        if: steps.inputs.outputs.skip != 'true'" in workflow
