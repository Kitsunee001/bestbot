"""Build BestBot.exe: the whole bot in one folder (dist/BestBot/) that runs on Windows without Python.

Run from the BestBot folder with a Python that has PyInstaller (6.22.3 was used; the research project's .venv has it):
    ../quant-trend-research/.venv/Scripts/python tools/build_exe.py

The folder holds everything next to the exe (--contents-directory .), so config/, state/, logs/ and data/ stay
writable and visible. A rebuild replaces dist/BestBot/, but first copies back the QQQ minute sessions the exe saved
(they are append-only market data). For a Linux server, run the Python version instead (HOSTING.md).
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP = DIST / "BestBot"
DATA = [  # (source relative to BestBot, destination folder relative to BestBot.exe)
    ("bot/*.py", "bot"),
    ("qtr/*.py", "qtr"),
    ("bestbot_core/*.py", "bestbot_core"),
    ("research/user20/01_twenty_strategies.py", "research/user20"),
    ("research/stops/01_stops_targets.py", "research/stops"),
    ("config", "config"),
    ("state", "state"),
    ("data/raw", "data/raw"),
    ("data/processed", "data/processed"),
    ("results", "results"),
]
DOCS = ["README.md", "LEARNINGS.md", "BACKTEST_REPORT.md", "HOSTING.md"]


def keep_saved_sessions(src: Path, dst: Path) -> list:
    """Copy back every saved QQQ minute session the source folder lacks (a saved session never changes)."""
    if not src.exists():
        return []
    dst.mkdir(parents=True, exist_ok=True)
    new = sorted(f for f in src.glob("*.csv") if not (dst / f.name).exists())
    for f in new:
        shutil.copy2(f, dst / f.name)
    return [f.stem for f in new]


SETTINGS = ["config/capital.json"]      # survives a rebuild; bot.json is shared, and an old copy blocks new positions


def read_settings(app: Path) -> dict:
    return {rel: (app / rel).read_bytes() for rel in SETTINGS if (app / rel).exists()}


def clear(app: Path) -> None:
    """Remove the old exe folder, all or nothing: it is moved aside first, which Windows refuses while anything in it
    is open or a console sits in it. Deleting in place emptied the folder, settings included, before failing on the
    folder itself (2026-12-15)."""
    old = app.with_name(app.name + ".old")
    shutil.rmtree(old, ignore_errors=True)                   # a leftover from an earlier build
    try:
        app.rename(old)
    except OSError:
        raise SystemExit(f"Could not replace {app}: close BestBot.exe and any window open in that folder, then run "
                         "the build again. Nothing was deleted.") from None
    shutil.rmtree(old, ignore_errors=True)


def main():
    import PyInstaller.__main__
    settings = read_settings(APP) if APP.exists() else {}
    if APP.exists():
        kept = keep_saved_sessions(APP / "data" / "raw" / "forward" / "qqq_1m", ROOT / "data" / "raw" / "forward" / "qqq_1m")
        if kept:
            print(f"Kept {len(kept)} QQQ minute session(s) that the exe saved: {', '.join(kept)}")
        clear(APP)
    args = [str(ROOT / "bestbot.py"), "--name", "BestBot", "--onedir", "--console", "--noconfirm", "--clean",
            "--contents-directory", ".", "--distpath", str(DIST), "--workpath", str(ROOT / "build" / "work"),
            "--specpath", str(ROOT / "build"), "--paths", str(ROOT),
            "--collect-submodules", "bot", "--collect-submodules", "qtr", "--collect-submodules", "bestbot_core",
            "--collect-all", "curl_cffi", "--collect-submodules", "yfinance", "--collect-data", "tzdata",
            "--exclude-module", "matplotlib", "--exclude-module", "tkinter", "--exclude-module", "PyInstaller"]
    for src, dst in DATA:
        args += ["--add-data", f"{ROOT / src}{';' if sys.platform == 'win32' else ':'}{dst}"]
    shim = Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"   # Python 3.15: curl_cffi's abi3t extension
    if shim.exists():
        args += ["--add-binary", f"{shim};."]
    PyInstaller.__main__.run(args)
    for d in DOCS:
        if (ROOT / d).exists():
            shutil.copy2(ROOT / d, APP / d)
    for rel, data in settings.items():                    # put back your own settings (demo or live, automatic orders)
        (APP / rel).write_bytes(data)
    if settings:
        print(f"Kept your settings: {', '.join(settings)}")
    size = sum(f.stat().st_size for f in APP.rglob("*") if f.is_file()) / 1e6
    print(f"\nBuilt {APP / 'BestBot.exe'} ({size:,.0f} MB folder)")


if __name__ == "__main__":
    main()
