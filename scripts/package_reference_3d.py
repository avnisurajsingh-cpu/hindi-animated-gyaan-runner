from pathlib import Path
import json, subprocess, sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audio_pipeline import generate_original_music_bed, generate_original_sfx, mix_video_audio, audio_quality_check
OUT=ROOT/"reference-3d"
silent=OUT/"reference-3d-silent.mp4"
final=OUT/"reference-3d-remake.mp4"
if not silent.is_file() or silent.stat().st_size<10000: raise SystemExit("3D render missing")
music=generate_original_music_bed(OUT/"original-comedy-bed.wav",duration_seconds=24)
events=[]
for i,cat in enumerate(("steps","success","warning","success")):
    p=generate_original_sfx(cat,OUT/f"cue-{i}.wav")
    events.append({"path":str(p),"offset_seconds":2.0+i*4.5,"gain":0.22,"category":cat})
mix_video_audio(silent,final,music_path=music,sfx_events=events,music_gain=.24)
q=audio_quality_check(final)
if not q.get("passed"): raise SystemExit("Audio quality verification failed: "+json.dumps(q))
subprocess.run(["ffmpeg","-v","error","-i",str(final),"-f","null","-"],check=True,capture_output=True)
print("REFERENCE_3D_FINAL="+str(final))
print("REFERENCE_3D_AUDIO_QC="+json.dumps(q))
print("REFERENCE_3D_SOUND=original music bed + 4 timed SFX cues")
