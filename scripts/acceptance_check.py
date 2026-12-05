"""Automated acceptance self-check covering dataset, typography, scaling, UI, and packaged exe.

Safely backs up and restores any existing %LOCALAPPDATA%\\Zakerni user data when finished.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def real_user_data_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "Zakerni"
    return Path.home() / "AppData" / "Local" / "Zakerni"


def smoke_test_packaged_exe(exe_path: Path) -> None:
    if not exe_path.exists():
        raise FileNotFoundError(f"Packaged executable not found at {exe_path}")

    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env["ZAKERNI_DATA_DIR"] = tmp

        p1 = subprocess.Popen([str(exe_path)], env=env)
        try:
            state_file = Path(tmp) / "state.json"
            log_file = Path(tmp) / "zakerni.log"
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                if state_file.exists() and log_file.exists():
                    break
                if p1.poll() is not None:
                    raise RuntimeError(f"Packaged exe exited unexpectedly with code {p1.returncode}")
                time.sleep(0.25)

            if not state_file.exists():
                raise AssertionError("Packaged exe did not initialize state.json within 15s")
            if not log_file.exists():
                raise AssertionError("Packaged exe did not initialize zakerni.log within 15s")

            # Verify single-instance guard: second launch must exit cleanly with code 0
            p2 = subprocess.run([str(exe_path)], env=env, timeout=10)
            assert p2.returncode == 0, f"Second instance exited with {p2.returncode}"
            assert p1.poll() is None, "Primary packaged instance exited unexpectedly"
            print("Packaged exe smoke test + single-instance check: OK")
        finally:
            if p1.poll() is None:
                p1.terminate()
                try:
                    p1.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p1.kill()


def main() -> int:
    user_dir = real_user_data_dir()
    backup_dir: Path | None = None
    had_user_dir = user_dir.exists()

    if had_user_dir:
        backup_dir = Path(tempfile.mkdtemp(prefix="zakerni_user_backup_"))
        shutil.copytree(user_dir, backup_dir / "Zakerni", dirs_exist_ok=True)
        print(f"Backed up existing user data from {user_dir}")

    try:
        print("=== Running full automated unittest suite ===")
        res = subprocess.run(
            [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                str(ROOT / "tests"),
                "-t",
                str(ROOT),
                "-v",
            ],
            cwd=str(ROOT),
        )
        if res.returncode != 0:
            return res.returncode

        exe_path = ROOT / "dist" / "Zakerni" / "Zakerni.exe"
        print("=== Running packaged executable offline smoke test ===")
        smoke_test_packaged_exe(exe_path)
        print("=== ALL ACCEPTANCE CHECKS PASSED ===")
        return 0
    finally:
        if had_user_dir and backup_dir is not None:
            if user_dir.exists():
                shutil.rmtree(user_dir, ignore_errors=True)
            shutil.copytree(backup_dir / "Zakerni", user_dir, dirs_exist_ok=True)
            shutil.rmtree(backup_dir, ignore_errors=True)
            print(f"Restored original user data at {user_dir}")


if __name__ == "__main__":
    raise SystemExit(main())
