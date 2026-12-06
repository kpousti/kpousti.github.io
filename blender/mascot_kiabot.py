# Kia-bot, the film-quality version of the small desk robot in the Side builds chapter (kb.* in build_scenes.py):
# the same tapered torso with a speaker grille, brass collar, head on a neck joint, two amber eyes on a dark glass face,
# brass ears, an antenna with an amber tip and two short arms. Built from nothing every time this runs: no files are read.
# Third version (2026-12-03 evening): built once as a rig and posed, limbs that read as limbs, a brass plate on the back, a five-node mouth.
# Second version (2026-12-03, the manager's six demands): black enamel with a navy sheen on its edges, a thin black disc for a stand,
# thin strip reflections, eyes that light the glass, real legs, and a mouth that is a route traced on a small graph of road nodes.
#
#   /Applications/Blender.app/Contents/MacOS/Blender -b --python blender/mascot_kiabot.py -- <what> [samples]
#   what: draft  every pose small, on one sheet in film/src/mascot/ (for looking, not for showing)
#         final  the three pictures in mascot/concept/ (hero, acting sheet, at the size it is seen) and film/src/mascot/kiabot.blend
#         hero | acting | size   one of the three
#         pose:<name>            one pose, small, in film/src/mascot/ (for trying a pose out)
#         turn                   the hero pose from the front, the side, the back and three-quarters behind, small, in film/src/mascot/
#         compare                the first version beside the second, cut from the two hero pictures (no render)
#         fixes                  the arms-up pose 250 px tall (and twice that), and the back, in film/src/mascot/v3/
# Since the third version the three pictures go to film/src/mascot/v3/ (working pictures stay out of git).
# The hero run also prints two measurements from the finished picture (MEASURE lines): how dark the enamel reads, how much of the glass its reflections cover.
#
# The robot faces -Y and stands on z = 0. Every part is rigid and turns about its own origin:
#   kb.body (hips) > kb.neck (slides up and down) > kb.head (the ball it turns on) > glass, eyes, ears, antenna
#   kb.body > kb.upper.L/R (shoulder) > kb.fore.L/R (elbow) > kb.hand.L/R        (L is the +X side)
#   feet stand on the ground on their own (kb.sole > kb.foot, kb.ankle); thigh, knee and shin are placed between hip and ankle for each pose
import bpy, bmesh, math, os, sys, time, atexit
import numpy as np
from mathutils import Vector, Matrix, Quaternion
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "film", "src", "mascot"); OUT = os.path.join(WORK, "v3")   # working pictures stay out of git; mascot/ is only for what the page ships
MARK = os.environ.get("KB_NOTES", "/Users/kiapousti/Library/Application Support/Claude/side-session-notes/local_cefa127b-1df3-4b8c-938f-5c393f6b8b6d")
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
WHAT = ARGS[0] if ARGS else "draft"; SAMPLES = int(ARGS[1]) if len(ARGS) > 1 and ARGS[1].isdigit() else 0   # the film script's own arguments ("tests final") also reach here when it imports this file
INK = np.array([0x0e, 0x15, 0x1e], np.float32) / 255   # the page

X_, Y_, Z_, DOWN = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)), Vector((0, 0, -1))
def Q(axis, deg): return Quaternion(axis, math.radians(deg))
def smooth(a, b, x): t = min(1.0, max(0.0, (x - a) / (b - a))); return t * t * (3 - 2 * t)

# ---------------- shapes ----------------
class Geo:
    def __init__(s): s.V = []; s.F = []
    def add(s, V, F, M=None):
        b = len(s.V); s.V += [(M @ Vector(v)) if M else Vector(v) for v in V]; s.F += [tuple(b + i for i in f) for f in F]; return s

def rnd(pts, t, n=10):
    """round the inner corners of a line: each corner becomes a curve that starts t before it and ends t after"""
    P = [Vector(p) for p in pts]; out = [P[0]]
    for i in range(1, len(P) - 1):
        ti = t[i - 1] if isinstance(t, (list, tuple)) else t; a, b, c = P[i - 1], P[i], P[i + 1]
        if ti <= 0: out.append(b); continue
        p0 = b + (a - b).normalized() * min(ti, (b - a).length * 0.5); p2 = b + (c - b).normalized() * min(ti, (c - b).length * 0.5)
        for k in range(n + 1): u = k / n; out.append(p0 * (1 - u) ** 2 + b * 2 * u * (1 - u) + p2 * u * u)
    out.append(P[-1])
    return [tuple(p) for i, p in enumerate(out) if i == 0 or (p - out[i - 1]).length > 1e-7]

def lathe(prof, seg=128, sq=2.0, closed=False, flute=None, nfl=0, amp=0.0):
    """a side line of (r, z) spun round z. sq above 2 squares the section off; flute(z) ripples the radius; closed joins the line into a ring"""
    V, F, rings = [], [], []
    for (r, z) in prof:
        if r < 1e-9: rings.append([len(V)]); V.append((0, 0, z)); continue
        ring = []; f = flute(z) if flute else 0
        for k in range(seg):
            a = math.tau * k / seg; c, s = math.cos(a), math.sin(a); m = (abs(c) ** sq + abs(s) ** sq) ** (-1 / sq)
            if f: m *= 1 + amp * f * math.cos(nfl * a)
            ring.append(len(V)); V.append((r * m * c, r * m * s, z))
        rings.append(ring)
    for A, B in zip(rings, rings[1:] + ([rings[0]] if closed else [])):
        if len(A) == 1 and len(B) == 1: continue
        for k in range(seg):
            k2 = (k + 1) % seg
            F.append((A[0], B[k2], B[k]) if len(A) == 1 else (A[k], A[k2], B[0]) if len(B) == 1 else (A[k], A[k2], B[k2], B[k]))
    if not closed:
        if len(rings[0]) > 1: F.append(tuple(reversed(rings[0])))
        if len(rings[-1]) > 1: F.append(tuple(rings[-1]))
    return V, F

def capsule(L, r0, r1=None, n=24):
    """the side line of a rod with round ends: the top end's middle is the origin (the pivot), the other is L below it"""
    r1 = r0 if r1 is None else r1; h = math.pi / 2
    return [(r1 * math.sin(h * k / n), -L - r1 * math.cos(h * k / n)) for k in range(n + 1)] + [(r0 * math.cos(h * k / n), r0 * math.sin(h * k / n)) for k in range(n + 1)]

def superq(a, b, c, p, n=64, fn=None):
    """a box with every edge rounded off (|x/a|^p + |y/b|^p + |z/c|^p = 1), meshed as six square grids so there is no pole to pinch"""
    V, F = [], []
    for axis in range(3):
        for sgn in (-1, 1):
            base = len(V)
            for i in range(n + 1):
                for j in range(n + 1):
                    d = [0.0, 0.0, 0.0]; d[axis] = sgn; d[(axis + 1) % 3] = 2 * i / n - 1; d[(axis + 2) % 3] = 2 * j / n - 1
                    t = (abs(d[0]) ** p + abs(d[1]) ** p + abs(d[2]) ** p) ** (-1 / p); P = Vector((a * d[0] * t, b * d[1] * t, c * d[2] * t))
                    V.append(fn(P) if fn else P)
            F += [(base + i * (n + 1) + j, base + (i + 1) * (n + 1) + j, base + (i + 1) * (n + 1) + j + 1, base + i * (n + 1) + j + 1) for i in range(n) for j in range(n)]
    return V, F

def patch(n, ex, fn):
    """a square grid squeezed into a superellipse; fn(x, y, rho) places each point (x, y inside the unit outline, rho 0 in the middle and 1 on the rim)"""
    V = []
    for i in range(n + 1):
        for j in range(n + 1):
            u, v = 2 * i / n - 1, 2 * j / n - 1; s = max(abs(u), abs(v)); L = math.hypot(u, v)
            if L < 1e-12: V.append(fn(0, 0, 0)); continue
            dx, dy = u / L, v / L; R = (abs(dx) ** ex + abs(dy) ** ex) ** (-1 / ex); V.append(fn(dx * s * R, dy * s * R, s))
    F = [(i * (n + 1) + j, (i + 1) * (n + 1) + j, (i + 1) * (n + 1) + j + 1, i * (n + 1) + j + 1) for i in range(n) for j in range(n)]
    rim = [i * (n + 1) for i in range(n)] + [n * (n + 1) + j for j in range(n)] + [i * (n + 1) + n for i in range(n, 0, -1)] + [j for j in range(n, 0, -1)]
    return V, F, rim

def shell(n, ex, f_out, f_in):
    """two patches joined round the rim into one closed skin (the glass, the screen, a screw head)"""
    Vo, Fo, rim = patch(n, ex, f_out); Vi, Fi, _ = patch(n, ex, f_in); k = len(Vo); m = len(rim)
    return Vo + Vi, Fo + [tuple(k + i for i in f) for f in Fi] + [(rim[i], rim[(i + 1) % m], k + rim[(i + 1) % m], k + rim[i]) for i in range(m)]

def sweep(P, Nn, Bb, prof):
    """a closed ring: the outline prof (b, n) carried round the path P, b along Bb (away from the middle) and n along Nn (out of the surface)"""
    V, F, m, n = [], [], len(prof), len(P)
    for i in range(n): V += [P[i] + Bb[i] * pb + Nn[i] * pn for (pb, pn) in prof]
    for i in range(n):
        i2 = (i + 1) % n; F += [(i * m + j, i2 * m + j, i2 * m + (j + 1) % m, i * m + (j + 1) % m) for j in range(m)]
    return V, F

def tube(path, rad, seg=24):
    """a round tube through the points, flat at both ends; rad is one number or one per point"""
    P = [Vector(p) for p in path]; n = len(P); V, F = [], []
    T = [(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]).normalized() for i in range(n)]; u = T[0].orthogonal().normalized()
    for i in range(n):
        if i: u = T[i - 1].rotation_difference(T[i]) @ u
        u = (u - T[i] * u.dot(T[i])).normalized(); v = T[i].cross(u); r = rad[i] if hasattr(rad, "__len__") else rad
        V += [P[i] + (u * math.cos(math.tau * k / seg) + v * math.sin(math.tau * k / seg)) * r for k in range(seg)]
    for i in range(n - 1): F += [(i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k) for k in range(seg)]
    F.append(tuple(range(seg - 1, -1, -1))); F.append(tuple((n - 1) * seg + k for k in range(seg)))
    return V, F

def outline(a, b, ex, n):
    """n points evenly spaced round a superellipse"""
    t = np.linspace(0, math.tau, 6001); c, s = np.cos(t), np.sin(t)
    x = a * np.sign(c) * np.abs(c) ** (2 / ex); z = b * np.sign(s) * np.abs(s) ** (2 / ex)
    d = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(z)))]); u = np.linspace(0, d[-1], n, endpoint=False)
    return list(zip(np.interp(u, d, x), np.interp(u, d, z)))

def screw(r):
    """a slotted brass screw head, r wide, sitting on z = 0"""
    def top(x, y, rho): return Vector((r * x, r * y, 0.42 * r * math.sqrt(max(0.0, 1 - 0.8 * rho * rho)) - 0.3 * r * (1 - smooth(0.09, 0.2, abs(y)))))
    return shell(26, 2, top, lambda x, y, rho: Vector((r * x, r * y, -0.5 * r)))

def eye_outline(w, h, n=2.6, lift=0.0, lid=1.0, slope=0.0, hbr=1.0, m=44):
    """one eye as an outline. w, h: half width and height; lift bows the lower edge up (a smile, then a crescent); lid cuts the top flat (sleepy), slope tips the lid; hbr: how much of the lower half is there"""
    rows = []
    for k in range(m + 1):
        x = -w * math.cos(math.pi * k / m); q = max(0.0, 1 - abs(x / w) ** n) ** (1 / n)
        t = min(h * q, lid + slope * x); b = -h * hbr * q + lift * (1 - (x / w) ** 2)
        if t - b > 3e-4: rows.append((x, t, b))
    P = [Vector((x, t)) for x, t, b in rows] + [Vector((x, b)) for x, t, b in reversed(rows)]
    for _ in range(2):   # cut the corners twice so nothing on the face is sharp
        P = [p for i in range(len(P)) for p in (P[i] * 0.75 + P[(i + 1) % len(P)] * 0.25, P[i] * 0.25 + P[(i + 1) % len(P)] * 0.75)]
    return P

# ---------------- the head's surface, which the face is laid on ----------------
HA, HB, HC, HP, HT = 0.33, 0.255, 0.235, 4.2, 0.07   # half width, depth and height; how square; how much wider the jaw is than the crown
HCEN = Vector((0, -0.03, 0.29))                       # the head's middle, measured from the neck ball
GW, GH, GN, ZF = 0.262, 0.168, 3.4, -0.012            # the glass: half width and height, how square, how far below the middle
def head_fn(P): s = 1 - HT * P.z / HC; return Vector((P.x * s, P.y * s, P.z)) + HCEN
def head_front(X, Z):
    """the point on the front of the head at (X across, Z up from its middle) and the way out of the surface there"""
    def y(X, Z): s = 1 - HT * Z / HC; return -HB * s * max(1e-9, 1 - abs(X / (HA * s)) ** HP - abs(Z / HC) ** HP) ** (1 / HP)
    e = 1e-4; return Vector((X, y(X, Z), Z)) + HCEN, Vector(((y(X + e, Z) - y(X - e, Z)) / (2 * e), -1.0, (y(X, Z + e) - y(X, Z - e)) / (2 * e))).normalized()
def on_face(X, Z, out):
    P, N = head_front(X, Z); return P + N * out

TORSO = rnd([(0, 0), (0.19, 0), (0.214, 0.10), (0.168, 0.335), (0, 0.347)], [0.07, 0.09, 0.05], 14)
def chest(z):
    """how far out the front of the torso is at height z, and how far the surface leans back there"""
    rs, zs = [p[0] for p in TORSO], [p[1] for p in TORSO]; r = lambda z: float(np.interp(z, zs, rs))
    return r(z), math.atan(-(r(z + 0.004) - r(z - 0.004)) / 0.008)

HIP, SHX, SHZ, NECKZ, L1, L2, LL = 0.27, 0.2045, 0.262, 0.392, 0.152, 0.155, 0.124   # LL: thigh and shin, each
JOINT, HAND, ARM, LEG = 0.018, 0.04, 0.017, 0.016   # radius of an elbow or knee ball, of a hand, of an arm tube, of a leg tube

# ---------------- materials: all made here, nothing read from a file ----------------
def principled(name, **kw):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for k, v in kw.items():
        if k in b.inputs: b.inputs[k].default_value = v
        else: print("principled has no input", k)
    return m, nt, b
def node(nt, typ, **kw):
    n = nt.nodes.new(typ)
    for k, v in kw.items():
        if k in n.inputs: n.inputs[k].default_value = v
        else: setattr(n, k, v)
    return n
def wobble(nt, b, coords, lo, hi, scale, into, bump=0.0, bump_scale=300.0, normals=("Normal",)):
    """small imperfections: a slow cloud that varies one input between lo and hi (smudges), and a fine grain pressed into the surface"""
    n1 = node(nt, "ShaderNodeTexNoise", Scale=scale, Detail=5.0, Roughness=0.62); nt.links.new(coords, n1.inputs["Vector"])
    mr = node(nt, "ShaderNodeMapRange"); mr.inputs[1].default_value = 0.3; mr.inputs[2].default_value = 0.7; mr.inputs[3].default_value = lo; mr.inputs[4].default_value = hi
    nt.links.new(n1.outputs[0], mr.inputs[0])
    for k in into: nt.links.new(mr.outputs[0], b.inputs[k])
    if bump:
        n2 = node(nt, "ShaderNodeTexNoise", Scale=bump_scale, Detail=2.0); nt.links.new(coords, n2.inputs["Vector"])
        bp = node(nt, "ShaderNodeBump", Strength=bump, Distance=0.002); nt.links.new(n2.outputs[0], bp.inputs["Height"])
        for k in normals: nt.links.new(bp.outputs[0], b.inputs[k])

HAZE = 0.10   # how much of the eyes' light the inside of the glass catches
def materials():
    M = {}
    # stove enamel: black where you look straight at it, a navy sheen only where the surface turns away (the edges), under a hard clear coat
    m, nt, b = principled("kb enamel", **{"Roughness": 0.16, "Coat Weight": 1.0, "Coat Roughness": 0.03, "Coat IOR": 1.55})
    lw = node(nt, "ShaderNodeLayerWeight", Blend=0.42); ramp = node(nt, "ShaderNodeValToRGB"); e = ramp.color_ramp.elements
    e[0].position = 0.5; e[0].color = (0.0022, 0.0028, 0.004, 1); e[1].position = 0.97; e[1].color = (0.01, 0.03, 0.09, 1)
    nt.links.new(lw.outputs["Facing"], ramp.inputs[0]); nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    tc = node(nt, "ShaderNodeTexCoord"); wobble(nt, b, tc.outputs["Object"], 0.015, 0.13, 4.0, ["Coat Roughness"], 0.018, 520.0, ("Normal", "Coat Normal")); M["enamel"] = m
    M["shoe"] = principled("kb enamel satin", **{"Base Color": (0.0022, 0.0028, 0.004, 1), "Roughness": 0.3, "Coat Weight": 1.0, "Coat Roughness": 0.11, "Coat IOR": 1.55})[0]   # the same black rubbed satin, for the shoes: only the thin lights fall on it (no soft lights, no rim: those turned it grey), and their reflections come out soft
    M["stand"] = principled("kb enamel stand", **{"Base Color": (0.0022, 0.0028, 0.004, 1), "Roughness": 0.16, "Coat Weight": 1.0, "Coat Roughness": 0.04, "Coat IOR": 1.55})[0]   # the same black for the stand, without the sheen
    # brass: turned and lacquered, a little duller where it is handled and darker in the corners; "satin" is the same metal rubbed matt (the soles)
    for key, lo, hi in (("brass", 0.15, 0.36), ("satin", 0.36, 0.52)):
        m, nt, b = principled("kb " + key, **{"Base Color": (0.8, 0.51, 0.16, 1), "Metallic": 1.0, "Roughness": 0.24})
        tc = node(nt, "ShaderNodeTexCoord"); wobble(nt, b, tc.outputs["Object"], lo, hi, 7.0, ["Roughness"], 0.03, 420.0)
        ao = node(nt, "ShaderNodeAmbientOcclusion", Distance=0.035); ramp = node(nt, "ShaderNodeValToRGB"); e = ramp.color_ramp.elements
        e[0].position = 0.45; e[0].color = (0.17, 0.085, 0.025, 1); e[1].position = 0.92; e[1].color = (0.8, 0.51, 0.16, 1)
        nt.links.new(ao.outputs["AO"], ramp.inputs[0]); nt.links.new(ramp.outputs[0], b.inputs["Base Color"]); M[key] = m
    m, nt, b = principled("kb glass", **{"Base Color": (0.93, 0.95, 0.97, 1), "Roughness": 0.0, "IOR": 1.5, "Transmission Weight": 1.0})
    tc = node(nt, "ShaderNodeTexCoord"); wobble(nt, b, tc.outputs["Object"], 0.0, 0.035, 5.0, ["Roughness"]); M["glass"] = m
    m, nt, b = principled("kb screen", **{"Base Color": (0.045, 0.045, 0.05, 1), "Roughness": 0.7}); M["screen"] = m   # lit only by the eyes, so it stays black but for their glow
    # amber glass for the antenna tip and the chest lamp, each with a lit core inside
    m, nt, b = principled("kb amber glass", **{"Base Color": (1.0, 0.7, 0.28, 1), "Roughness": 0.03, "IOR": 1.48, "Transmission Weight": 1.0}); M["amber"] = m
    m, nt, b = principled("kb rubber", **{"Base Color": (0.014, 0.014, 0.016, 1), "Roughness": 0.62})
    tc = node(nt, "ShaderNodeTexCoord"); wobble(nt, b, tc.outputs["Object"], 0.5, 0.75, 30.0, ["Roughness"], 0.2, 600.0); M["rubber"] = m
    # a faint haze on the inside of the glass: it lets nearly everything through and catches a little of the eyes' light, which is the soft glow round them
    m = bpy.data.materials.new("kb haze"); m.use_nodes = True; nt = m.node_tree; out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent"); tl = nt.nodes.new("ShaderNodeBsdfTranslucent"); tl.inputs["Color"].default_value = (1.0, 0.82, 0.6, 1); mix = nt.nodes.new("ShaderNodeMixShader"); mix.inputs[0].default_value = HAZE
    nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(tl.outputs[0], mix.inputs[2]); nt.links.new(mix.outputs[0], out.inputs["Surface"]); M["haze"] = m
    return M
def glow(name, strength, radius=0.0, ball=False):
    """amber light. With a radius it is an eye: lit from behind, brightest in the middle and a deeper amber toward its edge. ball: a lit core, dimmer round its rim"""
    m, nt, b = principled(name, **{"Base Color": (0, 0, 0, 1), "Emission Color": (1.0, 0.45, 0.04, 1), "Emission Strength": strength})
    if radius:
        tc = node(nt, "ShaderNodeTexCoord"); ln = node(nt, "ShaderNodeVectorMath", operation="LENGTH"); nt.links.new(tc.outputs["Object"], ln.inputs[0]); mr = node(nt, "ShaderNodeMapRange")
        mr.inputs[1].default_value = 0.0; mr.inputs[2].default_value = radius; mr.inputs[3].default_value = strength * 1.3; mr.inputs[4].default_value = strength * 0.62
        nt.links.new(ln.outputs["Value"], mr.inputs[0]); nt.links.new(mr.outputs[0], b.inputs["Emission Strength"])
    if ball:
        lw = node(nt, "ShaderNodeLayerWeight", Blend=0.5); mr = node(nt, "ShaderNodeMapRange"); mr.inputs[3].default_value = strength * 1.4; mr.inputs[4].default_value = strength * 0.3
        nt.links.new(lw.outputs["Facing"], mr.inputs[0]); nt.links.new(mr.outputs[0], b.inputs["Emission Strength"])
    return m

# ---------------- the character: every part is made once, then posed ----------------
EYE = dict(w=0.046, h=0.064, n=2.6, lift=0.0, lid=1.0, slope=0.0, hbr=1.0, dx=0.0, dz=0.0)   # one eye with every number spelled out, so two eyes can be blended
def eye(**kw): return dict(EYE, **kw)
MOUTH = {f"A{i}": (-0.1125 + 0.075 * i, -0.106) for i in range(4)}; MOUTH.update({f"B{i}": (-0.15 + 0.075 * i, -0.138) for i in range(5)})   # the graph under the eyes: four nodes above, five below
MOUTH_ROADS = [(f"A{i}", f"A{i + 1}") for i in range(3)] + [(f"B{i}", f"B{i + 1}") for i in range(4)] + [(f"A{i}", f"B{i}") for i in range(4)] + [(f"A{i}", f"B{i + 1}") for i in range(4)]
SMILE = ["A0", "B1", "B2", "B3", "A3"]   # five nodes, a shallow U: its usual mouth, and the shape the film's cheapest path is matched to
BASE = dict(yaw=0, lean=0, roll=0, lift=0, neck=0, head=(0, 0, 0), ant=(0.0, 0.0), glow=1.0, bulb=1.0, route=SMILE, route_p=None, mouth=1.0, at=(0.0, 0.0), sq_body=1.0, sq_head=1.0, feet_world=False,
            armL=((0.4, 0, -1), (0.12, -0.35, -1)), armR=((-0.4, 0, -1), (-0.12, -0.35, -1)), eyeL=eye(), eyeR=eye(), footL=(0, 0, 0, 12, 0), footR=(0, 0, 0, -12, 0))
POSES = {
    # head = (up, turn, tilt) in degrees; arms = the way the upper arm and the forearm point (body space, L is +X); ant = how far the antenna tip is pushed over
    # route = the mouth: the graph nodes it lights, in order; a route that ends where it began is an open mouth. route_p = how far along it is lit (None: all of it)
    # mouth = how bright the lit route is (it is faded out and in when the mouth changes shape, so nothing pops)
    # sq_body, sq_head = squash (under 1) or stretch (over 1) of torso and head, volume kept; feet_world = feet given in world space (the film), not relative to the body
    "hero": dict(head=(5, 15, 7), lean=-2, ant=(0.035, 0.0), armL=((1.0, -0.35, 0.2), (0.5, -0.45, 1.0))),
    "curious": dict(head=(-3, 22, -15), lean=9, neck=0.022, ant=(0.02, -0.07), armL=((0.45, -0.75, -0.45), (-0.5, -0.45, 0.75)), armR=((-0.35, 0.3, -1), (-0.1, 0.15, -1)),
                    eyeL=eye(w=0.05, h=0.07, n=2.4, dz=0.012), eyeR=eye(w=0.042, h=0.058), route=["B1", "B2", "A2"]),
    "delighted": dict(head=(11, 14, 4), lean=-5, lift=0.008, ant=(0.0, 0.01), bulb=2.2, armL=((0.95, -0.15, 0.45), (0.55, -0.2, 1.0)), armR=((-0.95, -0.15, 0.45), (-0.55, -0.2, 1.0)),
                      eyeL=eye(w=0.06, h=0.056, hbr=0.0, lift=0.03), eyeR=eye(w=0.06, h=0.056, hbr=0.0, lift=0.03), footL=(0.02, 0, 0, 24, 0), footR=(-0.02, 0, 0, -24, 0), route=["A0", "B1", "B2", "B3", "A3", "A2", "A1", "A0"]),
    "startled": dict(head=(10, 20, -4), lean=-12, lift=0.008, neck=0.06, ant=(-0.015, 0.02), bulb=3.0, armL=((1.0, 0.1, 0.45), (0.6, -0.25, 0.85)), armR=((-1.0, 0.1, 0.45), (-0.6, -0.25, 0.85)),
                     eyeL=eye(w=0.066, h=0.066, n=2.0, dz=0.01), eyeR=eye(w=0.066, h=0.066, n=2.0, dz=0.01), footL=(0.035, -0.035, 0.06, 22, -22), route=["A1", "A2", "B3", "B2", "B1", "A1"]),
    "sleepy": dict(head=(-17, 8, 11), lean=5, roll=3, lift=-0.008, neck=-0.014, ant=(0.125, -0.03), glow=0.38, bulb=0.25, armL=((0.2, 0, -1), (0.04, -0.1, -1)), armR=((-0.2, 0, -1), (-0.04, -0.1, -1)),
                   eyeL=eye(w=0.056, h=0.05, lid=0.006, slope=-0.22), eyeR=eye(w=0.056, h=0.05, lid=0.006, slope=0.22), route=["B1", "B2", "B3"]),
}
def full(pose): return dict(BASE, **(POSES[pose] if isinstance(pose, str) else pose))
def aim(d): return DOWN.rotation_difference(Vector(d).normalized())
def face_dot(g, c, r, out): g.add([on_face(c[0] + r * math.cos(math.tau * k / 20), ZF + c[1] + r * math.sin(math.tau * k / 20), out) for k in range(20)], [tuple(range(20))])
def face_seg(g, pa, pb, w, out):
    pa, pb = Vector(pa), Vector(pb)
    if (pb - pa).length < 1e-6: return
    d = (pb - pa).normalized(); nrm = Vector((-d.y, d.x)) * w / 2; g.add([on_face(q.x, ZF + q.y, out) for q in (pa - nrm, pb - nrm, pb + nrm, pa + nrm)], [(0, 1, 2, 3)])
def shine(m, strength, kind="flat", radius=None):
    """set how bright a glowing material is (the eyes and the lit cores carry their strength in a falloff, the rest directly)"""
    nt = m.node_tree; mr = next((n for n in nt.nodes if n.type == "MAP_RANGE"), None)
    if mr is None: next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED").inputs["Emission Strength"].default_value = strength; return
    a, b = (1.3, 0.62) if kind == "eye" else (1.4, 0.3); mr.inputs[3].default_value = strength * a; mr.inputs[4].default_value = strength * b
    if radius: mr.inputs[2].default_value = radius

class Rig:
    """Kia-bot. Every part is made once; pose() then moves the rigid parts and redraws the three that change shape: the eyes, the lit mouth and the antenna stalk."""
    def __init__(self, sc, plinth=True):
        self.sc = sc; self.P = {}; self.M = M = materials(); self.was = {}; self.stretched = 0.0; make = self.make; dummy = ([(0, 0, 0), (1e-4, 0, 0), (0, 0, 1e-4)], [(0, 1, 2)])
        # ---- torso: a soft-cornered pot, wider at the hips ----
        body = make("torso", lathe(TORSO, 160, 2.5), M["enamel"])
        make("collar", lathe(rnd([(0, 0.325), (0.128, 0.325), (0.128, 0.358), (0.06, 0.362), (0, 0.362)], [0.006, 0.008, 0.002]), 128), M["brass"], body)
        # the speaker: a brass ring let into the chest, five brass slats over a dark mesh, four slotted screws
        zg = 0.166; rg, lean = chest(zg); g = Geo().add(*lathe(rnd([(0.064, -0.03), (0.064, 0.012), (0.07, 0.017), (0.091, 0.017), (0.097, 0.011), (0.097, -0.03)], [0.003, 0.003, 0.003, 0.004]), 128, closed=True))
        for k in range(4): a = math.pi / 4 + math.pi / 2 * k; g.add(*screw(0.0075), Matrix.Translation((0.0808 * math.cos(a), 0.0808 * math.sin(a), 0.0168)) @ Matrix.Rotation(0.6 + 1.9 * k, 4, "Z"))
        qg = Quaternion(X_, math.pi / 2 - lean); make("grille", g, M["brass"], body, (0, -rg, zg), qg)
        g = Geo()
        for h in (-0.042, -0.021, 0.0, 0.021, 0.042):
            half = math.sqrt(0.064 ** 2 - h * h) + 0.003; g.add(*lathe(capsule(2 * half, 0.0068), 20), Matrix.Translation((-half, h, 0.0095)) @ Matrix.Rotation(-math.pi / 2, 4, "Y"))
        make("slats", g, M["brass"], body, (0, -rg, zg), qg)
        make("mesh", lathe([(0, -0.03), (0.066, -0.03), (0.066, 0.0025), (0, 0.0025)], 64), M["rubber"], body, (0, -rg, zg), qg)   # in front of the chest, so the dark shows between the slats
        # the chest lamp: amber glass in a brass ring (lit when it speaks)
        zl = 0.297; rl, lean = chest(zl); ql = Quaternion(X_, math.pi / 2 - lean)
        make("lamp", lathe(rnd([(0, -0.012), (0.024, -0.012), (0.024, 0.004), (0.017, 0.007), (0.017, -0.004)], [0, 0.003, 0.002]), 64), M["brass"], body, (0, -rl, zl), ql)
        make("lamplens", lathe([(0.0172 * math.cos(math.pi / 2 * k / 40), 0.003 + 0.013 * math.sin(math.pi / 2 * k / 40)) for k in range(41)], 160), M["amber"], body, (0, -rl, zl), ql)
        make("lampcore", lathe([(0, 0.0045), (0.011, 0.0045), (0.011, 0.009), (0, 0.009)], 32), glow("kb lampcore", 1.2), body, (0, -rl, zl), ql)
        # the back: a brass maker's plate held by four slotted screws, three raised lines where the lettering would be
        zb = 0.2; rb, lean = chest(zb); g = Geo().add(*shell(22, 4.0, lambda x, y, rho: Vector((0.085 * x, 0.052 * y, 0.008 - 0.002 * rho ** 6)), lambda x, y, rho: Vector((0.085 * x, 0.052 * y, -0.03))))
        for sx in (-1, 1):
            for sy in (-1, 1): g.add(*screw(0.0065), Matrix.Translation((sx * 0.066, sy * 0.035, 0.0072)) @ Matrix.Rotation(0.4 + sx + 2 * sy, 4, "Z"))
        for k, half in enumerate((0.045, 0.045, 0.028)): g.add(*lathe(capsule(2 * half, 0.0032), 12), Matrix.Translation((-0.045, 0.014 - 0.014 * k, 0.0082)) @ Matrix.Rotation(-math.pi / 2, 4, "Y"))
        make("plate", g, M["brass"], body, (0, rb, zb), Q(Z_, 180) @ Quaternion(X_, math.pi / 2 - lean))

        # ---- neck: a brass ball on a rod that slides out of the collar; the head turns on the ball ----
        g = Geo().add(*lathe(capsule(0, 0.058), 96)).add(*lathe([(0, -0.16), (0.04, -0.16), (0.04, -0.03), (0, -0.03)], 64))   # the rod is long: what is not pulled out stays inside the torso
        neck = make("neck", g, M["brass"], body, (0, 0, NECKZ))
        head = make("head", superq(HA, HB, HC, HP, 72, head_fn), M["enamel"], neck)
        make("cup", lathe([(0.067 * math.cos(math.pi / 2 * k / 12), 0.067 * math.sin(math.pi / 2 * k / 12)) for k in range(13)], 96), M["rubber"], head)

        # ---- face: a dark screen, two lit eyes, a haze that catches their light, a domed glass standing proud on a deep brass bezel whose inside wall the eyes light ----
        scr = lambda out: (lambda x, y, rho: on_face(GW * x, ZF + GH * y, out))
        make("screen", shell(40, GN, scr(0.0016), scr(-0.006)), M["screen"], head)
        dome = lambda out: (lambda x, y, rho: on_face(GW * x, ZF + GH * y, out + 0.014 * (1 - rho ** 2.5)))
        make("glass", shell(56, GN, dome(0.0300), dome(0.0225)), M["glass"], head)
        V, F, rim = patch(40, GN, scr(0.0135)); make("haze", (V, F), M["haze"], head)   # close over the eyes, so their glow stays near them
        path = outline(GW, GH, GN, 260); PN = [head_front(x, ZF + z) for x, z in path]; Pp = [p for p, n in PN]; Nn = [n for p, n in PN]; cen = on_face(0, ZF, 0)
        Bb = []
        for i in range(len(Pp)):
            t = (Pp[(i + 1) % len(Pp)] - Pp[i - 1]).normalized(); b = t.cross(Nn[i]).normalized(); Bb.append(b if b.dot(Pp[i] - cen) > 0 else -b)
        make("bezel", sweep(Pp, Nn, Bb, rnd([(-0.0115, -0.006), (-0.0115, 0.0305), (-0.004, 0.037), (0.008, 0.037), (0.0175, 0.027), (0.0195, -0.006)], [0.004, 0.004, 0.006, 0.008], 6)), M["brass"], head)
        for key in ("eyeL", "eyeR"): make(key, dummy, glow("kb " + key, 1.4, 0.07), head)
        # the signature: its mouth is a route. A small graph of road nodes lies under the eyes, faint; the cheapest path between two of them is lit.
        # (Kia builds routing engines, A* over about 1.2 million road nodes, and says "I think in graphs".)
        g = Geo()
        for c in MOUTH.values(): face_dot(g, c, 0.0055, 0.0040)
        for a, b in MOUTH_ROADS: face_seg(g, MOUTH[a], MOUTH[b], 0.0028, 0.0038)
        make("graph", g, glow("kb graph", 0.16), head); make("route", dummy, glow("kb route", 1.15), head)

        # ---- ears: the two knobs of a car radio (it is a voice agent for the car), fluted, each with a slotted screw ----
        kn = rnd([(0, -0.02), (0.085, -0.02), (0.085, 0.006), (0.071, 0.012), (0.071, 0.05), (0.06, 0.058), (0, 0.062)], [0, 0.004, 0.004, 0.004, 0.006])
        for side, key in ((1, "knobL"), (-1, "knobR")):
            g = Geo().add(*lathe(kn, 224, flute=lambda z: smooth(0.014, 0.019, z) * (1 - smooth(0.045, 0.05, z)), nfl=28, amp=0.04)).add(*screw(0.016), Matrix.Translation((0, 0, 0.0615)) @ Matrix.Rotation(0.5 + side, 4, "Z"))
            make(key, g, M["brass"], head, (side * HA, HCEN.y, HCEN.z), Q(Y_, 90 * side))

        # ---- antenna: a brass boss, a springy stalk that bends where it is pushed, an amber glass tip with a lit core in a brass ferrule ----
        self.top = Vector((0, HCEN.y, HCEN.z + HC))
        make("boss", lathe(rnd([(0, -0.012), (0.038, -0.012), (0.038, 0.005), (0.019, 0.024), (0, 0.026)], [0, 0.005, 0.008]), 96), M["brass"], head, self.top)
        make("stalk", dummy, M["brass"], head, self.top)
        make("bulb", lathe(capsule(0, 0.045, n=72), 288), M["amber"], head)   # fine, because coarse glass shows its facets in what it bends
        make("bulbcore", lathe(capsule(0, 0.027), 64), glow("kb bulbcore", 1.3, ball=True), head)

        # ---- arms: plain enamel tubes between small brass ball joints; the hands are two of the board's brass balls ----
        for side, key in ((1, "L"), (-1, "R")):
            make("shoulder" + key, lathe(capsule(0, 0.022), 64), M["brass"], body, (side * SHX, 0, SHZ))
            upper = make("upper" + key, lathe(capsule(L1, ARM), 48), M["enamel"], body, (side * SHX, 0, SHZ))
            make("elbow" + key, lathe(capsule(0, JOINT), 64), M["brass"], upper, (0, 0, -L1))
            fore = make("fore" + key, lathe(capsule(L2, ARM), 48), M["enamel"], upper, (0, 0, -L1))
            make("hand" + key, lathe(capsule(0, HAND), 128), M["brass"], fore, (0, 0, -L2))

        # ---- legs and feet: a thigh and a shin of fixed length on a small brass knee (the knee goes where the two lengths put it), a brass ankle collar,
        #      a small satin-black shoe on a satin-brass sole that shows all the way round it. The feet stay where they are planted. ----
        def shoe_fn(p): return Vector((p.x, p.y, p.z if p.z > 0 else p.z * 0.15))
        def sole_fn(p): return Vector((p.x, p.y, (p.z if p.z > 0 else p.z * 0.35) + 0.0035))
        for key in "LR":
            sole = make("sole" + key, superq(0.066, 0.098, 0.010, 2.6, 36, sole_fn), M["satin"])
            make("foot" + key, superq(0.055, 0.084, 0.04, 2.6, 40, shoe_fn), M["shoe"], sole, (0, 0.004, 0.012))
            make("ankle" + key, lathe(rnd([(0, 0.03), (0.034, 0.03), (0.034, 0.05), (0.029, 0.056), (0, 0.056)], [0.004, 0.004, 0.003]), 64), M["brass"], sole, (0, 0.03, 0))
            make("thigh" + key, lathe(capsule(LL, LEG), 48), M["enamel"]); make("shin" + key, lathe(capsule(LL, LEG), 48), M["enamel"]); make("knee" + key, lathe(capsule(0, JOINT), 64), M["brass"])

        # ---- the stand: a thin disc in the same black with a brass edge, no wider than the robot ----
        if plinth:
            make("plinth", lathe(rnd([(0, -0.03), (0.355, -0.03), (0.365, -0.022), (0.365, -0.006), (0.357, 0), (0, 0)], [0.004, 0.004, 0.004, 0.004]), 192), M["stand"])
            make("band", lathe(rnd([(0.361, -0.024), (0.3685, -0.024), (0.3685, -0.007), (0.361, -0.007)], [0.002, 0.002]), 192, closed=True), M["brass"])

    def make(self, key, g, mat, parent=None, loc=(0, 0, 0), rot=None, sharp=40):
        V, F = (g.V, g.F) if isinstance(g, Geo) else g
        me = bpy.data.meshes.new("kb." + key); me.from_pydata([tuple(v) for v in V], [], F)
        bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        try: me.set_sharp_from_angle(angle=math.radians(sharp))
        except Exception as e: print("sharp:", e)
        me.materials.append(mat); me.update()
        o = bpy.data.objects.new("kb." + key, me); self.sc.collection.objects.link(o); o.parent = parent; o.location = loc; o.rotation_mode = "QUATERNION"
        if rot is not None: o.rotation_quaternion = rot
        self.P[key] = o; return o

    def redraw(self, key, V, F, smooth=False):
        me = self.P[key].data; me.clear_geometry(); me.from_pydata([tuple(v) for v in V], [], F)
        if smooth:
            me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
            try: me.set_sharp_from_angle(angle=math.radians(40))
            except Exception: pass
        me.update()

    def pose(self, pose):
        """put the robot in a pose: the name of one of POSES, or a table of the same kind"""
        po = full(pose); P = self.P; self.stretched = 0.0; qy = Q(Z_, po["yaw"]); at = Vector((po["at"][0], po["at"][1], 0)); sb, sh = po["sq_body"], po["sq_head"]
        qb = qy @ Q(X_, po["lean"]) @ Q(Y_, po["roll"]); bl = at + Vector((0, 0, HIP + po["lift"])); Mb = Matrix.Translation(bl) @ qb.to_matrix().to_4x4()
        P["torso"].location = bl; P["torso"].rotation_quaternion = qb; P["torso"].scale = (sb ** -0.5, sb ** -0.5, sb)
        P["neck"].location = (0, 0, NECKZ + po["neck"]); P["neck"].scale = (sb ** 0.5, sb ** 0.5, 1 / sb)   # the neck undoes the torso's squash, so the head keeps its own shape
        up, turn, tilt = po["head"]; P["head"].rotation_quaternion = Q(Z_, turn) @ Q(X_, -up) @ Q(Y_, tilt); P["head"].scale = (sh ** -0.5, sh ** -0.5, sh)
        for side, key in ((1, "eyeL"), (-1, "eyeR")):   # the eyes: redrawn only when their shape changes
            e = dict(EYE, **po[key]); cx, cz = side * 0.112 + e["dx"], ZF - 0.006 + e["dz"]; sig = tuple(round(e[k], 5) for k in sorted(e))
            if self.was.get(key) != sig:
                self.was[key] = sig; c0 = on_face(cx, cz, 0.006); pts = eye_outline(e["w"], e["h"], e["n"], e["lift"], e["lid"], e["slope"], e["hbr"]); P[key].location = c0
                self.redraw(key, [on_face(cx + q.x, cz + q.y, 0.006) - c0 for q in pts], [tuple(range(len(pts)))] if len(pts) > 2 else [])
            shine(P[key].data.materials[0], 1.4 * po["glow"], "eye", 1.1 * max(e["w"], e["h"]))
        r = po["route"]; n = len(r) - 1; p = n if po["route_p"] is None else max(0.0, min(n, po["route_p"])); sig = (tuple(r), round(p, 3))
        if self.was.get("route") != sig:   # the mouth: the lit part of its route, which can be traced a little at a time
            self.was["route"] = sig; g = Geo(); k = int(p); pts = [Vector(MOUTH[q]) for q in r]
            for i in range(k + 1): face_dot(g, pts[i], 0.0095, 0.0052)
            for i in range(k): face_seg(g, pts[i], pts[i + 1], 0.0115, 0.005)
            if p > k: face_seg(g, pts[k], pts[k] + (pts[k + 1] - pts[k]) * (p - k), 0.0115, 0.005)
            if r[0] != r[-1]:
                face_dot(g, pts[0], 0.0135, 0.0054)   # the two ends of the trip are bigger
                if p >= n: face_dot(g, pts[-1], 0.0135, 0.0054)
            self.redraw("route", g.V, g.F)
        shine(P["route"].data.materials[0], 1.15 * po["glow"] * po["mouth"]); shine(P["graph"].data.materials[0], 0.16 * po["glow"])
        bx, by = po["ant"]; AL = 0.19; tip = Vector((bx, by, math.sqrt(max(0.004, AL * AL - bx * bx - by * by)))); mid = Vector((0, 0, AL * 0.55)); lift = Vector((0, 0, 0.015))
        pts = [mid * 2 * u * (1 - u) + tip * u * u + lift for u in [k / 28 for k in range(29)]]; tan = (pts[-1] - pts[-2]).normalized(); sig = (round(bx, 4), round(by, 4))
        if self.was.get("stalk") != sig:   # the antenna stalk: redrawn when it bends
            self.was["stalk"] = sig; g = Geo().add(*tube(pts, [0.0125 - 0.003 * k / 28 for k in range(29)])).add(*tube([pts[-1] - tan * 0.002, pts[-1] + tan * 0.02], 0.0175, 32)); self.redraw("stalk", g.V, g.F, True)
        P["bulb"].location = P["bulbcore"].location = self.top + pts[-1] + tan * 0.052
        shine(P["bulbcore"].data.materials[0], 1.3 * po["bulb"], "ball"); shine(P["lampcore"].data.materials[0], 1.2 * po["bulb"])
        for side, key in ((1, "L"), (-1, "R")):
            d1, d2 = (Vector(v).normalized() for v in po["arm" + key]); q1 = aim(d1); P["upper" + key].rotation_quaternion = q1; P["fore" + key].rotation_quaternion = aim(q1.inverted() @ d2)
            fx, fy, fz, fyaw, fpitch = po["foot" + key]
            if po["feet_world"]: fl = Vector((fx, fy, fz)); qf = Q(Z_, fyaw) @ Q(X_, fpitch)
            else: fl = at + qy @ Vector((side * 0.1 + fx, -0.07 + fy, fz)); qf = Q(Z_, po["yaw"] + fyaw) @ Q(X_, fpitch)
            P["sole" + key].location = fl; P["sole" + key].rotation_quaternion = qf; Mf = Matrix.Translation(fl) @ qf.to_matrix().to_4x4()
            hip = Mb @ Vector((side * 0.095, -0.005, 0.014)); ank = Mf @ Vector((0, 0.03, 0.05)); d = (ank - hip).length; self.stretched = max(self.stretched, d - 2 * LL)
            fwd = qb @ Vector((0, -1, 0)); ax = (ank - hip).normalized(); fwd = (fwd - ax * fwd.dot(ax)).normalized(); knee = (hip + ank) / 2 + fwd * math.sqrt(max(0.0, LL * LL - d * d / 4))
            P["thigh" + key].location = hip; P["thigh" + key].rotation_quaternion = aim(knee - hip); P["knee" + key].location = knee; P["shin" + key].location = knee; P["shin" + key].rotation_quaternion = aim(ank - knee)
            if d - 2 * LL > 1e-4: print(f"leg {key} is stretched {d - 2 * LL:.3f} past its length")
        bpy.context.view_layer.update()

def build(sc, pose, plinth=True):
    """the whole robot in one pose; returns its parts by name"""
    rig = Rig(sc, plinth); rig.pose(pose); return rig.P

def clip_check(P):
    """the self-check: which moving parts cut into each other in this pose (parts that are made to nest, like a ball in its socket, are left out)"""
    def tree(o): return BVHTree.FromPolygons([o.matrix_world @ v.co for v in o.data.vertices], [tuple(p.vertices) for p in o.data.polygons])
    T = {k: tree(o) for k, o in P.items()}; arm = lambda s: ["upper" + s, "elbow" + s, "fore" + s, "hand" + s]
    headg = ["head", "bezel", "glass", "knobL", "knobR", "boss", "stalk", "bulb"]; bodyg = ["torso", "collar", "grille", "slats", "lamp", "lamplens", "plate"]
    feet = ["footL", "footR", "soleL", "soleR", "ankleL", "ankleR"]; legs = ["thighL", "thighR", "shinL", "shinR", "kneeL", "kneeR"]
    pairs = [(a, b) for a in headg for b in bodyg + feet + legs + ["shoulderL", "shoulderR", "plinth"]] + [(a, b) for a in arm("L") for b in arm("R")] + [("bulb", "head"), ("stalk", "head")]
    pairs += [(a, "torso") for a in feet + ["shinL", "shinR", "kneeL", "kneeR"]] + [(a + "L", b + "R") for a in ("foot", "sole", "ankle", "thigh", "shin", "knee") for b in ("foot", "sole", "ankle", "thigh", "shin", "knee")]
    pairs += [(a, "plinth") for a in legs + ["footL", "footR", "ankleL", "ankleR"]]
    for s_, o in (("L", "R"), ("R", "L")): pairs += [(a, b) for a in arm(s_) for b in headg + bodyg + feet + legs + ["shoulder" + o, "plinth"]]
    return [(a, b) for a, b in pairs if a in T and b in T and T[a].overlap(T[b])]

# ---------------- the stage: camera, key, fill, rim ----------------
def stage(sc, P, fstop=None, az=28, el=10, dist=4.35):
    w = bpy.data.worlds.new("kb world"); w.use_nodes = True; bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND"); bg.inputs[0].default_value = (0.02, 0.03, 0.05, 1); bg.inputs[1].default_value = 0.35; sc.world = w
    def look(o, target): o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()
    MIRRORS = ("kb enamel", "kb enamel satin", "kb enamel stand", "kb glass")   # these show their lights as shapes, so the big soft lights skip them and thin strips draw on them instead
    def light(name, loc, power, size, color, size_y=None, skip=(), target=(0, 0, 0.72)):
        L = bpy.data.lights.new(name, "AREA"); L.energy = power; L.size = size; L.color = color; L.shape = "RECTANGLE" if size_y else "DISK"
        if size_y: L.size_y = size_y
        o = bpy.data.objects.new(name, L); sc.collection.objects.link(o); o.location = loc; look(o, target)
        if skip:
            c = bpy.data.collections.new(name + " lights these")
            for q in P.values():
                if q.data.materials[0].name not in skip: c.objects.link(q)
            o.light_linking.receiver_collection = c
    light("key", (-1.9, -2.7, 2.6), 650, 1.9, (1.0, 0.88, 0.74), skip=MIRRORS)       # warm, big and soft, high on the camera's left: the brass, the amber, the rubber
    light("fill", (2.7, -2.1, 0.9), 130, 2.8, (0.62, 0.76, 1.0), skip=MIRRORS)       # cool and low on the right, so shadows stay open
    light("top", (0.2, -0.3, 3.4), 130, 2.4, (0.9, 0.94, 1.0), skip=MIRRORS)         # a sheen along the brass on top
    light("rim", (1.6, 2.5, 2.4), 1100, 1.2, (0.8, 0.89, 1.0), skip=("kb enamel stand", "kb enamel satin"))                    # behind, to draw the black enamel's edge against the ink
    light("kick", (-2.5, 1.7, 1.1), 520, 1.1, (1.0, 0.74, 0.46), skip=("kb enamel stand", "kb enamel satin"))                  # a warm edge on the other side
    light("strip key", (-1.75, -2.6, 2.3), STRIP[0], 0.13, (1.0, 0.93, 0.84), 2.8)     # a tall thin light: one curved line down the enamel and the glass
    light("strip top", (0.3, -1.3, 3.3), STRIP[1], 2.6, (0.86, 0.92, 1.0), 0.11)       # a long thin light overhead: one line along each crown
    light("strip side", (2.7, -1.7, 1.3), STRIP[2], 0.11, (0.7, 0.82, 1.0), 2.6)       # a cool thin line on the shadow side
    cam = bpy.data.cameras.new("kb cam"); o = bpy.data.objects.new("kb cam", cam); sc.collection.objects.link(o); sc.camera = o; t = Vector((0, 0, 0.74)); a, e = math.radians(az), math.radians(el)
    o.location = t + dist * Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))); look(o, t); cam.lens = 85; cam.sensor_width = 36
    if fstop: cam.dof.use_dof = True; cam.dof.focus_distance = dist - 0.27; cam.dof.aperture_fstop = fstop
STRIP = (300, 220, 110)   # watts of the three strip lights

def render(sc, path, px, samples):
    r = sc.render; r.engine = "CYCLES"; r.resolution_x = r.resolution_y = px; r.resolution_percentage = 100; r.film_transparent = True; r.filepath = path
    r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGBA"; r.image_settings.color_depth = "8"; r.dither_intensity = 1.0
    cy = sc.cycles; cy.samples = samples; cy.use_adaptive_sampling = True; cy.adaptive_threshold = 0.008; cy.use_denoising = True
    cy.max_bounces = 8; cy.glossy_bounces = 6; cy.transmission_bounces = 8; cy.caustics_reflective = False; cy.caustics_refractive = False; cy.sample_clamp_indirect = 6.0
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences; prefs.compute_device_type = "METAL"; prefs.get_devices()
        for d in prefs.devices: d.use = True
        cy.device = "GPU"
    except Exception as e: print("device:", e)
    try: sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception as e: print("view:", e)
    t0 = time.time(); bpy.ops.render.render(write_still=True); print(f"rendered {os.path.basename(path)} {px}px {samples}spp in {time.time() - t0:.1f}s")

# ---------------- taking turns with whoever is measuring speed (team rules) ----------------
def take_turn():
    t0 = time.time()
    while os.path.exists(os.path.join(MARK, "busy-measuring")) and time.time() - t0 < 600: time.sleep(5)
    print(f"waited {time.time() - t0:.0f}s for busy-measuring" + (" and went ahead after ten minutes" if time.time() - t0 >= 600 else ""))
    open(os.path.join(MARK, "busy-rendering"), "w").close()
def give_turn():
    try: os.remove(os.path.join(MARK, "busy-rendering"))
    except OSError: pass
atexit.register(give_turn)

# ---------------- pictures: laid on the page's ink the way a browser would (in display values) ----------------
def load(path):
    im = bpy.data.images.load(path, check_existing=False); w, h = im.size; a = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im); return a.reshape(h, w, 4)
def save(path, rgb):
    h, w, _ = rgb.shape; im = bpy.data.images.new("kb out", w, h, alpha=False); a = np.ones((h, w, 4), np.float32); a[..., :3] = np.clip(rgb, 0, 1)
    im.pixels.foreach_set(a.ravel()); im.filepath_raw = path; im.file_format = "PNG"; im.save(); bpy.data.images.remove(im); print("wrote", path)
def on_ink(img): a = img[..., 3:4]; return img[..., :3] * a + INK * (1 - a)
def shrink(img, nh, nw):
    """resize by averaging the area under each new pixel, which is what a good browser does when it draws a picture smaller"""
    def W(n, m):
        Wm = np.zeros((n, m), np.float32); s = m / n
        for i in range(n):
            a, b = i * s, (i + 1) * s
            for j in range(int(math.floor(a)), min(int(math.ceil(b)), m)): Wm[i, j] = min(b, j + 1) - max(a, j)
        return Wm / s
    return np.einsum("ij,jkc->ikc", W(nh, img.shape[0]), np.einsum("jlc,kl->jkc", img, W(nw, img.shape[1])))

def shoot(name, px, samples, plinth=True, fstop=5.6, keep=False, az=28, check=False):
    bpy.ops.wm.read_homefile(use_empty=True); sc = bpy.context.scene; t0 = time.time()
    P = build(sc, name, plinth); stage(sc, P, fstop, az); bpy.context.view_layer.update(); clips = clip_check(P)
    print(f"{name}: built in {time.time() - t0:.1f}s, {sum(len(o.data.polygons) for o in P.values())} faces, parts cutting into each other: {clips or 'none'}")
    path = os.path.join(WORK, f"{name}{'' if plinth else '_bare'}_{px}.png"); render(sc, path, px, samples)
    if keep: bpy.ops.wm.save_as_mainfile(filepath=os.path.join(WORK, "kiabot.blend"))
    img = load(path)
    if check: measure(sc, P, img, px)
    return img

def measure(sc, P, img, px):
    """numbers the manager asked for, taken from the finished picture: how dark the enamel reads next to the page's ink, and how much of the face glass its reflections cover"""
    names = {k: o.data.materials[0].name for k, o in P.items()}; mats = {}
    for key, strength in (("white", 1.0), ("black", 0.0)): mats[key] = principled("kb matte " + key, **{"Base Color": (0, 0, 0, 1), "Specular IOR Level": 0.0, "Emission Color": (1, 1, 1, 1), "Emission Strength": strength})[0]
    for o in sc.objects:
        if o.type == "LIGHT": o.hide_render = True
    next(n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND").inputs[1].default_value = 0.0; sc.camera.data.dof.use_dof = False
    sc.cycles.samples = 8; sc.cycles.use_denoising = False; sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "None"; rgb = on_ink(img)
    for label, want in (("enamel", ("kb enamel",)), ("glass", ("kb glass",))):
        for k, o in P.items(): o.data.materials[0] = mats["white" if names[k] in want else "black"]
        sc.render.filepath = os.path.join(WORK, "matte_" + label + ".png"); bpy.ops.render.render(write_still=True); mask = load(sc.render.filepath)[..., 0] > 0.9; px_ = rgb[mask]
        lum = px_ @ np.array([0.2126, 0.7152, 0.0722], np.float32); ink = float(INK @ np.array([0.2126, 0.7152, 0.0722], np.float32))
        if label == "enamel":
            med = np.median(px_, 0) * 255; print("MEASURE enamel: %d pixels, median colour #%02x%02x%02x (the page's ink is #0e151e), median brightness %.1f against the ink's %.1f (0-255), a tenth of it is brighter than %.0f, a quarter brighter than %.0f"
                                                 % (mask.sum(), *[int(round(v)) for v in med], np.median(lum) * 255, ink * 255, np.percentile(lum, 90) * 255, np.percentile(lum, 75) * 255))
        else:
            cool = px_[:, 2] > 0.8 * px_[:, 0]; print("MEASURE glass: %d pixels; reflections (brighter than 77 of 255 and not amber) cover %.1f%% of it, faint ones included (brighter than 38) %.1f%%"
                                                      % (mask.sum(), 100 * float(((lum > 0.3) & cool).mean()), 100 * float(((lum > 0.15) & cool).mean())))

def compare(rows):
    """the first version beside the second, cut from the two hero pictures: rows of (x, y, size) for the old picture and for the new one, measured from the top left"""
    old, new = load(os.path.join(WORK, "kiabot-hero-v1.png"))[..., :3], load(os.path.join(OUT, "kiabot-hero.png"))[..., :3]; out = []
    for (x0, y0, s0), (x1, y1, s1) in rows:
        a = old[old.shape[0] - y0 - s0:old.shape[0] - y0, x0:x0 + s0]; b = new[new.shape[0] - y1 - s1:new.shape[0] - y1, x1:x1 + s1]
        out.append(np.concatenate([shrink(a, 520, 520), np.ones((520, 12, 3), np.float32) * INK, shrink(b, 520, 520)], 1))
    return np.concatenate(out[::-1], 0)

def sheet(names, px, samples):
    """four poses, two by two, first one top left (pictures are held bottom row first)"""
    t = [on_ink(shoot(n, px, samples)) for n in names]; return np.concatenate([np.concatenate(t[2:4], 1), np.concatenate(t[0:2], 1)], 0)

def at_size(px, samples):
    """the figure alone, cut to its own outline, on the page's ink: the hero 140 px tall and three times that, then the four moods at the same small size"""
    def cut(name):
        img = shoot(name, px, samples, plinth=False, fstop=None); img[..., :3] *= img[..., 3:4]
        rows = np.where(img[..., 3].max(1) > 0.02)[0]; cols = np.where(img[..., 3].max(0) > 0.02)[0]; return img[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    hero = cut("hero"); k = 140 / hero.shape[0]; canvas = np.ones((520, 1340, 3), np.float32) * INK; x = 60
    for fig, f in [(hero, k), (hero, 3 * k)] + [(cut(n), k) for n in ("curious", "delighted", "startled", "sleepy")]:
        hgt, wid = round(fig.shape[0] * f), round(fig.shape[1] * f); s = shrink(fig, hgt, wid); a = s[..., 3:4]
        canvas[50:50 + hgt, x:x + wid] = s[..., :3] + canvas[50:50 + hgt, x:x + wid] * (1 - a); x += wid + 70
    return canvas[:, :x - 10]

COMPARE = [((540, 900, 480), (560, 880, 480)), ((450, 260, 760), (470, 250, 760)), ((500, 1150, 440), (560, 1160, 440))]   # chest enamel, face glass, legs and feet

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True); os.makedirs(WORK, exist_ok=True)
    if WHAT == "compare": save(os.path.join(OUT, "kiabot-before-after.png"), compare(COMPARE)); sys.exit()
    take_turn()
    try:
        if WHAT == "draft":
            s_ = SAMPLES or 48; a = sheet(["curious", "delighted", "startled", "sleepy"], 440, s_); h = on_ink(shoot("hero", 880, s_)); save(os.path.join(WORK, "draft.png"), np.concatenate([h, a], 1))
            save(os.path.join(WORK, "draft_size.png"), at_size(520, s_))
        if WHAT.startswith("pose:"): save(os.path.join(WORK, "pose_" + WHAT[5:] + ".png"), on_ink(shoot(WHAT[5:], 640, SAMPLES or 64)))
        if WHAT == "turn": save(os.path.join(WORK, "turn.png"), np.concatenate([on_ink(shoot("hero", 560, SAMPLES or 64, az=a)) for a in (0, 90, 180, 235)], 1))
        if WHAT == "fixes":   # the three fixes of stage B, each as its own picture
            f = shoot("delighted", 760, SAMPLES or 128, plinth=False, fstop=None); f[..., :3] *= f[..., 3:4]; rows = np.where(f[..., 3].max(1) > 0.02)[0]; cols = np.where(f[..., 3].max(0) > 0.02)[0]; f = f[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
            c = np.ones((560, 760, 3), np.float32) * INK; x = 40
            for hgt in (250, 500):
                wid = round(f.shape[1] * hgt / f.shape[0]); q = shrink(f, hgt, wid); c[30:30 + hgt, x:x + wid] = q[..., :3] + c[30:30 + hgt, x:x + wid] * (1 - q[..., 3:4]); x += wid + 60
            save(os.path.join(OUT, "fix1-arms-up-250.png"), c)
            save(os.path.join(OUT, "fix3-back.png"), np.concatenate([on_ink(shoot("hero", 800, SAMPLES or 128, az=a)) for a in (180, 150)], 1))
        if WHAT in ("hero", "final"): save(os.path.join(OUT, "kiabot-hero.png"), on_ink(shoot("hero", 1600, SAMPLES or 320, keep=True, check=True)))
        if WHAT in ("acting", "final"): save(os.path.join(OUT, "kiabot-acting.png"), sheet(["curious", "delighted", "startled", "sleepy"], 800, SAMPLES or 224))
        if WHAT in ("size", "final"): save(os.path.join(OUT, "kiabot-at-size.png"), at_size(1040, SAMPLES or 192))
    finally: give_turn()
