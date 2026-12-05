"""Path resolution for bundled read-only assets and persistent local user data."""

import os
import sys
from pathlib import Path


def bundle_root() -> Path:
    """Return the root folder containing bundled read-only assets."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[1]


def assets_dir() -> Path:
    return bundle_root() / "assets"


def quran_db_path() -> Path:
    return assets_dir() / "data" / "quran.db"


def quran_font_path() -> Path:
    return assets_dir() / "fonts" / "AmiriQuran-Regular.ttf"


def ui_icons_dir() -> Path:
    return assets_dir() / "icons"


def user_data_dir(override: Path | None = None) -> Path:
    """Return persistent per-user storage directory (%LOCALAPPDATA%\\Zakerni)."""
    if override is not None:
        p = Path(override)
    elif os.environ.get("ZAKERNI_DATA_DIR"):
        p = Path(os.environ["ZAKERNI_DATA_DIR"])
    else:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            p = Path(local_app_data) / "Zakerni"
        else:
            p = Path.home() / "AppData" / "Local" / "Zakerni"
    p.mkdir(parents=True, exist_ok=True)
    return p


def state_file_path(data_dir: Path | None = None) -> Path:
    return user_data_dir(data_dir) / "state.json"


def log_file_path(data_dir: Path | None = None) -> Path:
    return user_data_dir(data_dir) / "zakerni.log"
