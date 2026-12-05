"""Build the Player build: one folder that plays AI Arcade with nothing installed.

    python player/build.py --out D:/ai-arcade-player            # from this machine's virtual environments
    python player/build.py --out dist --pip-install             # install each service's locked packages fresh

What goes in (and nothing else): a Python runtime, one packages folder per service, the four services' own code,
the shared house plan, the built Nuxt pages with a Node.js runtime, and the launcher. No .env, no database, no logs,
no tests, no key: the build refuses to finish if it finds a file that looks like one of those.

Options:
  --python-home  folder of a relocatable Python 3.12 (default: the Python this script runs on)
  --node         the node executable to bundle (default: the one on PATH)
  --pip-install  fill each packages folder with `pip install --target` from requirements.txt instead of copying the
                 service's .venv (used by the release workflow, where no .venv exists)
  --zip          also write AIArcade-<system>.zip (Windows) or .tar.gz (Linux) beside the folder
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IS_WINDOWS = os.name == "nt"
SERVICES = {"gateway": "gateway", "mystery": "games/mystery", "kitchen": "games/kitchen", "quiz": "games/quiz"}
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "tests", "test", "*.log", "*.db", "*.sqlite*", ".env*")
PYTHON_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages", "test", "tests", "Doc", "Tools", "idlelib",
                                     "ensurepip", "Scripts", "share", "include", "libs", "NEWS.txt", "*.pdb")


def copy(src: Path, dst: Path, ignore=SKIP) -> None:
    print(f"  {src.relative_to(ROOT) if ROOT in src.parents else src}  ->  {dst.name}", flush=True)
    shutil.copytree(src, dst, ignore=ignore, dirs_exist_ok=True)


def site_packages_of(service_dir: Path) -> Path:
    venv = service_dir / ".venv"
    for candidate in (venv / "Lib" / "site-packages", *venv.glob("lib/python3*/site-packages")):
        if candidate.is_dir():
            return candidate
    raise SystemExit(f"{service_dir}: no .venv found; run the setup script first or use --pip-install")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--python-home", default=sys.base_prefix)
    parser.add_argument("--node", default=shutil.which("node"))
    parser.add_argument("--pip-install", action="store_true")
    parser.add_argument("--zip", action="store_true")
    args = parser.parse_args()

    out = Path(args.out).resolve() / "AIArcade"
    if out.exists():
        shutil.rmtree(out)
    (out / "app" / "games").mkdir(parents=True)
    print("Python runtime")
    copy(Path(args.python_home), out / "python", ignore=PYTHON_SKIP)

    print("Services and their packages")
    for name, rel in SERVICES.items():
        copy(ROOT / rel / "app", out / "app" / rel / "app")
        target = out / "site" / name
        if args.pip_install:
            target.mkdir(parents=True)
            # The Python running this script must be the same version and system as the bundled one.
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-compile", "--target", str(target),
                            "-r", str(ROOT / rel / "requirements.txt")], check=True)
        else:
            copy(site_packages_of(ROOT / rel), target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "pip", "pip-*",
                                                                                     "setuptools", "setuptools-*", "_virtualenv*"))
    (out / "app" / "shared" / "mansion").mkdir(parents=True)
    shutil.copy2(ROOT / "shared" / "mansion" / "layout.json", out / "app" / "shared" / "mansion" / "layout.json")

    print("The page and Node.js")
    built = ROOT / "web" / ".output"
    if not (built / "server" / "index.mjs").exists():
        raise SystemExit("web/.output is missing: run `npm ci` and `npm run build` in web/ first")
    copy(built, out / "app" / "web" / ".output", ignore=shutil.ignore_patterns("*.map"))
    if not args.node or not Path(args.node).is_file():   # a shell may hand over a path this system cannot open
        args.node = shutil.which("node")
    if not args.node:
        raise SystemExit("no node executable found; pass --node")
    node_dir = out / "node" / ("" if IS_WINDOWS else "bin")
    node_dir.mkdir(parents=True)
    shutil.copy2(args.node, node_dir / ("node.exe" if IS_WINDOWS else "node"))

    print("Launcher")
    for name in ("launcher.py", "run_service.py"):
        shutil.copy2(ROOT / "player" / name, out / name)
    suggested = {"openai_model": "", "price_input_per_m": "", "price_output_per_m": ""}
    summary = ROOT / "reports" / "summary.json"
    if summary.exists():   # the model and prices the cost report was made with: a suggestion, not a secret
        data = json.loads(summary.read_text(encoding="utf-8"))
        suggested = {"openai_model": data.get("model", ""), "price_input_per_m": data.get("price_input_per_m", ""),
                     "price_output_per_m": data.get("price_output_per_m", "")}
    (out / "defaults.json").write_text(json.dumps(suggested, indent=2), encoding="utf-8")
    system = "windows" if IS_WINDOWS else "linux"
    for item in (ROOT / "player" / system).iterdir():
        destination = (out if item.name.startswith(("AI Arcade", "ai-arcade")) else out.parent) / item.name
        shutil.copy2(item, destination)
        if not IS_WINDOWS:
            os.chmod(destination, 0o755)

    print("Checking that nothing private went in")
    ours = [p for p in (out / "app").rglob("*") if p.is_file() and ".output" not in p.parts] + [p for p in out.iterdir() if p.is_file()]
    bad = [p for p in ours if p.name.startswith(".env") or p.suffix in {".db", ".sqlite", ".sqlite3", ".log", ".jsonl"}
           or p.name in {"settings.json"}]
    if bad:
        raise SystemExit("private or developer files in the bundle: " + ", ".join(str(p.relative_to(out)) for p in bad[:10]))
    files = sum(1 for p in out.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 1e6
    print(f"Built {out}: {files} files, {size:.0f} MB")

    if args.zip:
        archive = out.parent / f"AIArcade-{system}"
        extras = [p.name for p in out.parent.iterdir() if p.is_file() and p.suffix in {".cmd", ".sh", ".txt"}]
        if IS_WINDOWS:   # bsdtar ships with Windows and is much faster than zipfile for many small files
            subprocess.run(["tar", "-a", "-c", "-f", str(archive) + ".zip", "-C", str(out.parent), "AIArcade", *extras], check=True)
            print(f"Wrote {archive}.zip ({(Path(str(archive) + '.zip').stat().st_size / 1e6):.0f} MB)")
        else:
            subprocess.run(["tar", "-czf", str(archive) + ".tar.gz", "-C", str(out.parent), "AIArcade", *extras], check=True)
            print(f"Wrote {archive}.tar.gz")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
