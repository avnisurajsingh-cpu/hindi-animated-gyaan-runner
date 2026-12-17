# Audio production assets

## Imported Kenney packs
The repository audio importer accepts these five original ZIP files in a local staging directory:
- `kenney_digital-audio.zip`
- `kenney_interface-sounds.zip`
- `kenney_rpg-audio.zip`
- `kenney_impact-sounds.zip`
- `kenney_music-jingles.zip`

Run:
```bash
python scripts/import_kenney_audio.py --zip-dir /path/to/kenney-zips --audio-root assets/audio
python -c "from audio_pipeline import build_audio_catalog; print(build_audio_catalog()['asset_count'])"
```

The importer validates the included License.txt files as CC0 with commercial-use wording, stores per-file license records, and separates short jingles under `cues/`. Do not use Kenney Music Jingles as continuous background beds.

## Soundtrack behavior
- Voiceover remains the primary audio stem.
- A licensed long-form music bed is used only when its per-file manifest entry confirms commercial use.
- Otherwise the renderer synthesizes an original, royalty-free ambient underscore locally (no API or subscription).
- Music is faded at the start/end and sidechain-compressed against narration.
- Scene SFX are selected conservatively from scene text and verified license metadata, then placed on the narration timeline.
- FFmpeg mixes to AAC at 48 kHz, applies limiting and EBU-style loudness normalization, then runs audio QC.

## QC gates
Audio QC rejects missing audio, all-silence audio, unexpected sample rate, or near-full-scale clipping. It records duration, codec, sample rate, channel count, mean level and peak level in each job's `audio_qc.json`.

## License
Kenney Digital Audio, Interface Sounds, RPG Audio, Impact Sounds and Music Jingles are each distributed under Creative Commons Zero (CC0), and their included license files explicitly permit commercial use. Attribution is optional.


## Optional full-length CC0 music bed

The renderer also accepts a separately verified `.m4a` or `.flac` instrumental bed in `assets/audio/music/`. One candidate is [Slow Tide by WSOS](https://wsos.app/music/slow-tide): the source page lists a 1:05 ambient instrumental, CC0 1.0, commercial use, and no attribution requirement. Download it manually from the source page, place it in `assets/audio/music/slow-tide.m4a`, and add this entry to `assets/audio/LICENSES.json`:

```json
{
  "music/slow-tide.m4a": {
    "license": "CC0",
    "commercial_use": true,
    "attribution": "WSOS Team — optional",
    "source": "https://wsos.app/music/slow-tide",
    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/"
  }
}
```

Until a separate long-form music file is supplied, the renderer uses its locally synthesized original underscore. The Kenney Music Jingles pack is not treated as a continuous soundtrack.
