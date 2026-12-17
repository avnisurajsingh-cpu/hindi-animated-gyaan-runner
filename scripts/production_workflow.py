"""Build a reviewable storyboard, scene-timed Hindi VO, and per-beat visual QA evidence."""
import asyncio, json, subprocess
from pathlib import Path
import edge_tts

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-qa-3d"
VIDEO=OUT/"cozyclay-finance-3d-silent.mp4"
VOICE=OUT/"hindi-narration.mp3"
PLAN=OUT/"storyboard.json"
BEATS=[
 {"id":"01-hook","title":"Pehle khud ko pay karo","text":"कमाई आते ही बचत का हिस्सा अलग रखें।","visual":"Savings jar and coins; establish the money-saving idea."},
 {"id":"02-action","title":"Kharch par control","text":"ज़रूरी खर्च लिखें और गैर-ज़रूरी खर्च पहचानें।","visual":"Cash stack and budget ledger; communicate planned spending."},
 {"id":"03-payoff","title":"Chhoti bachat, bada asar","text":"छोटी बचत भी समय के साथ बड़ी बन सकती है।","visual":"Rising growth bars; communicate gradual compounding."}
]
def run(args):
 result=subprocess.run(args,check=True,capture_output=True,text=True)
 return result.stdout+"\n"+result.stderr
def probe_duration(path):
 data=json.loads(run(["ffprobe","-v","error","-show_entries","format=duration","-of","json",str(path)]))
 return float(data["format"]["duration"])
async def main():
 OUT.mkdir(parents=True,exist_ok=True)
 if not VIDEO.is_file(): raise SystemExit("3D render missing; cannot plan or QA")
 duration=probe_duration(VIDEO)
 # The current CozyClay export is one continuous camera shot. Beat boundaries are editorial
 # review markers, not claims of separate rendered cuts.
 cuts=[0.0,duration/3,duration*2/3,duration]
 segments=[]
 for i,beat in enumerate(BEATS):
  path=OUT/f"vo-{i+1:02d}.mp3"
  await edge_tts.Communicate(beat["text"],"hi-IN-MadhurNeural",rate="+5%").save(str(path))
  segments.append(path)
 # Place each narration segment at its storyboard beat boundary.
 inputs=[]
 filters=[]
 labels=[]
 for i,(path,start,end) in enumerate(zip(segments,cuts[:-1],cuts[1:])):
  segdur=probe_duration(path)
  target=max(0.5,(end-start)*0.88)
  tempo=max(1.0,segdur/target)
  if tempo>1.8:
   raise SystemExit(f"VO line {BEATS[i]['id']} too long for its beat ({segdur:.2f}s); shorten script")
  label=f"v{i}"
  delay_ms=int(start*1000)
  filters.append(f"[{i}:a]atempo={tempo:.4f},adelay={delay_ms}|{delay_ms}[{label}]")
  labels.append(f"[{label}]")
  inputs += ["-i",str(path)]
 graph=";".join(filters+["".join(labels)+f"amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.95[out]"])
 cmd=["ffmpeg","-y"]+inputs+["-filter_complex",graph,"-map","[out]","-c:a","libmp3lame","-q:a","3",str(VOICE)]
 run(cmd)
 plan={"format":"storyboard-v1","render_duration_seconds":round(duration,3),"render_structure":"single continuous 3D camera shot; beat markers are editorial QA sections","beats":[]}
 for i,beat in enumerate(BEATS):
  start,end=cuts[i],cuts[i+1]
  frame=OUT/f"beat-{i+1:02d}.jpg"
  run(["ffmpeg","-y","-ss",f"{(start+end)/2:.3f}","-i",str(VIDEO),"-frames:v","1","-q:v","2",str(frame)])
  stats=run(["ffmpeg","-hide_banner","-i",str(frame),"-vf","signalstats,metadata=print","-frames:v","1","-f","null","-"])
  import re
  match=re.search(r"lavfi.signalstats.YAVG=([0-9.]+)",stats)
  yavg=float(match.group(1)) if match else None
  if yavg is None or yavg<8: raise SystemExit(f"Visual QA failed: dark/empty beat {beat['id']} (YAVG={yavg})")
  plan["beats"].append({**beat,"start_seconds":round(start,3),"end_seconds":round(end,3),"qa_frame":frame.name,"mean_luma":round(yavg,2),"visual_check":"non-black frame"})
 PLAN.write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding="utf-8")
 print("STORYBOARD=PASS; beats=3; structure=single continuous shot")
 print("SCENE_FRAME_QA=PASS; sampled_frames=3")
 print("SEGMENTED_HINDI_VO=PASS; voice_segments=3")
asyncio.run(main())
