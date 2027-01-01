from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FISH_ROOT = REPO_ROOT / "config" / "fish"


@pytest.mark.parametrize("shell", ["fish", "bash"])
@pytest.mark.parametrize("custom_ca", [False, True])
def test_shell_ca_defaults_preserve_explicit_overrides(
    tmp_path: Path, shell: str, custom_ca: bool
) -> None:
    certificates = tmp_path / ".nix-profile/etc/ssl/certs"
    certificates.mkdir(parents=True)
    bundle = certificates / "ca-bundle.crt"
    bundle.touch()
    environment = os.environ.copy()
    environment["HOME"] = str(tmp_path)
    for key in ("SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE"):
        environment.pop(key, None)
    expected = [str(bundle), str(certificates), str(bundle)]
    if custom_ca:
        expected = [
            str(tmp_path / "custom.pem"),
            str(tmp_path / "custom-certs"),
            str(tmp_path / "nix-custom.pem"),
        ]
        environment.update(
            zip(("SSL_CERT_FILE", "SSL_CERT_DIR", "NIX_SSL_CERT_FILE"), expected, strict=True)
        )
    if shell == "fish":
        command = [
            shell,
            "--no-config",
            "-c",
            'source $argv[1]; printf "%s\\n" "$SSL_CERT_FILE" "$SSL_CERT_DIR" "$NIX_SSL_CERT_FILE"',
            str(FISH_ROOT / "conf.d/10-nix.fish"),
        ]
    else:
        command = [
            shell,
            "--noprofile",
            "--norc",
            "-c",
            '. "$1"; printf "%s\\n" "$SSL_CERT_FILE" "$SSL_CERT_DIR" "$NIX_SSL_CERT_FILE"',
            "test",
            str(REPO_ROOT / "config/shell-nix.sh"),
        ]
    result = subprocess.run(command, env=environment, text=True, capture_output=True, check=True)
    assert result.stdout.splitlines()[-3:] == expected


def read_repo_file(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text()


def test_flake_declares_fish_node_and_default_package_shell() -> None:
    flake = read_repo_file("flake.nix")

    for package in ("fish", "nodejs"):
        assert re.search(rf"\b{package}\b", flake)

    assert "default = workstation;" in flake
    assert "default = self.devShells.${pkgs.stdenv.hostPlatform.system}.checks" in flake


def test_required_fish_config_files_exist() -> None:
    required_files = (
        "config.fish",
        "conf.d/10-nix.fish",
        "conf.d/20-direnv.fish",
        "conf.d/30-starship.fish",
        "functions/nix-try.fish",
        "functions/nix-install.fish",
        "functions/qmd.fish",
    )

    missing = [
        relative_path
        for relative_path in required_files
        if not (FISH_ROOT / relative_path).is_file()
    ]
    assert not missing, f"missing Fish configuration files: {', '.join(missing)}"


def test_all_tracked_fish_files_parse_when_fish_is_available() -> None:
    fish = shutil.which("fish")
    assert fish is not None, "fish is required by the canonical Nix test suite"

    fish_files = sorted(
        path for path in FISH_ROOT.rglob("*.fish") if not path.is_symlink() or path.exists()
    )
    assert fish_files

    for fish_file in fish_files:
        result = subprocess.run(
            [fish, "--no-execute", str(fish_file)],
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, f"{fish_file.relative_to(REPO_ROOT)}:\n{result.stderr}"


def test_linker_and_codex_templates_are_wired() -> None:
    from dotfiles_setup.links import managed_links

    qmd = read_repo_file("config/fish/functions/qmd.fish")
    home = Path("/example")
    links = {link.destination: link.source for link in managed_links(
        REPO_ROOT, home=home, config_home=home / ".config", codex_home=home / ".codex",
        system="Linux",
    )}
    assert links[home / ".config/fish/config.fish"] == FISH_ROOT / "config.fish"
    assert home / ".config/fish/fish_variables" not in links
    for path in (".agents/AGENTS.md", ".codex/AGENTS.md", ".claude/CLAUDE.md", ".gemini/AGENTS.md"):
        assert links[home / path] == REPO_ROOT / "config/agents/AGENTS.md"
    assert (REPO_ROOT / "config/codex/config.toml").is_file()
    assert (REPO_ROOT / "config/agents/AGENTS.md").is_file()
    compatibility_agents = REPO_ROOT / "config/codex/AGENTS.md"
    assert compatibility_agents.is_symlink()
    assert compatibility_agents.readlink() == Path("../agents/AGENTS.md")
    assert "GGML_METAL_NO_RESIDENCY=1" in qmd
    assert "GGML_METAL_TENSOR_DISABLE=1" in qmd
    assert "command qmd" in qmd


@pytest.mark.parametrize("active", [True, False])
def test_fish_path_priorities_and_nix_defaults_are_preserved(tmp_path: Path, active: bool) -> None:
    nix_config = read_repo_file("config/fish/conf.d/10-nix.fish")
    repair_function = read_repo_file("config/fish/functions/fix-paths.fish")

    home = tmp_path / "home with spaces"
    paths = [home / folder / "bin" for folder in (
        ".nix-profile", "go", ".cargo", ".blood", ".tiup", ".", ".local", ".bun",
    )]
    if active:
        paths.insert(0, home / "state/dotfiles/current/bin")
    for path in paths:
        path.mkdir(parents=True)
    result = subprocess.check_output(
        ["fish", "--no-config", "-c",
         r'source $argv[1]; source $argv[1]; string join \n $PATH',
         str(FISH_ROOT / "conf.d/10-nix.fish")],
        env=dict(os.environ, HOME=str(home), XDG_STATE_HOME=str(home / "state"),
                 __ETC_PROFILE_NIX_SOURCED="1", PATH=f"{paths[-1]}:{os.environ['PATH']}"),
        text=True,
    )
    assert [Path(line) for line in result.splitlines() if Path(line) in paths] == paths

    assert "test -d $HOME/.tiup/bin; and set new_path $HOME/.tiup/bin $new_path" in repair_function
    assert "experimental-features = nix-command flakes" in nix_config

    assert repair_function.index("$HOME/.bun/bin") < repair_function.index("$HOME/.local/bin")


@pytest.mark.parametrize("installed", [True, False])
def test_docker_desktop_helpers_are_optional_and_last(tmp_path: Path, installed: bool) -> None:
    home = tmp_path / "home with spaces"
    helpers = home / ".docker/bin"
    if installed:
        helpers.mkdir(parents=True)
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               __ETC_PROFILE_NIX_SOURCED="1")
    for script in ("conf.d/10-nix.fish", "functions/fix-paths.fish"):
        setup = "source $argv[1]; "
        if script.startswith("functions/"):
            setup += "fix-paths >/dev/null; "
        result = subprocess.check_output(
            ["fish", "--no-config", "-c", setup * 2 + r"string join \n $PATH",
             str(FISH_ROOT / script)],
            env=env, text=True,
        ).splitlines()
        assert result.count(str(helpers)) == int(installed)
        if installed:
            assert result[-1] == str(helpers)


def test_direnv_uses_the_repository_flake() -> None:
    envrc = read_repo_file(".envrc")
    assert "use flake" in envrc


def test_retired_deno_integration_is_absent() -> None:
    from dotfiles_setup.links import managed_links

    home = Path("/tmp/dotfiles-test-home")
    links = managed_links(
        REPO_ROOT,
        home=home,
        config_home=home / ".config",
        codex_home=home / ".codex",
        system="Darwin",
    )
    assert all(link.source != REPO_ROOT / "config/deno" for link in links)
    assert not (FISH_ROOT / "conf.d/15-deno.fish").exists()
    assert not (FISH_ROOT / "completions/deno.fish").exists()
    assert "deno" not in read_repo_file("config/shell-nix.sh").lower()


@pytest.mark.parametrize("custom_java", [False, True])
@pytest.mark.parametrize("installed", [False, True])
def test_java_home_uses_available_homebrew_jdk_without_overriding_user(
    tmp_path: Path, custom_java: bool, installed: bool
) -> None:
    bin_home = tmp_path / "bin"
    bin_home.mkdir()
    jdk = tmp_path / "homebrew" / "openjdk"
    if installed:
        (jdk / "bin").mkdir(parents=True)
    brew = bin_home / "brew"
    brew.write_text(f"#!/bin/sh\nprintf '%s\\n' '{jdk}'\n")
    brew.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = f"{bin_home}:{environment['PATH']}"
    environment.pop("JAVA_HOME", None)
    if custom_java:
        environment["JAVA_HOME"] = "/custom/jdk"
    result = subprocess.run(
        [
            "fish",
            "--no-config",
            "-c",
            'source $argv[1]; printf "%s" "$JAVA_HOME"',
            str(FISH_ROOT / "conf.d/java.fish"),
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    expected = "/custom/jdk" if custom_java else str(jdk) if installed else ""
    assert result.stdout == expected


def test_java_home_uses_known_homebrew_prefix_without_running_brew(tmp_path: Path) -> None:
    prefix = tmp_path / "homebrew"
    (prefix / "bin").mkdir(parents=True)
    (prefix / "opt/openjdk/bin").mkdir(parents=True)
    brew = prefix / "bin/brew"
    brew.write_text("#!/bin/sh\nexit 1\n")
    brew.chmod(0o755)
    environment = os.environ.copy()
    environment.update(PATH=f"{prefix / 'bin'}:{environment['PATH']}", HOMEBREW_PREFIX=str(prefix))
    environment.pop("JAVA_HOME", None)
    result = subprocess.run(
        [
            "fish",
            "--no-config",
            "-c",
            'source $argv[1]; printf "%s\\n" "$JAVA_HOME"; contains -- "$JAVA_HOME/bin" $PATH',
            str(FISH_ROOT / "conf.d/java.fish"),
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == str(prefix / "opt/openjdk")


def test_nix_daemon_import_handles_newlines_empty_values_and_shell_state(tmp_path: Path) -> None:
    daemon = tmp_path / "nix-daemon.sh"
    daemon.write_text(
        "export NIX_TEST_VALUE='a=b\nc'\n"
        "export NIX_TEST_EMPTY=''\n"
        "export NIX_PROFILES='system user'\n"
        'export PATH="/daemon/path:$PATH"\n'
    )
    config = tmp_path / "nix.fish"
    config.write_text(
        (FISH_ROOT / "conf.d/10-nix.fish")
        .read_text()
        .replace(
            "/nix/var/nix/profiles/default/etc/profile.d/nix-daemon.fish", str(tmp_path / "missing")
        )
        .replace("/nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh", str(daemon))
    )
    env = os.environ.copy()
    env["HOME"] = str(tmp_path)
    env.pop("__ETC_PROFILE_NIX_SOURCED", None)
    env.pop("NIX_TEST_EMPTY", None)
    env.pop("NIX_TEST_VALUE", None)
    result = subprocess.run(
        [
            "fish",
            "--no-config",
            "-c",
            'source $argv[1]; test "$NIX_TEST_VALUE" = "a=b\nc"; or exit 1; '
            'set -q NIX_TEST_EMPTY; or exit 2; test -z "$NIX_TEST_EMPTY"; or exit 3; '
            'test "$NIX_PROFILES" = "system user"; or exit 4; '
            "contains -- /daemon/path $PATH; and exit 5; "
            'printf "%s" "$NIX_TEST_VALUE"',
            str(config),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "a=b\nc"
    # A parent shell already initialized Nix. Do not source the daemon twice.
    env["__ETC_PROFILE_NIX_SOURCED"] = "1"
    subprocess.run(
        ["fish", "--no-config", "-c", "source $argv[1]; not set -q NIX_TEST_VALUE", str(config)],
        env=env, check=True,
    )


@pytest.mark.parametrize("standard_brew", [False, True])
def test_homebrew_initialization_preserves_standard_and_custom_installs(
    tmp_path: Path, standard_brew: bool
) -> None:
    prefix = tmp_path / "homebrew"
    (prefix / "bin").mkdir(parents=True)
    other_bin = tmp_path / "other-bin"
    other_bin.mkdir()
    log = tmp_path / "brew.log"
    brew = (prefix / "bin" if standard_brew else other_bin) / "brew"
    brew.write_text(f"#!/bin/sh\nprintf called > '{log}'\nprintf 'export BREW_EXTRA=custom\\n'\n")
    brew.chmod(0o755)
    config = tmp_path / "homebrew.fish"
    config.write_text(
        (FISH_ROOT / "conf.d/05-homebrew.fish").read_text()
        .replace("/opt/homebrew", str(prefix))
        .replace("/System/Library/CoreServices", str(tmp_path))
    )
    env = os.environ.copy()
    env["PATH"] = f"{other_bin}:{env['PATH']}"
    env.pop("HOMEBREW_PREFIX", None)
    env.pop("BREW_EXTRA", None)
    result = subprocess.run(
        [
            "fish",
            "--no-config",
            "-c",
            'source $argv[1]; printf "%s\\n" "$HOMEBREW_PREFIX" "$BREW_EXTRA"',
            str(config),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.splitlines() == [str(prefix), "" if standard_brew else "custom"]
    assert log.exists() is not standard_brew


@pytest.mark.parametrize("installed", [False, True])
def test_project_envrc_uses_cache_when_available_and_falls_back(
    tmp_path: Path, installed: bool
) -> None:
    if installed:
        script = tmp_path / ".nix-profile/share/nix-direnv/direnvrc"
        script.parent.mkdir(parents=True)
        script.write_text(
            "use_flake() { printf 'cached\\n'; }\n"
            "nix_direnv_disallow_fallback() { printf 'no stale fallback\\n'; }\n"
        )
    env = os.environ.copy()
    env.update(HOME=str(tmp_path), XDG_STATE_HOME=str(tmp_path / "state"))
    command = (
        "use() { if declare -F use_flake >/dev/null; then use_flake; "
        "else printf 'builtin\\n'; fi; }; source \"$1\""
    )
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c", command, "test", str(REPO_ROOT / ".envrc")],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.splitlines() == (
        ["no stale fallback", "cached"] if installed else ["builtin"]
    )


@pytest.mark.parametrize(
    ("stale", "expected"),
    [
        (None, ["watch flake.nix flake.lock", "import cache"]),
        ("flake.nix", ["use flake"]),
        ("flake.lock", ["use flake"]),
        (".envrc", ["use flake"]),
        ("profile", ["use flake"]),
    ],
)
def test_project_envrc_imports_fresh_cache_without_nix_direnv_checks(
    tmp_path: Path, stale: str | None, expected: list[str]
) -> None:
    project = tmp_path / "project"
    cache = project / ".direnv/flake-profile-test.rc"
    cache.parent.mkdir(parents=True)
    (project / ".envrc").write_text(read_repo_file(".envrc"))
    for name in ("flake.nix", "flake.lock"):
        (project / name).write_text("")
    cache.write_text("")
    if stale != "profile":
        cache.with_suffix("").write_text("")
    for path in project.iterdir():
        os.utime(path, (1_000, 1_000))
    os.utime(cache, (2_000, 2_000))
    if stale not in (None, "profile"):
        os.utime(project / stale, (3_000, 3_000))
    env = os.environ.copy()
    env.update(HOME=str(tmp_path), XDG_STATE_HOME=str(tmp_path / "state"))
    env.pop("DIRENV_CONFIG", None)
    env.pop("XDG_CONFIG_HOME", None)
    command = (
        "nix_direnv_version() { :; }; "
        "_nix_import_env() { printf 'import cache\\n'; }; "
        "watch_file() { printf 'watch %s %s\\n' \"$1\" \"$2\"; }; "
        "use() { printf 'use %s\\n' \"$1\"; }; source ./.envrc"
    )
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c", command],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.splitlines() == expected


def test_project_envrc_keeps_existing_nix_direnv_configuration(tmp_path: Path) -> None:
    script = tmp_path / ".nix-profile/share/nix-direnv/direnvrc"
    script.parent.mkdir(parents=True)
    script.write_text("printf 'unexpected override\\n'\n")
    env = os.environ.copy()
    env.update(HOME=str(tmp_path), XDG_STATE_HOME=str(tmp_path / "state"))
    command = (
        "nix_direnv_version() { :; }; "
        "nix_direnv_disallow_fallback() { printf 'unexpected override\\n'; }; "
        "use() { printf 'existing cache\\n'; }; source \"$1\""
    )
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c", command, "test", str(REPO_ROOT / ".envrc")],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "existing cache\n"


def test_project_envrc_keeps_custom_direnvrc(tmp_path: Path) -> None:
    script = tmp_path / ".nix-profile/share/nix-direnv/direnvrc"
    script.parent.mkdir(parents=True)
    script.write_text("printf 'unexpected override\\n'\n")
    config = tmp_path / "custom-direnv"
    config.mkdir()
    (config / "direnvrc").write_text("# Existing configuration\n")
    env = os.environ.copy()
    env.update(HOME=str(tmp_path), DIRENV_CONFIG=str(config))
    command = "use() { printf 'existing implementation\\n'; }; source \"$1\""
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c", command, "test", str(REPO_ROOT / ".envrc")],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "existing implementation\n"


def test_native_nix_import_keeps_session_paths(tmp_path: Path) -> None:
    daemon = tmp_path / "nix-daemon.fish"
    daemon.write_text(
        "set -gx NIX_PROFILES native\n"
        "set -g fish_user_paths /daemon\n"
        "set -gx PATH /daemon $PATH\n"
    )
    config = tmp_path / "nix.fish"
    config.write_text(
        (FISH_ROOT / "conf.d/10-nix.fish").read_text().replace(
            "/nix/var/nix/profiles/default/etc/profile.d/nix-daemon.fish", str(daemon)
        )
    )
    subprocess.run(
        ["fish", "--no-config", "-c",
         "set -e __ETC_PROFILE_NIX_SOURCED; set -g fish_user_paths /original; "
         "source $argv[1]; test \"$NIX_PROFILES\" = native; and "
         "test \"$fish_user_paths\" = /original; and not contains /daemon $PATH", str(config)],
        env=dict(os.environ, HOME=str(tmp_path)), check=True,
    )


def test_right_prompt_tracks_config_and_overrides(tmp_path: Path) -> None:
    (tmp_path / "starship.fish").write_text("function fish_right_prompt; echo rendered; end\n")
    config = tmp_path / "starship.toml"
    config.write_text('format = "left"\n')
    result = subprocess.check_output(
        ["fish", "--no-config", "-i", "-c",
         'set -e STARSHIP_CONFIG; set -e RIGHT_TRANSIENT; set -g __dotfiles_hooks $argv[1]; '
         'source $argv[2]; echo first; fish_right_prompt; echo second; '
         'echo right_format >> $argv[1]/starship.toml; fish_right_prompt; '
         'echo third; echo left > $argv[1]/starship.toml; '
         'set -gx STARSHIP_CONFIG custom; fish_right_prompt',
         str(tmp_path), str(FISH_ROOT / "conf.d/30-starship.fish")],
        env=dict(os.environ, HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path),
                 TERM="xterm-256color"), text=True,
    )
    assert result.splitlines() == ["first", "second", "rendered", "third", "rendered"]


def test_command_prefix_preserves_arguments(tmp_path: Path) -> None:
    result = subprocess.check_output(
        ["fish", "--no-config", "-c",
         'source $argv[1]; function git; string join "|" -- $argv; end; '
         'gsw "a b" "" "*"; abbr -q gco',
         str(FISH_ROOT / "conf.d/40-aliases.fish")],
        env=dict(os.environ, HOME=str(tmp_path)), text=True,
    )
    assert result.strip() == "switch|-c|a b||*"


def test_vendor_completions_follow_the_active_generation_once(tmp_path: Path) -> None:
    state = tmp_path / "state"
    profile = state / "dotfiles/current"
    (profile / "bin").mkdir(parents=True)
    tool = profile / "bin/dotfiles-example"
    tool.write_text("#!/bin/sh\nexit 0\n")
    tool.chmod(0o755)
    completions = profile / "share/fish/vendor_completions.d"
    completions.mkdir(parents=True)
    (completions / "dotfiles-example.fish").write_text(
        "complete -c dotfiles-example -l from-generation\n"
    )
    result = subprocess.check_output(
        [
            "fish", "--no-config", "-c",
            "set -g fish_complete_path /local /fallback; source $argv[1]; source $argv[1]; "
            "printf '%s\\n' $fish_complete_path; complete -C 'dotfiles-example --from-'",
            str(FISH_ROOT / "conf.d/10-nix.fish"),
        ],
        env=dict(os.environ, HOME=str(tmp_path), XDG_STATE_HOME=str(state),
                 __ETC_PROFILE_NIX_SOURCED="1"),
        text=True,
    )
    assert result.splitlines() == ["/local", str(completions), "/fallback", "--from-generation"]


def test_missing_optional_tools_do_not_offer_shortcuts(tmp_path: Path) -> None:
    fish = shutil.which("fish")
    assert fish is not None
    script = """
        source $argv[1]/conf.d/40-aliases.fish
        source $argv[1]/conf.d/60-infrastructure.fish
        source $argv[1]/agent-permissions.fish
        for name in p lg ldc dotfiles n ts td lfgc lfg lfgt lfga
            functions -q $name; and echo $name
        end
        for name in br l kctx
            abbr -q $name; and echo $name
        end
        true
    """
    result = subprocess.run(
        [fish, "--no-config", "-c", script, str(FISH_ROOT)],
        env={"HOME": str(tmp_path), "PATH": str(tmp_path)},
        check=True, text=True, capture_output=True,
    )
    assert not result.stdout and not result.stderr
