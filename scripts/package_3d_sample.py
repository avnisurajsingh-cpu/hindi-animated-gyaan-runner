import asyncio
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from audio_pipeline import (
    audio_quality_check, build_audio_catalog, generate_original_music_bed, generate_original_sfx,
    mix_video_audio, plan_scene_effect, scene_effect_categories,
)

OUT=ROOT/"visual-qa-3d"
VIDEO=OUT/"cozyclay-finance-3d-silent.mp4"
VOICE=OUT/"hindi-narration.mp3"
FINAL=OUT/"hindi-finance-3d-sample.mp4"
if not VOICE.is_file() or VOICE.stat().st_size<1000:
    raise SystemExit("Segmented Hindi voiceover missing; run scripts/production_workflow.py first")
def probe(path):
    p=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_name,width,height,sample_rate,channels,r_frame_rate","-of","json",str(path)],check=True,capture_output=True,text=True)
    return json.loads(p.stdout)
if not VIDEO.is_file() or VIDEO.stat().st_size<10000:
    raise SystemExit("CozyClay 3D silent MP4 missing or too small")
v=probe(VIDEO)
vs=next(s for s in v["streams"] if s.get("codec_name")=="h264")
assert (vs["width"],vs["height"])==(1920,1080),vs
duration=float(v["format"]["duration"])
a=probe(VOICE)
ad=float(a["format"]["duration"])
pad=max(1.0,ad-duration+0.5)
# Hold the final rendered frame when narration runs slightly longer than the camera shot.
narrated=OUT/"narrated-intermediate.mp4"
subprocess.run(["ffmpeg","-y","-i",str(VIDEO),"-i",str(VOICE),"-vf",f"tpad=stop_mode=clone:stop_duration={pad:.3f}","-filter:a","highpass=f=80,lowpass=f=14500,loudnorm=I=-16:TP=-1.5:LRA=11","-c:v","libx264","-preset","veryfast","-crf","18","-r","30","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-ar","48000","-ac","2","-shortest",str(narrated)],check=True,capture_output=True)

# Add a continuous original instrumental bed and timed scene-specific sound effects.
# If verified CC0 assets are installed, use them; otherwise create original local cues.
audio_root=ROOT/"assets"/"audio"
music_candidates=sorted((audio_root/"music").glob("*")) if (audio_root/"music").exists() else []
licensed_music=[]
license_file=audio_root/"LICENSES.json"
licenses=json.loads(license_file.read_text("utf-8")) if license_file.exists() else {}
for candidate in music_candidates:
    rel=candidate.relative_to(audio_root).as_posix()
    meta=licenses.get(rel,{})
    if candidate.is_file() and meta.get("license")=="CC0" and meta.get("commercial_use"):
        licensed_music.append(candidate)
music_path=licensed_music[0] if licensed_music else generate_original_music_bed(
    OUT/"original-finance-music-bed.wav", duration_seconds=max(16,math.ceil(float(probe(narrated)["format"]["duration"])+2))
)
audio_catalog=build_audio_catalog(audio_root)
scene_specs=[
    {"narration":"कमाई आते ही बचत का हिस्सा अलग रखें।","visual_prompt":"Savings jar coins falling","badge":"पहले बचत करें"},
    {"narration":"ज़रूरी खर्च लिखें और गैर-ज़रूरी खर्च पहचानें।","visual_prompt":"Cash stack budget ledger","badge":"खर्च की योजना"},
    {"narration":"छोटी बचत भी समय के साथ बड़ी बन सकती है।","visual_prompt":"Growth bars rising coins","badge":"बड़ा भविष्य"},
]
video_duration=float(probe(narrated)["format"]["duration"])
sfx_events=[]
sfx_index=0
for scene_index,scene in enumerate(scene_specs):
    scene_start=video_duration*scene_index/len(scene_specs)
    categories=scene_effect_categories(scene)
    licensed_cues=plan_scene_effect(scene,audio_catalog,max_effects=2)
    licensed_by_category={cue["category"]:cue for cue in licensed_cues}
    for category in categories:
        selected=licensed_by_category.get(category)
        if selected:
            cue_path=audio_root/selected["path"]
            cue_offset=float(selected.get("offset_seconds",0.2))
            source="Kenney CC0"
        else:
            cue_path=generate_original_sfx(category,OUT/f"sfx-{scene_index+1:02d}-{category}.wav")
            cue_offset=0.45+0.38*sfx_index
            source="original synthesized fallback"
        sfx_events.append({
            "path":str(cue_path),"offset_seconds":round(scene_start+cue_offset,3),
            "gain":0.20 if category in {"warning","success"} else 0.18,
            "category":category,"scene":scene_index+1,"source":source,
        })
        sfx_index+=1
if len(sfx_events)<3:
    raise SystemExit(f"Sound design incomplete: only {len(sfx_events)} scene SFX events")
mix_video_audio(narrated,FINAL,music_path=music_path,sfx_events=sfx_events,music_gain=0.34)
f=probe(FINAL)
audio_qc=audio_quality_check(FINAL)
if not audio_qc.get("passed"):
    raise SystemExit("Final soundtrack audio QC failed")
# A music bed must remain audible through narration pauses; reject voice-only or silent-gap exports.
silence=subprocess.run(
    ["ffmpeg","-hide_banner","-i",str(FINAL),"-vn","-af","silencedetect=noise=-48dB:d=0.45","-f","null","-"],
    capture_output=True,text=True,timeout=180,
)
silence_durations=[float(x) for x in re.findall(r"silence_duration:\\s*([0-9.]+)",silence.stderr)]
long_silence=max(silence_durations,default=0.0)
if long_silence>0.60:
    raise SystemExit(f"Background music continuity QC failed: {long_silence:.2f}s silence detected")
manifest={
    "music":{"file":music_path.name,"type":"verified_cc0" if licensed_music else "original_synthesized","continuous":True,"ducked_under_voice":True,"gain":0.34},
    "sound_effects":sfx_events,
    "voice":"Hindi TTS narration",
    "mix":{"sample_rate":audio_qc["sample_rate"],"channels":audio_qc["channels"],"mean_volume_db":audio_qc["mean_volume_db"],"peak_volume_db":audio_qc["peak_volume_db"],"max_detected_silence_seconds":round(long_silence,3)},
}
(OUT/"audio_mix_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),"utf-8")
assert any(s.get("codec_name")=="h264" for s in f["streams"])
video=next(s for s in f["streams"] if s.get("codec_name")=="h264")
rate=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=avg_frame_rate,r_frame_rate","-of","json",str(FINAL)],check=True,capture_output=True,text=True)
rate_data=json.loads(rate.stdout)["streams"][0]
assert rate_data.get("avg_frame_rate")=="30/1" or rate_data.get("r_frame_rate")=="30/1",rate_data
audio=next(s for s in f["streams"] if s.get("codec_name")=="aac")
assert audio.get("sample_rate")=="48000" and audio.get("channels")==2,audio
assert float(f["format"]["duration"])>=ad-0.15
subprocess.run(["ffmpeg","-v","error","-i",str(FINAL),"-f","null","-"],check=True,capture_output=True)
print("3D_SAMPLE_FINAL="+str(FINAL))
print("3D_SAMPLE_DURATION="+str(f["format"]["duration"]))
print("3D_SAMPLE_VIDEO=1920x1080 H.264")
print("3D_SAMPLE_AUDIO=AAC 48kHz stereo; Hindi TTS + ducked music + timed scene SFX")
print("3D_SAMPLE_AUDIO_QC="+json.dumps(audio_qc))
print("3D_SAMPLE_SFX_EVENTS="+str(len(sfx_events)))
print("3D_SAMPLE_MUSIC_CONTINUITY=PASS; max_silence="+str(round(long_silence,3))+"s")
print("3D_SAMPLE_DECODE=PASS")
