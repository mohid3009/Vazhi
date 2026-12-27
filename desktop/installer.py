"""Makes the installer from dist/Vazhi (see desktop/package.py). Needs Inno Setup 6.5 or newer.

    .venv/Scripts/python desktop/installer.py           -> dist/release: Vazhi-Setup.exe and three model files

All four go into the GitHub release named v<version>. People download only Vazhi-Setup.exe, which fetches the rest.
GitHub takes at most 2 GiB per file, so the model is cut in two.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE, OUT = ROOT / "dist/Vazhi", ROOT / "dist/release"
CUT = 1_900_000_000
VERSION = json.loads((ROOT / "desktop/tauri.conf.json").read_text(encoding="utf-8"))["version"]


def part(source: Path, name: str, start: int, end: int) -> tuple[int, str]:
    """Puts these bytes in dist/release, unless they are there already, and returns their size and SHA-256."""
    def blocks():
        with source.open("rb") as f:
            f.seek(start)
            left = end - start
            while left and (block := f.read(min(1 << 24, left))):
                left -= len(block)
                yield block

    sha, to = hashlib.sha256(), OUT / name
    for block in blocks():
        sha.update(block)
    if to.is_file():
        with to.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() == sha.hexdigest():
                return end - start, sha.hexdigest()
    with to.open("wb") as f:
        f.writelines(blocks())
    return end - start, sha.hexdigest()


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else f"https://github.com/mohid3009/Vazhi/releases/download/v{VERSION}"        # another address only to test
    iscc = next((p for p in (Path(os.environ["LOCALAPPDATA"], "Programs/Inno Setup 6/ISCC.exe"), Path("C:/Program Files (x86)/Inno Setup 6/ISCC.exe")) if p.is_file()), None)
    if not iscc or not PACKAGE.is_dir():
        sys.exit("Install Inno Setup 6 and run desktop/package.py first.")
    if (PACKAGE / "data").exists() or (PACKAGE / "data-demo").exists():
        sys.exit("dist/Vazhi has been used: it holds a data folder, and cases must never go into an installer. Make it again.")
    OUT.mkdir(parents=True, exist_ok=True)
    m = json.loads((PACKAGE / "models/manifest.json").read_text(encoding="utf-8"))
    model, speech = PACKAGE / "models" / m["file"], PACKAGE / "models" / m["speech"]["file"]
    size = model.stat().st_size
    parts = [part(model, "Vazhi-model-1.bin", 0, CUT), part(model, "Vazhi-model-2.bin", CUT, size), part(speech, "Vazhi-speech.bin", 0, speech.stat().st_size)]
    values = {"Version": VERSION, "Base": base, "Out": OUT, "Model": model.name, "ModelSize": size, "Speech": speech.name}
    for i, (n, sha) in enumerate(parts, 1):
        values |= {f"Size{i}": n, f"Hash{i}": sha}
    for left in range(4, -1, -1):          # a virus scanner can lock the new file for a moment, and Inno Setup then gives up
        if not subprocess.run([iscc, "/Qp", *(f"/D{k}={v}" for k, v in values.items()), ROOT / "desktop/installer.iss"]).returncode:
            break
        if not left:
            sys.exit("The installer could not be built.")
        time.sleep(5)
    for p in sorted(OUT.iterdir()):
        print(f"{p.stat().st_size / 1e6:8.1f} MB  {p.name}")


if __name__ == "__main__":
    main()
