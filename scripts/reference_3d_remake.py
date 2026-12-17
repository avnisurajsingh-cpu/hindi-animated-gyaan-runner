"""Vertical 3D toy-animation recreation of the supplied seaside comedy reference."""
import math, os, subprocess
from pathlib import Path
import bpy
from mathutils import Vector

ROOT=Path(os.environ.get("GITHUB_WORKSPACE", Path(__file__).resolve().parents[1]))
OUT=ROOT/"reference-3d"
FRAMES=OUT/"frames"
OUT.mkdir(parents=True,exist_ok=True)
if FRAMES.exists():
    import shutil; shutil.rmtree(FRAMES)
FRAMES.mkdir(parents=True)
W,H,FPS,RENDER_FPS=720,1280,30,15
DURATION=31
def mat(n,c,metal=0,rough=.55):
    m=bpy.data.materials.new(n); m.diffuse_color=(*c,1); m.use_nodes=True
    p=m.node_tree.nodes.get("Principled BSDF"); p.inputs["Base Color"].default_value=(*c,1)
    p.inputs["Metallic"].default_value=metal; p.inputs["Roughness"].default_value=rough
    return m
sand=mat("warm beach sand",(0.78,.61,.36)); sea=mat("turquoise ocean",(.015,.29,.42),.12,.24)
sky=mat("soft blue sky",(.22,.57,.78)); black=mat("glossy black car",(.012,.018,.026),.72,.2)
rubber=mat("rubber",(.018,.02,.025)); skin=mat("warm skin",(.78,.48,.30)); shirt=mat("teal shirt",(.03,.42,.43))
pants=mat("ochre trousers",(.65,.39,.12)); suit=mat("charcoal suit",(.055,.075,.11)); white=mat("shirt white",(.88,.88,.82))
hair=mat("dark hair",(.035,.025,.02)); rodmat=mat("fishing rod",(.12,.07,.035)); red=mat("red accent",(.85,.12,.055))
def cube(n,loc,scale,m,bev=.08):
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc); o=bpy.context.object; o.name=n
    o.dimensions=scale; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True); o.data.materials.append(m)
    if bev:
        b=o.modifiers.new("rounded edges","BEVEL"); b.width=bev; b.segments=3
        o.modifiers.new("weighted normals","WEIGHTED_NORMAL")
    return o
def uv(n,loc,scale,m):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24,ring_count=16,location=loc); o=bpy.context.object; o.name=n
    o.scale=scale; o.data.materials.append(m); bpy.ops.object.shade_smooth(); return o
def cyl(n,a,b,r,m,verts=16):
    d=Vector(b)-Vector(a); mid=(Vector(a)+Vector(b))/2
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts,radius=r,depth=d.length,location=mid)
    o=bpy.context.object; o.name=n; o.rotation_euler=d.to_track_quat("Z","Y").to_euler(); o.data.materials.append(m)
    bevel=o.modifiers.new("soft edges","BEVEL"); bevel.width=min(r*.35,.035); bevel.segments=2
    o.modifiers.new("normals","WEIGHTED_NORMAL"); return o
def limb(n,a,b,r,m):
    return cyl(n,a,b,r,m)
def animate(o, f, loc=None, rot=None):
    bpy.context.scene.frame_set(f)
    if loc is not None: o.location=loc; o.keyframe_insert(data_path="location",frame=f)
    if rot is not None: o.rotation_euler=rot; o.keyframe_insert(data_path="rotation_euler",frame=f)
def person(prefix,x,y,z,formal=False):
    top=suit if formal else shirt; bottom=suit if formal else pants
    # friendly stylised 3D human, separate mesh pieces (no rigs/puppets)
    torso=uv(prefix+" torso",(x,y,z+1.02),(.34,.22,.48),top)
    head=uv(prefix+" head",(x,y,z+1.72),(.27,.25,.30),skin)
    uv(prefix+" hair",(x,y-.01,z+1.91),(.28,.25,.14),hair)
    for dx in [-.095,.095]:
        uv(prefix+" eye",(x+dx,y-.235,z+1.76),(.035,.025,.045),white)
        uv(prefix+" pupil",(x+dx,y-.26,z+1.76),(.016,.012,.025),rubber)
    limb(prefix+" left leg",(x-.14,y,z+.7),(x-.18,y,z+.12),.095,bottom)
    limb(prefix+" right leg",(x+.14,y,z+.7),(x+.19,y,z+.12),.095,bottom)
    uv(prefix+" left shoe",(x-.18,y-.07,z+.09),(.16,.23,.08),rubber)
    uv(prefix+" right shoe",(x+.19,y-.07,z+.09),(.16,.23,.08),rubber)
    arm1=limb(prefix+" left arm",(x-.29,y,z+1.28),(x-.48,y-.02,z+.92),.075,top)
    arm2=limb(prefix+" right arm",(x+.29,y,z+1.28),(x+.49,y-.02,z+.98),.075,top)
    uv(prefix+" left hand",(x-.48,y-.02,z+.91),(.09,.09,.09),skin)
    uv(prefix+" right hand",(x+.49,y-.02,z+.98),(.09,.09,.09),skin)
    if formal:
        cube(prefix+" tie",(x,y-.226,z+1.16),(.09,.025,.35),red,.02)
    return torso,head,arm1,arm2
def text3d(body,loc,size,material):
    bpy.ops.object.text_add(location=loc,rotation=(math.radians(90),0,0))
    o=bpy.context.object; o.data.body=body; o.data.size=size; o.data.extrude=.008
    o.data.align_x="CENTER"; o.data.materials.append(material); return o
def main():
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    sc=bpy.context.scene; sc.render.engine="BLENDER_EEVEE"
    sc.eevee.taa_render_samples=4
    sc.render.resolution_x=W; sc.render.resolution_y=H; sc.render.resolution_percentage=67
    sc.render.fps=FPS; sc.render.image_settings.file_format="PNG"; sc.render.image_settings.color_mode="RGB"
    sc.view_settings.view_transform="AgX"
    sc.frame_start=1; sc.frame_end=DURATION*RENDER_FPS
    sc.world.color=(.22,.22,.22)
    # Beach, ocean, horizon and bright clear sky
    cube("sand beach",(0,-1.8,-.42),(24,12,.72),sand,.08)
    cube("wet shoreline",(0,2.8,-.25),(24,2.2,.28),mat("wet reflective sand",(.42,.34,.24),.05,.28),.04)
    cube("ocean",(0,9,-.35),(24,13,.5),sea,.03)
    cube("sky backdrop",(0,15,8),(30,.3,18),sky,.02)
    for i in range(5):
        crest=cube("rolling white wave crest",(0,3.2+i*1.0,-.04),(18,.16,.07),white,.07)
        animate(crest,1,loc=(0,3.2+i*1.0,-.04))
        animate(crest,465,loc=(0,-1.2+i*.45,-.02))
    for i in range(18):
        uv("ocean glint",(-8+(i%6)*3.1,5+(i//6)*1.8,-.06),(.42,.035,.018),white)
    # fishing man seated on a low beach stool, foreground left
    torso,head,arm1,arm2=person("fisherman",-2.35,-2.45,0,False)
    cube("small beach stool",(-2.35,-2.45,.42),(.72,.62,.18),rubber,.08)
    rod=cyl("fishing rod",(-1.9,-2.45,1.22),(1.1,-2.1,3.15),.035,rodmat)
    line=cyl("fishing line",(1.1,-2.1,3.15),(1.25,-2.0,.15),.008,white)
    bob=uv("red fishing bobber",(1.25,-2.0,.1),(.10,.10,.16),red)
    animate(bob,1,loc=(1.25,-2.0,.12)); animate(bob,465,loc=(1.25,-2.0,.35))
    # Black luxury car in middle distance, three-quarter view
    cube("car lower body",(1.15,.15,.62),(3.9,1.72,.76),black,.24)
    cube("car cabin",(1.18,.18,1.2),(2.05,1.42,.82),black,.24)
    glass=mat("smoked blue glass",(.025,.10,.15),.35,.12)
    cube("front windshield",(1.18,-.545,1.22),(1.72,.035,.62),glass,.035)
    cube("rear windshield",(1.18,.905,1.22),(1.72,.035,.62),glass,.035)
    cube("front grille",(1.18,-.735,.52),(.95,.035,.20),rubber,.025)
    for hx in [.0,2.3]:
        uv("LED headlight",(hx,-.76,.72),(.22,.045,.10),white)
        uv("red tail lamp",(hx,1.02,.72),(.16,.04,.09),red)
    for mx in [-.9,3.25]:
        uv("side mirror",(mx,-.08,1.12),(.16,.12,.10),black)
    for x in [-.15,2.45]:
        for y in [-.02,1.02]:
            bpy.ops.mesh.primitive_torus_add(major_radius=.31,minor_radius=.10,major_segments=32,minor_segments=12,location=(x,y,.35),rotation=(math.pi/2,0,0))
            bpy.context.object.data.materials.append(rubber)
            uv("alloy hub",(x,y-.02,.35),(.16,.05,.16),white)
    # suited visitor at right, walking in and gesturing
    visitor=person("suited visitor",3.0,-2.15,0,True)
    for idx,obj in enumerate(visitor[2:]):
        animate(obj,1,rot=obj.rotation_euler.copy())
        animate(obj,232,rot=(obj.rotation_euler.x,obj.rotation_euler.y, obj.rotation_euler.z+(.42 if idx==0 else -.42)))
        animate(obj,465,rot=obj.rotation_euler.copy())
    # Camera: vertical social-video composition, full cast and car
    bpy.ops.object.camera_add(location=(0,-15,6.0)); cam=bpy.context.object
    cam.rotation_euler=(Vector((0,1.1,1.5))-cam.location).to_track_quat("-Z","Y").to_euler()
    cam.data.type="ORTHO"; cam.data.ortho_scale=9.2; sc.camera=cam
    bpy.ops.object.light_add(type="AREA",location=(-4,-6,9)); key=bpy.context.object; key.data.energy=1700; key.data.shape="DISK"; key.data.size=7
    bpy.ops.object.light_add(type="AREA",location=(5,2,6)); fill=bpy.context.object; fill.data.energy=900; fill.data.size=6
    # Timed bold keyword cards, with no generated gibberish
    labels=[("A QUIET DAY",1,105),("WHO PARKS HERE?",106,210),("THE TIDE IS COMING!",211,330),("MOVE THAT CAR!",331,465)]
    for word,start,end in labels:
        t=text3d(word,(0,-4.1,3.45),.52,white)
        animate(t,start,loc=(0,-4.1,3.45)); animate(t,end,loc=(0,-4.1,3.45))
        # hide outside its active beat
        sc.frame_set(1); t.hide_render=(start!=1); t.keyframe_insert(data_path="hide_render",frame=1)
        sc.frame_set(start); t.hide_render=False; t.keyframe_insert(data_path="hide_render",frame=start)
        sc.frame_set(min(DURATION*RENDER_FPS,end+1)); t.hide_render=True; t.keyframe_insert(data_path="hide_render",frame=min(DURATION*RENDER_FPS,end+1))
    # Reaction beat: suited visitor throws both hands outward, fisherman turns toward him
    for obj in [visitor[2],visitor[3]]:
        animate(obj,326,rot=(obj.rotation_euler.x,obj.rotation_euler.y,obj.rotation_euler.z))
        animate(obj,300,rot=(obj.rotation_euler.x,obj.rotation_euler.y,obj.rotation_euler.z+1.05))
    # Car arrives from the right; camera subtly reframes for the story beats.
    car_objects=[o for o in bpy.data.objects if o.name.startswith(("car lower body","car cabin","alloy hub"))]
    for obj in car_objects:
        original=obj.location.copy()
        animate(obj,1,loc=original+Vector((4.2,0,0)))
        animate(obj,105,loc=original)
        animate(obj,465,loc=original)
    for i in range(12):
        splash=uv("sea spray",(-1.0+i*.42,-.55,.35+(i%3)*.16),(.12,.12,.18),white)
        animate(splash,300,loc=(-1.0+i*.42,1.9,.08))
        animate(splash,390,loc=(-1.0+i*.42,-.42,.35+(i%3)*.16))
        animate(splash,465,loc=(-1.0+i*.42,-.25,.15))
    cam_start=cam.location.copy()
    animate(cam,1,loc=cam_start+Vector((-.4,0,0)))
    animate(cam,210,loc=cam_start)
    animate(cam,330,loc=cam_start+Vector((.25,0,-.25)))
    animate(cam,465,loc=cam_start)
    sc.render.filepath=str(FRAMES/"f_%04d.png")
    for f in range(1,DURATION*RENDER_FPS+1):
        sc.frame_set(1+(f-1)*2); sc.render.filepath=str(FRAMES/f"f_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
    silent=OUT/"reference-3d-silent.mp4"
    subprocess.run(["ffmpeg","-y","-framerate",str(RENDER_FPS),"-i",str(FRAMES/"f_%04d.png"),
      "-f","lavfi","-i","anullsrc=channel_layout=stereo:sample_rate=48000",
      "-vf",f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir,scale=1080:1920:flags=lanczos",
      "-map","0:v:0","-map","1:a:0","-c:v","libx264","-preset","veryfast","-crf","19","-pix_fmt","yuv420p",
      "-c:a","aac","-b:a","96k","-shortest","-r",str(FPS),str(silent)],check=True)
    print("REFERENCE_3D_RENDER=PASS; duration=31; resolution=1080x1920; fps=30")
if __name__=="__main__": main()
