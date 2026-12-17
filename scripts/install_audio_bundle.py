"""Safely install the prepared Kenney CC0 audio bundle into the repository."""
from __future__ import annotations
import argparse, json, zipfile
from pathlib import Path, PurePosixPath

def install(bundle: Path, project_root: Path) -> dict:
    bundle, project_root = Path(bundle), Path(project_root).resolve()
    if not bundle.is_file():
        raise FileNotFoundError(f"Audio bundle not found: {bundle}")
    with zipfile.ZipFile(bundle) as zf:
        names = zf.namelist()
        for name in names:
            p = PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts:
                raise ValueError(f"Unsafe archive path: {name}")
        if "assets/audio/LICENSES.json" not in names:
            raise ValueError("Bundle is missing assets/audio/LICENSES.json")
        licenses = json.loads(zf.read("assets/audio/LICENSES.json"))
        if len(licenses) < 400:
            raise ValueError(f"Expected the full Kenney pack (>=400 licensed assets), found {len(licenses)}")
        for rel, meta in licenses.items():
            if meta.get("license") != "CC0" or not meta.get("commercial_use"):
                raise ValueError(f"Asset is not cleared for commercial use: {rel}")
            member = f"assets/audio/{rel}"
            if member not in names:
                raise ValueError(f"Manifest entry is missing from bundle: {member}")
        for name in names:
            if not (name.startswith("assets/audio/") or name == "README_AUDIO_ASSETS.md"):
                continue
            target = (project_root / name).resolve()
            if project_root not in target.parents and target != project_root:
                raise ValueError(f"Archive path escaped project root: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.write_bytes(zf.read(name))
    from audio_pipeline import build_audio_catalog
    catalog = build_audio_catalog(project_root / "assets" / "audio")
    if catalog["asset_count"] < 400:
        raise RuntimeError(f"Installed audio catalog is incomplete: {catalog['asset_count']} files")
    failed = [a for a in catalog["assets"] if a.get("inspection_error")]
    if failed:
        raise RuntimeError(f"{len(failed)} audio assets failed ffprobe inspection")
    return {"installed": catalog["asset_count"], "licensed": len(licenses), "decode_inventory": "ffprobe_pass"}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, default=Path("."))
    args = parser.parse_args()
    print(json.dumps(install(args.bundle, args.project_root), indent=2))
