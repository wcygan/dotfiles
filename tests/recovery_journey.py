"""Run the same isolated failure and recovery scenarios as the regression suite."""

import argparse
import shutil
import tempfile
from pathlib import Path

import pytest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="retain the temp tree")
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(prefix="dotfiles-recovery-journey-"))
    try:
        tests = Path(__file__).parent
        code = pytest.main(
            [
                "-q",
                "--basetemp",
                str(root / "homes"),
                str(tests / "test_generations.py"),
                str(tests / "test_crash_sweep.py"),
                str(tests / "test_local_state.py"),
                str(tests / "test_transaction_recovery.py"),
            ]
        )
        if not code:
            print("recovery journey passed")
        return int(code)
    finally:
        if args.keep:
            print(f"kept isolated tree: {root}")
        else:
            shutil.rmtree(root)


if __name__ == "__main__":
    raise SystemExit(main())
