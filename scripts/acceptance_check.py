"""Automated acceptance self-check for dataset, typography, scaling, UI, and packaged app.

Safely backs up and restores any existing %LOCALAPPDATA%\\Zakerni user data when finished.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def real_user_data_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "Zakerni"
    return Path.home() / "AppData" / "Local" / "Zakerni"


def verify_verse_tests_are_discovered() -> int:
    """Fail fast if an older passage-based test suite is being run accidentally."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "tests"),
        pattern="test*.py",
        top_level_dir=str(ROOT),
    )

    def _flatten(current):
        for item in current:
            if isinstance(item, unittest.TestSuite):
                yield from _flatten(item)
            else:
                yield item

    test_ids = {test.id() for test in _flatten(suite)}
    required = {
        "tests.test_core_engine.CoreEngineTests.test_position_safety_and_verse_wrap",
        "tests.test_ui_integration.UIIntegrationTests.test_surah_and_verse_dropdowns_are_modern_and_keep_individual_verse",
        "tests.test_ui_typography_and_scaling.TypographyAndScalingTests.test_line_break_mark_attachment_all_6236_verses_at_16_22_34pt",
        "tests.test_ui_typography_and_scaling.TypographyAndScalingTests.test_scaling_100_150_200_light_and_dark",
    }
    missing = sorted(required - test_ids)
    if missing:
        raise RuntimeError(
            "The acceptance suite is missing required verse-based tests: " + ", ".join(missing)
        )
    print(f"Verified verse-based acceptance suite: {len(test_ids)} tests discovered")
    return len(test_ids)


def smoke_test_packaged_app(exe_path: Path) -> None:
    if not exe_path.exists():
        raise FileNotFoundError(f"Packaged application not found at {exe_path}")

    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env["ZAKERNI_DATA_DIR"] = tmp
        if sys.platform != "win32":
            env.setdefault("QT_QPA_PLATFORM", "offscreen")

        p1 = subprocess.Popen([str(exe_path)], env=env)
        try:
            state_file = Path(tmp) / "state.json"
            log_file = Path(tmp) / "zakerni.log"
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                if state_file.exists() and log_file.exists():
                    break
                if p1.poll() is not None:
                    raise RuntimeError(f"Packaged app exited unexpectedly with code {p1.returncode}")
                time.sleep(0.25)

            if not state_file.exists():
                raise AssertionError("Packaged app did not initialize state.json within 15s")
            if not log_file.exists():
                raise AssertionError("Packaged app did not initialize zakerni.log within 15s")

            # Verify single-instance guard: second launch must exit cleanly with code 0
            p2 = subprocess.run([str(exe_path)], env=env, timeout=10)
            assert p2.returncode == 0, f"Second instance exited with {p2.returncode}"
            assert p1.poll() is None, "Primary packaged instance exited unexpectedly"
            print("Packaged app smoke test + single-instance check: OK")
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
        print("=== Verifying verse-based test discovery ===")
        verify_verse_tests_are_discovered()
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

        executable_name = "Zakerni.exe" if sys.platform == "win32" else "Zakerni"
        exe_path = ROOT / "dist" / "Zakerni" / executable_name
        print("=== Running packaged executable offline smoke test ===")
        smoke_test_packaged_app(exe_path)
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
