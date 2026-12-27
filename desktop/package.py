"""Puts everything Vazhi needs into one folder that runs on another Windows computer with nothing installed and no internet:

    cd desktop && cargo build --release && cd ..        (and "npm run build" in ui/)
    .venv/Scripts/python desktop/package.py             -> dist/Vazhi

Nothing is downloaded: Python, PostgreSQL and the model are copied from this computer. An existing dist/Vazhi is not touched.
"""
import hashlib
import json
import re
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "Vazhi"
# The Windows C++ runtime. Microsoft allows it to be placed beside the programs that need it.
CPP = ["vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "vcomp140.dll"]
SYSTEM = Path("C:/Windows/System32")
# What postgres.exe, initdb.exe and pg_ctl.exe load. The installer's folder holds much more: maps, admin tools, headers.
PG_BIN = re.compile(r"(postgres|initdb|pg_ctl|pg_dump)\.exe|lib(ssl|crypto|intl|iconv|winpthread|xml2|lz4|zstd|pq).*\.dll|(icu|zlib).*\.dll")
PG_LIB = re.compile(r"plpgsql|dict_snowball|libpqwalreceiver|(utf8|euc|latin|cyrillic|ascii).*and")


def needed(names: list[str]) -> dict:
    """These packages and everything they need."""
    found, todo = {}, list(names)
    while todo:
        name = re.split(r"[\s;<>=!~\[(]", todo.pop())[0].lower().replace("_", "-")
        if name in found:
            continue
        found[name] = d = distribution(name)
        extras = {"binary"} if name == "psycopg" else set()
        for r in d.requires or []:
            rule = r.partition(";")[2]
            if "extra" in rule and not any(f"'{e}'" in rule or f'"{e}"' in rule for e in extras):
                continue
            try:
                distribution(re.split(r"[\s;<>=!~\[(]", r)[0])
            except Exception:
                continue            # only for another system or Python version
            todo.append(r)
    return found


def main() -> None:
    if OUT.exists():
        sys.exit(f"{OUT} already exists. Move or delete it first.")
    model = json.loads((ROOT / "models/manifest.json").read_text(encoding="utf-8"))
    postgres = max(Path("C:/Program Files/PostgreSQL").glob("*/bin/postgres.exe"), key=lambda p: int(p.parts[-3])).parents[1]
    base, junk = Path(sys.base_prefix), shutil.ignore_patterns("__pycache__", "*.pyc")
    copy = lambda a, b, ignore=junk: shutil.copytree(a, OUT / b, ignore=ignore, dirs_exist_ok=True)

    def files(paths, folder: str) -> None:
        (OUT / folder).mkdir(parents=True, exist_ok=True)
        for p in paths:
            shutil.copy2(p, OUT / folder)

    files([ROOT / "desktop/target/release/vazhi.exe"], ".")
    copy(ROOT / "app", "app")
    copy(ROOT / "sample", "sample")
    copy(ROOT / "ui/dist", "ui/dist")
    files([ROOT / "eval/questions.jsonl"], "eval")

    files([base / x for x in ("python.exe", "python3.dll", f"python3{sys.version_info.minor}.dll", "LICENSE.txt")], "python")
    copy(base / "DLLs", "python/DLLs")
    copy(base / "Lib", "python/Lib", shutil.ignore_patterns("__pycache__", "site-packages", "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip"))
    lines = (ROOT / "requirements.txt").read_text().split("# tests")[0].split()
    for d in needed(lines).values():
        for f in d.files or []:
            if ".." not in f.parts and "__pycache__" not in f.parts:
                to = OUT / "python/Lib/site-packages" / f
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(d.locate_file(f), to)
    # This file makes Python use only what is in the package, whatever else is installed on the computer.
    (OUT / f"python/python3{sys.version_info.minor}._pth").write_text("Lib\nDLLs\nLib/site-packages\n..\n")

    files([p for p in (postgres / "bin").iterdir() if PG_BIN.fullmatch(p.name)], "runtime/pgsql/bin")
    files([p for p in (postgres / "lib").iterdir() if PG_LIB.match(p.name) and p.suffix == ".dll"], "runtime/pgsql/lib")
    copy(postgres / "share", "runtime/pgsql/share", lambda folder, names: [n for n in names if n in ("contrib", "locale", "doc") or Path(folder).name == "extension" and not n.startswith("plpgsql")])
    files([postgres / "server_license.txt"], "runtime/pgsql")
    files([p for p in (ROOT / "runtime").iterdir() if p.name in ("llama-server.exe", "llama-server-impl.dll", "llama-common.dll", "llama.dll", "mtmd.dll", "libomp.dll") or p.name.startswith(("ggml", "LICENSE")) and p.suffix != ".exe"], "runtime")
    for folder in ("python", "runtime", "runtime/pgsql/bin"):
        files([SYSTEM / n for n in CPP], folder)
    files([ROOT / "models/manifest.json", ROOT / "models" / model["file"], ROOT / "models" / model["speech"]["file"]], "models")

    (OUT / "Start here.txt").write_text(START, encoding="utf-8-sig")
    sums = []
    for p in sorted(x for x in OUT.rglob("*") if x.is_file()):
        with p.open("rb") as f:
            sums.append(f"{hashlib.file_digest(f, 'sha256').hexdigest()}  {p.relative_to(OUT).as_posix()}")
    (OUT / "SHA256.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    if any(f"{m['sha256']}  models/{m['file']}" not in sums for m in (model, model["speech"])):
        sys.exit("A model file does not match models/manifest.json.")
    print(f"{OUT}: {len(sums)} files, {sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file()) / 1e9:.2f} GB")


START = """VAZHI

1. Copy this whole folder to the computer, for example to D:\\Vazhi. Keep the files together.
2. Open vazhi.exe. The first start takes a little longer, because it creates an empty database.
3. Create the administrator account. The administrator then adds the officers.

No internet connection and no other program is needed. Windows 10 needs the Microsoft Edge WebView2 Runtime, which Windows 11 already has.
To look around with made-up cases first, press "Try the demo" on the first page.
Demo officer: officer1, password officer123. Demo administrator: admin1, password admin123.

Cases are kept in the "data" folder here. Back up that folder, and turn on BitLocker for the drive.
SHA256.txt lists every file, so you can check that nothing was changed on the way.


வழி

1. இந்தக் கோப்புறை முழுவதையும் கணினியில் நகலெடுக்கவும், எடுத்துக்காட்டாக D:\\Vazhi. கோப்புகளைப் பிரிக்க வேண்டாம்.
2. vazhi.exe-ஐத் திறக்கவும். முதல் முறை சற்று நேரம் எடுக்கும், ஏனெனில் புதிய தரவுத்தளம் உருவாக்கப்படுகிறது.
3. நிர்வாகி கணக்கை உருவாக்கவும். பின்னர் நிர்வாகி அலுவலர்களைச் சேர்ப்பார்.

இணையமோ வேறு எந்த மென்பொருளோ தேவையில்லை. வழக்குகள் இங்குள்ள "data" கோப்புறையில் இருக்கும். அதைக் காப்புப் பிரதி எடுக்கவும், இயக்ககத்திற்கு BitLocker-ஐ இயக்கவும்.
"""

if __name__ == "__main__":
    main()
