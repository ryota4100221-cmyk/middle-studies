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

# ------------------------------------------------------------- LOOK
LOOK = dict(
    aspect=(3, 2),
    lens=90,
    fstop=8.0,
    view="AgX",
    look="AgX - Medium High Contrast",
    exposure=float(os.environ.get('II_EXP','-0.85')),
    bg=tuple(c * float(os.environ.get('II_BG','0.25')) for c in (0.38, 0.41, 0.47)),    # 背景紙の灰（linear）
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


# ------------------------------------------------------------- 舞台：明るい灰の無限背景紙（卓上）
R, W, D, H = 0.45, 6.0, 2.5, 3.0
YW = 0.55                                  # 立ち上がりの位置（被写体の奥）
pts = [(-D, 0.0), (0.0, 0.0)] + [(R * math.sin(t), R - R * math.cos(t)) for t in
                                  [i / 16 * math.pi / 2 for i in range(1, 17)]] + [(R, H)]
verts, faces = [], []
for x in (-W / 2, W / 2):
    for (y, z) in pts:
        verts.append((x, y + YW, z))
n = len(pts)
for i in range(n - 1):
    faces.append((i, i + 1, n + i + 1, n + i))
me = bpy.data.meshes.new("sweep_me")
me.from_pydata(verts, [], faces); me.update()
sweep = bpy.data.objects.new("sweep", me); scene.collection.objects.link(sweep)
for p in me.polygons:
    p.use_smooth = True
_sm = principled("sweep", LOOK["bg"] + (1.0,), rough=0.9)
sweep.data.materials.append(_sm)
_n, _l = _sm.node_tree.nodes, _sm.node_tree.links
_tc = _n.new("ShaderNodeTexCoord"); _sep = _n.new("ShaderNodeSeparateXYZ"); _mr = _n.new("ShaderNodeMapRange")
_ramp = _n.new("ShaderNodeValToRGB")
_l.new(_tc.outputs["Object"], _sep.inputs["Vector"]); _l.new(_sep.outputs["Z"], _mr.inputs["Value"])
_mr.inputs["From Min"].default_value, _mr.inputs["From Max"].default_value = 0.05, float(os.environ.get("II_WMAX", "1.0"))
_l.new(_mr.outputs["Result"], _ramp.inputs["Fac"])
_c = LOOK["bg"]
_ramp.color_ramp.elements[0].color = (_c[0], _c[1], _c[2], 1)
_wt = float(os.environ.get('II_WTOP', '0.85')); _ramp.color_ramp.elements[1].color = (_c[0] * _wt, _c[1] * _wt * 1.02, _c[2] * _wt * 1.05, 1)
_mx2 = _n.new("ShaderNodeMapRange")
_l.new(_sep.outputs["X"], _mx2.inputs["Value"])
_mx2.inputs["From Min"].default_value, _mx2.inputs["From Max"].default_value = -0.1, 0.8
_mx2.inputs["To Min"].default_value, _mx2.inputs["To Max"].default_value = 1.0, float(os.environ.get('II_BGX', '0.35'))
_mul = _n.new("ShaderNodeMix"); _mul.data_type = 'RGBA'; _mul.blend_type = 'MULTIPLY'; _mul.inputs["Factor"].default_value = 1.0
_l.new(_ramp.outputs["Color"], _mul.inputs[6])
_my = _n.new("ShaderNodeMapRange")
_l.new(_sep.outputs["Y"], _my.inputs["Value"])
_my.inputs["From Min"].default_value, _my.inputs["From Max"].default_value = 0.1, 1.0
_my.inputs["To Min"].default_value, _my.inputs["To Max"].default_value = 1.0, float(os.environ.get('II_BGY', '0.35'))
_mxy = _n.new("ShaderNodeMath"); _mxy.operation = 'MULTIPLY'
_l.new(_mx2.outputs["Result"], _mxy.inputs[0]); _l.new(_my.outputs["Result"], _mxy.inputs[1])
_cc = _n.new("ShaderNodeCombineXYZ")
for _k in "XYZ":
    _l.new(_mxy.outputs[0], _cc.inputs[_k])
_l.new(_cc.outputs["Vector"], _mul.inputs[7])
_l.new(_mul.outputs[2], _n["Principled BSDF"].inputs["Base Color"])

world = bpy.data.worlds.new("world"); scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.5, 0.5, 0.5, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = float(os.environ.get("II_WS",'0.3'))

# ------------------------------------------------------------- 造形：曲線に折った蛇腹の紙
#   左：根元から放射状に開く扇（外縁が鋸歯）→ 右：同じ帯が幅方向に巻いて筒になる
def smoothstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (b - a) * t


N_PLEAT = int(os.environ.get('II_NP','56'))
WARP = float(os.environ.get('II_WARP','1.6'))
import random as _rnd
_rnd.seed(38)
SB, TF = float(os.environ.get('II_SB','0.5')), float(os.environ.get('II_TF','0.72'))
def smap(t):
    # 折りの番号 t → 帯の位置 s：扇（s<SB）を TF 割の本数で密に、筒を残りで疎に
    return t / TF * SB if t < TF else SB + (t - TF) / (1 - TF) * (1 - SB)
JIT = [0.0] + [_rnd.uniform(-1, 1) * float(os.environ.get('II_JIT','0.25')) for _ in range(400)]
SUB = 4
FR = [float(x) for x in os.environ.get('II_FRT','0,0.06,0.5,0.94').split(',')]
FR_FAN = [0.0, 0.25, 0.50, 0.75]               # 非対称の折り（#117）
NV = 40


PHI_OFF = float(os.environ.get('II_PHI', '0'))
TURN = float(os.environ.get('II_TURN', '70'))
TILT_UP = 0
CURL_DIR = float(os.environ.get('II_DIR', '1'))
_AX = []
def _build_axis():
    p = Vector((0.0, 0.0, 0.0)); n = 400
    L = float(os.environ.get('II_L','0.24'))
    for i in range(n + 1):
        u = -0.8 + 1.8 * i / n
        h = math.radians(float(os.environ.get('II_H0','10')) - TURN * smoothstep(0.1, 1.0, u) + TILT_UP * 0)
        pt = math.radians(float(os.environ.get('II_PITCH','45')) * smoothstep(0.2, 1.0, u))
        d = Vector((math.cos(h) * math.cos(pt), math.sin(h) * math.cos(pt), math.sin(pt)))
        _AX.append((u, p.copy(), d))
        p += d * (L * 1.8 / n)
_build_axis()
_O = min(_AX, key=lambda a: abs(a[0]))[1].copy()
E=lambda k,d: float(os.environ.get(k,d))
AXO=Vector((E('II_AX','-0.08'),E('II_AY','-0.20'),0.0))
_AX = [(u, p - _O + AXO, d) for (u, p, d) in _AX]


def tube_axis(u):
    i = max(0, min(len(_AX) - 1, round((u + 0.8) / 1.8 * (len(_AX) - 1))))
    return _AX[i][1] + Vector((0.0, 0.0, 0.0)), _AX[i][2]


def base_point(s, v):
    """折る前の面。s＝帯の長さ方向 0→1、v＝幅 0（内縁）→1（外縁）"""
    # 扇：根元 A のまわりに角度 a で開く半円錐
    A = Vector((-0.07, 0.0, E('II_AZ','-0.03')))
    a = math.radians(mix(E('II_A0','165'), E('II_A1','55'), smoothstep(0.0, 0.62, s) ** 1.3 * 0.6 + min(1.0, s / 0.62) * 0.4) + E('II_BEND','15') * v * v * (1 - smoothstep(0.3, 0.6, s)))
    e1 = Vector((1, 0, 0)); e2 = Vector((0, 0.12, 0.99)).normalized()
    ax = Vector((0.55, -0.83, 0.0)).normalized()
    c = math.radians(E('II_C','15'))
    U = (math.cos(a) * e1 + math.sin(a) * e2) * math.cos(c) + ax * math.sin(c)
    r_in, r_out = 0.03, 0.03 + E('II_FR','0.50') * (0.75 + 0.25 * math.sin(math.pi * min(1.0, s / 0.6)))
    fan = A + U * mix(r_in, r_out, v)
    # 筒：軸 D に沿って進みながら、幅を周方向に巻く
    u = (s - 0.40) / 0.60
    C, D = tube_axis(u)
    rho = E('II_R0','0.12') + E('II_R1','0.02') * smoothstep(0.2, 1.0, u)
    C = C + Vector((0, 0, rho - E('II_TDROP','0.015') * smoothstep(0.0, 0.5, u)))
    th = math.radians(mix(E('II_TH0','250'), E('II_TH1','300'), smoothstep(0.0, 1.0, u)))
    phi0 = math.radians(mix(70, 105, u) + PHI_OFF)

    up = Vector((0, 0, 1)); side = D.cross(up).normalized(); up2 = side.cross(D).normalized()
    ang = phi0 - CURL_DIR * th * v
    tube = C + rho * (math.cos(ang) * side + math.sin(ang) * up2)
    b = smoothstep(E('II_B0','0.24'), E('II_B1','0.70'), s)
    if E('II_SQ','1') > 0:
        fan.z = 0.5 * (fan.z + math.sqrt(fan.z * fan.z + 4e-5))   # 床で柔らかく受ける
    return fan.lerp(tube, b)


FAN_DROP = 0.0
FAN_DROP = min(base_point(k / 60 * 0.3, j / 8).z for k in range(61) for j in range(9))


def depth(s, v):
    b = smoothstep(0.24, 0.70, s)
    calm = 1.0 - E('II_CALM','0.2') * math.exp(-((s - SB) / E('II_CW','0.06')) ** 2)   # つなぎは折りを浅く
    fan_d = (0.0015 + E('II_FD','0.02') * v ** 1.2) * mix(E('II_FOOT','0.2'), 1.0, smoothstep(0.0, 0.10, s))
    tube_d = E('II_TD','0.014') + E('II_TE','0.0015') * (abs(v - 0.5) * 2) ** E('II_TEP','2')
    _fl = smoothstep(E('II_FL0','2'), 1.0, s)
    return mix(mix(fan_d, tube_d, b), E('II_FLD','0.010') * (0.3 + 0.7 * v), _fl) * calm


ns = N_PLEAT * SUB + 1
grid = []
for k in range(ns):
    _s0 = (k // SUB) / N_PLEAT; _bb = smoothstep(0.35, 0.6, smap(_s0)); _fr = mix(FR_FAN[k % SUB], FR[k % SUB], _bb)
    s = min(1.0, max(0.0, (k // SUB + _fr + (JIT[k // SUB] if 0 < k // SUB < N_PLEAT * TF else 0)) / N_PLEAT)) ; s = smap(s)
    grid.append([base_point(s, j / (NV - 1)) for j in range(NV)])
verts = []
eps = 1e-3
_GZ = min(q.z for row in grid for q in row)
for k in range(ns):
    _s0 = (k // SUB) / N_PLEAT; _bb = smoothstep(0.35, 0.6, smap(_s0)); _fr = mix(FR_FAN[k % SUB], FR[k % SUB], _bb)
    s = min(1.0, max(0.0, (k // SUB + _fr + (JIT[k // SUB] if 0 < k // SUB < N_PLEAT * TF else 0)) / N_PLEAT)) ; s = smap(s)
    _tt = [float(x) for x in os.environ.get('II_TRI', '1,-1,-1,-1').split(',')]
    _bt = smoothstep(SB - 0.05, SB + 0.05, s)
    _fl = smoothstep(E('II_FL0','2'), 1.0, s)   # 筒の先は再び扇のジグザグへ開く
    _bt = _bt * (1 - _fl)
    tri = mix([-1.0, 0.0, 1.0, 0.0][k % SUB], _tt[k % SUB], _bt)
    for j in range(NV):
        v = j / (NV - 1)
        p = grid[k][j]
        ds = base_point(min(1, s + eps), v) - base_point(max(0, s - eps), v)
        dv = base_point(s, min(1, v + 0.01)) - base_point(s, max(0, v - 0.01))
        nrm = ds.cross(dv).normalized()
        _ed = smoothstep(E('II_ED0','0.7'), 1.0, abs(v - 0.5) * 2) * _bt   # 帯の両端はジグザグ（縁を鋸歯に）
        _tri = mix(tri, [-1.0, 0.0, 1.0, 0.0][k % SUB], _ed)
        _fz = smoothstep(0.0, E('II_FZ','0.012'), p.z - _GZ) if E('II_FZ','0.012') > 0 else 1.0   # 床際は折りを寝かせる（潰れの絡まりを消す）
        verts.append(p + nrm * (depth(s, v) + E('II_EDD','0.010') * _ed) * _tri * _fz)
_zmin = min(v.z for v in verts)
verts = [v - Vector((0, 0, _zmin - 0.0004)) for v in verts]
faces = []
for k in range(int(E('II_SKIP','8')), ns - 1):   # 帯の頭（床で潰れる最初の折り）を切り落とす
    for j in range(NV - 1):
        a0 = k * NV + j
        faces.append((a0, a0 + 1, a0 + NV + 1, a0 + NV))
me = bpy.data.meshes.new("pleat")
me.from_pydata([tuple(v) for v in verts], [], faces); me.update()
for poly in me.polygons:
    poly.use_smooth = True
sharp = me.attributes.new("sharp_edge", 'BOOLEAN', 'EDGE')
for e in me.edges:
    a0, b0 = e.vertices
    if a0 // NV == b0 // NV and (a0 // NV) % SUB in (0, 2):
        sharp.data[e.index].value = True
sheet = bpy.data.objects.new("sheet", me); scene.collection.objects.link(sheet)
sol = sheet.modifiers.new("paper", 'SOLIDIFY')
sol.thickness = 0.0007; sol.offset = 0.0; sol.use_even_offset = False

paper = principled("paper", (0.80, 0.79, 0.76, 1.0), rough=0.8)
pp = paper.node_tree.nodes["Principled BSDF"]
pp.inputs["Subsurface Weight"].default_value = 0.06
pp.inputs["Subsurface Radius"].default_value = (1.0, 0.95, 0.85)
pp.inputs["Subsurface Scale"].default_value = 0.002
pp.inputs["Specular IOR Level"].default_value = 0.25
_pn, _pl = paper.node_tree.nodes, paper.node_tree.links
_nz = _pn.new("ShaderNodeTexNoise"); _nz.inputs["Scale"].default_value = 2600.0; _nz.inputs["Detail"].default_value = 4.0
_bp = _pn.new("ShaderNodeBump"); _bp.inputs["Strength"].default_value = 0.08; _bp.inputs["Distance"].default_value = 0.0002
_pl.new(_nz.outputs["Fac"], _bp.inputs["Height"]); _pl.new(_bp.outputs["Normal"], pp.inputs["Normal"])
_aos = float(os.environ.get('II_AO', '1'))
if _aos > 0:   # 溝の奥を暗く：AO（距離＝溝の深さ程度）で基色を落とす
    _ao = _pn.new("ShaderNodeAmbientOcclusion"); _ao.inside = False; _ao.samples = 8
    _ao.inputs["Distance"].default_value = float(os.environ.get('II_AOD', '0.010'))
    _ao.inputs["Color"].default_value = pp.inputs["Base Color"].default_value[:]
    _gm = _pn.new("ShaderNodeMath"); _gm.operation = 'POWER'
    _l2 = _pl.new(_ao.outputs["AO"], _gm.inputs[0]); _gm.inputs[1].default_value = _aos
    _mx = _pn.new("ShaderNodeMix"); _mx.data_type = 'RGBA'; _mx.blend_type = 'MULTIPLY'
    _mx.inputs["Factor"].default_value = 1.0
    _mx.inputs[6].default_value = pp.inputs["Base Color"].default_value[:]
    _pl.new(_gm.outputs[0], _mx.inputs[7])
    _pl.new(_mx.outputs[2], pp.inputs["Base Color"])
sheet.data.materials.append(paper)

rig = bpy.data.objects.new("rig", None); scene.collection.objects.link(rig)
rig.location = (0.05, 0.0, 0.0)
sheet.parent = rig; sheet.location = (-0.05, 0, 0)
parts = [sheet]

# ------------------------------------------------------------- 光：右奥の低い1灯（長い落ち影を左手前へ）＋弱い起こし
key = area("key", (E('II_KX','1.4'), E('II_KY','0.0'), E('II_KZ','0.45')), E('II_KS','0.8'), E('II_KE','380'), (1.0, 0.93, 0.82), target=(0.0, 0.0, 0.15))
key.data.spread = math.radians(E('II_SPREAD','70'))
fill = area("fill", (-1.2, -1.8, 0.9), 2.5, 3, (0.90, 0.95, 1.0), target=(0, 0, 0.15))
fill.data.energy = E('II_FILL','40')
key_light = key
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
TGT = Vector((E('II_TX','-0.10'), E('II_TY','-0.04'), E('II_TZ','0.12')))
HERO = (TGT + (Vector((0.06, -2.20, 0.58)) * E('II_CD','1.05')), TGT)
KEY0 = Vector((E('II_KX','1.4'), E('II_KY','0.0'), E('II_KZ','0.45')))
SHOTS = [
    # 回り込み（引き）：右奥から扇の正面へ、輪の口越しに回り込む
    dict(sec=3.0, cam=lambda t: (orbit(TGT, 1.5, 0.50, 48 - 26 * ease(t)), TGT, 65, 8.0, None)),
    # マクロ：扇の上の縁（鋸歯）を右→左へなめる
    dict(sec=2.8, cam=lambda t: (lerp((E('II_M0X','-0.05'), -0.75, E('II_MZ','0.62')), (E('II_M1X','-0.35'), -0.80, E('II_MZ','0.62')), ease(t)),
                                 lerp((E('II_M0X','-0.05') - 0.02, 0.0, E('II_MTZ','0.30')), (E('II_M1X','-0.35') - 0.02, 0.0, E('II_MTZ','0.30')), ease(t)),
                                 130, 2.8, None)),
    # 光の走り：カメラはゆっくり寄り、キーが手前から奥へ回って扇の上の斜めの影が動く
    dict(sec=2.7, cam=lambda t: (lerp(TGT + Vector((-0.25, -1.55, 0.30)), TGT + Vector((-0.18, -1.40, 0.26)), ease(t)),
                                 TGT + Vector((-0.12, 0, 0.05)), 85, 5.6, None)),
    # 決め：hero の構図に入って止まる
    dict(sec=3.0, cam=lambda t: (lerp(HERO[0] + Vector((0.25, 0.15, 0.10)), HERO[0], ease_out(min(1.0, t / 0.6))), HERO[1],
                                 LOOK["lens"], LOOK["fstop"], None)),
]
shot_start, N_FRAMES = [], 0
for sh in SHOTS:
    shot_start.append(N_FRAMES + 1)
    sh["frames"] = round(sh["sec"] * FPS)
    N_FRAMES += sh["frames"]
STILL_FRAME = N_FRAMES


RIG_YAW = float(os.environ.get('II_YAW', '0'))


def pose(i, t, T):
    rig.rotation_euler = (0, 0, math.radians(RIG_YAW))


def light_path(i, t):
    if i == 2:
        key_light.location = KEY0 + Vector((0.0, -0.5 + 0.6 * ease(t), 0.0))
    else:
        key_light.location = KEY0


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
        rig.keyframe_insert("rotation_euler", frame=f)
        light_path(i, t)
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
    still(os.path.join(OUT, os.environ.get("II_OUT", "_test.png")), int(os.environ.get("II_LS","720")), 48)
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
    # glb はビューアで回して見せる：紙を床の上でゆっくり1回転（描画には効かない＝最後に書き出すだけ）
    for f in range(1, N_FRAMES + 2, 12):
        sheet.rotation_euler = (0, 0, 2 * math.pi * (f - 1) / N_FRAMES)
        sheet.keyframe_insert("rotation_euler", frame=f)
    names = {o.name for o in parts}
    for o in bpy.data.objects:
        o.select_set(o.name in names)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "model.glb"), export_format='GLB',
                              use_selection=True, export_animations=True, export_yup=True)
    print(">> GLB %.1fMB" % (os.path.getsize(os.path.join(OUT, "model.glb")) / 1e6))
    scene.frame_end = N_FRAMES

print(">> ALL DONE")
