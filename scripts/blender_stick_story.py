"""Free Blender 3D stick-story renderer prototype.

Run:
  blender -b -t 2 --python scripts/blender_stick_story.py -- \
    --output-dir artifacts/blender-story --action walk --seconds 5
"""
from __future__ import annotations
import argparse, math, sys, subprocess, json, hashlib, time, shutil, os
from pathlib import Path
import bpy
from mathutils import Vector

FPS = 30


def load_quality_profile():
    """Read the latest Telegram review tags saved by the production pipeline."""
    history_path = Path(__file__).resolve().parents[1] / "data" / "quality_improvement_history.json"
    issues = []
    if history_path.is_file():
        try:
            payload = json.loads(history_path.read_text(encoding="utf-8"))
            records = payload.get("records", []) if isinstance(payload, dict) else []
            for record in reversed(records[-5:]):
                feedback = record.get("quality_feedback", {})
                tags = feedback.get("issues", []) if isinstance(feedback, dict) else []
                if isinstance(tags, list):
                    issues.extend(str(tag).strip().lower() for tag in tags)
        except (OSError, ValueError, TypeError):
            print("QUALITY_HISTORY_READ=FAILED; using baseline 3D profile")
    return {"enhanced_3d": os.getenv("FORCE_3D_QUALITY_PROFILE", "").strip() == "1" or "3d_quality" in issues}


def frame_cache_signature(action, seconds, portrait, ci_preview, quality_profile):
    script_bytes = Path(__file__).read_bytes()
    history_path = Path(__file__).resolve().parents[1] / "data" / "quality_improvement_history.json"
    history_bytes = history_path.read_bytes() if history_path.is_file() else b""
    config = json.dumps({
        "action": action, "seconds": seconds, "portrait": portrait,
        "ci_preview": ci_preview, "quality_profile": quality_profile,
    }, sort_keys=True).encode("utf-8")
    return hashlib.sha256(script_bytes + history_bytes + config).hexdigest()

def mat(name, color, roughness=.55, metallic=0.0, emission=0.0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.use_nodes=True
    p=m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value=(*color,1)
    p.inputs["Roughness"].default_value=roughness
    p.inputs["Metallic"].default_value=metallic
    if emission:
        p.inputs["Emission Color"].default_value=(*color,1)
        p.inputs["Emission Strength"].default_value=emission
    return m

def sphere(name, loc, scale, material, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, location=loc)
    o=bpy.context.object; o.name=name; o.scale=scale; o.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    if parent: o.parent=parent
    return o

def cylinder_between(name, a, b, radius, material, parent=None, vertices=16):
    mid=(Vector(a)+Vector(b))/2; vec=Vector(b)-Vector(a)
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=vec.length, location=mid)
    o=bpy.context.object; o.name=name; o.rotation_mode="QUATERNION"
    o.rotation_quaternion=vec.to_track_quat("Z","Y"); o.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    if parent: o.parent=parent
    bevel=o.modifiers.new("Soft rounded edges","BEVEL"); bevel.width=radius*.42; bevel.segments=3
    o.modifiers.new("Weighted corner normals","WEIGHTED_NORMAL")
    return o

def key_rotation(obj, frames):
    for frame, angle in frames:
        obj.rotation_euler[1]=angle
        obj.keyframe_insert(data_path="rotation_euler", index=1, frame=frame)

def make_character(mats, action, end):
    root=bpy.data.objects.new("Story_Stickman_ROOT",None); bpy.context.collection.objects.link(root)
    skin=mats["skin"]; ink=mats["ink"]; shirt=mats["shirt"]; pants=mats["pants"]
    # Slightly dimensional, rounded stylized figure; no flat SVG cutout.
    torso=sphere("Torso",(0,0,1.48),(.34,.22,.53),shirt,root)
    pelvis=sphere("Pelvis",(0,0,1.02),(.29,.2,.22),pants,root)
    head=sphere("Head",(0,-.015,2.22),(.43,.36,.43),skin,root)
    sphere("Hair",(0,.015,2.48),(.43,.36,.19),ink,root)
    for side in (-1,1):
        sphere("Eye",(side*.15,-.34,2.27),(.045,.035,.065),ink,root)
        sphere("Ear",(side*.42,0,2.2),(.09,.08,.13),skin,root)
    # Smile curve as a small dark arc.
    bpy.ops.curve.primitive_bezier_curve_add(radius=1, location=(0,-.355,2.08))
    smile=bpy.context.object; smile.name="Friendly_Smile"; smile.scale=(.13,.035,.055); smile.data.bevel_depth=.012
    smile.data.materials.append(ink); smile.parent=root
    # Shoulder/hip pivots make limbs rotate through actual 3D arcs.
    limbs={}
    for side,label in [(-1,"L"),(1,"R")]:
        shoulder=bpy.data.objects.new("Shoulder_"+label,None); bpy.context.collection.objects.link(shoulder)
        shoulder.parent=root; shoulder.location=(side*.29,0,1.82)
        upper=cylinder_between("UpperArm_"+label,(0,0,0),(side*.02,0,-.43),.085,skin,shoulder)
        elbow=sphere("Elbow_"+label,(side*.02,0,-.43),(.09,.09,.09),skin,shoulder)
        lower=cylinder_between("Forearm_"+label,(side*.02,0,-.43),(side*.04,-.01,-.78),.07,skin,shoulder)
        hand=sphere("Hand_"+label,(side*.04,-.01,-.8),(.11,.09,.12),skin,shoulder)
        limbs["arm_"+label]=shoulder
        hip=bpy.data.objects.new("Hip_"+label,None); bpy.context.collection.objects.link(hip)
        hip.parent=root; hip.location=(side*.16,0,.98)
        thigh=cylinder_between("Thigh_"+label,(0,0,0),(0,0,-.43),.105,pants,hip)
        knee=sphere("Knee_"+label,(0,0,-.43),(.105,.11,.1),pants,hip)
        shin=cylinder_between("Shin_"+label,(0,0,-.43),(0,-.015,-.83),.075,pants,hip)
        foot=sphere("Shoe_"+label,(0,-.11,-.88),(.17,.25,.1),ink,hip)
        limbs["leg_"+label]=hip
    # Grounded walk cycle with opposite arm swing and subtle body bounce.
    if action in ("walk","approach","demo"):
        for i in range(3):
            f=1+i*end//3
            phase=2*math.pi*i/3
            key_rotation(limbs["leg_L"],[(f,.48*math.sin(phase))])
            key_rotation(limbs["leg_R"],[(f,.48*math.sin(phase+math.pi))])
            key_rotation(limbs["arm_L"],[(f,.36*math.sin(phase+math.pi))])
            key_rotation(limbs["arm_R"],[(f,.36*math.sin(phase))])
        for f,z in [(1,0),(end//4,.055),(end//2,0),(3*end//4,.055),(end,0)]:
            root.location.z=z; root.keyframe_insert("location",index=2,frame=f)
        root.location.x=-1.8; root.keyframe_insert("location",index=0,frame=1)
        root.location.x=.65; root.keyframe_insert("location",index=0,frame=end)
    elif action=="talk":
        for side,label in [(-1,"L"),(1,"R")]:
            key_rotation(limbs["arm_"+label],[(1,.15*side),(end//2,-.65*side),(end,.15*side)])
    elif action=="surprise":
        for label in ("L","R"):
            key_rotation(limbs["arm_"+label],[(1,0),(end//3,-1.35),(end, -1.15)])
        for f,s in [(1,1),(end//2,1.12),(end,1)]:
            head.scale=(s,s,s); head.keyframe_insert("scale",frame=f)
    return root

def make_set(m, enhanced=False):
    floor=mat("Midnight teal floor",(.018,.09,.12),.42 if enhanced else .8)
    wall=mat("Deep blue studio",(.012,.035,.075),.9)
    gold=mat("Warm gold",(.95,.52,.08),.2 if enhanced else .28,.82 if enhanced else .65)
    green=mat("Savings green",(.05,.68,.34),.24 if enhanced else .3,.35 if enhanced else .25)
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0,0,-.08)); bpy.context.object.data.materials.append(floor)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0,2,3), scale=(12,.2,7))
    bpy.context.object.data.materials.append(wall)
    # Large stylized bank-vault ring and floating coins create depth and readable story context.
    bpy.ops.mesh.primitive_torus_add(major_radius=1.25,minor_radius=.12,major_segments=64,minor_segments=16,location=(1.9,1.25,2.55),rotation=(math.pi/2,0,0))
    bpy.context.object.data.materials.append(gold)
    for i in range(7):
        x=-2.7+i*.48
        bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=.19,depth=.07,location=(x,.2,.18+i*.045),rotation=(math.pi/2,0,0))
        c=bpy.context.object; c.name="Gold_Coin"; c.data.materials.append(gold)
        b=c.modifiers.new("Coin bevel","BEVEL"); b.width=.025; b.segments=3
        c.modifiers.new("Coin normals","WEIGHTED_NORMAL")
    # Glowing savings icon.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24,ring_count=12,radius=.24,location=(2.1,.9,2.55))
    bpy.context.object.data.materials.append(green)

def setup_camera(end, portrait, enhanced=False):
    bpy.ops.object.camera_add(location=(0,-10,3.05)); cam=bpy.context.object
    bpy.context.scene.camera=cam; cam.data.lens=52 if enhanced else 48
    for f,loc,target in [(1,(0,-10,3.05),(0,0,1.35)),(end,(.7,-8.7,2.9),(.35,0,1.4))]:
        cam.location=loc; cam.rotation_euler=(Vector(target)-cam.location).to_track_quat("-Z","Y").to_euler()
        cam.keyframe_insert("location",frame=f); cam.keyframe_insert("rotation_euler",frame=f)
    cam.data.dof.use_dof=True; cam.data.dof.focus_distance=10; cam.data.dof.aperture_fstop=4.2 if enhanced else 5.6

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--output-dir",required=True); ap.add_argument("--action",choices=["walk","talk","surprise","approach","demo"],default="demo")
    ap.add_argument("--seconds",type=int,default=5); ap.add_argument("--portrait",action="store_true")
    ap.add_argument("--ci-preview",action="store_true",help="Render a tiny 3-frame CI smoke preview")
    args=ap.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    out=Path(args.output_dir); out.mkdir(parents=True,exist_ok=True)
    quality_profile = load_quality_profile()
    (out/"quality_profile.json").write_text(
        json.dumps(quality_profile, indent=2), encoding="utf-8"
    )
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    mats={"skin":mat("Warm skin",(.93,.62,.39),.65),"ink":mat("Deep charcoal",(.018,.024,.032),.5),
          "shirt":mat("Electric blue jacket",(.035,.24,.82),.36),"pants":mat("Charcoal trousers",(.045,.065,.09),.65)}
    enhanced_3d = quality_profile["enhanced_3d"]
    print("QUALITY_PROFILE_3D_ENHANCED=" + ("1" if enhanced_3d else "0"))
    make_set(mats, enhanced=enhanced_3d)
    make_character(mats,args.action,args.seconds*FPS)
    setup_camera(args.seconds*FPS,args.portrait,enhanced=enhanced_3d)
    scene=bpy.context.scene; scene.render.engine="BLENDER_EEVEE"
    scene.render.resolution_x=1080 if args.portrait else 1920
    scene.render.resolution_y=1920 if args.portrait else 1080
    scene.render.resolution_percentage=15 if args.ci_preview else 100
    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = 8 if args.ci_preview else (64 if enhanced_3d else 32)
    if hasattr(scene.render, "use_persistent_data"):
        scene.render.use_persistent_data = True
    scene.render.fps=FPS; scene.frame_start=1
    scene.frame_end=3 if args.ci_preview else args.seconds*FPS
    scene.render.image_settings.file_format="PNG"; scene.render.film_transparent=False
    scene.world.color=(.018,.025,.05)
    bpy.ops.object.light_add(type="AREA",location=(-4,-4,7)); key=bpy.context.object; key.data.energy=1850 if enhanced_3d else 1500; key.data.shape="DISK"; key.data.size=5
    bpy.ops.object.light_add(type="AREA",location=(4,1,5)); rim=bpy.context.object; rim.data.energy=1150 if enhanced_3d else 900; rim.data.color=(.12,.38,1); rim.data.size=4
    if enhanced_3d:
        bpy.ops.object.light_add(type="AREA", location=(0,-4,4.2))
        fill=bpy.context.object; fill.name="Quality_Fill_Light"
        fill.data.energy=520; fill.data.color=(.48,.68,1); fill.data.size=6
    scene.view_settings.view_transform="AgX"
    # Blender 5 removed FFMPEG from ImageFormatSettings; render PNG frames and encode externally.
    frames=out/"frames"; frames.mkdir(parents=True,exist_ok=True)
    scene.render.image_settings.file_format="PNG"
    signature = frame_cache_signature(args.action, args.seconds, args.portrait, args.ci_preview, quality_profile)
    manifest = frames/"render_manifest.json"
    cached_signature = manifest.read_text(encoding="utf-8").strip() if manifest.is_file() else ""
    if cached_signature != signature:
        for stale in frames.glob("frame_*.png"):
            stale.unlink(missing_ok=True)
    manifest.write_text(signature, encoding="utf-8")
    scene.render.use_file_extension = False
    rendered_frames = 0
    cache_hits = 0
    render_started = time.monotonic()
    # Reuse only frames with an identical script, action, output profile and review-history signature.
    for frame_number in range(scene.frame_start, scene.frame_end + 1):
        frame_path = frames/f"frame_{frame_number:04d}.png"
        if frame_path.is_file() and frame_path.stat().st_size > 1000:
            cache_hits += 1
            continue
        scene.frame_set(frame_number)
        scene.render.filepath = str(frame_path)
        bpy.ops.render.render(write_still=True)
        if not frame_path.is_file() or frame_path.stat().st_size <= 1000:
            raise RuntimeError("Blender failed to produce frame " + str(frame_number))
        rendered_frames += 1
    print("BLENDER_FRAME_CACHE_HITS=" + str(cache_hits))
    print("BLENDER_FRAMES_RENDERED=" + str(rendered_frames))
    print("BLENDER_FRAME_RENDER_SECONDS=" + str(round(time.monotonic()-render_started, 3)))
    print("NVIDIA_GPU_PROBE=" + ("AVAILABLE" if shutil.which("nvidia-smi") else "NOT_DETECTED"))
    (out/"render_metrics.json").write_text(json.dumps({
        "cache_hits": cache_hits,
        "rendered_frames": rendered_frames,
        "render_seconds": round(time.monotonic()-render_started, 3),
        "nvidia_gpu_probe": "available" if shutil.which("nvidia-smi") else "not_detected",
        "gpu_acceleration_verified": False,
        "scene_cache": "frame_cache_enabled",
    }, indent=2), encoding="utf-8")
    video=out/"stick_story.mp4"
    subprocess.run([
        "ffmpeg","-y","-v","error","-framerate",str(FPS),
        "-i",str(frames/"frame_%04d.png"),
        *(["-vf","tpad=stop_mode=clone:stop_duration=0.9","-r",str(FPS),"-t","1"] if args.ci_preview else []),
        "-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-movflags","+faststart",str(video)
    ],check=True)
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(video),"-frames:v","1",str(out/"preview.png")],check=True)
    print("STICK_STORY_RENDER_COMPLETE=1")
    print("VIDEO="+str(out/"stick_story.mp4"))
    print("PREVIEW="+str(out/"preview.png"))

if __name__=="__main__":
    main()
