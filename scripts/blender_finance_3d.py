"""Procedural, non-rigged 3D finance explainer: three animated shots, 12 seconds, 30 fps."""
import math, os, subprocess
from pathlib import Path
import bpy
from mathutils import Vector

ROOT=Path(os.environ.get("GITHUB_WORKSPACE", Path(__file__).resolve().parents[1]))
OUT=ROOT/"visual-qa-3d"
FRAMES=OUT/"blender-frames"
OUT.mkdir(parents=True,exist_ok=True)
if FRAMES.exists():
    import shutil; shutil.rmtree(FRAMES)
FRAMES.mkdir(parents=True)
W,H,FPS=1920,1080,30
RENDER_FPS=15  # render half the temporal samples, then motion-interpolate to delivery 30 fps
SHOT_SECONDS=4
TOTAL=SHOT_SECONDS*3
GOLD=(0.72,0.38,0.045,1)
DARK=(0.018,0.035,0.075,1)
GREEN=(0.08,0.52,0.30,1)
WHITE=(0.82,0.88,0.94,1)
BLUE=(0.06,0.22,0.42,1)

def mat(name,color,metal=0.0,rough=0.35,alpha=1.0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*color[:3],alpha)
    m.use_nodes=True; bs=m.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value=(*color[:3],alpha)
    bs.inputs["Metallic"].default_value=metal; bs.inputs["Roughness"].default_value=rough
    if alpha<1:
        bs.inputs["Alpha"].default_value=alpha
        if hasattr(m,"surface_render_method"): m.surface_render_method="DITHERED"
        elif hasattr(m,"blend_method"): m.blend_method="BLEND"
    return m
gold=mat("Brushed gold",GOLD,0.78,0.23)
green=mat("Growth green",GREEN,0.28,0.26)
navy=mat("Deep navy",DARK,0.12,0.42)
paper=mat("Warm ivory",(0.88,0.83,0.68,1),0,0.68)
ink=mat("Ink blue",BLUE,0.08,0.32)
silver=mat("Cool silver",(0.48,0.61,0.72,1),0.75,0.22)
glass=mat("Jar glass",(0.22,0.55,0.72,1),0.15,0.12,0.24)
def reset():
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    for datablocks in (bpy.data.meshes,bpy.data.curves,bpy.data.materials):
        pass
def cube(name,loc,scale,material,bevel=0.08):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc); o=bpy.context.object; o.name=name
    o.dimensions=scale; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    o.data.materials.append(material)
    if bevel:
        mod=o.modifiers.new("Soft manufactured edges","BEVEL"); mod.width=bevel; mod.segments=3
        o.modifiers.new("Weighted corner normals","WEIGHTED_NORMAL")
    return o
def cyl(name,loc,radius,depth,material,vertices=64):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=loc)
    o=bpy.context.object; o.name=name; o.data.materials.append(material)
    bevel=o.modifiers.new("Machined edge","BEVEL"); bevel.width=min(0.035,depth*0.12); bevel.segments=3
    o.modifiers.new("Weighted normals","WEIGHTED_NORMAL")
    return o
def text_obj(body,loc,size,material):
    bpy.ops.object.text_add(location=loc, rotation=(math.radians(90),0,0))
    o=bpy.context.object; o.name="Typography: "+body; o.data.body=body; o.data.size=size
    devanagari=Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf")
    if devanagari.is_file():
        try: o.data.font=bpy.data.fonts.load(str(devanagari), check_existing=True)
        except TypeError: o.data.font=bpy.data.fonts.load(str(devanagari))
    o.data.extrude=0.008; o.data.bevel_depth=0.002; o.data.materials.append(material)
    return o
def animate(o,frame,loc=None,rot=None,scale=None):
    bpy.context.scene.frame_set(frame)
    if loc is not None: o.location=loc; o.keyframe_insert(data_path="location",frame=frame)
    if rot is not None: o.rotation_euler=rot; o.keyframe_insert(data_path="rotation_euler",frame=frame)
    if scale is not None: o.scale=scale; o.keyframe_insert(data_path="scale",frame=frame)
def setup_camera(loc,target,lens=52):
    bpy.ops.object.camera_add(location=loc); cam=bpy.context.object
    cam.name="Cinematic camera"; cam.data.lens=lens
    cam.rotation_euler=(Vector(target)-cam.location).to_track_quat("-Z","Y").to_euler()
    bpy.context.scene.camera=cam
    cam.data.dof.use_dof=False
    return cam
def lighting():
    bpy.ops.object.light_add(type="AREA", location=(0,-4,7)); key=bpy.context.object
    key.data.energy=1500; key.data.shape="DISK"; key.data.size=6
    bpy.ops.object.light_add(type="AREA", location=(4,2,4)); rim=bpy.context.object
    rim.data.energy=1100; rim.data.color=(0.32,0.58,1.0); rim.data.size=5
    bpy.ops.object.light_add(type="AREA", location=(-4,-1,2)); fill=bpy.context.object
    fill.data.energy=650; fill.data.size=4
def world_and_floor():
    scene=bpy.context.scene
    scene.render.engine="BLENDER_EEVEE"
    scene.world.color=(0.025,0.025,0.025)
    cube("Seamless studio floor",(0,0,-0.22),(18,14,0.4),navy,0.18)
    lighting()
def scene_common(frame_start):
    s=bpy.context.scene; s.frame_start=1; s.frame_end=SHOT_SECONDS*FPS
    s.render.resolution_x=W; s.render.resolution_y=H; s.render.resolution_percentage=50
    # GitHub-hosted CPU runners use software EGL; cap EEVEE temporal samples to keep renders tractable.
    eevee=getattr(s,"eevee",None)
    if eevee is not None:
        if hasattr(eevee,"taa_render_samples"): eevee.taa_render_samples=4
        if hasattr(eevee,"taa_samples"): eevee.taa_samples=4
        if hasattr(eevee,"use_raytracing"): eevee.use_raytracing=False
    s.render.fps=FPS; s.render.image_settings.file_format="PNG"
    s.render.image_settings.color_mode="RGBA"
    s.view_settings.view_transform="AgX"
    s.render.filepath=str(FRAMES/f"frame_{frame_start:04d}_")
    s.render.image_settings.color_mode="RGB"
    return s
def shot_one():
    reset(); s=bpy.context.scene; world_and_floor()
    # Savings jar: thick glass cylinder, open top, with a distinct rim and base.
    jar=cyl("Transparent savings jar",(0,0,1.35),0.92,2.2,glass)
    jar.scale.x=0.78; jar.scale.y=0.78
    cyl("Jar bottom",(0,0,0.28),0.73,0.12,silver)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.70,minor_radius=0.075,major_segments=64,minor_segments=16,location=(0,0,2.48))
    bpy.context.object.data.materials.append(glass)
    for i in range(7):
        coin=cyl(f"Falling coin {i+1}",(-1.8+(i%3)*0.52,-0.1,3.8+(i//3)*0.5),0.28,0.075,gold,48)
        coin.rotation_euler=(math.radians(90),0,0)
        animate(coin,1,loc=coin.location.copy(),rot=coin.rotation_euler.copy())
        animate(coin,45,loc=(coin.location.x*0.55,-0.1,1.4+(i%3)*0.16),rot=(math.radians(90),0,math.radians(160)))
        animate(coin,95,loc=(coin.location.x*0.3,0,0.55+(i%3)*0.12),rot=(math.radians(90),0,math.radians(360)))
    text_obj("पहले बचत करें",( -2.55,-0.08,3.0),0.43,paper)
    cam=setup_camera((4.5,-9,5.1),(0,0,1.35),48)
    animate(cam,1,loc=(5.2,-10,5.5)); animate(cam,120,loc=(3.9,-8.2,4.6))
    scene_common(1)
def shot_two():
    reset(); world_and_floor()
    book=cube("Open budget ledger",(0,0,0.12),(3.8,2.3,0.25),paper,0.12)
    cube("Ledger spine",(0,0,0.28),(0.12,2.25,0.12),gold,0.035)
    for row in range(4):
        cube(f"Budget writing line {row}",(-0.7,-0.68+row*0.38,0.27),(1.5,0.025,0.018),ink,0.005)
    for i in range(3):
        cube(f"Budget category {i}",(0.48,-0.66+i*0.42,0.30),(0.42,0.18,0.035),green if i==0 else silver,0.025)
    pen=cyl("Fountain pen",(1.8,-0.1,0.55),0.075,2.1,ink,32); pen.rotation_euler=(0,math.radians(90),math.radians(18))
    cash=cube("Cash bundle",(-2.25,-0.2,0.42),(0.9,0.55,0.2),green,0.05)
    for j in range(4):
        stripe=cube(f"Cash band {j}",(-2.25,-0.2,0.54+j*0.018),(0.92,0.07,0.012),gold,0.008)
        animate(stripe,1,loc=(-3.5,-0.2,0.54+j*0.018))
        animate(stripe,70,loc=(-2.25,-0.2,0.54+j*0.018))
    animate(cash,1,loc=(-3.5,-0.2,0.42)); animate(cash,70,loc=(-2.25,-0.2,0.42))
    text_obj("खर्च की योजना बनाएं",(-1.65,-1.18,0.48),0.28,ink)
    cam=setup_camera((0,-6.8,7.5),(0,0,0.25),48)
    animate(cam,1,loc=(-1.0,-7.5,7.2)); animate(cam,120,loc=(0.5,-6.1,6.1))
    scene_common(121)
def shot_three():
    reset(); world_and_floor()
    # Three dimensional bars grow sequentially; coin rises above the final bar.
    for i,(x,h) in enumerate([(-1.55,0.85),(-0.52,1.45),(0.52,2.15),(1.56,3.0)]):
        bar=cube(f"Growth bar {i+1}",(x,0,h/2+0.05),(0.72,0.82,h),green if i==3 else silver,0.07)
        animate(bar,1,scale=(1,1,0.03)); animate(bar,22+i*18,scale=(1,1,1))
        animate(bar,35+i*18,scale=(1,1,1))
    baseline=cube("Chart baseline",(0,0,-0.02),(4.6,1.05,0.12),ink,0.04)
    coin=cyl("Rising golden reward",(1.56,-0.08,3.5),0.36,0.12,gold,64)
    animate(coin,1,loc=(1.56,-0.08,0.7)); animate(coin,105,loc=(1.56,-0.08,3.75),rot=(0,0,math.radians(360)))
    text_obj("छोटी बचत, बड़ा भविष्य",(-2.55,-0.9,3.55),0.25,paper)
    cam=setup_camera((4.5,-9,5.3),(0,0,1.35),48)
    animate(cam,1,loc=(5.1,-10,5.4)); animate(cam,120,loc=(3.5,-8,4.7))
    scene_common(241)

def main():
    shot_builders=[shot_one,shot_two,shot_three]
    for idx,build in enumerate(shot_builders):
        build()
        s=bpy.context.scene
        for frame in range(1,SHOT_SECONDS*RENDER_FPS+1):
            source_frame=1+(frame-1)*(FPS//RENDER_FPS)
            s.frame_set(source_frame)
            s.render.filepath=str(FRAMES/f"frame_{idx*SHOT_SECONDS*RENDER_FPS+frame:04d}.png")
            bpy.ops.render.render(write_still=True)
        # Save a representative frame for independent human visual review.
        s.frame_set(1+(SHOT_SECONDS*RENDER_FPS//2-1)*(FPS//RENDER_FPS))
        s.render.filepath=str(OUT/f"blender-shot-{idx+1:02d}.png")
        bpy.ops.render.render(write_still=True)
    silent=OUT/"cozyclay-finance-3d-silent.mp4"
    subprocess.run(["ffmpeg","-y","-framerate",str(RENDER_FPS),"-i",str(FRAMES/"frame_%04d.png"),
      "-vf",f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir,scale=1920:1080:flags=lanczos",
      "-c:v","libx264","-preset","veryfast","-crf","17","-pix_fmt","yuv420p","-r",str(FPS),str(silent)],check=True)
    # Contact sheet for human QA; this is evidence, not an automated visual-quality claim.
    subprocess.run(["ffmpeg","-y","-i",str(OUT/"blender-shot-01.png"),"-i",str(OUT/"blender-shot-02.png"),
      "-i",str(OUT/"blender-shot-03.png"),"-filter_complex","[0:v]scale=640:360[a];[1:v]scale=640:360[b];[2:v]scale=640:360[c];[a][b][c]hstack=inputs=3[out]",
      "-map","[out]","-frames:v","1",str(OUT/"cozyclay-3d-scene.png")],check=True)
    print(f"BLENDER_3D_RENDER=PASS; shots=3; duration={TOTAL}s; fps={FPS}; resolution={W}x{H}")
    print("ANIMATED_ELEMENTS=coins_falling,cash_sliding,growth_bars_scaling,coin_rising,camera_moves")
if __name__=="__main__": main()
