import asyncio
import json
import subprocess
from pathlib import Path
import edge_tts

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-qa-3d"
VIDEO=OUT/"cozyclay-finance-3d-silent.mp4"
VOICE=OUT/"hindi-narration.mp3"
FINAL=OUT/"hindi-finance-3d-sample.mp4"
TEXT="खर्च सोचकर करें। बचत पहले रखें। छोटी बचत, समय के साथ बड़ी बनती है।"
async def main():
    await edge_tts.Communicate(TEXT,"hi-IN-MadhurNeural",rate="+8%",volume="+0%",pitch="+0Hz").save(str(VOICE))
asyncio.run(main())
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
subprocess.run(["ffmpeg","-y","-i",str(VIDEO),"-i",str(VOICE),"-vf",f"tpad=stop_mode=clone:stop_duration={pad:.3f}","-filter:a","highpass=f=80,lowpass=f=14500,loudnorm=I=-16:TP=-1.5:LRA=11","-c:v","libx264","-preset","veryfast","-crf","18","-r","30","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-ar","48000","-ac","2","-shortest",str(FINAL)],check=True,capture_output=True)
f=probe(FINAL)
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
print("3D_SAMPLE_AUDIO=AAC 48kHz stereo; Hindi TTS")
print("3D_SAMPLE_DECODE=PASS")
