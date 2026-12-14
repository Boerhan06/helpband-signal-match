#!/usr/bin/env python3
"""Build HelpBandSignalMatch.exe (desktop app) and optional Windows Setup Installer."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = [
    "index.html",
    "phone.html",
    "reference_waveforms.json",
    "bg_world.jpg",
    "logo_title.png",
    "btn_sand.png",
    "btn_crimson.png",
    "btn_moss.png",
    "card_tablet.png",
    "arena_hud.png",
    "arena_board.png",
    "bgm.mp3",
    "belajar_lagi.mp3",
]


def make_icon() -> Path | None:
    logo = ROOT / "logo_title.png"
    ico = ROOT / "app_icon.ico"
    if not logo.exists():
        return None
    try:
        from PIL import Image

        im = Image.open(logo).convert("RGBA")
        size = max(im.size)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2), im)
        canvas.save(
            ico,
            format="ICO",
            sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
        )
        return ico
    except Exception as exc:
        print(f"[WARN] Gagal membuat app_icon.ico ({exc}), lanjut tanpa ikon.")
        return None


def find_iscc() -> str | None:
    found = shutil.which("iscc")
    if found:
        return found
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Build HelpBand Signal Match Desktop App & Installer")
    parser.add_argument("--installer", action="store_true", help="Compile Windows Setup Installer via Inno Setup")
    args = parser.parse_args()

    ico = make_icon()
    sep = ";" if sys.platform.startswith("win") else ":"
    pyinstaller_args = [
        "--onefile",
        "--noconsole",
        "--clean",
        "--noconfirm",
        "--name",
        "HelpBandSignalMatch",
    ]
    if ico and ico.exists():
        pyinstaller_args.extend(["--icon", str(ico)])

    for asset in ASSETS:
        if (ROOT / asset).exists():
            pyinstaller_args.extend(["--add-data", f"{asset}{sep}."])
        else:
            print(f"[WARN] Aset tidak ditemukan: {asset}")

    pyinstaller_args.append("server.py")

    if shutil.which("uv"):
        cmd = [
            "uv",
            "run",
            "--with",
            "pyinstaller",
            "--with",
            "pyserial",
            "--with",
            "pywebview",
            "pyinstaller",
            *pyinstaller_args,
        ]
    else:
        cmd = [sys.executable, "-m", "PyInstaller", *pyinstaller_args]

    print("Menjalankan:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=ROOT)
    if res.returncode != 0:
        return res.returncode

    exe_path = ROOT / "dist" / ("HelpBandSignalMatch.exe" if sys.platform.startswith("win") else "HelpBandSignalMatch")
    print(f"\n[OK] Build desktop app selesai: {exe_path}")

    if args.installer:
        iscc = find_iscc()
        if not iscc:
            print("[ERROR] Inno Setup (ISCC.exe) tidak ditemukan. Install via: winget install JRSoftware.InnoSetup")
            return 1
        iss_file = ROOT / "installer.iss"
        print(f"Menjalankan Inno Setup: {iscc} {iss_file}")
        res2 = subprocess.run([iscc, str(iss_file)], cwd=ROOT)
        if res2.returncode != 0:
            return res2.returncode
        print(f"\n[OK] Setup Installer selesai: {ROOT / 'dist' / 'HelpBandSignalMatch-Setup-1.0.0.exe'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
