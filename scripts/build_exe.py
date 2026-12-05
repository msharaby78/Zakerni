"""Package Zakerni with PyInstaller (Windows .exe on Windows; native smoke build elsewhere)."""

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
IS_WINDOWS = sys.platform == "win32"


def build_exe() -> Path:
    ico = ROOT / "assets" / "zakerni.ico"
    if not ico.exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_icon.py")], check=True)

    excludes = [
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.QtQml",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtMultimedia",
        "PySide6.QtCharts",
        "PySide6.QtSql",
        "tkinter",
    ]

    data_sep = ";" if IS_WINDOWS else os.pathsep
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        "Zakerni",
    ]
    if IS_WINDOWS:
        cmd.extend(["--icon", str(ico)])
    cmd.extend(
        [
            "--add-data",
            f"{ROOT / 'assets' / 'data' / 'quran.db'}{data_sep}assets/data",
            "--add-data",
            f"{ROOT / 'assets' / 'fonts' / 'AmiriQuran-Regular.ttf'}{data_sep}assets/fonts",
            "--add-data",
            f"{ROOT / 'assets' / 'icons'}{data_sep}assets/icons",
            "--distpath",
            str(ROOT / "dist"),
            "--workpath",
            str(ROOT / "build"),
            "--specpath",
            str(ROOT / "build"),
        ]
    )
    for mod in excludes:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "zakerni" / "main.py"))

    print("Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    executable = ROOT / "dist" / "Zakerni" / ("Zakerni.exe" if IS_WINDOWS else "Zakerni")
    assert executable.exists(), f"Missing output executable: {executable}"
    print(f"Packaged successfully: {executable}")
    if not IS_WINDOWS:
        print("Note: this host produced a native Linux build; create the Windows .exe on Windows.")
    return executable


if __name__ == "__main__":
    build_exe()
