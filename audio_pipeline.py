"""Scene-aware, license-aware soundtrack production for Hindi finance videos.

Kenney CC0 effects are imported with scripts/import_kenney_audio.py. When no
commercially-cleared music bed is present, a deterministic original ambient bed
is synthesized locally; no third-party music is downloaded or assumed licensed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import struct
import subprocess
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AUDIO_ROOT = ROOT / "assets" / "audio"
SFX_ROOT = AUDIO_ROOT / "sfx"
MUSIC_ROOT = AUDIO_ROOT / "music"
CUES_ROOT = AUDIO_ROOT / "cues"
CATALOG_PATH = AUDIO_ROOT / "audio_catalog.json"
LICENSE_PATH = AUDIO_ROOT / "LICENSES.json"

SCENE_EFFECTS = {
    "phone": ("phone", "mobile", "call", "message", "otp", "notification", "फोन", "मोबाइल", "मैसेज", "नोटिफिकेशन"),
    "money": ("money", "cash", "coin", "payment", "upi", "wallet", "पैसा", "रुपये", "भुगतान", "सिक्का"),
    "typing": ("type", "keyboard", "computer", "laptop", "टाइप", "लिख", "कंप्यूटर"),
    "paper": ("book", "page", "paper", "document", "bill", "किताब", "कागज", "बिल", "दस्तावेज"),
    "steps": ("walk", "walking", "footstep", "run", "चल", "दौड़", "कदम"),
    "success": ("success", "goal", "save", "saving", "growth", "profit", "जीत", "बचत", "सफल", "फायदा"),
    "warning": ("alert", "warning", "error", "danger", "scam", "risk", "धोखा", "धोखे", "धोखाधड़ी", "ठगी", "खतरा", "सावधान", "गलती"),
}
EFFECT_FILE_HINTS = {
    "phone": ("notification", "phone", "message", "bong", "confirmation", "select", "click"),
    "money": ("handlecoins", "coin", "drop_", "pluck_", "pickup", "cash"),
    "typing": ("click_", "select_", "tick_", "toggle_", "switch_"),
    "paper": ("bookopen", "bookflip", "bookclose", "bookplace", "open_", "close_"),
    "steps": ("footstep",),
    "success": ("confirmation", "powerup", "highup", "pepsound", "jingles_hit"),
    "warning": ("error_", "glitch_", "impactgeneric", "impactmetal", "lowdown", "zap"),
}

def _probe(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is required to inspect audio assets")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "format=duration:stream=codec_name,sample_rate,channels",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    return {
        "duration_seconds": round(float(data.get("format", {}).get("duration", 0)), 3),
        "codec": streams[0].get("codec_name") if streams else None,
        "sample_rate": int(streams[0].get("sample_rate", 0)) if streams else None,
        "channels": int(streams[0].get("channels", 0)) if streams else None,
    }

def build_audio_catalog(root: Path = AUDIO_ROOT) -> dict:
    """Index audio files, including duration/codec and their verified license."""
    root = Path(root)
    manifest_path = root / "LICENSES.json"
    licenses = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {}
    records = []
    if root.exists():
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".ogg", ".mp3", ".wav", ".flac", ".m4a"}:
                continue
            try:
                relative = path.relative_to(root).as_posix()
                records.append({
                    "path": relative, **_probe(path),
                    "license": licenses.get(relative, {}).get("license", "UNVERIFIED"),
                    "attribution": licenses.get(relative, {}).get("attribution", ""),
                    "source": licenses.get(relative, {}).get("source", "unknown"),
                    "commercial_use": bool(licenses.get(relative, {}).get("commercial_use", False)),
                })
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                records.append({"path": path.relative_to(root).as_posix(), "inspection_error": str(exc)})
    catalog = {"schema_version": 2, "asset_count": len(records), "assets": records}
    root.mkdir(parents=True, exist_ok=True)
    (root / "audio_catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), "utf-8")
    return catalog

def scene_effect_categories(scene: dict) -> list[str]:
    """Return scene-relevant sound categories in stable catalogue order."""
    text = " ".join(str(scene.get(k, "")) for k in ("narration", "visual_prompt", "badge")).lower()
    return [name for name, words in SCENE_EFFECTS.items() if any(w in text for w in words)]


def generate_original_sfx(category: str, path: Path, sample_rate: int = 24000) -> Path:
    """Synthesize a short original cue when no verified CC0 effect asset exists."""
    if category not in SCENE_EFFECTS:
        raise ValueError(f"Unsupported sound-effect category: {category}")
    if sample_rate < 8000:
        raise ValueError("SFX sample rate must be at least 8000 Hz")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    duration = 0.42 if category in {"phone", "success", "warning"} else 0.32
    count = int(sample_rate * duration)
    tones = {
        "phone": (880.0, 1320.0), "money": (1046.5, 1568.0),
        "typing": (740.0,), "paper": (520.0, 390.0),
        "steps": (115.0,), "success": (659.3, 880.0, 1318.5),
        "warning": (330.0, 247.0),
    }[category]
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        frames = bytearray()
        for n in range(count):
            t = n / sample_rate
            progress = n / max(1, count - 1)
            envelope = min(1.0, progress * 18.0) * max(0.0, (1.0-progress) ** 2.2)
            if category == "steps":
                envelope *= max(0.0, math.sin(math.pi * progress * 5.0)) ** 2
            sample = sum(math.sin(2.0 * math.pi * f * t) for f in tones) / len(tones)
            if category == "warning":
                sample *= 0.65 + 0.35 * math.sin(2.0 * math.pi * 7.0 * t)
            frames.extend(struct.pack("<h", int(max(-1.0, min(1.0, sample * envelope * 0.42)) * 32767)))
        wav.writeframes(frames)
    return path


def plan_scene_effect(scene: dict, catalog: dict, max_effects: int = 2) -> list[dict]:
    """Suggest up to max_effects CC0/licensed scene cues; stable variety by scene text."""
    if max_effects < 0:
        raise ValueError("max_effects must be non-negative")
    if max_effects == 0:
        return []
    text = " ".join(str(scene.get(k, "")) for k in ("narration", "visual_prompt", "badge")).lower()
    categories = [name for name, words in SCENE_EFFECTS.items() if any(w in text for w in words)]
    assets = catalog.get("assets", [])
    selected = []
    used = set()
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    for category in categories:
        hints = EFFECT_FILE_HINTS[category]
        candidates = [
            asset for asset in assets
            if not asset.get("inspection_error")
            and asset.get("license") not in {None, "", "UNVERIFIED"}
            and (asset.get("commercial_use") or asset.get("license") == "CC0")
            and any(hint in Path(asset.get("path", "")).name.lower() for hint in hints)
            and asset.get("path") not in used
        ]
        if not candidates:
            continue
        pick = int.from_bytes(seed[len(selected):len(selected)+4] or seed[:4], "big") % len(candidates)
        asset = candidates[pick]
        used.add(asset["path"])
        selected.append({
            "category": category,
            "path": asset["path"],
            # Stagger cues instead of stacking them at narration onset.
            "offset_seconds": 0.14 + 0.48 * len(selected),
            "gain": 0.20 if category in {"warning", "success"} else 0.15,
            "selection_basis": "scene_keyword_and_verified_license",
        })
        if len(selected) >= max_effects:
            break
    return selected

def generate_original_music_bed(path: Path, duration_seconds: int = 48, sample_rate: int = 22050) -> Path:
    """Synthesize a calm, original, loopable finance explainer underscore as PCM WAV."""
    if duration_seconds < 16 or sample_rate < 8000:
        raise ValueError("music bed requires duration >=16s and sample_rate >=8000Hz")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    chords = (
        (130.81, 164.81, 196.00, 261.63),  # C
        (110.00, 130.81, 164.81, 220.00),  # Am
        (87.31, 110.00, 130.81, 174.61),   # F
        (98.00, 123.47, 146.83, 196.00),   # G
    )
    total = int(duration_seconds * sample_rate)
    frames = bytearray()
    two_pi = 2.0 * math.pi
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        chunk = 4096
        for start in range(0, total, chunk):
            end = min(total, start + chunk)
            block = bytearray()
            for n in range(start, end):
                t = n / sample_rate
                chord = chords[int(t // (duration_seconds / 4)) % 4]
                phase = t % (duration_seconds / 4)
                pad = sum(math.sin(two_pi * f * t) for f in chord) * 0.045
                bass = math.sin(two_pi * (chord[0] / 2) * t) * 0.055
                beat_phase = t % 1.5
                pluck = math.sin(two_pi * chord[2] * t) * math.exp(-beat_phase * 4.0) * 0.065
                # Soft original kick and high tick add a gentle rhythmic pulse without masking speech.
                kick_phase = t % 0.75
                kick = math.sin(two_pi * (58.0 - 18.0 * min(1.0, kick_phase / 0.12)) * t) * math.exp(-kick_phase * 18.0) * 0.045
                tick_phase = t % 0.375
                tick = math.sin(two_pi * 6200.0 * t) * math.exp(-tick_phase * 34.0) * 0.008
                pulse = 0.90 + 0.10 * math.sin(two_pi * 0.18 * t)
                fade = min(1.0, t / 2.0, max(0.0, (duration_seconds - t) / 2.0))
                sample = max(-0.85, min(0.85, (pad + bass + pluck + kick + tick) * pulse * fade))
                block.extend(struct.pack("<h", int(sample * 32767)))
            wav.writeframesraw(block)
    return path

def _video_duration(path: Path) -> float:
    data = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=30,
    ).stdout)
    return float(data["format"]["duration"])

def mix_video_audio(video_path: Path, output_path: Path, music_path: Path | None = None,
                    sfx_events: list[dict] | None = None, music_gain: float = 0.16) -> Path:
    """Mix narration-led audio with ducked music, timed SFX, fades and loudness control."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        raise RuntimeError("ffmpeg and ffprobe are required for audio mixing")
    video_path, output_path = Path(video_path), Path(output_path)
    if not video_path.is_file():
        raise FileNotFoundError(video_path)
    duration = _video_duration(video_path)
    events = list(sfx_events or [])
    inputs = ["-i", str(video_path)]
    music_index = None
    if music_path and Path(music_path).is_file():
        music_index = 1
        inputs += ["-stream_loop", "-1", "-i", str(music_path)]
    valid_events = []
    for event in events:
        asset = Path(event.get("path", ""))
        if not asset.is_absolute():
            asset = AUDIO_ROOT / asset
        if asset.is_file():
            valid_events.append((event, asset))
    for _, asset in valid_events:
        inputs += ["-i", str(asset)]
    if music_index is None and not valid_events:
        shutil.copy2(video_path, output_path)
        return output_path

    # Light voice cleanup: remove low rumble and gently level Hindi narration.
    filters = [
        "[0:a]aresample=48000,highpass=f=80,lowpass=f=14500,"
        "afftdn=nf=-25:tn=1,"
        "equalizer=f=220:t=q:w=1.0:g=-1.8,"
        "equalizer=f=3200:t=q:w=1.1:g=1.2,"
        "acompressor=threshold=0.10:ratio=2.6:attack=8:release=220:makeup=1.25,"
        "asetpts=PTS-STARTPTS[voice]"
    ]
    mix_labels = ["[voice]"]
    if music_index is not None:
        gain = max(0.0, min(0.35, float(music_gain)))
        fade_in_duration = min(1.8, max(0.25, duration / 4.0))
        fade_out_duration = min(2.0, max(0.25, duration / 4.0))
        fade_out_start = max(0.0, duration - fade_out_duration)
        filters.append(
            f"[1:a]aresample=48000,atrim=duration={duration:.3f},asetpts=PTS-STARTPTS,"
            f"volume={gain},afade=t=in:st=0:d={fade_in_duration:.3f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_duration:.3f}[music_pre]"
        )
        # sidechaincompress takes main signal first and voice key signal second.
        filters.append(
            "[music_pre][voice]sidechaincompress=threshold=0.025:ratio=8:attack=20:release=420[ducked]"
        )
        mix_labels.append("[ducked]")
    for index, (event, _) in enumerate(valid_events):
        input_index = 2 + index if music_index is not None else 1 + index
        delay = max(0, int(float(event.get("offset_seconds", 0)) * 1000))
        gain = max(0.0, min(0.65, float(event.get("gain", 0.25))))
        label = f"sfx{index}"
        filters.append(
            f"[{input_index}:a]aresample=48000,volume={gain},"
            f"adelay={delay}|{delay}[{label}]"
        )
        mix_labels.append(f"[{label}]")
    filters.append(
        "".join(mix_labels) +
        f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2,"
        "loudnorm=I=-16:TP=-3.0:LRA=11,"
        "alimiter=limit=0.70:attack=5:release=50,"
        "volume=0.75[aout]"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-y", "-v", "error", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
        "-t", f"{duration:.3f}", str(output_path),
    ]
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=900)
    if not output_path.is_file() or output_path.stat().st_size < 1024:
        raise RuntimeError("Audio mix did not produce a valid output file")
    return output_path

def audio_quality_check(path: Path) -> dict:
    """Fail on missing/invalid audio, full-length silence or hard digital clipping."""
    path = Path(path)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,sample_rate,channels,duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=30,
    )
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not audio:
        raise RuntimeError("Audio QC failed: no audio stream found")
    duration = float(data.get("format", {}).get("duration", 0))
    sample_rate = int(audio.get("sample_rate", 0))
    audio_duration = float(audio.get("duration", duration))
    if abs(audio_duration - duration) > 0.25:
        raise RuntimeError(
            f"Audio QC failed: audio/video duration mismatch ({audio_duration:.3f}s vs {duration:.3f}s)"
        )
    if sample_rate != 48000:
        raise RuntimeError(f"Audio QC failed: expected 48000 Hz, got {sample_rate} Hz")
    stats = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect",
         "-f", "null", "-"],
        capture_output=True, text=True, timeout=180,
    )
    report = stats.stderr
    mean_match = re.search(r"mean_volume:\s*(-?inf|-?[0-9.]+) dB", report)
    peak_match = re.search(r"max_volume:\s*(-?inf|-?[0-9.]+) dB", report)
    mean_db = mean_match.group(1) if mean_match else None
    peak_db = peak_match.group(1) if peak_match else None
    if mean_db in {None, "-inf"}:
        raise RuntimeError("Audio QC failed: audio is silent or volume statistics are unavailable")
    if peak_db not in {None, "-inf"} and float(peak_db) >= -0.5:
        raise RuntimeError(f"Audio QC failed: clipping risk, measured peak {peak_db} dB")
    return {
        "duration_seconds": round(duration, 3),
        "audio_duration_seconds": round(audio_duration, 3),
        "av_sync_delta_seconds": round(audio_duration - duration, 3),
        "codec": audio.get("codec_name"),
        "sample_rate": sample_rate,
        "channels": int(audio.get("channels", 0)),
        "mean_volume_db": mean_db,
        "peak_volume_db": peak_db,
        "passed": True,
    }
