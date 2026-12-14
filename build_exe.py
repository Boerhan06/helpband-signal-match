#!/usr/bin/env python3
"""Build HelpBandSignalMatch.exe using PyInstaller (via uv or local Python)."""

from __future__ import annotations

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


def main() -> int:
    ico = make_icon()
    sep = ";" if sys.platform.startswith("win") else ":"
    pyinstaller_args = [
        "--onefile",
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
        cmd = ["uv", "run", "--with", "pyinstaller", "--with", "pyserial", "pyinstaller", *pyinstaller_args]
    else:
        cmd = [sys.executable, "-m", "PyInstaller", *pyinstaller_args]

    print("Menjalankan:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=ROOT)
    if res.returncode == 0:
        exe_path = ROOT / "dist" / ("HelpBandSignalMatch.exe" if sys.platform.startswith("win") else "HelpBandSignalMatch")
        print(f"\n[OK] Build selesai: {exe_path}")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
