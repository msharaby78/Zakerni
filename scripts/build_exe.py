"""Package Zakerni as an offline Windows executable using PyInstaller."""

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def build_exe() -> None:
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
        "--icon",
        str(ico),
        "--add-data",
        f"{ROOT / 'assets' / 'data' / 'quran.db'};assets/data",
        "--add-data",
        f"{ROOT / 'assets' / 'fonts' / 'AmiriQuran-Regular.ttf'};assets/fonts",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "build"),
    ]
    for mod in excludes:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "zakerni" / "main.py"))

    print("Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    exe_path = ROOT / "dist" / "Zakerni" / "Zakerni.exe"
    assert exe_path.exists(), f"Missing output executable: {exe_path}"
    print(f"Packaged successfully: {exe_path}")


if __name__ == "__main__":
    build_exe()
