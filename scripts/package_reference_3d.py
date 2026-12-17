from pathlib import Path
import json, subprocess, sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from audio_pipeline import generate_original_music_bed, generate_original_sfx, mix_video_audio, audio_quality_check
OUT=ROOT/"reference-3d"
silent=OUT/"reference-3d-silent.mp4"
narrated=OUT/"reference-3d-narrated.mp4"
final=OUT/"reference-3d-remake.mp4"
if not silent.is_file() or silent.stat().st_size<10000:
    raise SystemExit("3D render missing")

# New Hindi story: the fisherman warns the visitor about the incoming tide.
narration=("समुद्र किनारे मछुआरा आराम से मछली पकड़ रहा था। "
           "तभी एक रईस आदमी अपनी चमचमाती कार लेकर बीच पर आ गया। "
           "उसने पूछा, भाई, यहाँ पार्किंग मिलेगी? "
           "मछुआरा बोला, मिल तो जाएगी... लेकिन ज्वार आने से पहले कार निकाल लेना! "
           "तभी तेज़ लहर कार की तरफ बढ़ी। "
           "रईस घबरा गया। मछुआरा मुस्कुराया, भाई, मछली पकड़ो... मुसीबत नहीं!")
voice=OUT/"hindi-story-voice.mp3"
subprocess.run(["edge-tts","--voice","hi-IN-MadhurNeural","--text",narration,"--write-media",str(voice)],check=True,timeout=180)
subprocess.run(["ffmpeg","-y","-v","error","-i",str(silent),"-i",str(voice),
    "-map","0:v:0","-map","1:a:0","-af","apad=pad_dur=31,atrim=duration=31",
    "-c:v","copy","-c:a","aac","-b:a","160k","-ar","48000","-t","31",str(narrated)],
    check=True,capture_output=True,text=True,timeout=180)

music=generate_original_music_bed(OUT/"original-comedy-bed.wav",duration_seconds=36)
events=[]
for i,cat in enumerate(("steps","success","warning","success")):
    path=generate_original_sfx(cat,OUT/f"cue-{i}.wav")
    events.append({"path":str(path),"offset_seconds":(2.5,9.0,18.5,25.0)[i],"gain":0.22,"category":cat})
mix_video_audio(narrated,final,music_path=music,sfx_events=events,music_gain=.22)
q=audio_quality_check(final)
if not q.get("passed"):
    raise SystemExit("Audio quality verification failed: "+json.dumps(q))
probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_type,codec_name,width,height,avg_frame_rate,sample_rate",
    "-of","json",str(final)],check=True,capture_output=True,text=True,timeout=30)
meta=json.loads(probe.stdout)
video=next(x for x in meta["streams"] if x["codec_type"]=="video")
if (video.get("width"),video.get("height"))!=(1080,1920):
    raise SystemExit("Unexpected final resolution: "+str(video))
if abs(float(meta["format"]["duration"])-31.0)>0.35:
    raise SystemExit("Unexpected final duration: "+meta["format"]["duration"])
print("REFERENCE_3D_FINAL="+str(final))
print("REFERENCE_3D_VIDEO_QC="+json.dumps(video))
print("REFERENCE_3D_AUDIO_QC="+json.dumps(q))
print("REFERENCE_3D_STORY=Hindi narration + original music + 4 timed SFX")
