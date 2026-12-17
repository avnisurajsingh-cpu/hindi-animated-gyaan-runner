"""Import Kenney CC0 audio ZIPs into the project's categorized audio tree."""
from __future__ import annotations
import argparse, json, zipfile
from pathlib import Path, PurePosixPath

PACKS = {
    "kenney_digital-audio.zip": ("sfx/kenney_digital", "Digital Audio"),
    "kenney_interface-sounds.zip": ("sfx/kenney_interface", "Interface Sounds"),
    "kenney_rpg-audio.zip": ("sfx/kenney_rpg", "RPG Audio"),
    "kenney_impact-sounds.zip": ("sfx/kenney_impact", "Impact Sounds"),
    "kenney_music-jingles.zip": ("cues/kenney_music_jingles", "Music Jingles"),
}

def safe_target(base: Path, member: str) -> Path:
    clean = PurePosixPath(member)
    if clean.is_absolute() or ".." in clean.parts:
        raise ValueError(f"Unsafe ZIP member path: {member}")
    return base / clean.name

def import_packs(zip_dir: Path, audio_root: Path) -> dict:
    zip_dir, audio_root = Path(zip_dir), Path(audio_root)
    licenses = {}
    imported = 0
    for archive_name, (folder, label) in PACKS.items():
        archive = zip_dir / archive_name
        if not archive.is_file():
            raise FileNotFoundError(f"Required Kenney archive is missing: {archive}")
        with zipfile.ZipFile(archive) as zf:
            license_members = [n for n in zf.namelist() if PurePosixPath(n).name.lower() == "license.txt"]
            if not license_members:
                raise ValueError(f"{archive_name} has no License.txt")
            license_text = zf.read(license_members[0]).decode("utf-8", "replace")
            if "creative commons zero" not in license_text.lower() or "commercial" not in license_text.lower():
                raise ValueError(f"{archive_name} license did not verify as CC0 with commercial-use permission")
            for member in zf.namelist():
                if member.endswith("/") or PurePosixPath(member).name.lower() in {"license.txt", "preview.ogg"}:
                    continue
                if PurePosixPath(member).suffix.lower() not in {".ogg", ".wav", ".mp3"}:
                    continue
                target = safe_target(audio_root / folder, member)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(member))
                relative = target.relative_to(audio_root).as_posix()
                licenses[relative] = {
                    "license": "CC0",
                    "commercial_use": True,
                    "attribution": "Kenney (www.kenney.nl) — optional, not required",
                    "source": "Kenney",
                    "pack": label,
                    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                }
                imported += 1
    audio_root.mkdir(parents=True, exist_ok=True)
    (audio_root / "LICENSES.json").write_text(json.dumps(licenses, ensure_ascii=False, indent=2), "utf-8")
    return {"imported": imported, "licensed_assets": len(licenses), "license": "CC0"}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip-dir", type=Path, required=True)
    parser.add_argument("--audio-root", type=Path, default=Path("assets/audio"))
    args = parser.parse_args()
    print(json.dumps(import_packs(args.zip_dir, args.audio_root), indent=2))
