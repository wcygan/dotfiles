"""Exercise the actual cold start wrapper without Nix, root, or resource exhaustion."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "src/dotfiles_setup/constrained-build.sh"


@pytest.fixture
def guard(tmp_path: Path):
    mem = tmp_path / "meminfo"
    mem.write_text("MemAvailable: 500000 kB\nSwapFree: 10000 kB\n")
    wrapper = tmp_path / "wrapper"
    wrapper.write_text(
        SCRIPT.read_text()
        .replace("/proc/meminfo", str(mem))
        .replace("/sys/fs/cgroup", str(tmp_path / "cgroup"))
    )
    for name, script in {
        "uname": "echo Linux",
        "nix": """
echo "build $*" >> log
if [[ "$*" == *--dry-run* ]]; then
  echo "  /nix/store/00000000000000000000000000000000-binary" >&2
  echo "  /nix/store/00000000000000000000000000000000-build.drv" >&2
  echo "  /nix/store/invalid/foo" >&2
  if [[ -e pressure ]]; then
    if [[ -e ignore-term ]]; then
      trap '' TERM
      echo "$$" > pid
    fi
    echo 'MemAvailable: 30000 kB' > meminfo
    exec sleep 20
  fi
fi
""",
        "nix-store": 'echo "fetch $*" >> log; test ! -e fail',
    }.items():
        tool = tmp_path / name
        tool.write_text("#!/bin/bash\n" + script)
        tool.chmod(0o755)

    def run(*args):
        return subprocess.run(
            ["bash", str(wrapper), *(args or ("nix", "build", ".#minimal"))],
            cwd=tmp_path,
            env=dict(os.environ, PATH=f"{tmp_path}:/bin:/usr/bin"),
            capture_output=True,
            text=True,
            timeout=8,
        )

    return run


def test_warm_only_cache_paths_before_locked_build(guard, tmp_path):
    assert guard().returncode == 0
    assert (tmp_path / "log").read_text().splitlines() == [
        "build build .#minimal --dry-run",
        "fetch --realise --max-jobs 0 /nix/store/00000000000000000000000000000000-binary",
        "build build .#minimal",
    ]


def test_pressure_stops_dry_run_without_activation(guard, tmp_path):
    (tmp_path / "pressure").touch()
    result = guard()
    assert result.returncode != 0 and "low memory" in result.stderr
    assert (tmp_path / "log").read_text().splitlines() == ["build build .#minimal --dry-run"]


def test_low_cgroup_headroom_blocks_even_with_free_host_memory(guard, tmp_path):
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    for name, value in [
        ("max", "500000000"),
        ("current", "460000000"),
        ("stat", "inactive_file 0"),
    ]:
        (cgroup / f"memory.{name}").write_text(value + "\n")
    assert guard().returncode == 75
    assert not (tmp_path / "log").exists()


def test_cache_failure_stops_before_final_build(guard, tmp_path):
    (tmp_path / "fail").touch()
    assert guard().returncode != 0
    assert len((tmp_path / "log").read_text().splitlines()) == 2


def test_pressure_kills_client_ignoring_term(guard, tmp_path):
    (tmp_path / "ignore-term").touch()
    (tmp_path / "pressure").touch()
    result = guard()
    assert result.returncode != 0 and "low memory" in result.stderr
    assert (tmp_path / "log").read_text().splitlines() == ["build build .#minimal --dry-run"]
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)


@pytest.mark.parametrize(
    ("limit", "usage", "stats", "allowed"),
    [
        (512, 480, "total_inactive_file 0", False),
        (512, 220, "inactive_file 0", False),  # Host swap cannot cover this deficit.
        (512, 220, "inactive_file 0\ntotal_inactive_file 134217728", True),
        (512, 220, "inactive_file 134217728", True),
        (512, 220, "inactive_file 134217728\ntotal_inactive_file 0", False),
        (512, 220, "total_inactive_file 999999999", False),
        (None, 480, "total_inactive_file 0", True),
    ],
)
def test_v1_headroom(guard, tmp_path, limit, usage, stats, allowed):
    (tmp_path / "meminfo").write_text("MemAvailable: 300000 kB\nSwapFree: 900000 kB\n")
    if limit is not None:
        (tmp_path / "meminfo").write_text("MemAvailable: 900000 kB\nSwapFree: 900000 kB\n")
    root = tmp_path / "cgroup" / "memory"
    root.mkdir(parents=True)
    capacity = 9223372036854771712 if limit is None else limit * 1024**2
    (root / "memory.limit_in_bytes").write_text(f"{capacity}\n")
    (root / "memory.usage_in_bytes").write_text(f"{usage * 1024**2}\n")
    (root / "memory.stat").write_text(stats + "\n")
    assert (guard("--check-start").returncode == 0) is allowed
