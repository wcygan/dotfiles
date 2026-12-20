"""Controller tests. The explicit Docker rehearsal also exercises real ARM64 programs."""

import io
import subprocess
import tarfile
from pathlib import Path

import pytest

from dotfiles_setup import embedded
from dotfiles_setup.cli import build_parser, main


def test_repeatable_bundle_and_integrity(tmp_path: Path) -> None:
    item = tmp_path / "fish"
    item.write_bytes(b"one")
    item.chmod(0o755)
    first = embedded.pack(tmp_path)
    item.touch()
    assert first == embedded.pack(tmp_path)
    with tarfile.open(fileobj=io.BytesIO(first.archive)) as archive:
        assert archive.getnames() == ["fish", "SHA256SUMS"]
        assert archive.getmember("fish").mode == 0o700
        manifest = archive.extractfile("SHA256SUMS").read()
        assert embedded.digest(manifest) == first.release
        assert manifest == f"{embedded.digest(b'one')}  fish\n".encode()
    item.write_bytes(b"two")
    assert first.release != embedded.pack(tmp_path).release


def test_payload_refuses_links(tmp_path: Path) -> None:
    (tmp_path / "foreign").symlink_to(tmp_path.parent)
    with pytest.raises(ValueError, match="Unexpected embedded"):
        embedded.pack(tmp_path)


@pytest.mark.parametrize("action", ["deploy", "rollback"])
def test_explicit_embedded_authority(action: str) -> None:
    args = ["embedded", action, "--host", "tv", "--expect", "none"]
    if action == "deploy":
        args.extend(["--release", "a" * 64])
    with pytest.raises(SystemExit):
        build_parser().parse_args(args)
    assert build_parser().parse_args([*args, "--apply"]).apply


def test_fail_before_contact_on_changed_bundle_or_invalid_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(embedded, "assemble", lambda _: embedded.Bundle("a" * 64, b""))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected SSH"))
    assert main(["embedded", "inspect", "--host=-option"]) == 1
    assert (
        main(
            [
                "embedded",
                "deploy",
                "--host",
                "tv",
                "--apply",
                "--release",
                "b" * 64,
                "--expect",
                "none",
            ]
        )
        == 1
    )
    assert main(["embedded", "rollback", "--host", "tv", "--apply", "--expect", "../"]) == 1


def test_inspect_uses_pinned_host_and_no_input(monkeypatch: pytest.MonkeyPatch) -> None:
    def capture(cmd, **kwargs):
        assert cmd[0] == "ssh"
        assert "-oStrictHostKeyChecking=yes" in cmd
        assert "-oBatchMode=yes" in cmd
        assert cmd[-2] == "appliance"
        assert cmd[-1].endswith("embedded inspect")
        assert kwargs["input"] is None
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", capture)
    assert main(["embedded", "inspect", "--host", "appliance"]) == 0


def test_repeated_deploy_verifies_without_resending_payload(monkeypatch):
    key = "c" * 64
    monkeypatch.setattr(embedded, "assemble", lambda _: embedded.Bundle(key, b"bundle"))

    def capture(cmd, **kwargs):
        assert kwargs["input"] == b""
        assert f"deploy {key} {key}" in cmd[-1]
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", capture)
    assert (
        main(["embedded", "deploy", "--host", "tv", "--release", key, "--expect", key, "--apply"])
        == 0
    )
