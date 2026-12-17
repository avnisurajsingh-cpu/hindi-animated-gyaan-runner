"""Hand-illustrated cartoon scene renderer inspired by the supplied reference.

This is an original procedural 2D illustration style: layered environments, outlined
characters, grounded props, a visible horizon/ground plane, and scene-specific staging.
It uses only Pillow, NumPy and the Python standard library.
"""
import math
import re
import numpy as np
from PIL import Image, ImageDraw


def _mix(a, b, t):
    return tuple(int(a[i] * (1-t) + b[i] * t) for i in range(3))


def _rounded(d, box, r, fill, outline=(75, 66, 57), width=3):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def _scene_kind(scene):
    s = (str(scene.get("visual_prompt", "")) + " " + str(scene.get("narration", ""))).lower()
    rules = [
        ("card", ("credit card", "debit card", "card", "क्रेडिट कार्ड", "कार्ड", "ईएमआई")),
        ("shop", ("shop", "store", "market", "खरीद", "दुकान", "shopping", "mall")),
        ("bank", ("bank", "loan", "insurance", "बैंक", "लोन", "बीमा", "कर्ज")),
        ("office", ("office", "salary", "job", "काम", "सैलरी", "तनख्वाह", "नौकरी")),
        ("home", ("home", "house", "rent", "घर", "किराया", "मकान", "परिवार")),
        ("street", ("road", "street", "travel", "रास्ता", "सड़क", "यात्रा")),
        ("phone", ("phone", "mobile", "scam", "fraud", "otp", "फोन", "मोबाइल", "ठगी", "ओटीपी")),
        ("desk", ("budget", "saving", "wallet", "investment", "बचत", "बजट", "निवेश", "खर्च")),
    ]
    for kind, words in rules:
        if any(w in s for w in words):
            return kind
    return "home"


def _sky_and_land(im, d, kind, t, w, h):
    # Soft painted sky with a deliberately readable horizon line and ground plane.
    top = (199, 229, 231)
    bottom = (245, 237, 211)
    horizon = int(h * (0.57 if kind in ("shop", "bank", "office", "home", "desk", "card") else 0.61))
    yy = np.arange(h, dtype=np.float32)[:, None, None]
    sky_q = np.clip(yy / max(1, horizon), 0.0, 1.0)
    ground_q = np.clip((yy - horizon) / max(1, h-horizon), 0.0, 1.0)
    sky = np.asarray(top, dtype=np.float32)[None, None, :] * (1-sky_q) + np.asarray(bottom, dtype=np.float32)[None, None, :] * sky_q
    ground = np.asarray((225,205,157), dtype=np.float32)[None, None, :] * (1-ground_q) + np.asarray((192,166,119), dtype=np.float32)[None, None, :] * ground_q
    arr = np.broadcast_to(np.where(yy < horizon, sky, ground).astype(np.uint8), (h, w, 3)).copy()
    im.paste(Image.fromarray(arr, "RGB"))
    # Distant landscape/buildings, kept behind characters.
    if kind in ("street", "home"):
        d.polygon([(0,horizon),(0,horizon- h*.12),(w*.18,horizon-h*.22),(w*.34,horizon-h*.10),
                   (w*.52,horizon-h*.25),(w*.72,horizon-h*.11),(w,horizon-h*.19),(w,horizon)],
                  fill=(166, 190, 177), outline=(130, 158, 146))
    else:
        d.rectangle((0, horizon-h*.12, w, horizon), fill=(202, 218, 199))
    # Soft clouds.
    for cx, cy, scale in ((.18,.16,.10),(.72,.20,.13),(.48,.10,.07)):
        x, y, r = int(w*cx), int(h*cy), int(w*scale)
        d.ellipse((x-r,y-r*.28,x+r,y+r*.30), fill=(250,250,241))
        d.ellipse((x-r*.55,y-r*.55,x+r*.25,y+r*.20), fill=(250,250,241))
        d.ellipse((x-r*.08,y-r*.48,x+r*.72,y+r*.22), fill=(250,250,241))
    # Ground is a continuous plane, not a floating dark strip.
    ground = (221, 194, 145) if kind in ("street", "shop") else (205, 190, 158)
    d.rectangle((0,horizon,w,h), fill=ground)
    d.line((0,horizon,w,horizon), fill=(139, 151, 126), width=max(2,int(w*.003)))
    # Ground texture and small tufts establish scale and contact.
    for i in range(22):
        x = int((i*0.173 % 1.0)*w)
        y = int(horizon + (0.12 + (i*0.137 % .78))*(h-horizon))
        d.ellipse((x,y,x+max(2,int(w*.004)),y+max(1,int(h*.002))), fill=(174,151,113))
    for x in (int(w*.08), int(w*.91)):
        y = horizon + int(h*.20)
        d.line((x,y,x-int(w*.018),y-int(h*.025)), fill=(111,132,91), width=max(2,int(w*.004)))
        d.line((x,y,x+int(w*.022),y-int(h*.032)), fill=(111,132,91), width=max(2,int(w*.004)))
    return horizon


def _environment(d, kind, horizon, w, h, accent):
    # Architecture and furniture are drawn as physical objects on the same ground plane.
    ink=(78,70,62); cream=(244,231,202); wood=(145,103,69)
    if kind in ("home","office","desk"):
        # Interior wall, skirting and floor perspective.
        d.rectangle((0,0,w,int(h*.57)), fill=(226,224,205))
        d.rectangle((0,int(h*.545),w,int(h*.57)), fill=(160,145,119))
        d.polygon([(0,horizon),(w,horizon),(w,h),(0,h)], fill=(190,166,132))
        d.line((0,horizon,w,horizon), fill=ink, width=max(2,int(w*.003)))
        # window and sill
        _rounded(d,(w*.08,h*.12,w*.34,h*.43),int(w*.012),(188,218,220),ink,max(2,int(w*.004)))
        d.line((w*.21,h*.12,w*.21,h*.43),fill=cream,width=max(3,int(w*.008)))
        d.line((w*.08,h*.28,w*.34,h*.28),fill=cream,width=max(3,int(w*.008)))
        # wall picture / shelf
        _rounded(d,(w*.68,h*.13,w*.88,h*.34),int(w*.008),(241,226,193),ink,max(2,int(w*.004)))
        d.line((w*.70,h*.30,w*.86,h*.17),fill=(108,145,119),width=max(3,int(w*.008)))
        if kind in ("desk","office"):
            d.rectangle((w*.49,h*.53,w*.94,h*.57),fill=wood,outline=ink,width=max(2,int(w*.004)))
            d.rectangle((w*.52,h*.57,w*.55,h*.77),fill=wood,outline=ink,width=max(2,int(w*.004)))
            d.rectangle((w*.88,h*.57,w*.91,h*.77),fill=wood,outline=ink,width=max(2,int(w*.004)))
        else:
            _rounded(d,(w*.60,h*.39,w*.90,h*.53),int(w*.025),(174,126,103),ink,max(2,int(w*.004)))
            d.rectangle((w*.63,h*.49,w*.66,h*.62),fill=wood,outline=ink,width=2)
            d.rectangle((w*.84,h*.49,w*.87,h*.62),fill=wood,outline=ink,width=2)
    elif kind in ("shop","bank"):
        d.rectangle((0,h*.18,w,horizon),fill=(229,216,185),outline=ink,width=max(2,int(w*.004)))
        d.rectangle((w*.08,h*.25,w*.92,h*.32),fill=(112,147,128),outline=ink,width=max(2,int(w*.004)))
        d.rectangle((w*.12,h*.36,w*.42,h*.54),fill=(190,218,218),outline=ink,width=max(2,int(w*.004)))
        d.rectangle((w*.58,h*.36,w*.88,h*.54),fill=(190,218,218),outline=ink,width=max(2,int(w*.004)))
        d.rectangle((w*.08,h*.54,w*.92,h*.57),fill=wood,outline=ink,width=2)
        if kind=="bank":
            for xx in (.18,.38,.62,.82):
                d.rectangle((w*xx,h*.34,w*(xx+.035),h*.54),fill=cream,outline=ink,width=2)
            d.polygon([(w*.07,h*.25),(w*.5,h*.12),(w*.93,h*.25)],fill=(180,190,174),outline=ink)
    elif kind=="street":
        d.polygon([(w*.34,horizon),(w*.66,horizon),(w*.93,h),(w*.07,h)],fill=(139,145,137))
        d.line((w*.5,horizon,w*.5,h),fill=(244,228,177),width=max(2,int(w*.005)))
    elif kind=="phone":
        d.rectangle((0,h*.12,w,horizon),fill=(221,229,218))
        d.rectangle((0,horizon,w,h),fill=(206,183,146))
        d.rectangle((w*.08,h*.30,w*.92,h*.33),fill=(154,127,93),outline=ink,width=2)


def _cartoon_person(d, x, ground, scale, t, pose, palette, facing=1):
    """Draw a clean, line-based stick figure with smooth, readable action cycles.

    The character silhouette deliberately avoids filled torsos, oversized joint
    circles and puppet-like segmented clothing. Identity comes from head shape,
    stroke colour and stable proportions; motion comes from continuous joint paths.
    """
    ink = (35, 42, 50)
    skin = (255, 224, 190)
    shirt, trousers, shoe = palette
    s = float(scale)
    phase = 2.0 * math.pi * 1.35 * float(t)
    wave = math.sin(phase)
    stride = math.sin(phase)
    bob = abs(math.sin(phase)) * s * 0.045 if pose == "walk" else math.sin(phase * .75) * s * .022
    lean = math.sin(phase) * s * .035 if pose == "walk" else math.sin(phase * .5) * s * .018
    cx = x + lean
    head_y = ground - s * 1.62 + bob
    hr = s * .245
    line_w = max(3, int(s * .052))
    joint_r = max(2, int(s * .025))

    # Grounding shadow and a simple, consistent round head.
    shadow_w = s * (.34 - (.025 * abs(wave) if pose == "walk" else 0))
    d.ellipse((cx-shadow_w, ground-s*.025, cx+shadow_w, ground+s*.018),
              fill=(151, 135, 111))
    d.ellipse((cx-hr, head_y-hr, cx+hr, head_y+hr),
              fill=skin, outline=ink, width=max(2, int(s*.018)))
    # Hair cap, expressive eyes and mouth remain restrained at video scale.
    d.arc((cx-hr*.98, head_y-hr*1.02, cx+hr*.98, head_y+hr*.65),
          185, 350, fill=ink, width=max(2, int(s*.025)))
    eye_y = head_y - s*.012
    eye_r = max(2, int(s*.014))
    if pose == "shock":
        eye_r = max(3, int(s*.027))
        for ex in (cx-s*.075, cx+s*.075):
            d.ellipse((ex-eye_r, eye_y-eye_r, ex+eye_r, eye_y+eye_r), fill=ink)
        d.arc((cx-s*.055, head_y+s*.035, cx+s*.055, head_y+s*.19),
              0, 360, fill=ink, width=max(2, int(s*.018)))
        d.line((cx-s*.12, head_y-s*.10, cx-s*.045, head_y-s*.14), fill=ink, width=max(2, int(s*.018)))
        d.line((cx+s*.12, head_y-s*.10, cx+s*.045, head_y-s*.14), fill=ink, width=max(2, int(s*.018)))
    else:
        for ex in (cx-s*.075, cx+s*.075):
            d.ellipse((ex-eye_r, eye_y-eye_r, ex+eye_r, eye_y+eye_r), fill=ink)
    if pose == "celebrate":
        d.arc((cx-s*.09, head_y+s*.025, cx+s*.09, head_y+s*.16), 5, 175,
              fill=ink, width=max(2, int(s*.018)))
    elif pose == "think":
        d.arc((cx-s*.08, head_y+s*.045, cx+s*.08, head_y+s*.14), 190, 345,
              fill=ink, width=max(2, int(s*.018)))
    else:
        d.arc((cx-s*.075, head_y+s*.035, cx+s*.075, head_y+s*.13), 5, 175,
              fill=ink, width=max(2, int(s*.016)))

    neck = (cx, ground-s*1.30+bob)
    shoulder_y = ground-s*1.22+bob
    shoulder_l = (cx-s*.17, shoulder_y)
    shoulder_r = (cx+s*.17, shoulder_y)
    hip = (cx, ground-s*.67+bob)
    # A single uninterrupted torso stroke: no filled shirt/puppet body.
    d.line((cx, neck[1], hip[0], hip[1]), fill=shirt, width=line_w)

    arms = []
    for side in (-1, 1):
        shoulder = shoulder_l if side < 0 else shoulder_r
        if pose == "walk":
            swing = math.sin(phase + (math.pi if side < 0 else 0))
            elbow = (cx+side*s*(.27+swing*.035), shoulder_y+s*(.25+swing*.045))
            hand = (cx+side*s*(.39+swing*.09), shoulder_y+s*(.48-swing*.07))
        elif pose == "phone" and side == facing:
            tap = (math.sin(phase*2)+1)*.5
            elbow = (cx+facing*s*.29, head_y+s*.31)
            hand = (cx+facing*s*(.16+.035*tap), head_y+s*(.19+.025*tap))
        elif pose == "think" and side == facing:
            elbow = (cx+facing*s*.30, shoulder_y+s*.30)
            hand = (cx+facing*s*.13, head_y+s*.10+math.sin(phase)*s*.012)
        elif pose == "celebrate":
            pulse = math.sin(phase*.5)*s*.045
            elbow = (cx+side*s*.30, shoulder_y-s*.20+pulse)
            hand = (cx+side*s*.43, shoulder_y-s*.48+pulse)
        elif pose == "point" and side == facing:
            reach = .5 + .035*math.sin(phase*1.4)
            elbow = (cx+facing*s*.34, shoulder_y-s*.04)
            hand = (cx+facing*s*reach, shoulder_y-s*.18)
        elif pose == "shock":
            recoil = math.sin(phase*1.6)*s*.035
            elbow = (cx+side*s*.34, shoulder_y+s*.12+recoil)
            hand = (cx+side*s*.48, shoulder_y-s*.13+recoil)
        elif pose == "explain":
            beat = math.sin(phase*1.15 + (0 if side < 0 else math.pi))
            elbow = (cx+side*s*(.30+.035*beat), shoulder_y+s*(.20-.08*max(0,beat)))
            hand = (cx+side*s*(.48+.10*max(0,beat)), shoulder_y+s*(.28-.18*max(0,beat)))
        else:
            gesture = math.sin(phase * .85 + (0 if side < 0 else math.pi))
            emphasis = max(0.0, gesture)
            elbow = (cx+side*s*(.28+.065*gesture), shoulder_y+s*(.29-.055*emphasis))
            hand = (cx+side*s*(.42+.15*emphasis), shoulder_y+s*(.46-.19*emphasis))
        arms.append((shoulder, elbow, hand))
    for shoulder, elbow, hand in arms:
        d.line((shoulder, elbow, hand), fill=shirt, width=line_w, joint="curve")
        d.ellipse((elbow[0]-joint_r, elbow[1]-joint_r, elbow[0]+joint_r, elbow[1]+joint_r),
                  fill=shirt, outline=ink, width=max(1, int(s*.009)))
        d.ellipse((hand[0]-joint_r*.8, hand[1]-joint_r*.8,
                   hand[0]+joint_r*.8, hand[1]+joint_r*.8),
                  fill=skin, outline=ink, width=max(1, int(s*.009)))

    # Thin articulated legs with alternating stride and planted-foot contact.
    for side in (-1, 1):
        swing = math.sin(phase + (math.pi if side < 0 else 0))
        lift = max(0.0, math.cos(phase + (math.pi if side < 0 else 0))) * s*.105 if pose == "walk" else 0
        step = swing*s*(.16 if pose == "walk" else .018)
        hip_x = cx + side*s*.075
        knee = (hip_x + step*.48, ground-s*.34+bob-lift*.35)
        ankle = (hip_x + step, ground-s*.065+bob-lift)
        d.line((hip_x, hip[1], knee[0], knee[1], ankle[0], ankle[1]),
               fill=trousers, width=line_w, joint="curve")
        d.ellipse((knee[0]-joint_r*.7, knee[1]-joint_r*.7,
                   knee[0]+joint_r*.7, knee[1]+joint_r*.7), fill=trousers)
        foot_end = ankle[0] + facing*s*.18
        d.line((ankle[0], ankle[1], foot_end, ankle[1]), fill=shoe,
               width=max(3, int(s*.065)))
    return (cx, head_y)

def _prop(d, kind, x, y, s):
    ink=(65,57,49)
    # Props are supported by a tabletop or held near the hand, never floating arbitrarily.
    if kind=="phone":
        _rounded(d,(x-s*.15,y-s*.31,x+s*.15,y+s*.31),int(s*.035),(45,58,72),ink,max(2,int(s*.018)))
        d.rectangle((x-s*.11,y-s*.23,x+s*.11,y+s*.18),fill=(154,204,213))
        d.ellipse((x-s*.025,y+s*.22,x+s*.025,y+s*.27),fill=(238,222,187))
    elif kind == "card":
        _rounded(d,(x-s*.34,y-s*.20,x+s*.34,y+s*.20),int(s*.04),(54,104,151),ink,max(2,int(s*.018)))
        d.rectangle((x-s*.34,y-s*.06,x+s*.34,y+s*.015),fill=(220,190,126))
        d.rectangle((x-s*.25,y+s*.08,x-s*.08,y+s*.13),fill=(240,222,179))
    elif kind in ("bank","shop"):
        d.rectangle((x-s*.30,y-s*.10,x+s*.30,y+s*.20),fill=(177,135,89),outline=ink,width=2)
        d.polygon([(x-s*.34,y-s*.10),(x,y-s*.30),(x+s*.34,y-s*.10)],fill=(185,174,143),outline=ink)
        for dx in (-.18,0,.18):
            d.rectangle((x+s*dx-s*.035,y-s*.08,x+s*dx+s*.035,y+s*.13),fill=(245,231,198),outline=ink)
    else:
        # Open notebook and a coin stack on the desk.
        d.polygon([(x-s*.32,y),(x,y-s*.10),(x,y+s*.18),(x-s*.32,y+s*.24)],fill=(241,232,205),outline=ink)
        d.polygon([(x,y-s*.10),(x+s*.32,y),(x+s*.32,y+s*.24),(x,y+s*.18)],fill=(252,245,221),outline=ink)
        for j in range(3):
            yy=y+s*.08-j*s*.045
            d.ellipse((x+s*.39,yy-s*.035,x+s*.58,yy+s*.035),fill=(225,177,65),outline=(133,99,43),width=2)


def render_illustrated_scene(scene, index, t, duration, width, height, font_fn, include_characters=True):
    kind=_scene_kind(scene)
    im=Image.new("RGB",(width,height),(220,230,220))
    d=ImageDraw.Draw(im)
    horizon=_sky_and_land(im,d,kind,t,width,height)
    _environment(d,kind,horizon,width,height,(118,143,119))
    # Two recurring story characters with fixed wardrobe colors across scenes.
    scale=min(width,height)*.285
    base=int(height*.91)
    lead_x=int(width*(.40 if index%2==0 else .35))
    companion_x=int(width*(.72 if index%2==0 else .76))
    narration=str(scene.get("narration","")).lower()
    if any(w in narration for w in ("धोखा","फंस","नुकसान","गलती","scam","fraud","खतरा")): pose="shock"
    elif any(w in narration for w in ("सोच","योजना","समझ","plan","कैसे")): pose="think"
    elif kind=="phone": pose="phone"
    elif any(w in narration for w in ("चल","रास्ता","आगे","बढ़")): pose="walk"
    elif any(w in narration for w in ("देखो","ध्यान","याद","मान लो","उदाहरण","इसलिए")): pose="point"
    elif any(w in narration for w in ("सफल","बचत","फायदा","जीत","हल")): pose="celebrate"
    else: pose="explain"
    if include_characters:
        lead_head = _cartoon_person(d,lead_x,base,scale,t,pose,((65,104,133),(49,62,72),(45,43,40)))
        _cartoon_person(d,companion_x,base,scale*.84,t+.6,"talk",((130,143,91),(86,80,65),(45,43,40)),-1)
    else:
        # Character animation is composited as a transparent layer per frame.
        lead_head = (lead_x, base - scale * 1.62)
    # Place props on the counter/desk or directly in the lead character's hand.
    if kind == "phone":
        px=int(lead_x + scale*.25); py=int(lead_head[1] + scale*.22)
    elif kind in ("home","office","desk"):
        px=int(width*.73); py=int(height*.525)
    elif kind in ("bank","shop","card"):
        px=int(width*.73); py=int(height*.515)
    else:
        px=int(width*.80); py=int(height*.84)
    _prop(d,kind,px,py,scale*.48)
    # Natural ground contact lines and subtle foreground depth.
    d.ellipse((lead_x-scale*.43,base-scale*.025,lead_x+scale*.43,base+scale*.018),fill=(156,139,111))
    # Slight hand-held camera drift; preserve full ground/horizon geometry.
    shift=int(math.sin(t*.55+index)*width*.004)
    if shift:
        canvas=Image.new("RGB",(width,height),(220,230,220))
        canvas.paste(im,(shift,0))
        im=canvas
    return np.asarray(im)


def render_character_overlay(scene, index, t, duration, width, height):
    """Render a consistent, articulated foreground cast on a transparent layer.

    The background artwork is generated without people; this layer supplies repeatable
    character identity and genuine per-frame body motion across every AI background.
    """
    from PIL import Image, ImageDraw

    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    kind = _scene_kind(scene)
    narration = str(scene.get("narration", "")).lower()

    if any(word in narration for word in ("धोखा", "फंस", "नुकसान", "गलती", "scam", "fraud", "खतरा")):
        pose = "shock"
    elif any(word in narration for word in ("सोच", "योजना", "समझ", "plan", "कैसे")):
        pose = "think"
    elif kind == "phone":
        pose = "phone"
    elif any(word in narration for word in ("चल", "रास्ता", "आगे", "बढ़")):
        pose = "walk"
    elif any(word in narration for word in ("देखो", "ध्यान", "याद", "मान लो", "उदाहरण", "इसलिए")):
        pose = "point"
    elif any(word in narration for word in ("सफल", "बचत", "फायदा", "जीत", "हल")):
        pose = "celebrate"
    else:
        pose = "explain"

    # Fixed wardrobe, proportions and screen placement maintain character identity.
    scale = min(width, height) * 0.245
    ground = int(height * 0.875)
    lead_x = int(width * (0.35 if index % 2 == 0 else 0.39))
    companion_x = int(width * (0.76 if index % 2 == 0 else 0.72))
    # Walk cycles translate the whole character slightly; other actions use a
    # restrained breathing/bounce so the cast never reads as a static sticker.
    stride = math.sin(t * 5.8 + index * 0.7)
    if pose == "walk":
        lead_x += int(stride * scale * 0.12)
    else:
        lead_x += int(math.sin(t * 1.8 + index) * scale * 0.012)
    companion_x += int(math.sin(t * 1.5 + 1.2) * scale * 0.012)
    lead_head = _cartoon_person(
        draw, lead_x, ground, scale, t, pose,
        ((65, 104, 133), (49, 62, 72), (45, 43, 40)), 1
    )
    companion_pose = "think" if any(w in narration for w in ("सोच", "योजना", "समझ")) else "explain"
    _cartoon_person(
        draw, companion_x, ground, scale * 0.82, t + 0.6, companion_pose,
        ((130, 143, 91), (86, 80, 65), (45, 43, 40)), -1
    )

    if kind == "phone":
        prop_x = int(lead_x + scale * 0.25)
        prop_y = int(lead_head[1] + scale * 0.22)
        # Incoming alerts create a brief, readable vibration rather than a static phone.
        prop_x += int(math.sin(t * 25.0) * scale * 0.025)
        prop_y += int(abs(math.sin(t * 12.5)) * scale * 0.018)
    elif kind in ("home", "office", "desk", "bank", "shop", "card"):
        prop_x, prop_y = int(width * 0.73), int(height * 0.59)
        prop_y += int(math.sin(t * 2.8 + index) * scale * 0.018)
    else:
        prop_x, prop_y = int(width * 0.80), int(height * 0.80)
    prop_size = scale * 0.48
    # Rotate only a compact prop patch, never the full 1080x1920 frame.
    # This keeps per-frame object animation cheap enough for 30 FPS rendering.
    extent = max(12, int(prop_size * 1.38))
    prop_patch = Image.new("RGBA", (extent * 2, extent * 2), (0, 0, 0, 0))
    prop_draw = ImageDraw.Draw(prop_patch)
    _prop(prop_draw, kind, extent, extent, prop_size)
    if kind == "phone":
        angle = math.sin(t * 25.0) * 3.2
    elif any(w in narration for w in ("बचत", "पैसा", "रुपये", "coin", "निवेश")):
        angle = math.sin(t * 2.6) * 1.4
    else:
        angle = math.sin(t * 1.7) * 0.8
    if abs(angle) > 0.15:
        prop_patch = prop_patch.rotate(
            angle, resample=Image.Resampling.BICUBIC, center=(extent, extent)
        )
    layer.alpha_composite(prop_patch, (prop_x - extent, prop_y - extent))
    # Emotion/action accents are timed to narration: warning pulse for risk, sparkle
    # for positive outcomes. They remain behind the character silhouette.
    if pose == "shock":
        pulse = (math.sin(t * 8.0) + 1.0) * 0.5
        radius = int(scale * (0.30 + pulse * 0.07))
        accent = ImageDraw.Draw(layer)
        cx, cy = int(lead_head[0]), int(lead_head[1] - scale * 0.34)
        accent.arc((cx-radius, cy-radius, cx+radius, cy+radius),
                   205, 335, fill=(231, 91, 72, 190), width=max(2, int(scale*.018)))
        for side in (-1, 1):
            sx = cx + side * int(scale * 0.34)
            accent.line((sx, cy-int(scale*.08), sx+side*int(scale*.035),
                         cy-int(scale*.15)), fill=(231, 91, 72, 210),
                        width=max(2, int(scale*.014)))
    elif pose == "celebrate":
        pulse = (math.sin(t * 7.0) + 1.0) * 0.5
        accent = ImageDraw.Draw(layer)
        cx, cy = int(lead_head[0]), int(lead_head[1] - scale * 0.36)
        for side in (-1, 1):
            sx = cx + side * int(scale * (0.34 + pulse * 0.05))
            accent.line((sx, cy-int(scale*.05), sx+side*int(scale*.07),
                         cy-int(scale*(.16+pulse*.04))), fill=(230, 181, 65, 220),
                        width=max(2, int(scale*.018)))
    return layer
