# =============================================================
# MIDDLE STUDIES II — 雛形（2026-09-23）
#
#   Blender --background --factory-startup --python script.py -- <modes>
#   modes: test / testhero / still / anim / glb / shots   （省略時 test）
#
# 🔴 これは「インフラ」の雛形であって、見た目の雛形ではない。
#    第1期の雛形（白床・3色・85mm・キャプション・4灯）は**持ち込まない**。
#    LOOK（色・地・光・レンズ・判型）は毎回ここで決め直し、works.json の look に同じ値を書く。
#    下の LOOK の値は動作確認用の仮置き。**そのまま出すと check.py look で前作と比べられる**。
#
# 残してあるのは、どの見た目でも要るものだけ：
#   出力モード／判型から解像度を出す計算／Cycles+GPU+デノイズ／毎フレームキーのループ／
#   面取り（bmesh・clamp の罠つき）／glb 書き出し
# =============================================================
import bpy, bmesh, math, os, sys
from mathutils import Vector

OUT = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
modes = set(argv) or {"test"}

# ------------------------------------------------------------- LOOK（037 RIM）
LOOK = dict(
    aspect=(3, 2),
    lens=100,
    fstop=2.8,
    view="AgX",
    look=os.environ.get("VLOOK", "AgX - Base Contrast"),
    exposure=float(os.environ.get("EXPO", "0.35")),
    bg=(0.05, 0.05, 0.05),
)
FPS = 24
# 尺（N_FRAMES）と静止画のフレーム（STILL_FRAME）は、下の「動画」節の SHOTS から決まる

# 納品寸法：長辺で決める（hero 2560 / loop 1080）
def res(long_side):
    a, b = LOOK["aspect"]
    if a >= b:
        return long_side, round(long_side * b / a / 2) * 2
    return round(long_side * a / b / 2) * 2, long_side


def hex_to_linear(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


# ------------------------------------------------------------- 初期化
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ------------------------------------------------------------- 造形の道具
def bevel_obj(ob, width, segments=3, clamp=True, angle=30):
    """🔴 面取りは bmesh で（BEVELモディファイア＋harden_normals は硬く見える）。
    Boolean 合体後の仕上げは clamp=False（clamp=True だと極小エッジに引っ張られ面取りが0に縮む）。
    薄板に clamp=False を掛けると反転して針状に潰れる＝薄いものは合体に混ぜず clamp=True で別部品。"""
    me = ob.data
    bm = bmesh.new(); bm.from_mesh(me)
    edges = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(angle)]
    bmesh.ops.bevel(bm, geom=edges, offset=width, segments=segments, profile=0.5,
                    affect='EDGES', clamp_overlap=clamp)
    bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return ob


def principled(name, color, rough=0.35, metal=0.0, coat=0.0, trans=0.0, ior=1.45):
    """roughness の目安：モノは 0.16〜0.55（0.8 はキャラの肌の値で、モノが粘土に見える）"""
    m = bpy.data.materials.new(name); m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = color
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Transmission Weight"].default_value = trans
    p.inputs["IOR"].default_value = ior
    return m


def area(name, loc, size, energy, color=(1, 1, 1), target=(0, 0, 0.8), shape='RECTANGLE'):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.energy, ld.color, ld.shape, ld.size = energy, color, shape, size
    L = bpy.data.objects.new(name, ld); scene.collection.objects.link(L)
    L.location = loc
    L.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    return L


# ------------------------------------------------------------- 舞台：無地の中灰の壁＋暗い床（基準＝室内の展示台）
def plane(name, loc, size, rot, color, rough=0.9):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = size
    o.data.materials.append(principled(name, color, rough=rough))
    return o

wall = plane("wall", (0, float(os.environ.get("WALLY","2.6")), 2.0), (12, 6, 1), (math.radians(90), 0, 0), hex_to_linear("#4C4B4A"))
floor = plane("floor", (0, 0, 0), (12, 12, 1), (0, 0, 0), hex_to_linear("#161311"))

world = bpy.data.worlds.new("world"); scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.02, 0.022, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = float(os.environ.get("WS","0.35"))

# ------------------------------------------------------------- 被写体：焼き締めの鉢（手びねりの歪み・不均一な口縁）
import random
random.seed(37)


def fourier(n, amp):
    """低い周波数の歪み（手の跡）。θ→値"""
    cs = [(k, random.uniform(-1, 1) * amp / k ** 0.9, random.uniform(0, 6.283)) for k in range(1, n + 1)]
    return lambda th: sum(c * math.sin(k * th + p) for k, c, p in cs)


def vessel(name, H, prof, rim, wobble, wall_t=0.022, nu=320, n_out=110, n_lip=14, n_in=90, ex=1.0, ey=1.0,
           floor_v=0.08, chip=lambda th: 0.0, jag2=lambda th: 0.0, lip_mat=False):
    """prof(v)=半径（v=0底→1口）。rim(θ)=口縁の高さの倍率。wobble(θ,v)=半径の倍率の揺れ。
    断面：外壁を上る → 口縁を丸く回る → 内壁を下る → 内底。底の外は閉じる（画面に出ない）"""
    rings = []   # (rho_func, z_func) を θ ごとに評価する
    for i in range(n_out):
        v = i / (n_out - 1)
        rings.append(("out", v, 0.0))
    for j in range(1, n_lip):
        rings.append(("lip", 1.0, j / n_lip))
    for i in range(n_in):
        v = 1.0 - i / (n_in - 1) * (1.0 - floor_v)
        rings.append(("in", v, 0.0))
    verts = []
    for kind, v, s in rings:
        for iu in range(nu):
            th = iu / nu * 2 * math.pi
            hz = H * rim(th)
            w = wobble(th, v)
            r_out = prof(v) * w
            if kind == "out":
                rho, z = r_out, v * hz
            elif kind == "in":
                rho, z = r_out - wall_t * (1.0 + 0.6 * (1 - v)), v * hz - 0.0
            else:  # 平らな天端（角だけ小さく丸める）＋欠け
                a = s * math.pi
                rho = r_out - wall_t * (0.5 - 0.5 * math.cos(a)) ** 1.0
                z = hz + wall_t * 0.16 * min(1.0, math.sin(a) * 2.5) - chip(th) * (float(os.environ.get("CL0", "0")) + (1 - float(os.environ.get("CL0", "0"))) * s)
                rho += 0.0025 * jag2(th)
            if kind == "out" and v > 0.96:
                z -= chip(th) * ((v - 0.96) / 0.04) ** 2 * float(os.environ.get("CHO", "0.4"))
            verts.append((rho * math.cos(th) * ex, rho * math.sin(th) * ey, z))
    nr = len(rings)
    faces = []
    for r in range(nr - 1):
        for iu in range(nu):
            a0 = r * nu + iu; a1 = r * nu + (iu + 1) % nu
            faces.append((a0, a1, a1 + nu, a0 + nu))
    # 内底と外底を閉じる
    ci = len(verts); verts.append((0, 0, floor_v * H)); last = (nr - 1) * nu
    for iu in range(nu):
        faces.append((last + (iu + 1) % nu, last + iu, ci))
    co = len(verts); verts.append((0, 0, 0))
    for iu in range(nu):
        faces.append((iu, (iu + 1) % nu, co))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces); me.update()
    me.validate()
    ob = bpy.data.objects.new(name, me); scene.collection.objects.link(ob)
    lip_from = (n_out - 1) * nu                  # 天端＝素材2（灰白のざらつき）
    inner_from = (n_out - 1 + n_lip) * nu        # 内壁＝素材1
    for p in me.polygons:
        p.use_smooth = True
        if p.index >= inner_from and p.index < (nr - 1) * nu:
            p.material_index = 1
        elif lip_from <= p.index < inner_from and len(me.materials) >= 0:
            p.material_index = 2 if lip_mat else 0
    return ob


def clay_mat(name, base_hex, flake_hex, warm_hex, rough=0.78, bump=1.0, scale=1.0, sheen=0.0, stretch=(1, 1, 1), flake=60, flake_lo=0.46, flake_hi=0.58, grain=0.12, step=0.25, crust=0.0, crust_lo=0.5, crust_dark=0.25):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links
    p = N["Principled BSDF"]
    tc0 = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = stretch
    L.new(tc0.outputs["Object"], mp.inputs["Vector"])
    class _T: outputs = {"Object": mp.outputs["Vector"]}
    tc = _T
    # 斑（灰の薄い剥がれ）
    n1 = N.new("ShaderNodeTexNoise"); n1.inputs["Scale"].default_value = flake * scale
    n1.inputs["Detail"].default_value = 12; n1.inputs["Roughness"].default_value = 0.62
    L.new(tc.outputs["Object"], n1.inputs["Vector"])
    r1 = N.new("ShaderNodeValToRGB"); r1.color_ramp.elements[0].position = flake_lo; r1.color_ramp.elements[1].position = flake_hi
    L.new(n1.outputs["Fac"], r1.inputs["Fac"])
    # 暖色のむら（焼きむら）
    n2 = N.new("ShaderNodeTexNoise"); n2.inputs["Scale"].default_value = 2.2 * scale
    n2.inputs["Detail"].default_value = 4
    L.new(tc.outputs["Object"], n2.inputs["Vector"])
    r2 = N.new("ShaderNodeValToRGB"); r2.color_ramp.elements[0].position = 0.45; r2.color_ramp.elements[1].position = 0.75
    L.new(n2.outputs["Fac"], r2.inputs["Fac"])
    mixw = N.new("ShaderNodeMix"); mixw.data_type = 'RGBA'
    mixw.inputs[6].default_value = hex_to_linear(base_hex); mixw.inputs[7].default_value = hex_to_linear(warm_hex)
    L.new(r2.outputs["Color"], mixw.inputs["Factor"])
    mixf = N.new("ShaderNodeMix"); mixf.data_type = 'RGBA'
    L.new(mixw.outputs[2], mixf.inputs[6]); mixf.inputs[7].default_value = hex_to_linear(flake_hex)
    L.new(r1.outputs["Color"], mixf.inputs["Factor"])
    # 焦げの斑（縁のはっきりした暗い斑・crust>0 のときだけ）
    if crust > 0:
        n5 = N.new("ShaderNodeTexNoise"); n5.inputs["Scale"].default_value = crust
        n5.inputs["Detail"].default_value = 8; n5.inputs["Roughness"].default_value = 0.6; n5.inputs["Distortion"].default_value = float(os.environ.get("CRX", "0.6"))
        L.new(tc.outputs["Object"], n5.inputs["Vector"])
        r5 = N.new("ShaderNodeValToRGB"); r5.color_ramp.elements[0].position = crust_lo; r5.color_ramp.elements[1].position = crust_lo + float(os.environ.get("CRW", "0.12"))
        L.new(n5.outputs["Fac"], r5.inputs["Fac"])
        mixc = N.new("ShaderNodeMix"); mixc.data_type = 'RGBA'; mixc.blend_type = 'MULTIPLY'
        mixc.inputs["Factor"].default_value = 1.0
        L.new(mixf.outputs[2], mixc.inputs[6])
        inv = N.new("ShaderNodeMapRange"); L.new(r5.outputs["Color"], inv.inputs["Value"])
        inv.inputs[3].default_value = 1.0; inv.inputs[4].default_value = crust_dark
        L.new(inv.outputs[0], mixc.inputs[7])
        L.new(mixc.outputs[2], p.inputs["Base Color"])
        spm = N.new("ShaderNodeMath"); spm.operation = 'MULTIPLY'; spm.inputs[1].default_value = 0.5
        L.new(inv.outputs[0], spm.inputs[0]); L.new(spm.outputs[0], p.inputs["Specular IOR Level"])   # 焦げは艶も落ちる（暗さの大半は鏡面の差）
    else:
        L.new(mixf.outputs[2], p.inputs["Base Color"])
    # 孔（細かいピンホール）
    vo = N.new("ShaderNodeTexVoronoi"); vo.inputs["Scale"].default_value = 140 * scale
    vo.feature = 'F1'
    L.new(tc.outputs["Object"], vo.inputs["Vector"])
    pr = N.new("ShaderNodeValToRGB"); pr.color_ramp.elements[0].position = 0.0; pr.color_ramp.elements[1].position = 0.12
    L.new(vo.outputs["Distance"], pr.inputs["Fac"])
    # 細かいざらつき
    n3 = N.new("ShaderNodeTexNoise"); n3.inputs["Scale"].default_value = 260 * scale
    n3.inputs["Detail"].default_value = 6
    L.new(tc.outputs["Object"], n3.inputs["Vector"])
    # 中くらいの凹凸（刷毛・へらの跡）
    n4 = N.new("ShaderNodeTexNoise"); n4.inputs["Scale"].default_value = 28 * scale
    n4.inputs["Detail"].default_value = 10; n4.inputs["Roughness"].default_value = 0.7
    L.new(tc.outputs["Object"], n4.inputs["Vector"])
    hsum = N.new("ShaderNodeMath"); hsum.operation = 'MULTIPLY_ADD'
    L.new(n3.outputs["Fac"], hsum.inputs[0]); hsum.inputs[1].default_value = grain
    L.new(n4.outputs["Fac"], hsum.inputs[2])
    hsum2 = N.new("ShaderNodeMath"); hsum2.operation = 'MULTIPLY_ADD'
    L.new(pr.outputs["Color"], hsum2.inputs[0]); hsum2.inputs[1].default_value = 0.4
    L.new(hsum.outputs[0], hsum2.inputs[2])
    hsum3 = N.new("ShaderNodeMath"); hsum3.operation = 'MULTIPLY_ADD'   # 剥がれは一段高い
    L.new(r1.outputs["Color"], hsum3.inputs[0]); hsum3.inputs[1].default_value = step
    L.new(hsum2.outputs[0], hsum3.inputs[2])
    bp = N.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.006
    L.new(hsum3.outputs[0], bp.inputs["Height"])
    L.new(bp.outputs["Normal"], p.inputs["Normal"])
    # 粗さ：剥がれはわずかに艶
    rr = N.new("ShaderNodeMapRange")
    L.new(r1.outputs["Color"], rr.inputs["Value"])
    rr.inputs[3].default_value = rough; rr.inputs[4].default_value = rough - 0.16
    L.new(rr.outputs[0], p.inputs["Roughness"])
    p.inputs["Sheen Weight"].default_value = sheen
    p.inputs["Sheen Roughness"].default_value = 0.6
    return m


# 主役：口が広く開き、胴が下へ細る。口縁は左奥が高く右へ下がる
H0 = 0.70
rim_f = fourier(5, 0.025)
rim_jag = fourier(60, 0.007)     # 欠けた口縁のガタつき
def make_chips(n=int(os.environ.get("NCH", "70"))):
    _d = float(os.environ.get("CHD", "1.3")); _w = float(os.environ.get("CHW", "1.8"))
    cs = [(random.uniform(0, 6.283), _d * random.uniform(0.0015, 0.006), _w * math.radians(random.uniform(0.3, 1.4))) for _ in range(n)]
    def f(th):
        d = 0.0
        for c, dep, w in cs:
            x = (th - c + math.pi) % (2 * math.pi) - math.pi
            if abs(x) < 3 * w:
                d = max(d, dep * math.exp(-(x / w) ** 2 * 2) ** 0.6)
        return d
    return f
chips = make_chips()
jag2 = fourier(140, float(os.environ.get("JAG", "0.05")))
PA, PB = float(os.environ.get("PA", "0.36")), float(os.environ.get("PB", "0.18"))
main = vessel(
    "rim_vessel", H0,
    prof=lambda v: PA + PB * v + 0.01 * v ** 2,
    rim=lambda th: 1.0 + float(os.environ.get("RIM_AMP", "0.42")) * math.exp(float(os.environ.get("RIM_K", "1.6")) * (math.cos(th - math.radians(float(os.environ.get("RIM_DEG", "225")))) - 1)) + 0.04 * math.exp(3 * (math.cos(th - math.radians(345)) - 1)) + rim_f(th) + rim_jag(th),
    wobble=(lambda f: lambda th, v: 1.0 + f(th) * (0.3 + 0.7 * v) + 0.03 * v ** 3 * math.exp(3 * (math.cos(th - math.radians(345)) - 1)))(fourier(4, float(os.environ.get("WOB", "0.035")))),
    ex=1.0, ey=0.9, wall_t=float(os.environ.get("WT", "0.032")), n_lip=18, chip=chips, jag2=jag2, lip_mat=True)
main.data.materials.append(clay_mat("clay_black", os.environ.get("BBS", "#1E0F08"), os.environ.get("BFL", "#050403"), os.environ.get("BWM", "#4A2214"), sheen=0.08, bump=float(os.environ.get("OB", "1.0")), flake=float(os.environ.get("FLK", "22")), flake_lo=float(os.environ.get("FLO", "0.48")), flake_hi=float(os.environ.get("FHI", "0.52")), grain=float(os.environ.get("GRN", "0.5")), step=float(os.environ.get("STP", "0.06")), crust=float(os.environ.get("CRS", "24")), crust_lo=float(os.environ.get("CRL", "0.50")), crust_dark=float(os.environ.get("CRD", "0.35"))))
main.data.materials.append(clay_mat("clay_inner", "#221E2C", "#2A2534", "#2C2638", bump=0.35, scale=0.8, sheen=float(os.environ.get("ISH","0.1")), stretch=(6, 6, 0.6)))
main.data.materials.append(clay_mat("clay_lip", os.environ.get("LIPC", "#5E5A62"), "#625E64", "#45414A", rough=0.85, bump=float(os.environ.get("LIPB", "1.2")), scale=1.6))

# 奥の黄土の鉢（ぼけ役）と、足元の灰の鉢
ochre = vessel("ochre", float(os.environ.get("OCHH", "0.92")), prof=lambda v: float(os.environ.get("OCHR","0.60")) + 0.06 * v ** 1.5,
               rim=lambda th: 1.0, wobble=lambda th, v: 1.0 + 0.01 * math.sin(3 * th), ex=1.0, ey=1.0,
               floor_v=float(os.environ.get("OFV", "0.995")), wall_t=0.05)   # 底を口のすぐ下に上げて、上端を閉じた弧に見せる
ochre.location = tuple(float(x) for x in os.environ.get("OCH", "0.75,1.4,0").split(","))
ochre.data.materials.append(clay_mat("clay_ochre", os.environ.get("OCC", "#2C1C06"), os.environ.get("OCF", "#2C1C06"), "#352003", bump=float(os.environ.get("OCB", "0.0"))))
ochre.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = float(os.environ.get("OSP", "0.22"))   # 斜めの光で灰に褪せないように
ochre.data.materials.append(clay_mat("clay_ochre_in", "#120C05", "#160F07", "#100A04", bump=0.2))   # 口の中は暗く（上端が暗い弧に読める）
_nf = len(ochre.data.polygons)
for _p in ochre.data.polygons[_nf - 2 * 320:_nf - 320]:   # 閉じた上面（内底の扇）も暗く
    _p.material_index = 1
bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=float(os.environ.get("GRR", "0.26")), location=tuple(float(x) for x in os.environ.get("GRP", "0.66,0.42,0.2").split(",")))
grey = bpy.context.object; grey.name = "grey"; grey.scale = (1.0, 1.0, 0.75)
for p in grey.data.polygons:
    p.use_smooth = True
grey.data.materials.append(clay_mat("clay_grey", "#2C3040", "#343849", "#282B39", bump=0.3))

# 内壁だけに灯りを当てるため、素材ごとに別オブジェクトへ分ける（light linking はオブジェクト単位）
for o in bpy.context.view_layer.objects:
    o.select_set(o == main)
bpy.context.view_layer.objects.active = main
bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.separate(type='MATERIAL'); bpy.ops.object.mode_set(mode='OBJECT')
vessel_objs = [o for o in scene.objects if o.name.startswith("rim_vessel")]
inner_obj = [o for o in vessel_objs if o.active_material and o.active_material.name.startswith("clay_inner")][0]
parts = vessel_objs   # 🔴 被写体（構図の点検はこれだけを測る）

# ------------------------------------------------------------- 光：左上やや奥の大きな柔光1灯＋右の照り返し
area("key", tuple(float(x) for x in os.environ.get("KEY", "-2.2,1.0,1.4").split(",")), 1.8, float(os.environ.get("KEYE", "70")), (1.0, 0.97, 0.94), target=(0.0, 0.1, 0.45))
bounce_l = area("bounce", tuple(float(x) for x in os.environ.get("BPOS", "1.3,-0.5,0.55").split(",")), 0.6, float(os.environ.get("BNC", "3")), (1.0, 0.62, 0.38), target=(0.15, 0.0, 0.35))
area("fill", tuple(float(x) for x in os.environ.get("FPOS", "0.6,-2.2,1.2").split(",")), 1.6, float(os.environ.get("FILL", "3")), (1.0, 0.95, 0.9), target=(0.0, 0.0, 0.5))
ochre_l = area("ochre_l", (2.2, -0.3, 1.5), 1.2, float(os.environ.get("OCL", "6")), (1.0, 0.85, 0.65), target=(0.6, 1.5, 0.6))
_oc = bpy.data.collections.new("ochre_only"); _oc.objects.link(ochre)
ochre_l.light_linking.receiver_collection = _oc   # 黄土の鉢だけを照らす（胴に当てない）
inner_l = area("inner_l", tuple(float(x) for x in os.environ.get("INP", "-1.0,-1.6,2.4").split(",")), 1.5, float(os.environ.get("INE", "35")), (0.92, 0.92, 1.0), target=(0.25, 0.25, 0.6))
_ic = bpy.data.collections.new("inner_only"); _ic.objects.link(inner_obj)
for _o in vessel_objs:
    if _o.active_material and _o.active_material.name.startswith("clay_lip"):
        _ic.objects.link(_o)   # 天端も受ける（手前の縁に灰白の線）
inner_l.light_linking.receiver_collection = _ic   # 内壁だけ（胴は黒いまま）
_bc = bpy.data.collections.new("bounce_only")
for _o in vessel_objs:
    if _o.active_material and _o.active_material.name.startswith("clay_black"):
        _bc.objects.link(_o)
_bc.objects.link(grey)
bounce_l.light_linking.receiver_collection = _bc   # 照り返しは胴の外と灰の鉢だけ（天端を茶に染めない）
_ww = area("wallwash", (-0.6, 1.2, 2.6), 2.5, float(os.environ.get("WWE", "70")), (0.95, 0.96, 1.0), target=(0.3, 2.6, 1.2))
_wc = bpy.data.collections.new("wall_only"); _wc.objects.link(wall); _wc.objects.link(floor)
_ww.light_linking.receiver_collection = _wc   # 壁だけを洗う（黄土の鉢を灰に褪せさせない）

# ------------------------------------------------------------- カメラ
cd = bpy.data.cameras.new("cam"); cam = bpy.data.objects.new("cam", cd)
scene.collection.objects.link(cam)
cd.dof.use_dof = True
cd.sensor_width = 36
scene.camera = cam

# ------------------------------------------------------------- 動画＝プロダクトフィルム（2026-09-23〜）
# 🔴 10〜12秒・3〜4カットの CM 型。ループは「最後のカット → 最初のカット」をカットで戻る（継ぎ目なしにしない）。
#    最後のカットは静止画（hero）と同じ構図で終わり、1秒以上止まる＝ STILL_FRAME はその中に置く。
# 型（組み合わせて使う。毎回同じ並びにしない）：
#   マクロ  … 長いレンズ（100〜150mm）で縁・肌理・部品をなめる。浅い被写界深度＋ピント送り
#   スライド… カメラが横・縦に平行移動して、光や物の前を滑る
#   回り込み… 被写体を中心に弧を描く（15〜60°）
#   押し込み… まっすぐ寄る／引く（レンズを変えずに距離で）
#   光の走り… 面光源を動かして、ハイライトの帯を表面に走らせる（カメラは止めてよい）
#   物の動き… 回る・開く・持ち上がる・落ちる・並ぶ
#   決め    … hero の構図。動きながら入ってきて止まる
# 🔴 カメラの動きは必ず加減速（ease）。等速の直線移動は安いCGに見える。
# 🔴 カットの切り替えは「動いている途中」で切る（止まってから切ると間延びする）。
# 🔴 モーションブラーは使わない：毎フレームキーのカメラは、カットの境目で前後のカットの間を補間してブレる。

def ease(t):                  # 加減速（sine in-out）
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))


def ease_out(t):              # 動きながら入って止まる（決めのカット向き）
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def lerp(a, b, t):
    return Vector(a).lerp(Vector(b), t)


def orbit(center, radius, height, deg):   # 被写体まわりの弧（deg=0 が正面 -Y）
    r = math.radians(deg)
    return Vector((center[0] + radius * math.sin(r), center[1] - radius * math.cos(r), height))

# 各カット：sec（秒）／cam(t)→(カメラ位置, 注視点, レンズmm, f値, ピント距離 or None=注視点まで)
#           ／pose(t)→物の動き（任意）。t はそのカットの中で 0→1。
# 🔴 下は動作確認用の仮置き。**毎回、基準と題材に合わせて組み直す**。
TGT = Vector((0.12, 0.0, 0.46))
HERO = dict(loc=Vector((float(os.environ.get("CAMX", "0.25")), -float(os.environ.get("CAMD", "2.8")), float(os.environ.get("CAMZ", "1.30")))), tgt=Vector((float(os.environ.get("TX", "0.15")), 0.0, float(os.environ.get("TZ_", "0.70")))), lens=100, fstop=float(os.environ.get("FST", "4.0")), focus=None)
HERO["focus"] = (HERO["loc"] - Vector(tuple(float(x) for x in os.environ.get("FOC", "0.48,-0.25,0.70").split(",")))).length
TIP = Vector((0.52, -0.13, 0.75))   # 先端の天端（RIM_DEG 225・345°の反り）
SHOTS = [
    # 1 光の走り：中くらいの距離で止めたまま、キーを奥から手前へ走らせ、胴の肌に光の帯を流す
    dict(sec=2.8, cam=lambda t: (lerp((1.10, -2.65, 0.80), (1.00, -2.70, 0.86), ease(t)), Vector((0.32, -0.25, 0.50)), 120, 5.6, None)),
    # 2 マクロ：先端の天端（欠け・灰白の帯）を 150mm で横になめる＋ピント送り（内壁→天端）
    dict(sec=2.6, cam=lambda t: (lerp((1.45, -1.40, 1.30), (1.15, -1.75, 1.24), ease(t)), lerp((0.45, -0.02, 0.70), (0.50, -0.14, 0.72), ease(t)), 150, 2.0,
                                 (lerp((1.45, -1.40, 1.30), (1.15, -1.75, 1.24), ease(t)) - lerp((0.30, 0.10, 0.70), TIP, ease(t))).length)),
    # 3 回り込み：器の左から正面へ弧を描く（引き・85mm）
    dict(sec=2.8, cam=lambda t: (orbit((0.10, 0.0, 0.5), 2.9, 1.15, -38 + 22 * ease(t)), Vector((0.10, 0.0, 0.58)), 85, 4.0, None)),
    # 4 決め：左下手前から hero の構図へ入って止まる（最後の1.2秒は静止）
    dict(sec=3.3, cam=lambda t: (lerp(HERO["loc"] + Vector((-0.35, -0.30, -0.12)), HERO["loc"], ease_out(min(1.0, t / 0.62))), HERO["tgt"], HERO["lens"], HERO["fstop"], HERO["focus"])),
]
shot_start, N_FRAMES = [], 0
for sh in SHOTS:
    shot_start.append(N_FRAMES + 1)
    sh["frames"] = round(sh["sec"] * FPS)
    N_FRAMES += sh["frames"]
STILL_FRAME = N_FRAMES        # 最後のフレーム＝決めのカットが止まったところ＝hero


def pose(i, t, T):
    pass


key_light = bpy.data.objects.get("key")


KEY0 = Vector(key_light.location) if key_light else None
def light_path(i, t, f):
    """1カット目だけキーを奥から手前へ走らせる（他のカットは元の位置）"""
    if not key_light:
        return
    if i == 0:
        key_light.location = Vector((-2.4, 2.0, 1.5)).lerp(Vector((-1.6, -1.2, 1.3)), ease(t))
    else:
        key_light.location = KEY0
    key_light.rotation_euler = (Vector((0.0, 0.1, 0.45)) - Vector(key_light.location)).to_track_quat('-Z', 'Y').to_euler()
    key_light.keyframe_insert("rotation_euler", frame=f)


for i, sh in enumerate(SHOTS):
    for k in range(sh["frames"]):
        f = shot_start[i] + k
        t = k / max(1, sh["frames"] - 1)
        T = (f - 1) / max(1, N_FRAMES - 1)
        loc, tgt, lens, fstop, focus = sh["cam"](t)
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        cd.lens = lens
        cd.dof.aperture_fstop = fstop
        cd.dof.focus_distance = focus if focus else (Vector(tgt) - Vector(loc)).length
        for path in ("location", "rotation_euler"):
            cam.keyframe_insert(path, frame=f)
        cd.keyframe_insert("lens", frame=f)
        cd.dof.keyframe_insert("aperture_fstop", frame=f)
        cd.dof.keyframe_insert("focus_distance", frame=f)
        pose(i, t, T)
        for o in parts:
            o.keyframe_insert("rotation_euler", frame=f)
            o.keyframe_insert("location", frame=f)
        light_path(i, t, f)
        if key_light:
            key_light.keyframe_insert("location", frame=f)

# ------------------------------------------------------------- レンダー設定
scene.render.engine = 'CYCLES'
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'METAL'; prefs.get_devices()
    for dv in prefs.devices:
        dv.use = True
    scene.cycles.device = 'GPU'
except Exception as e:
    print(">> GPU failed:", e)
scene.cycles.use_denoising = True
scene.cycles.denoiser = 'OPENIMAGEDENOISE'
scene.view_settings.view_transform = LOOK["view"]
try:
    scene.view_settings.look = LOOK["look"]
except TypeError:
    print(">> look not available:", LOOK["look"])
scene.view_settings.exposure = LOOK["exposure"]
scene.frame_start, scene.frame_end = 1, N_FRAMES
scene.render.fps = FPS
scene.render.film_transparent = False


def still(path, long_side, samples, frame=STILL_FRAME):
    scene.frame_set(frame)
    scene.render.resolution_x, scene.render.resolution_y = res(long_side)
    scene.render.resolution_percentage = 100
    scene.cycles.samples = samples
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


if "test" in modes:
    still(os.path.join(OUT, os.environ.get("TESTNAME", "_test.png")), int(os.environ.get("TESTRES", "720")), 48)
    print(">> test done")

if "testhero" in modes:
    still(os.path.join(OUT, "_testhero.png"), 1600, 128)
    print(">> testhero done")

if "shots" in modes:    # 各カットの頭・中・終わり（ii/scripts/contact.py で1枚に並べる）
    for i, sh in enumerate(SHOTS):
        for j, frac in enumerate((0.0, 0.5, 1.0)):
            fr = shot_start[i] + round(frac * (sh["frames"] - 1))
            still(os.path.join(OUT, "_shot_%d_%d.png" % (i, j)), 480, 24, fr)
    print(">> shots done")

if "still" in modes:
    still(os.path.join(OUT, "hero.png"), 2560, 256)
    print(">> hero done")

if "anim" in modes:
    scene.render.resolution_x, scene.render.resolution_y = res(int(os.environ.get("II_ANIM_LONG", "1080")))  # II_ANIM_LONG は試験用
    scene.cycles.samples = int(os.environ.get("II_ANIM_SAMPLES", "24"))
    scene.render.image_settings.media_type = 'VIDEO'
    scene.render.image_settings.file_format = 'FFMPEG'
    scene.render.ffmpeg.format = 'MPEG4'
    scene.render.ffmpeg.codec = 'H264'
    scene.render.ffmpeg.constant_rate_factor = 'HIGH'
    scene.render.ffmpeg.gopsize = 12
    scene.render.filepath = os.path.join(OUT, "loop.mp4")
    bpy.ops.render.render(animation=True)
    print(">> anim done")

# glb は最後（マテリアルを書き換える作品があるため）
if "glb" in modes:
    scene.frame_end = N_FRAMES + 1
    names = {o.name for o in parts}
    for o in bpy.data.objects:
        o.select_set(o.name in names)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "model.glb"), export_format='GLB',
                              use_selection=True, export_animations=True, export_yup=True)
    print(">> GLB %.1fMB" % (os.path.getsize(os.path.join(OUT, "model.glb")) / 1e6))
    scene.frame_end = N_FRAMES

print(">> ALL DONE")
