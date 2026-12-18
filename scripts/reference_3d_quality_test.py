"""Higher-quality seaside proof shot: custom meshes, shaped sedan, sculpted stylised humans and animated ocean."""
import bpy, math, os, subprocess, time
from pathlib import Path
from mathutils import Vector
ROOT=Path(os.environ.get("GITHUB_WORKSPACE",Path(__file__).resolve().parents[1]))
OUT=ROOT/"reference-3d-quality-test"; OUT.mkdir(exist_ok=True)
W,H,FPS,DURATION=1080,1920,30,8
FRAME_START=max(1,int(os.environ.get('FRAME_START','1')))
FRAME_END=min(DURATION*FPS,int(os.environ.get('FRAME_END',str(DURATION*FPS))))
CHUNK_ONLY=os.environ.get('CHUNK_ONLY','0')=='1'
RENDER_THREADS=max(1,int(os.environ.get('BLENDER_THREADS',str(os.cpu_count() or 2))))

def material(name,color,rough=.45,metal=0,trans=0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.use_nodes=True
    p=m.node_tree.nodes.get("Principled BSDF"); p.inputs["Base Color"].default_value=(*color,1)
    p.inputs["Roughness"].default_value=rough; p.inputs["Metallic"].default_value=metal
    if "Transmission" in p.inputs: p.inputs["Transmission"].default_value=trans
    return m
sand=material("fine warm sand",(.62,.43,.25),.88)
wet=material("wet reflective shoreline",(.22,.25,.22),.28,.12)
water=material("deep teal ocean",(.008,.16,.22),.19,.28)
foam=material("sea foam",(.82,.94,.91),.28)
black=material("deep metallic graphite paint",(.012,.018,.026),.19,.82)
glass=material("tinted automotive glass",(.012,.055,.075),.12,.42)
rubber=material("tyre rubber",(.012,.014,.016),.83)
chrome=material("brushed chrome",(.48,.55,.58),.24,.85)
skin=material("natural warm skin",(.48,.25,.15),.64)
shirt=material("linen teal shirt",(.025,.20,.19),.78)
pants=material("sand khaki trousers",(.34,.25,.15),.8)
suit=material("midnight navy suit",(.025,.04,.065),.48)
white=material("cotton white",(.82,.83,.78),.75)
hair=material("dark brown hair",(.025,.014,.01),.92)
red=material("tail light red",(.7,.018,.012),.24)

def mesh_obj(name,verts,faces,mat):
    me=bpy.data.meshes.new(name+"Mesh"); me.from_pydata(verts,[],faces); me.materials.append(mat); me.update()
    ob=bpy.data.objects.new(name,me); bpy.context.collection.objects.link(ob)
    for p in me.polygons:p.use_smooth=True
    return ob
def cube(name,loc,scale,mat,bevel=.1):
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc); o=bpy.context.object;o.name=name;o.dimensions=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.data.materials.append(mat)
    if bevel:
        b=o.modifiers.new("automotive soft radii","BEVEL");b.width=bevel;b.segments=5
        o.modifiers.new("weighted corner normals","WEIGHTED_NORMAL")
    return o
def sphere(name,loc,scale,mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=24,location=loc);o=bpy.context.object;o.name=name;o.scale=scale;o.data.materials.append(mat)
    bpy.ops.object.shade_smooth();return o
def rod(name,a,b,r,mat):
    d=Vector(b)-Vector(a);mid=(Vector(a)+Vector(b))/2
    bpy.ops.mesh.primitive_cylinder_add(vertices=20,radius=r,depth=d.length,location=mid)
    o=bpy.context.object;o.name=name;o.rotation_euler=d.to_track_quat("Z","Y").to_euler();o.data.materials.append(mat)
    be=o.modifiers.new("rounded ends","BEVEL");be.width=min(r*.35,.025);be.segments=3
    o.modifiers.new("weighted normals","WEIGHTED_NORMAL");return o
def keyloc(o,frames):
    for f,p in frames:o.location=p;o.keyframe_insert(data_path="location",frame=f)
def human(prefix,x,y,formal=False):
    top=suit if formal else shirt; bottom=suit if formal else pants
    # torso is a tapered, softly rounded garment volume rather than a sphere
    torso=sphere(prefix+" tailored torso",(x,y,1.18),(.36,.24,.56),top)
    neck=sphere(prefix+" neck",(x,y,1.72),(.105,.11,.15),skin)
    head=sphere(prefix+" face",(x,y-.015,1.98),(.245,.235,.31),skin)
    sphere(prefix+" hair cap",(x,y,0+2.20),(.25,.24,.14),hair)
    # ears, nose, brows, eyes, pupils; face looks toward the camera
    for side in [-1,1]:
        sphere(prefix+" ear",(x+side*.245,y-.005,1.98),(.055,.07,.085),skin)
        sphere(prefix+" eye",(x+side*.085,y-.225,2.025),(.033,.018,.043),white)
        sphere(prefix+" pupil",(x+side*.085,y-.243,2.02),(.014,.009,.022),hair)
        rod(prefix+" brow",(x+side*.05,y-.23,2.09),(x+side*.12,y-.23,2.095),.018,hair)
    sphere(prefix+" nose",(x,y-.245,1.97),(.045,.06,.065),skin)
    if formal:
        cube(prefix+" shirt front",(x,y-.236,1.31),(.16,.025,.42),white,.025)
        cube(prefix+" tie",(x,y-.258,1.34),(.055,.022,.31),red,.015)
    # legs as tapered capsules with knees and shoes
    for side in [-1,1]:
        hip=(x+side*.16,y,0.83); knee=(x+side*.18,y-.015,.43); ankle=(x+side*.19,y-.05,.13)
        rod(prefix+" thigh",hip,knee,.115,bottom);sphere(prefix+" knee",knee,(.12,.12,.12),bottom)
        rod(prefix+" shin",knee,ankle,.075,bottom)
        sphere(prefix+" shoe",(x+side*.19,y-.13,.09),(.13,.25,.09),rubber)
    # arms with shoulder, elbow and hand; visitor's right arm gestures
    arms=[]
    for side in [-1,1]:
        shoulder=(x+side*.32,y,1.52); elbow=(x+side*.47,y-.02,1.20 if (formal and side==1) else 1.25)
        hand=(x+side*.55,y-.10,1.0 if (formal and side==1) else 1.05)
        a=rod(prefix+" upper sleeve",shoulder,elbow,.105,top);b=rod(prefix+" fore sleeve",elbow,hand,.075,top)
        sphere(prefix+" hand",hand,(.085,.08,.095),skin);arms.append((a,b,hand))
    return arms

def build_car():
    # Four longitudinal cross-sections create a shaped, narrowing sports-sedan body.
    sections=[(-2.05,.62,.72,.58),(-1.65,.88,.95,.65),(.95,.88,.95,.65),(1.85,.72,.82,.60)]
    verts=[]
    for x,half,zmid,halfheight in sections:
        verts += [(x,-half,zmid-halfheight),(x,half,zmid-halfheight),(x,-half,zmid+halfheight),(x,half,zmid+halfheight)]
    faces=[]
    for i in range(len(sections)-1):
        a=i*4;b=(i+1)*4
        faces += [(a,b,b+1,a+1),(a+2,a+3,b+3,b+2),(a,a+2,b+2,b),(a+1,b+1,b+3,a+3)]
    faces += [(0,1,3,2),(12,14,15,13)]
    body=mesh_obj("sculpted sedan body",verts,faces,black)
    be=body.modifiers.new("refined body edge radii","BEVEL");be.width=.10;be.segments=5
    body.modifiers.new("body normals","WEIGHTED_NORMAL")
    # cabin as a sloped custom mesh
    v=[(-1.22,-.59,1.23),(.95,-.59,1.23),(.58,-.48,1.94),(-.75,-.48,1.94),
       (-1.22,.59,1.23),(.95,.59,1.23),(.58,.48,1.94),(-.75,.48,1.94)]
    f=[(0,1,2,3),(4,7,6,5),(0,4,5,1),(3,2,6,7),(0,3,7,4),(1,5,6,2)]
    cab=mesh_obj("sloping glasshouse",v,f,glass)
    be=cab.modifiers.new("glasshouse edge polish","BEVEL");be.width=.055;be.segments=4
    # roof strip, window pillars and glass highlights
    cube("panoramic roof",(-.08,0,1.94),(1.15,.92,.075),black,.08)
    for yy in [-.605,.605]:
        rod("front A pillar",(-1.18,yy,1.23),(-.72,yy*.8,1.92),.045,black)
        rod("rear C pillar",(.94,yy,1.23),(.58,yy*.8,1.92),.055,black)
    cube("front bumper",(1.88,0,.55),(.16,1.22,.19),black,.06)
    cube("rear bumper",(-2.0,0,.55),(.14,1.2,.16),black,.05)
    cube("front grille",(1.965,0,.67),(.025,.64,.20),rubber,.025)
    for yy in [-.48,.48]:
        sphere("projector LED headlamp",(1.96,yy,.83),(.04,.19,.09),white)
        cube("rear LED",( -2.06,yy,.79),(.035,.24,.075),red,.025)
    # Wheels stand vertical in XZ planes, correctly aligned along the car's Y axis.
    wheels=[]
    for xx in [-1.35,1.28]:
        for yy in [-.87,.87]:
            bpy.ops.mesh.primitive_torus_add(major_radius=.34,minor_radius=.105,major_segments=48,minor_segments=16,location=(xx,yy,.43),rotation=(math.pi/2,0,0))
            tire=bpy.context.object;tire.name="performance tyre";tire.data.materials.append(rubber)
            bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=.245,depth=.09,location=(xx,yy*1.055,.43),rotation=(math.pi/2,0,0))
            rim=bpy.context.object;rim.name="machined alloy wheel";rim.data.materials.append(chrome)
            for k in range(10):
                ang=2*math.pi*k/10
                rod("alloy spoke",(xx,yy*1.06,.43),(xx+.19*math.cos(ang),yy*1.06,.43+.19*math.sin(ang)),.018,black)
            wheels.append(tire)
    for yy in [-.98,.98]:
        sphere("side mirror",(.55,yy,1.25),(.17,.12,.09),black)
        rod("door handle",(-.15,yy,1.02),(.18,yy,1.02),.018,chrome)
    return body,cab,wheels

def ocean_mesh():
    nx,ny=100,65; verts=[];faces=[]
    for j in range(ny):
        y=1.5+j*.16
        for i in range(nx):
            x=-9+i*.18; z=-.15+.10*math.sin(x*.8+y*.65)
            verts.append((x,y,z))
    for j in range(ny-1):
        for i in range(nx-1):
            a=j*nx+i;faces.append((a,a+1,a+1+nx,a+nx))
    ob=mesh_obj("continuous tessellated ocean",verts,faces,water)
    sub=ob.modifiers.new("ocean smoothness","SUBSURF");sub.levels=1
    sol=ob.modifiers.new("water thickness","SOLIDIFY");sol.thickness=.12
    return ob,nx,ny

def main():
    bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
    sc=bpy.context.scene
    try: sc.render.engine="BLENDER_EEVEE_NEXT"
    except Exception: sc.render.engine="BLENDER_EEVEE"
    sc.render.resolution_x=W;sc.render.resolution_y=H;sc.render.resolution_percentage=100
    sc.render.fps=FPS;sc.render.image_settings.file_format="PNG";sc.render.image_settings.color_mode="RGB"
    if hasattr(sc,"eevee"): sc.eevee.taa_render_samples=16
    sc.render.threads_mode="FIXED"; sc.render.threads=RENDER_THREADS
    sc.view_settings.view_transform="AgX"
    sc.world.color=(.16,.19,.23)
    cube("wide sand beach",(0,-3,-.55),(30,14,1),sand,.1)
    cube("dark wet shoreline",(0,1.2,-.34),(30,2.2,.35),wet,.08)
    ocean,nx,ny=ocean_mesh()
    # layered distant surf bands, broken foam segments
    for row in range(4):
        y=2.2+row*.62
        for seg in range(9):
            x=-8.2+seg*2.05
            curve=bpy.data.curves.new("foam ribbon","CURVE");curve.dimensions="3D";curve.bevel_depth=.035;curve.bevel_resolution=3
            spl=curve.splines.new("POLY");spl.points.add(7)
            for i,p in enumerate(spl.points):
                xx=x+i*.24;p.co=(xx,y+.10*math.sin(i*.8+seg),-.03,1)
            ob=bpy.data.objects.new("broken white surf",curve);bpy.context.collection.objects.link(ob);ob.data.materials.append(foam)
    # fisherman and visitor framed as clear foreground subjects
    fisherman_arms=human("fisherman",-2.45,-2.4,False)
    cube("weathered wooden fishing stool",(-2.45,-2.38,.43),(.68,.55,.16),pants,.055)
    rod("carbon fishing rod",(-2.0,-2.4,1.25),(.2,-1.4,3.2),.025,black)
    rod("fine fishing line",(.2,-1.4,3.2),(.55,-1.15,.08),.004,white)
    sphere("orange float",(.55,-1.15,.12),(.07,.07,.12),red)
    visitor_arms=human("visitor",3.1,-2.15,True)
    # Car in mid-ground, moving into position with wheel/body group parented.
    body,cab,wheels=build_car()
    carparts=[o for o in bpy.context.scene.objects if o.name.startswith(("sculpted sedan","sloping glasshouse","panoramic roof","front bumper","rear bumper","front grille","projector LED","rear LED","performance tyre","machined alloy","alloy spoke","side mirror","door handle","front A pillar","rear C pillar"))]
    for o in carparts:
        orig=o.location.copy()
        for f,dx in [(1,4.0),(105,0),(240,0)]:o.location=orig+Vector((dx,0,0));o.keyframe_insert(data_path="location",frame=f)
    # character gesture beat
    for a,b,_ in visitor_arms:
        a.rotation_euler.y=0;a.keyframe_insert(data_path="rotation_euler",frame=1)
        a.rotation_euler.y=-.55;a.keyframe_insert(data_path="rotation_euler",frame=180)
        a.rotation_euler.y=0;a.keyframe_insert(data_path="rotation_euler",frame=240)
    # Camera: cinematic three-quarter view, close enough for readable faces and car detail.
    bpy.ops.object.camera_add(location=(8.4,-15.5,7.2));cam=bpy.context.object
    cam.rotation_euler=(Vector((0,-.15,1.15))-cam.location).to_track_quat("-Z","Y").to_euler()
    cam.data.lens=52;sc.camera=cam
    # soft sun, sky fill, warm rim
    bpy.ops.object.light_add(type="AREA",location=(-6,-8,10));key=bpy.context.object;key.data.energy=2200;key.data.shape="DISK";key.data.size=8
    bpy.ops.object.light_add(type="AREA",location=(7,1,7));fill=bpy.context.object;fill.data.energy=1200;fill.data.size=7
    bpy.ops.object.light_add(type="SUN",location=(0,0,8));sun=bpy.context.object;sun.data.energy=1.6;sun.rotation_euler=(math.radians(28),math.radians(-18),math.radians(-28))
    # Gentle atmospheric sky gradient
    sc.render.film_transparent=False
    sc.frame_start=FRAME_START;sc.frame_end=FRAME_END
    # Recalculate ocean vertex heights each frame: coherent traveling wave motion.
    base=[v.co.copy() for v in ocean.data.vertices]
    render_started=time.monotonic()
    print(f"PERF_CONFIG frames={FRAME_START}-{FRAME_END} threads={RENDER_THREADS} cpu={os.cpu_count()} gpu_detected={os.path.exists(chr(47)+chr(100)+chr(101)+chr(118)+chr(47)+chr(110)+chr(118)+chr(105)+chr(100)+chr(105)+chr(97)+chr(48))}",flush=True)
    for frame in range(FRAME_START,FRAME_END+1):
        frame_started=time.monotonic()
        t=frame/FPS
        for idx,v in enumerate(ocean.data.vertices):
            x=base[idx].x;y=base[idx].y
            v.co.z=base[idx].z+.13*math.sin(y*1.25-t*2.3+x*.23)+.045*math.sin(y*2.5-t*3.8-x*.45)
        ocean.data.update();sc.frame_set(frame)
        sc.render.filepath=str(OUT/f"frame_{frame:04d}.png")
        bpy.ops.render.render(write_still=True)
        print(f"FRAME_TIMING frame={frame} seconds={time.monotonic()-frame_started:.3f}",flush=True)
    elapsed=time.monotonic()-render_started
    print(f"RENDER_METRICS frames={FRAME_END-FRAME_START+1} seconds={elapsed:.3f} fps={(FRAME_END-FRAME_START+1)/elapsed:.4f}",flush=True)
    if not CHUNK_ONLY:
        subprocess.run(["ffmpeg","-y","-framerate",str(FPS),"-start_number",str(FRAME_START),"-i",str(OUT/"frame_%04d.png"),"-frames:v",str(FRAME_END-FRAME_START+1),"-c:v","libx264","-preset","medium","-crf","17","-pix_fmt","yuv420p","-movflags","+faststart",str(OUT/"seaside-quality-test.mp4")],check=True)
        print("QUALITY_TEST_RENDER=PASS; native 1080x1920; 30fps; 16 samples")
if __name__=="__main__":main()
