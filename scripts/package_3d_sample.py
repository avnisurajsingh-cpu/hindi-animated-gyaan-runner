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
TEXT="पैसा सिर्फ कमाना काफी नहीं, उसे सही जगह बचाना और बढ़ाना भी जरूरी है। छोटी बचत, नियमित निवेश की समझ और समय का साथ मिलकर लंबी अवधि में बड़ा फर्क ला सकते हैं। आज से अपने खर्च लिखिए और बचत को पहली प्राथमिकता बनाइए।"
async def main():
    await edge_tts.Communicate(TEXT,"hi-IN-MadhurNeural",rate="+8%",volume="+0%",pitch="+0Hz").save(str(VOICE))
asyncio.run(main())
def probe(path):
    p=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_name,width,height,sample_rate,channels","-of","json",str(path)],check=True,capture_output=True,text=True)
    return json.loads(p.stdout)
if not VIDEO.is_file() or VIDEO.stat().st_size<10000:
    raise SystemExit("CozyClay 3D silent MP4 missing or too small")
v=probe(VIDEO)
vs=next(s for s in v["streams"] if s.get("codec_name")=="h264")
assert (vs["width"],vs["height"])==(1920,1080),vs
duration=float(v["format"]["duration"])
a=probe(VOICE)
ad=float(a["format"]["duration"])
if ad>duration:
    raise SystemExit(f"Hindi narration ({ad:.2f}s) exceeds 3D video ({duration:.2f}s)")
subprocess.run(["ffmpeg","-y","-i",str(VIDEO),"-i",str(VOICE),"-filter:a","highpass=f=80,lowpass=f=14500,loudnorm=I=-16:TP=-1.5:LRA=11","-c:v","copy","-c:a","aac","-b:a","192k","-ar","48000","-ac","2","-shortest",str(FINAL)],check=True,capture_output=True)
f=probe(FINAL)
assert any(s.get("codec_name")=="h264" for s in f["streams"])
audio=next(s for s in f["streams"] if s.get("codec_name")=="aac")
assert audio.get("sample_rate")=="48000" and audio.get("channels")==2,audio
assert float(f["format"]["duration"])>=ad-0.15
subprocess.run(["ffmpeg","-v","error","-i",str(FINAL),"-f","null","-"],check=True,capture_output=True)
print("3D_SAMPLE_FINAL="+str(FINAL))
print("3D_SAMPLE_DURATION="+str(f["format"]["duration"]))
print("3D_SAMPLE_VIDEO=1920x1080 H.264")
print("3D_SAMPLE_AUDIO=AAC 48kHz stereo; Hindi TTS")
print("3D_SAMPLE_DECODE=PASS")
