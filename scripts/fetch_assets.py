"""Download the CC0 Poly Haven assets Midnight Mansion uses, and record where each file came from.

Usage (any Python 3.11+ with the standard library):  python scripts/fetch_assets.py
Files go to var/downloads/polyhaven/<asset>/ (git-ignored). The manifest at
docs/assets-manifest.json lists every file with its source URL, authors and licence, and
docs/ASSETS.md is written from it.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "var" / "downloads" / "polyhaven"
MANIFEST = ROOT / "docs" / "assets-manifest.json"
USER_AGENT = "ai-arcade-asset-fetch/1.0"
API = "https://api.polyhaven.com"

MODELS = [
    "ArmChair_01", "ClassicConsole_01", "ClassicNightstand_01", "GothicCabinet_01", "GothicCommode_01",
    "Chandelier_01", "Lantern_01", "WoodenChair_01", "WoodenTable_01", "Shelf_01", "book_encyclopedia_set_01",
    "brass_candleholders", "brass_goblets", "fancy_picture_frame_01", "chess_set",
    "drawer_cabinet", "Sofa_01", "Rockingchair_01",
]
TEXTURES = [
    "diagonal_parquet", "dark_paneled_wood", "decrepit_wallpaper", "white_plaster_02", "dirty_carpet",
    "marble_01", "fabric_leather_02", "floral_jacquard", "red_brick",
]
TEXTURE_MAPS = {"Diffuse": "jpg", "nor_gl": "jpg", "arm": "jpg"}
HDRIS = ["moonlit_golf", "satara_night_no_lamps"]
RESOLUTION = "1k"


def get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return json.loads(reply.read())


def download(url: str, target: Path, expected_md5: str | None) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or (expected_md5 and hashlib.md5(target.read_bytes()).hexdigest() != expected_md5):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=120) as reply:
            target.write_bytes(reply.read())
        time.sleep(0.2)  # be gentle with the API
    data = target.read_bytes()
    if expected_md5 and hashlib.md5(data).hexdigest() != expected_md5:
        raise RuntimeError(f"checksum mismatch for {url}")
    return {"path": target.relative_to(ROOT).as_posix(), "url": url, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def fetch(asset_id: str, kind: str) -> dict:
    info = get_json(f"{API}/info/{asset_id}")
    files = get_json(f"{API}/files/{asset_id}")
    folder = OUT / asset_id
    saved = []
    if kind == "model":
        entry = files["gltf"][RESOLUTION]["gltf"]
        saved.append(download(entry["url"], folder / Path(entry["url"]).name, entry.get("md5")))
        for relative, include in entry.get("include", {}).items():
            saved.append(download(include["url"], folder / relative, include.get("md5")))
    elif kind == "texture":
        for map_name, fmt in TEXTURE_MAPS.items():
            entry = files[map_name][RESOLUTION][fmt]
            saved.append(download(entry["url"], folder / Path(entry["url"]).name, entry.get("md5")))
    else:
        entry = files["hdri"][RESOLUTION]["hdr"]
        saved.append(download(entry["url"], folder / Path(entry["url"]).name, entry.get("md5")))
    return {"id": asset_id, "kind": kind, "name": info.get("name", asset_id),
            "authors": sorted(info.get("authors", {})), "licence": "CC0 1.0",
            "page": f"https://polyhaven.com/a/{asset_id}", "resolution": RESOLUTION, "files": saved}


def write_assets_md(entries: list[dict]) -> None:
    lines = [
        "# Midnight Mansion: asset sources and licences",
        "",
        "Every asset below is CC0 1.0 (public domain dedication): free to use, change and redistribute, no "
        "attribution required. Authors are credited anyway. Raw downloads live in `var/downloads/` and are not "
        "committed; `scripts/fetch_assets.py` fetches them again and checks their checksums.",
        "",
        "| Asset | Kind | Authors | Source | Licence |",
        "|---|---|---|---|---|",
    ]
    for e in entries:
        lines.append(f"| {e['name']} (`{e['id']}`) | {e['kind']} | {', '.join(e['authors'])} | "
                     f"[Poly Haven]({e['page']}) | {e['licence']} |")
    lines += [
        "",
        "## Other sources",
        "",
        "| Asset | Source | Licence | Notes |",
        "|---|---|---|---|",
        "| MPFB 2.0.18 (Blender add-on) | [Blender Extensions](https://extensions.blender.org/add-ons/mpfb/) | "
        "GPL-3.0 (the add-on); characters it outputs are CC0 | Used inside Blender only; not shipped |",
        "| MakeHuman system assets | [MakeHuman community](https://static.makehumancommunity.org/assets/assetpacks/"
        "makehuman_system_assets.html) | CC0 1.0 | Skins, eyes, hair, eyebrows, clothes for the characters |",
        "| Universal Animation Library | [Quaternius](https://quaternius.com/packs/universalanimationlibrary.html) | "
        "CC0 1.0 | Planned for phase 3 (characters); fetched from itch.io in a browser |",
        "| Procedural textures in the engine benchmark | Generated in code (`web/app/bench/spec.ts`) | Own work | |",
    ]
    (MANIFEST.parent / "ASSETS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    entries = []
    for kind, ids in (("model", MODELS), ("texture", TEXTURES), ("hdri", HDRIS)):
        for asset_id in ids:
            entry = fetch(asset_id, kind)
            size = sum(f["bytes"] for f in entry["files"]) / 1e6
            print(f"{kind:8} {asset_id:28} {len(entry['files']):3} files {size:6.1f} MB")
            entries.append(entry)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps({"source": "Poly Haven API", "entries": entries}, indent=2), encoding="utf-8")
    write_assets_md(entries)
    total = sum(f["bytes"] for e in entries for f in e["files"]) / 1e6
    print(f"total {total:.1f} MB in {sum(len(e['files']) for e in entries)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
