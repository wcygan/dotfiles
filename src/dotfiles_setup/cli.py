from __future__ import annotations

import argparse
import os
import platform
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from dotfiles_setup import embedded
from dotfiles_setup.agent_skills import (
    cleanup_legacy_agent_skills,
    install_agent_skills,
    verify_agent_skills,
)
from dotfiles_setup.cleanup import cleanup_links
from dotfiles_setup.doctor import run_doctor
from dotfiles_setup.errors import SetupError
from dotfiles_setup.generations import ROLES, Generations, detect
from dotfiles_setup.git_user import configure_git_user
from dotfiles_setup.installer import run_install, run_mutation, run_recovery_workflow
from dotfiles_setup.links import link_config
from dotfiles_setup.manifest import ManifestRepository
from dotfiles_setup.mutations import MutationExecutionError, preview_mutations
from dotfiles_setup.nix_profile import NixProfileError, ensure_profile
from dotfiles_setup.paths import UserPathContext
from dotfiles_setup.rustup import setup_rustup
from dotfiles_setup.shell_handoff import configure_shell_handoff, plan_shell_handoff
from dotfiles_setup.verify import run_verify

REPO_ROOT = Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dotfiles-setup",
        description="Install and verify the dotfiles repository.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    embedded.configure(subcommands.add_parser("embedded", help="Isolated webOS shell"))
    subcommands.add_parser("doctor", help="Run read-only environment diagnostics")
    verify = subcommands.add_parser("verify", help="Verify the configured environment")
    verify.add_argument("--candidate", help=argparse.SUPPRESS)
    probe = subcommands.add_parser("nightly-probe", help=argparse.SUPPRESS)
    probe.add_argument("token")
    nightly = subcommands.add_parser("nightly-schedule", help="Manage nightly local Nix updates")
    nightly.add_argument("action", choices=("enable", "disable", "status"))
    subcommands.add_parser("nightly-run", help="Run only inside the nightly update window")
    subcommands.add_parser("profile", help="Install or upgrade the Nix package profile")
    subcommands.add_parser(
        "rustup", help="Install rust-analyzer for the repository-pinned toolchain"
    )

    agent_skills_parser = subcommands.add_parser(
        "agent-skills",
        help="Install the repository-pinned shared Codex user skill catalog",
    )
    agent_skills_parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the pinned shared user skill catalog without changing it",
    )
    agent_skills_parser.add_argument(
        "--prune",
        action="store_true",
        help="Archive retired provider skills and skill trees containing obsolete files",
    )
    agent_skills_parser.add_argument(
        "--reset",
        action="store_true",
        help="Archive every shared user skill outside the pinned catalog; requires --yes",
    )
    agent_skills_parser.add_argument(
        "--cleanup-legacy",
        action="store_true",
        help="Remove the verified legacy Codex user-scope catalog after migration",
    )
    agent_skills_parser.add_argument(
        "--yes",
        action="store_true",
        help="Authorize legacy cleanup or a full shared-user reset",
    )

    link_parser = subcommands.add_parser("link", help="Link repository configuration")
    link_parser.add_argument("--dry-run", action="store_true", help="Preview filesystem changes")

    uninstall_parser = subcommands.add_parser("uninstall", help="Remove managed symlinks")
    uninstall_parser.add_argument("--dry-run", action="store_true", help="Preview removals")
    uninstall_parser.add_argument("--yes", action="store_true", help="Skip confirmation")

    recover_parser = subcommands.add_parser("recover", help="Inspect interrupted setup recovery")
    recover_parser.add_argument("--apply", action="store_true", help="Apply the recovery plan")
    recover_parser.add_argument("--yes", action="store_true", help="Authorize recovery mutation")

    handoff = subcommands.add_parser(
        "shell-handoff",
        help="Configure interactive Bash and zsh sessions to launch Fish",
    )

    handoff.add_argument(
        "--ssh-path-only", action="store_true",
        help="Only configure the active generation PATH for noninteractive Bash over SSH",
    )

    git_user_parser = subcommands.add_parser("git-user", help="Configure local Git identity")
    git_user_parser.add_argument("--name", help="Git user name for non-interactive setup")
    git_user_parser.add_argument("--email", help="Git email for non-interactive setup")
    git_user_parser.add_argument(
        "--remove-global",
        action="store_const",
        const=True,
        default=None,
        help="Remove redundant global Git identity after writing the local file",
    )

    install_parser = subcommands.add_parser("install", help="Run the complete setup workflow")

    preview = subcommands.add_parser("plan", help="Preview role and link changes")
    for command in (preview, install_parser, link_parser, verify):
        command.add_argument(
            "--agent-permissions", action="store_true",
            help="Include persistent elevated agent permissions and Fish bypass shortcuts",
        )
    for command in (preview, install_parser):
        command.add_argument("--role", choices=ROLES, help="Override automatic role detection")
    for name in ("history", "status", "rollback"):
        subcommands.add_parser(name)
    for command in (preview, install_parser, verify):
        command.add_argument(
            "--shell-handoff", action="store_true",
            help="Include the Fish handoff in Bash and zsh startup files",
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handlers: dict[str, Callable[[argparse.Namespace], int]] = {
        "embedded": lambda args: embedded.run(REPO_ROOT, args),
        "nightly-schedule": _handle_nightly_schedule,
        "nightly-run": _handle_nightly_run,
        "nightly-probe": _handle_nightly_probe,
        "doctor": lambda _args: run_doctor(),
        "verify": _handle_verify,
        "profile": lambda _args: _profile(),
        "rustup": lambda _args: run_mutation(
            "rustup", REPO_ROOT, lambda _journal: print(setup_rustup(REPO_ROOT))
        ),
        "agent-skills": _handle_agent_skills,
        "link": _handle_link,
        "recover": _handle_recover,
        "uninstall": _handle_uninstall,
        "shell-handoff": _handle_shell_handoff,
        "git-user": _handle_git_user,
        "install": _handle_install,
        **dict.fromkeys(("plan", "status", "history", "rollback"), _generation_command),
    }

    try:
        return handlers[args.command](args)
    except (
        NixProfileError,
        OSError,
        ValueError,
        SetupError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        print(f"{args.command} failed: {error}")
        return 1


def _handle_agent_skills(args: argparse.Namespace) -> int:
    if args.reset and (args.check or args.cleanup_legacy or args.prune):
        print("agent-skills --reset cannot be combined with --check, --cleanup-legacy or --prune.")
        return 2
    if args.reset and not args.yes:
        print("Shared catalog reset requires --yes.")
        return 2
    if args.prune and (args.check or args.cleanup_legacy):
        print("agent-skills --prune cannot be combined with --check or --cleanup-legacy.")
        return 2
    if args.check and args.cleanup_legacy:
        print("agent-skills --check cannot be combined with --cleanup-legacy.")
        return 2
    if args.yes and not (args.cleanup_legacy or args.reset):
        print("agent-skills --yes is only valid with --cleanup-legacy or --reset.")
        return 2
    if args.check:
        try:
            print(verify_agent_skills(REPO_ROOT))
            return 0
        except SetupError as error:
            print(f"agent-skills check failed: {error}")
            return 1
    if args.cleanup_legacy:
        if not args.yes:
            print("Legacy cleanup requires --yes.")
            return 2
        return run_mutation(
            "agent-skills",
            REPO_ROOT,
            lambda _journal: print(cleanup_legacy_agent_skills(REPO_ROOT)),
        )

    def install(_journal: object) -> None:
        if args.reset:
            result = install_agent_skills(REPO_ROOT, reset=True)
        elif args.prune:
            result = install_agent_skills(REPO_ROOT, prune=True)
        else:
            result = install_agent_skills(REPO_ROOT)
        print(result)

    return run_mutation("agent-skills", REPO_ROOT, install)


def _configuration_ready(profiles: Generations) -> bool:
    pending = ManifestRepository.from_environment(os.environ).pending()
    if pending is not None:
        print(f"Recovery needed for {pending.data['command']}. Inspect ./bootstrap.sh recover.")
        return False
    if profiles.pending.exists():
        print("Interrupted profile switch. Rerun install to reconcile.")
        return False
    return True


def _handle_link(args: argparse.Namespace) -> int:
    profiles = Generations(REPO_ROOT, os.environ)

    def apply(journal) -> None:
        if profiles.pending.exists():
            raise SetupError("Interrupted profile switch. Rerun install to reconcile.")
        role, _ = profiles.select()
        link_config(REPO_ROOT, role=role, agent_permissions=args.agent_permissions, journal=journal)

    if args.dry_run:
        if not _configuration_ready(profiles):
            return 1
        role, _ = profiles.select()
        link_config(REPO_ROOT, dry_run=True, role=role, agent_permissions=args.agent_permissions)
        return 0
    return run_mutation("link", REPO_ROOT, apply)


def _handle_recover(args: argparse.Namespace) -> int:
    if args.yes and not args.apply:
        print("Recovery --yes is only valid with --apply.")
        return 2

    profiles = Generations(REPO_ROOT, os.environ)
    if profiles.pending.exists():
        print("Interrupted profile switch. Retry install to reconcile the generation.")
    return run_recovery_workflow(apply=args.apply, yes=args.yes)


def _handle_uninstall(args: argparse.Namespace) -> int:
    if not args.dry_run and not args.yes:
        try:
            confirmed = input("Remove symlinks managed by this repository? [y/N] ")
        except EOFError:
            print("Confirmation required; rerun with --yes for non-interactive use.")
            return 2
        if confirmed.lower() != "y":
            print("No changes made.")
            return 0
    if args.dry_run:
        try:
            cleanup_links(REPO_ROOT, dry_run=True)
            return 0
        except SetupError as error:
            print(f"Uninstall preview failed: {error}")
            return 1
    return run_mutation(
        "uninstall",
        REPO_ROOT,
        lambda journal: cleanup_links(REPO_ROOT, dry_run=False, journal=journal),
    )


def _handle_shell_handoff(args: argparse.Namespace) -> int:
    def shell_handoff(journal: object) -> None:
        result = configure_shell_handoff(journal=journal, ssh_path_only=args.ssh_path_only)
        print(f"Updated {len(result.updated_files)} shell configuration file(s).")

    return run_mutation("shell-handoff", REPO_ROOT, shell_handoff)


def _handle_git_user(args: argparse.Namespace) -> int:
    def git_user(_journal: object) -> None:
        result = configure_git_user(
            name=args.name,
            email=args.email,
            remove_global=args.remove_global,
        )
        action = "Updated" if result.updated else "Preserved"
        print(f"{action} Git identity at {result.path}")

    return run_mutation("git-user", REPO_ROOT, git_user)


def _handle_verify(args: argparse.Namespace) -> int:
    profiles = Generations(REPO_ROOT, os.environ)
    if args.candidate:
        if not profiles.pending.exists() or profiles.active() != args.candidate:
            raise ValueError("Candidate changed during verification")
    elif profiles.pending.exists():
        print("[FAIL] Interrupted profile switch. Rerun install to reconcile.")
        return 1
    elif profiles.active() and not profiles.record(profiles.active())["verified"]:
        print("[FAIL] Incomplete generation. Rerun install.")
        return 1
    return run_verify(
        REPO_ROOT, agent_permissions=args.agent_permissions, shell_handoff=args.shell_handoff,
    )


def _profile() -> int:

    def update(_journal):
        profiles = Generations(REPO_ROOT, os.environ)
        if profiles.pending.exists():
            raise ValueError("Interrupted profile switch. Retry install first.")
        if not profiles.active():
            print(ensure_profile(REPO_ROOT))
            return
        role, reason, build = profiles.plan()
        if build:
            _switch_verified(profiles, profiles.build(role, reason))
        elif run_verify(REPO_ROOT):
            raise ValueError("Current profile failed verification")

    return run_mutation("profile", REPO_ROOT, update)


def _switch_verified(profiles: Generations, key: str, *, rollback: bool = False) -> None:
    profiles.activate(key, rollback=rollback)
    try:
        if run_verify(REPO_ROOT):
            raise ValueError("Profile switch failed verification")
        profiles.finish(key)
    except BaseException:
        profiles.restore()
        raise


def _handle_install(args: argparse.Namespace) -> int:
    return run_install(
        REPO_ROOT, role=args.role or "auto", shell_handoff=args.shell_handoff,
        agent_permissions=args.agent_permissions,
    )


def _preview_install_options(args: argparse.Namespace) -> None:
    """Show writes outside the link step without editing startup files or registering jobs."""

    from dotfiles_setup.nightly_schedule import (
        schedule_mutations,
        schedule_requested,
        schedule_state,
    )

    context = UserPathContext.from_environment()
    writes = []
    if args.shell_handoff:
        writes.extend(plan_shell_handoff(context.home, os.environ.get("SHELL", "")))
    if schedule_requested(os.environ):
        schedule_state(REPO_ROOT, context)
        writes.extend(schedule_mutations(REPO_ROOT, context, enabled=True))
        print("  Refresh the enabled nightly scheduler and run its installation probe")
    if not writes:
        return
    try:
        actions = preview_mutations(tuple(writes), authority_roots=(context.home,))
    except MutationExecutionError as error:
        raise SetupError(f"Cannot prepare optional install steps: {error}") from error
    for action in actions:
        name = "Back up and update" if action.backup is not None else "Create"
        print(f"  {name} {action.mutation.destination}")


def _generation_command(args: argparse.Namespace) -> int:

    profiles = Generations(REPO_ROOT, os.environ)
    active = profiles.active()
    if args.command == "history":
        for path in sorted(
            profiles.history.glob("*/receipt.json"), key=lambda p: p.stat().st_mtime
        ):
            key = path.parent.name
            record = profiles.record(key)
            print(
                key,
                record["role"],
                record["store"],
                "verified" if record["verified"] else "unverified",
                "active" if active == key else "",
            )
    elif args.command == "rollback":

        def rollback(_journal):
            if not active or profiles.active() != active:
                raise ValueError("Missing or changed active generation")
            previous = profiles.record(active)["previous"]
            if not previous:
                raise ValueError("No previous verified generation")
            _switch_verified(profiles, previous, rollback=True)

        return run_mutation("rollback", REPO_ROOT, rollback)
    else:
        role, reason, build = profiles.plan(getattr(args, "role", None))
        if args.command == "plan":
            packages = "build required" if build else "current"
            print(f"{role.capitalize()} ({reason}) · packages {packages}")
            if not _configuration_ready(profiles):
                return 1
            link_config(
                REPO_ROOT, dry_run=True, compact=True, role=role,
                agent_permissions=args.agent_permissions,
            )
            _preview_install_options(args)
            print("No conflicts. No recovery needed.")
            return 0
        print(f"{role} ({reason})")
        print("Active generation:", active or "none")
        if active:
            try:
                detected, evidence = detect(platform.system(), platform.release())
            except NixProfileError as error:
                print(f"Detection warning: {error}")
                detected = role
            if detected != role:
                print(f"Detected {detected} ({evidence}). Keeping {role} until overridden.")
        print("Packages:", "build required" if build else "current")
        if profiles.pending.exists():
            print("Interrupted switch. Rerun install to reconcile.")
    return 0


def _handle_nightly_schedule(args: argparse.Namespace) -> int:
    from dotfiles_setup.nightly_schedule import configure, status

    if args.action == "status":
        print(status())
        return 0
    return run_mutation(
        "nightly-schedule",
        REPO_ROOT,
        lambda journal: configure(REPO_ROOT, journal, enabled=args.action == "enable"),
    )


def _handle_nightly_run(_args: argparse.Namespace) -> int:
    from dotfiles_setup.nightly import run_nightly

    return run_nightly(REPO_ROOT)


def _handle_nightly_probe(args: argparse.Namespace) -> int:
    from dotfiles_setup.nightly_health import acknowledge

    acknowledge(REPO_ROOT, args.token)
    return 0
