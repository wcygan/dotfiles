"""Make a disposable checkout without copying any ignored or machine-local files."""

from pathlib import Path

from dotfiles_setup.links import managed_links

REPO = Path(__file__).resolve().parents[1]


def copy_configuration(root: Path) -> Path:
    repo = root / "repo"
    home = root / "home"
    links = managed_links(
        REPO,
        home=home,
        config_home=home / ".config",
        codex_home=home / ".codex",
        system="Linux",
        agent_permissions=True,
    )
    sources = {link.source for link in links}
    sources.update(
        REPO / "config" / path
        for path in (
            "git/config",
            "zed/settings.json",
            "zed/keymap.json",
            "vscode/settings.json",
            "vscode/keybindings.json",
            "nvim/lazy-lock.json",
            "codex/config.toml",
            "codex/permissions.toml",
            "t3/settings.json",
            "t3/client-settings.json",
            "t3/permissions.json",
        )
    )
    for source in sources:
        target = repo / source.relative_to(REPO)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            target.mkdir(exist_ok=True)
        else:
            target.write_bytes(source.read_bytes())
    return repo
