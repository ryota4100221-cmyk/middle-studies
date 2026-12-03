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

# ------------------------------------------------------------- LOOK（036 COLUMN）
# 基準：Tony Cragg「Elliptical Column」— 快晴の屋外・逆光・見上げ・鏡面の積層柱
LOOK = dict(
    aspect=(4, 5),
    lens=55,
    fstop=8.0,
    view="AgX",
    look="AgX - Medium High Contrast",
    exposure=0.0,
)
FPS = 24
SKY_ZENITH = (0.13, 0.52, 1.30, 1)     # 天頂の濃い青（linear）
SKY_HORIZON = (0.40, 0.86, 1.36, 1)    # 地平の淡い水色
SUN_GLOW = 0.45
SUN_DISC = 4.0
TREE_ZCUT = 0.26                       # カメラに写る木はこの仰角(sin)より下だけ
SKY_KEY = (0.45, 0.95)                   # HDRI の明るさでこの範囲を空とみなして差し替える
TREE_TINT = (0.42, 0.62, 0.32, 1)      # 葉を濃い緑へ
GROUND_GAIN = 2.0                      # 下半球（地面）を日の当たる舗装の明るさへ
HDRI_ROT_DEG = 200
LEAF_COL = (0.13, 0.25, 0.04, 1)
TREE_N = 26
FRAME_PALMS = [(3.6, 8.5, 5.3), (9.0, 13.0, 6.4), (-4.2, 9.5, 4.0)]
FRAME_TREES = [  # (x, y, 天辺の高さ, 半径) 画面の右下に高く・左下に低く
    (4.6, 15.0, 8.6, 3.2), (7.5, 20.0, 7.4, 3.6), (2.4, 21.0, 6.0, 3.0),
    (-3.6, 17.0, 5.4, 3.0), (-7.0, 14.0, 4.4, 2.8), (0.4, 25.0, 4.6, 3.2),
]
HOUSE = (-12.0, 11.5, 8.0, 6.0, 2.6, math.radians(-20))
PAVE_R = 3.5
HOUSES_BEHIND = [  # カメラの背後と脇（画面には写らない・鏡面に映る）
    (-5.0, -11.5, 12.0, 6.0, 4.4, math.radians(8)),
    (7.5, -9.0, 8.0, 6.0, 4.0, math.radians(-30)),
    (10.5, 2.0, 6.0, 9.0, 4.2, math.radians(10)),
    (-7.5, -2.0, 6.0, 7.0, 3.2, math.radians(25)),   # 2晩目：赤い屋根を近く低く（側面に赤を映す）
    (3.5, -11.0, 7.0, 4.0, 3.0, math.radians(-12)),
]
GROUND_COL = (0.62, 0.56, 0.50, 1)
import glob
HDRI = sorted(glob.glob('/Applications/Blender.app/Contents/Resources/*/datafiles/studiolights/world/forest.exr'))[0]

def res(long_side):
    a, b = LOOK["aspect"]
    if a >= b:
        return long_side, round(long_side * b / a / 2) * 2
    return round(long_side * a / b / 2) * 2, long_side


def hex_to_linear(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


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


# ------------------------------------------------------------- 舞台：空（森のHDRIの白い空を青空に差し替える）
import numpy as np
HERO_CAM = Vector((0.25, -6.2, 0.1))
TGT = Vector((0.30, 0.0, 2.87))
SUN_DIR = (Vector((-0.05, 0.6, 3.75)) - HERO_CAM).normalized()   # 太陽：柱の上端の真裏（カメラから見て）
world = bpy.data.worlds.new("world"); scene.world = world
world.use_nodes = True
nt = world.node_tree; N = nt.nodes; Lk = nt.links
for n in list(N):
    N.remove(n)
out = N.new("ShaderNodeOutputWorld")
bg = N.new("ShaderNodeBackground")
Lk.new(bg.outputs[0], out.inputs[0])
tc = N.new("ShaderNodeTexCoord")
mp = N.new("ShaderNodeMapping"); mp.inputs["Rotation"].default_value[2] = math.radians(HDRI_ROT_DEG if 'HDRI_ROT_DEG' in globals() else 200)
Lk.new(tc.outputs["Generated"], mp.inputs[0])
env = N.new("ShaderNodeTexEnvironment"); env.image = bpy.data.images.load(HDRI)
Lk.new(mp.outputs[0], env.inputs[0])
# 方向ベクトル
sep = N.new("ShaderNodeSeparateXYZ"); Lk.new(tc.outputs["Generated"], sep.inputs[0])

def mathn(op, a, b=None, clamp=False):
    m = N.new("ShaderNodeMath"); m.operation = op; m.use_clamp = clamp
    for k, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            m.inputs[k].default_value = v
        else:
            Lk.new(v, m.inputs[k])
    return m.outputs[0]

def mixc(fac, c1, c2):
    m = N.new("ShaderNodeMix"); m.data_type = 'RGBA'
    for sock, v in ((m.inputs[0], fac), (m.inputs[6], c1), (m.inputs[7], c2)):
        if isinstance(v, tuple):
            sock.default_value = v
        elif isinstance(v, (int, float)):
            sock.default_value = v
        else:
            Lk.new(v, sock)
    return m.outputs[2]

z = sep.outputs[2]
# 青空のグラデーション（地平の淡い水色 → 天頂の濃い青）
zz = mathn('POWER', mathn('MAXIMUM', z, 0.0), 0.55)
sky = mixc(zz, SKY_HORIZON, SKY_ZENITH)
# 太陽の滲み
dot = N.new("ShaderNodeVectorMath"); dot.operation = 'DOT_PRODUCT'
Lk.new(tc.outputs["Generated"], dot.inputs[0]); dot.inputs[1].default_value = SUN_DIR
glow = mathn('MULTIPLY', mathn('POWER', mathn('MAXIMUM', dot.outputs["Value"], 0.0), 400.0), SUN_GLOW)
disc = mathn('MULTIPLY', mathn('POWER', mathn('MAXIMUM', dot.outputs["Value"], 0.0), 3000.0), SUN_DISC)
sunadd = mathn('ADD', glow, disc)
skyl = N.new("ShaderNodeMix"); skyl.data_type = 'RGBA'; skyl.blend_type = 'ADD'; skyl.inputs[0].default_value = 1.0
Lk.new(sky, skyl.inputs[6]); skyl.inputs[7].default_value = (1.0, 0.97, 0.9, 1)
# ADD は色×係数で足す：係数に sunadd
skyl.inputs[0].default_value = 1.0
mulsun = N.new("ShaderNodeMix"); mulsun.data_type = 'RGBA'; mulsun.blend_type = 'MULTIPLY'; mulsun.inputs[0].default_value = 1.0
mulsun.inputs[6].default_value = (1.0, 0.96, 0.88, 1); Lk.new(sunadd, mulsun.inputs[7])
Lk.new(mulsun.outputs[2], skyl.inputs[7])
skycol = skyl.outputs[2]
# HDRIの白い空だけを抜く（明るく・彩度が低い所＝空）
bw = N.new("ShaderNodeRGBToBW"); Lk.new(env.outputs[0], bw.inputs[0])
key = N.new("ShaderNodeMapRange"); Lk.new(bw.outputs[0], key.inputs[0])
key.inputs[1].default_value = SKY_KEY[0]; key.inputs[2].default_value = SKY_KEY[1]
keyz = mathn('MULTIPLY', key.outputs[0], mathn('MAP_RANGE' if False else 'MULTIPLY', mathn('MINIMUM', mathn('MAXIMUM', mathn('MULTIPLY', z, 8.0), 0.0), 1.0), 1.0))
# 木々・地面は少し暖かく・強さを合わせる
treesc = N.new("ShaderNodeMix"); treesc.data_type = 'RGBA'; treesc.blend_type = 'MULTIPLY'; treesc.inputs[0].default_value = 1.0
Lk.new(env.outputs[0], treesc.inputs[6]); treesc.inputs[7].default_value = TREE_TINT
# 下半球：明るく・彩度を落とす（日の当たる舗装）
gbw = N.new("ShaderNodeRGBToBW"); Lk.new(env.outputs[0], gbw.inputs[0])
gcol = N.new("ShaderNodeMix"); gcol.data_type = 'RGBA'; gcol.inputs[0].default_value = 0.6
Lk.new(env.outputs[0], gcol.inputs[6]); Lk.new(gbw.outputs[0], gcol.inputs[7])
gm = N.new("ShaderNodeMix"); gm.data_type = 'RGBA'; gm.blend_type = 'MULTIPLY'; gm.inputs[0].default_value = 1.0
Lk.new(gcol.outputs[2], gm.inputs[6]); gm.inputs[7].default_value = (GROUND_GAIN, GROUND_GAIN * 0.97, GROUND_GAIN * 0.92, 1)
below = N.new("ShaderNodeMapRange"); Lk.new(z, below.inputs[0]); below.inputs[1].default_value = 0.02; below.inputs[2].default_value = -0.04
lower = mixc(below.outputs[0], treesc.outputs[2], gm.outputs[2])
final = mixc(keyz, lower, skycol)
lp = N.new("ShaderNodeLightPath")
zc = N.new("ShaderNodeMapRange"); Lk.new(z, zc.inputs[0]); zc.inputs[1].default_value = TREE_ZCUT; zc.inputs[2].default_value = TREE_ZCUT + 0.10
camfac = 1.0
camcol = skycol
final2 = mixc(lp.outputs["Is Camera Ray"], final, camcol)
Lk.new(final2, bg.inputs[0])
bg.inputs[1].default_value = 1.0

# ------------------------------------------------------------- 被写体：楕円の層を曲がった軸に積む
# 層ごとに 長径a・短径b・向きθ・長径方向のずれ sh・軸からのずれ を持ち、層の境は細い溝（g）でつなぐ
H = 5.0
rng = np.random.default_rng(36)
# 2晩目（12/4）作り直し：円盤の積み重ね → らせんに巻き上がる1本の帯
#   (u, z) の点で「らせん座標」t = z/PITCH - u/2π を取り、frac(t)=0 が溝。帯の通し番号 q = floor(t) + u/2π は
#   u を1周しても連続＝1本の帯。帯の張り出し（量・向き）を q の関数にして、舌も帯の一区間として出す
PITCH = 0.50
CORE = 0.21
NV, NU = 2200, 256
ZB = -0.7
def axis(v):     # 軸：下は右、中ほどで左、上で右へ戻る（v は 0..1）
    return np.stack([0.30 * np.sin(1.6 * v * math.pi + 0.3) + 0.25 - 0.45 * v,
                     0.22 * np.sin(1.3 * v * math.pi + 1.0),
                     v * H], -1)
zz = np.linspace(ZB, H, NV)
v = np.clip(zz / H, 0, 1)
u = np.linspace(0, 2 * math.pi, NU, endpoint=False)
U = np.broadcast_to(u[None, :], (NV, NU))
Zg = np.broadcast_to(zz[:, None], (NV, NU))
t = Zg / PITCH - U / (2 * math.pi)
k = np.floor(t); frac = t - k
q = k + U / (2 * math.pi)                        # 帯の通し位置（巻き数）
qh = np.clip((q + 0.5) * PITCH / H, 0, 1)        # 帯の高さ（0..1）
# 帯の張り出しの向き：1巻きで約140°ずつ回る＋ゆらぎ（左右に交互に膨らむ）
TH = math.radians(-20) + 2 * math.pi * 0.39 * q + 0.5 * np.sin(2.3 * q)
AMP = (0.44 + 0.08 * np.sin(3.1 * q + 0.7) + 0.04 * np.sin(7.3 * q)) * (1.25 - 0.35 * qh)
AMP = AMP * (1 - 0.25 * np.clip((qh - 0.8) / 0.2, 0, 1))
lobe = 0.5 + 0.5 * np.cos(U - TH)
bulge = AMP * (0.45 + 0.55 * lobe ** 1.3)
# 舌：下から2巻き目の帯が右手前へ大きく流れる
QT = 2.9; THT = math.radians(-12)
tongue = 0.72 * np.exp(-((q - QT) / 0.36) ** 2) * np.clip(np.cos(U - THT), 0, 1) ** 0.7
bulge = bulge + tongue
# 帯の断面：溝で芯まで落ち、帯の中ほどで丸く張る（下側をやや強く＝下向きの面が広い）
_e = 0.0008
prof = ((np.sin(math.pi * frac) ** 2 + _e) ** 0.15 - _e ** 0.15) / ((1 + _e) ** 0.15 - _e ** 0.15) * (1 + 0.18 * (0.5 - frac))
R = CORE + bulge * prof
# 芯の断面を楕円に（高さで向きが回る）
PHI = 1.1 * v[:, None] * math.pi
R = R * (1 + 0.16 * np.cos(2 * (U - PHI)))
# 面の細かいうねり＝映り込みを波打たせる
R = R * (1 + 0.055 * np.sin(3 * U + 5.0 * Zg) + 0.035 * np.sin(5 * U - 3.0 * Zg + 1.3) + 0.02 * np.sin(9 * U + 11 * Zg) + 0.012 * np.sin(13 * U - 17 * Zg + 0.4))
# 天辺を閉じる
capz = H - 0.30
cap = np.sqrt(np.clip(1 - ((Zg - capz) / 0.30) ** 2, 0, 1))
R = np.where(Zg > capz, R * cap, R)
C = axis(v)
X = C[:, 0, None] + R * np.cos(U)
Y = C[:, 1, None] + R * np.sin(U)
# 張り出した先ほど下へ垂らす（舌と帯の縁が下へ流れる）
sp = np.sin(math.pi * frac)
Z = Zg - 0.07 * (bulge * sp) ** 1.5 - 0.10 * tongue * sp ** 1.5
# 帯の傾き：断面ごとに傾ける（向きは高さで回る）＝帯が手前を斜めに横切る
Z = Z + 0.0 * np.cos(U - (0.6 + 0.5 * Zg))
verts = np.stack([X, Y, Z], -1).reshape(-1, 3)
faces = []
for i in range(NV - 1):
    for j in range(NU):
        j2 = (j + 1) % NU
        faces.append((i * NU + j, i * NU + j2, (i + 1) * NU + j2, (i + 1) * NU + j))
cme = bpy.data.meshes.new("column")
cme.from_pydata(verts.tolist(), [], faces); cme.update()
col = bpy.data.objects.new("column", cme); scene.collection.objects.link(col)
bm = bmesh.new(); bm.from_mesh(cme)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(cme); bm.free()
for p in cme.polygons:
    p.use_smooth = True
steel = principled("mirror-steel", (0.92, 0.92, 0.93, 1), rough=0.035, metal=1.0)
col.data.materials.append(steel)
parts = [col]

# ------------------------------------------------------------- 周りの木（葉の群れ）
# カメラには画面の下2割に・鏡面には側面いっぱいに映る。逆光なのでカメラ側は暗い緑
leaf_me = bpy.data.meshes.new("leaf")
lv = [(0, 0, 0), (0.5, 0.18, 0), (1.0, 0, 0), (0.5, -0.18, 0)]
leaf_me.from_pydata(lv, [], [(0, 1, 2, 3)]); leaf_me.update()
leafmat = bpy.data.materials.new("leaf"); leafmat.use_nodes = True
lp_ = leafmat.node_tree.nodes["Principled BSDF"]
lp_.inputs["Base Color"].default_value = LEAF_COL
_ln = leafmat.node_tree.nodes.new("ShaderNodeTexNoise"); _ln.inputs["Scale"].default_value = 3.0
_lr = leafmat.node_tree.nodes.new("ShaderNodeValToRGB")
_lr.color_ramp.elements[0].color = (LEAF_COL[0] * 0.45, LEAF_COL[1] * 0.5, LEAF_COL[2] * 0.5, 1)
_lr.color_ramp.elements[1].color = (LEAF_COL[0] * 0.95, LEAF_COL[1] * 0.95, LEAF_COL[2] * 0.9, 1)
leafmat.node_tree.links.new(_ln.outputs["Fac"], _lr.inputs[0]); leafmat.node_tree.links.new(_lr.outputs[0], lp_.inputs["Base Color"])
lp_.inputs["Roughness"].default_value = 0.75
lp_.inputs["Specular IOR Level"].default_value = 0.2
lp_.inputs["Subsurface Weight"].default_value = 0.0
lp_.inputs["Transmission Weight"].default_value = 0.0
# 逆光で透ける葉：Principled と Translucent を混ぜる
_tr = leafmat.node_tree.nodes.new("ShaderNodeBsdfTranslucent"); _tr.inputs["Color"].default_value = (0.10, 0.20, 0.03, 1)
_mx = leafmat.node_tree.nodes.new("ShaderNodeMixShader"); _mx.inputs[0].default_value = 0.35
_o = leafmat.node_tree.nodes["Material Output"]
leafmat.node_tree.links.new(lp_.outputs[0], _mx.inputs[1]); leafmat.node_tree.links.new(_tr.outputs[0], _mx.inputs[2])
leafmat.node_tree.links.new(_mx.outputs[0], _o.inputs[0])
try:
    lp_.inputs["Sheen Weight"].default_value = 0.0
except Exception:
    pass
trng = np.random.default_rng(7)
tv, tf = [], []
def add_canopy(cx, cy, cz, rx, rz, n, leaf):
    pts = trng.normal(size=(n, 3)); pts /= np.linalg.norm(pts, axis=1)[:, None]
    rr = trng.random(n) ** 0.35
    pts *= rr[:, None]
    pts[:, 0] *= rx; pts[:, 1] *= rx; pts[:, 2] *= rz
    # 小さな塊（房）に寄せる
    for k in range(n):
        base = len(tv)
        q = Vector(trng.normal(size=3)).normalized()
        e = Vector(trng.normal(size=3)).normalized().cross(q).normalized()
        f = q.cross(e)
        L = leaf * (0.6 + 0.8 * trng.random())
        o = Vector((cx + pts[k, 0], cy + pts[k, 1], cz + pts[k, 2]))
        tv.extend([tuple(o), tuple(o + e * 0.5 * L + f * 0.2 * L), tuple(o + e * L), tuple(o + e * 0.5 * L - f * 0.2 * L)])
        tf.append((base, base + 1, base + 2, base + 3))
cores = []
def tree(cx, cy, top, R, nleaf=30000):
    """房を3〜5個集めて1本にする（輪郭を崩す）。top＝天辺の高さ"""
    k = int(trng.integers(5, 9))
    for j in range(k):
        r = R * trng.uniform(0.45, 0.75)
        ox, oy = trng.normal(0, R * 0.6), trng.normal(0, R * 0.35)
        oz = top - r - trng.uniform(0, R * 0.9) * (j > 0)
        add_canopy(cx + ox, cy + oy, oz, r, r * trng.uniform(0.75, 1.05), int(nleaf * (r / R) ** 2), 0.12)
        cores.append((cx + ox, cy + oy, oz, r * 0.5, r * 0.48))
def palm(cx, cy, h, nfr=16, flen=3.2):
    """シュロ：わずかに傾いた幹＋放射状の葉軸＋両側の小葉（細い板）"""
    lean = Vector((trng.normal(0, 0.15), trng.normal(0, 0.15), 1)).normalized()
    top = Vector((cx, cy, -0.6)) + lean * (h + 0.6)
    # 幹（8角の筒）
    nb = len(trunk_v)
    for i in range(9):
        z = i / 8
        c = Vector((cx, cy, -0.6)) + lean * (h + 0.6) * z
        r = 0.22 * (1 - 0.3 * z)
        for j in range(8):
            a = j / 8 * 2 * math.pi
            trunk_v.append((c.x + r * math.cos(a), c.y + r * math.sin(a), c.z))
    for i in range(8):
        for j in range(8):
            j2 = (j + 1) % 8
            trunk_f.append((nb + i * 8 + j, nb + i * 8 + j2, nb + (i + 1) * 8 + j2, nb + (i + 1) * 8 + j))
    for k in range(nfr):
        az = k / nfr * 2 * math.pi + trng.normal(0, 0.15)
        el = trng.uniform(-0.2, 0.9)          # 上向き〜垂れ下がり
        L = flen * trng.uniform(0.75, 1.1)
        d0 = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        side = Vector((-math.sin(az), math.cos(az), 0))
        N = 44
        for i in range(2, N):
            t = i / N
            # 葉軸は放物線で垂れる
            p = top + d0 * (L * t) + Vector((0, 0, -1.0 * L * t * t))
            ll = 0.95 * math.sin(math.pi * min(1.0, t * 1.05)) ** 0.7 + 0.1
            for sgn in (-1, 1):
                dirl = (side * sgn * trng.uniform(0.6, 1.0) + Vector((0, 0, trng.uniform(-0.95, -0.25))) + d0 * 0.45).normalized()
                w = side.cross(dirl).normalized() * 0.022
                b0 = len(tv)
                tip = p + dirl * ll * trng.uniform(0.8, 1.1)
                tv.extend([tuple(p - w), tuple(p + w), tuple(tip + w * 0.15), tuple(tip - w * 0.15)])
                tf.append((b0, b0 + 1, b0 + 2, b0 + 3))
trunk_v, trunk_f = [], []
for (cx, cy, h) in FRAME_PALMS:
    palm(cx, cy, h)
# 画面に写る木（位置を決めて置く）：右に高く、左に低く
for (cx, cy, top, R) in FRAME_TREES:
    tree(cx, cy, top, R)
# 映り込み用の木：画面の外だけ（カメラの視野 ±22° の外か、カメラより手前）
rrng = np.random.default_rng(11)
view = math.atan2(TGT.x - HERO_CAM.x, TGT.y - HERO_CAM.y)
placed = 0
for k in range(10):   # 映り込み用のシュロ（画面外）
    ang = rrng.uniform(0, 2 * math.pi); d = rrng.uniform(6, 16)
    cx, cy = d * math.sin(ang), d * math.cos(ang)
    if cy > 0 and abs(cx) < 9:
        cy = -abs(cy) - 6
    palm(cx, cy, rrng.uniform(4.5, 7.5))
# カメラの背後の近い木（側面の映り込みに暗部を作る）
for k in range(8):
    ang = math.pi + rrng.uniform(-1.1, 1.1); d = rrng.uniform(5, 12)
    tree(HERO_CAM.x + d * math.sin(ang), HERO_CAM.y + d * math.cos(ang), rrng.uniform(5.0, 8.0), rrng.uniform(2.0, 3.2), 14000)
# 柱のすぐ周り（画面外）の高い木：帯の側面を濃い緑で埋める（2晩目）
near = 0
while near < 14:
    ang = rrng.uniform(0, 2 * math.pi); d = rrng.uniform(4.5, 9.0)
    cx, cy = d * math.sin(ang), d * math.cos(ang)
    va = math.atan2(cx - HERO_CAM.x, cy - HERO_CAM.y)
    if abs((va - view + math.pi) % (2 * math.pi) - math.pi) < math.radians(55):
        continue
    if math.hypot(cx - HERO_CAM.x, cy - HERO_CAM.y) < 4.0:
        continue
    tree(cx, cy, rrng.uniform(6.0, 9.0), rrng.uniform(1.8, 2.8), 14000)
    near += 1
while placed < TREE_N:
    ang = rrng.uniform(0, 2 * math.pi); d = rrng.uniform(8, 22)
    cx, cy = d * math.sin(ang), d * math.cos(ang)
    va = math.atan2(cx - HERO_CAM.x, cy - HERO_CAM.y)
    if cy > HERO_CAM.y and abs((va - view + math.pi) % (2 * math.pi) - math.pi) < math.radians(24):
        continue
    tree(cx, cy, rrng.uniform(5.0, 8.5), rrng.uniform(2.2, 3.6), 16000)
    placed += 1
tme = bpy.data.meshes.new("trees"); tme.from_pydata(tv, [], tf); tme.update()
trees = bpy.data.objects.new("trees", tme); scene.collection.objects.link(trees)
trees.data.materials.append(leafmat)
trk = bpy.data.meshes.new("trunks"); trk.from_pydata(trunk_v, [], trunk_f); trk.update()
trko = bpy.data.objects.new("trunks", trk); scene.collection.objects.link(trko)
for p_ in trk.polygons:
    p_.use_smooth = True
bk = bpy.data.materials.new("bark"); bk.use_nodes = True
bnt = bk.node_tree; bpb = bnt.nodes["Principled BSDF"]; bpb.inputs["Roughness"].default_value = 0.9
bwv = bnt.nodes.new("ShaderNodeTexWave"); bwv.wave_type = 'BANDS'; bwv.bands_direction = 'Z'
bwv.inputs["Scale"].default_value = 3.0; bwv.inputs["Distortion"].default_value = 2.0
bcr = bnt.nodes.new("ShaderNodeValToRGB")
bcr.color_ramp.elements[0].color = (0.05, 0.04, 0.03, 1); bcr.color_ramp.elements[1].color = (0.22, 0.18, 0.13, 1)
bnt.links.new(bwv.outputs["Fac"], bcr.inputs[0]); bnt.links.new(bcr.outputs[0], bpb.inputs["Base Color"])
bbump = bnt.nodes.new("ShaderNodeBump"); bbump.inputs["Strength"].default_value = 0.6
bnt.links.new(bwv.outputs["Fac"], bbump.inputs["Height"]); bnt.links.new(bbump.outputs[0], bpb.inputs["Normal"])
trko.data.materials.append(bk)
coremat = principled("core", (0.025, 0.055, 0.015, 1), rough=0.9)
for (cx, cy, cz, rx, rz) in cores:
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1, location=(cx, cy, cz))
    co = bpy.context.object; co.scale = (rx, rx, rz)
    for vv in co.data.vertices:
        n_ = vv.co.normalized()
        vv.co = vv.co * (1.0 + 0.28 * math.sin(5.1 * n_.x + cx) * math.sin(4.3 * n_.y + cy) * math.sin(6.7 * n_.z) + 0.12 * trng.normal())
    co.data.materials.append(coremat)
# 赤い瓦屋根の低い建物（左奥・画面の左下の角に入る）
def roof_house(x, y, wdt, dep, hgt, rot):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, hgt / 2 - 0.6))
    hb = bpy.context.object; hb.scale = (wdt, dep, hgt); hb.rotation_euler[2] = rot
    bpy.ops.object.transform_apply(scale=True)
    wm = bpy.data.materials.new("wall"); wm.use_nodes = True
    wnt = wm.node_tree; wpb = wnt.nodes["Principled BSDF"]; wpb.inputs["Roughness"].default_value = 0.6
    wb = wnt.nodes.new("ShaderNodeTexBrick"); wb.offset = 0.0
    wb.inputs["Color1"].default_value = (0.02, 0.025, 0.03, 1); wb.inputs["Color2"].default_value = (0.05, 0.06, 0.07, 1)
    wb.inputs["Mortar"].default_value = (0.80, 0.78, 0.72, 1); wb.inputs["Scale"].default_value = 1.0
    wb.inputs["Mortar Size"].default_value = 0.35; wb.inputs["Brick Width"].default_value = 1.6; wb.inputs["Row Height"].default_value = 1.4
    wtc = wnt.nodes.new("ShaderNodeTexCoord"); wsep = wnt.nodes.new("ShaderNodeSeparateXYZ"); wcomb = wnt.nodes.new("ShaderNodeCombineXYZ")
    wnt.links.new(wtc.outputs["Object"], wsep.inputs[0])
    wadd = wnt.nodes.new("ShaderNodeMath"); wadd.operation = 'ADD'
    wnt.links.new(wsep.outputs[0], wadd.inputs[0]); wnt.links.new(wsep.outputs[1], wadd.inputs[1])
    wnt.links.new(wadd.outputs[0], wcomb.inputs[0]); wnt.links.new(wsep.outputs[2], wcomb.inputs[1])
    wno = wnt.nodes.new("ShaderNodeTexNoise"); wno.inputs["Scale"].default_value = 0.35
    wmix = wnt.nodes.new("ShaderNodeVectorMath"); wmix.operation = 'MULTIPLY_ADD'
    wnt.links.new(wno.outputs["Color"], wmix.inputs[0]); wmix.inputs[1].default_value = (0.5, 0.5, 0.0)
    wnt.links.new(wcomb.outputs[0], wmix.inputs[2])
    wnt.links.new(wmix.outputs[0], wb.inputs["Vector"])
    wb.inputs["Brick Width"].default_value = trng.uniform(1.2, 2.2); wb.inputs["Mortar Size"].default_value = trng.uniform(0.25, 0.45)
    wnt.links.new(wb.outputs["Color"], wpb.inputs["Base Color"])
    hb.data.materials.append(wm)
    # 寄棟の屋根
    rme = bpy.data.meshes.new("roof")
    W2, D2, ov, rh = wdt / 2 + 0.5, dep / 2 + 0.5, 0, 1.6
    rv = [(-W2, -D2, 0), (W2, -D2, 0), (W2, D2, 0), (-W2, D2, 0), (-W2 + D2, 0, rh), (W2 - D2, 0, rh)]
    rme.from_pydata(rv, [], [(0, 1, 5, 4), (1, 2, 5), (2, 3, 4, 5), (3, 0, 4)]); rme.update()
    rf = bpy.data.objects.new("roof", rme); scene.collection.objects.link(rf)
    rf.location = (x, y, hgt - 0.6); rf.rotation_euler[2] = rot
    rmat = bpy.data.materials.new("tile"); rmat.use_nodes = True
    nt2 = rmat.node_tree; pb = nt2.nodes["Principled BSDF"]; pb.inputs["Roughness"].default_value = 0.65
    wv = nt2.nodes.new("ShaderNodeTexWave"); wv.wave_type = 'BANDS'; wv.bands_direction = 'X'
    wv.inputs["Scale"].default_value = 9.0; wv.inputs["Distortion"].default_value = 0.0
    cr = nt2.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].color = (0.30, 0.08, 0.04, 1); cr.color_ramp.elements[1].color = (0.62, 0.20, 0.10, 1)
    nt2.links.new(wv.outputs["Fac"], cr.inputs[0]); nt2.links.new(cr.outputs[0], pb.inputs["Base Color"])
    rf.data.materials.append(rmat)
    return hb, rf
roof_house(*HOUSE)
for hh in HOUSES_BEHIND:
    roof_house(*hh)
# 地面（芝と舗装）：カメラには写らない高さ。鏡面の下面に映る
bpy.ops.mesh.primitive_plane_add(size=80, location=(0, 0, -0.6))
ground = bpy.context.object; ground.name = "ground"
gm_ = bpy.data.materials.new("brick"); gm_.use_nodes = True
gnt = gm_.node_tree; gpb = gnt.nodes["Principled BSDF"]; gpb.inputs["Roughness"].default_value = 0.8
br = gnt.nodes.new("ShaderNodeTexBrick")
br.inputs["Color1"].default_value = (0.86, 0.74, 0.68, 1); br.inputs["Color2"].default_value = (0.92, 0.88, 0.84, 1)
br.inputs["Bias"].default_value = 0.55
br.inputs["Mortar"].default_value = (0.84, 0.78, 0.72, 1); br.inputs["Scale"].default_value = 60.0
br.inputs["Mortar Size"].default_value = 0.03
grass = gnt.nodes.new("ShaderNodeTexNoise"); grass.inputs["Scale"].default_value = 18.0; grass.inputs["Detail"].default_value = 8.0
gcr = gnt.nodes.new("ShaderNodeValToRGB")
gcr.color_ramp.elements[0].color = (0.012, 0.025, 0.008, 1); gcr.color_ramp.elements[1].color = (0.09, 0.15, 0.03, 1)
gnt.links.new(grass.outputs["Fac"], gcr.inputs[0])
gtc = gnt.nodes.new("ShaderNodeTexCoord"); glen = gnt.nodes.new("ShaderNodeVectorMath"); glen.operation = 'LENGTH'
gnt.links.new(gtc.outputs["Object"], glen.inputs[0])
gstep = gnt.nodes.new("ShaderNodeMath"); gstep.operation = 'GREATER_THAN'; gstep.inputs[1].default_value = PAVE_R
gnt.links.new(glen.outputs["Value"], gstep.inputs[0])
gmix = gnt.nodes.new("ShaderNodeMix"); gmix.data_type = 'RGBA'
gnt.links.new(gstep.outputs[0], gmix.inputs[0]); gnt.links.new(br.outputs["Color"], gmix.inputs[6]); gnt.links.new(gcr.outputs[0], gmix.inputs[7])
gnt.links.new(gmix.outputs[2], gpb.inputs["Base Color"])
gpb.inputs["Emission Color"].default_value = (1.0, 0.93, 0.88, 1)
gpb.inputs["Emission Strength"].default_value = 0.3   # 木の影の中でも舗装が白く映る（2晩目）
ground.data.materials.append(gm_)

# 光：空そのもの＋太陽（木々の葉と地面を照らす代わりに、鏡面のいちばん明るい点として）
sund = bpy.data.lights.new("sun", 'SUN'); sund.energy = 4.5; sund.angle = math.radians(1.2)
sun = bpy.data.objects.new("sun", sund); scene.collection.objects.link(sun)
sun.rotation_euler = (-SUN_DIR).to_track_quat('-Z', 'Y').to_euler()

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
def axis_at(z):               # 柱の軸の位置（高さ z）
    c = axis(np.array([max(0.0, min(1.0, z / H))]))[0]
    return Vector((float(c[0]), float(c[1]), z))

# 036：マクロ → スライド → 押し込み → 決め（035 は 物の動き→マクロ→押し込み→決め）
SHOTS = [
    dict(sec=3.0,   # マクロ：帯の縁と溝を下から上へなめる（120mm・浅いピント）
         cam=lambda t: (lerp((0.75, -1.85, 1.25), (0.55, -1.75, 1.95), ease(t)),
                        axis_at(1.75 + 0.7 * ease(t)) + Vector((0.15, 0, 0.15)), 120, 4.0,
                        (axis_at(1.75 + 0.7 * ease(t)) - lerp((0.75, -1.85, 1.25), (0.55, -1.75, 1.95), ease(t))).length - 0.45)),
    dict(sec=3.0,   # スライド：低い位置を左→右へ。舌の下面の白と映り込みが流れる
         cam=lambda t: (lerp((-1.0, -3.9, 0.25), (1.0, -4.1, 0.35), ease(t)), Vector((0.5, -0.2, 2.15)),
                        50, 5.6, None)),
    dict(sec=3.0,   # 押し込み：柱のすぐ脇から頂を見上げて寄る（20mm）
         cam=lambda t: (lerp((0.95, -1.75, 0.3), (0.8, -1.35, 0.55), ease(t)), Vector((-0.05, 0, 4.0)), 20, 8.0, None)),
    dict(sec=3.0,   # 決め：右下から入って hero に止まる（後半1.2秒は静止）
         cam=lambda t: (lerp(HERO_CAM + Vector((0.45, -0.5, -0.12)), HERO_CAM, ease_out(min(1.0, t / 0.6))),
                        lerp(TGT + Vector((0.1, 0, -0.15)), TGT, ease_out(min(1.0, t / 0.6))),
                        LOOK["lens"], LOOK["fstop"], None)),
]
shot_start, N_FRAMES = [], 0
for sh in SHOTS:
    shot_start.append(N_FRAMES + 1)
    sh["frames"] = round(sh["sec"] * FPS)
    N_FRAMES += sh["frames"]
STILL_FRAME = N_FRAMES        # 最後のフレーム＝決めのカットが止まったところ＝hero


def pose(i, t, T):
    col.rotation_euler = (0, 0, 0)


key_light = None


def light_path(i, t):
    pass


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
scene.cycles.glossy_bounces = 12; scene.cycles.max_bounces = 16   # 溝の中で鏡が往復する＝4回では黒く切れる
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
    still(os.path.join(OUT, "_test.png"), 720, 48)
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
    # 柱は 56万頂点＝そのままだと 27MB。glb だけ間引く（8MB 以下・2晩目）
    dm = col.modifiers.new("dec", 'DECIMATE'); dm.ratio = 0.22
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "model.glb"), export_format='GLB',
                              use_selection=True, export_animations=True, export_yup=True, export_apply=True)
    col.modifiers.remove(dm)
    print(">> GLB %.1fMB" % (os.path.getsize(os.path.join(OUT, "model.glb")) / 1e6))
    scene.frame_end = N_FRAMES

print(">> ALL DONE")
