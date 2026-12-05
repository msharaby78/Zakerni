"""Windows HKCU Run registry integration for optional start-with-Windows."""

import logging
import sys

try:
    import winreg
except ImportError:  # Keep the core app/test suite importable off Windows.
    class _UnavailableWinReg:
        HKEY_CURRENT_USER = object()
        KEY_READ = 0x20019
        KEY_SET_VALUE = 0x0002
        REG_SZ = 1

        @staticmethod
        def _unavailable(*_args, **_kwargs):
            raise OSError("Windows registry is only available on Windows")

        CreateKey = OpenKey = SetValueEx = QueryValueEx = DeleteValue = _unavailable

    winreg = _UnavailableWinReg()  # type: ignore[assignment]

logger = logging.getLogger("zakerni.autostart")

RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "Zakerni"


def build_startup_command(executable: str | None = None, script_path: str | None = None) -> str:
    """Return the exact quoted command registered under HKCU Run."""
    if getattr(sys, "frozen", False):
        exe = executable or sys.executable
        return f'"{exe}"'
    py_exe = executable or sys.executable
    target = script_path or sys.argv[0]
    return f'"{py_exe}" "{target}"'


def is_autostart_enabled(subkey: str = RUN_SUBKEY, value_name: str = APP_VALUE_NAME) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.warning("Could not query autostart registry key: %s", exc)
        return False


def set_autostart_enabled(
    enabled: bool,
    command: str | None = None,
    subkey: str = RUN_SUBKEY,
    value_name: str = APP_VALUE_NAME,
) -> bool:
    """Enable or disable HKCU startup entry. Returns True on success."""
    try:
        if enabled:
            cmd = command or build_startup_command()
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, subkey) as key:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
        else:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, value_name)
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        logger.error("Failed to update autostart (%s): %s", enabled, exc)
        return False
