# "The cheapest path": Kia-bot's hidden film. 18 seconds at 24 frames a second, 432 frames.
# Kia-bot stands on one node of a dark road graph and turns on the spot. It taps the node; a real A* search spreads from its foot;
# a far node answers with a warm light; the cheapest path lights up gold; the last cut goes from that path onto the path that is its mouth.
# This file holds the graph and the search, the set, the lights, the cameras, the robot's animation and the checks. Everything is built from nothing.
#
#   /Applications/Blender.app/Contents/MacOS/Blender -b --python blender/mascot_film_b.py -- <what> [more]
#   what: data             no render. Every frame's camera, feet, size in frame, face angle and penetration check -> animatic/data.csv and penetration.txt,
#                          then the plots, the beat table and the matched-cut numbers
#         peek f f f ...   a few frames small, side by side -> animatic/peek.png (for a quick look)
#         animatic a b     frames a to b-1, small (480 x 270, 12 samples) -> animatic/frames/NNNN.png
#         sheets           contact sheets of every 6th frame -> animatic/sheet-N.png
#         sound            the sound track, synthesised here -> animatic/cheapest-path.wav
#         video            the frames (and the sound track, if it has been made) as an MP4 -> animatic/cheapest-path-animatic.mp4
#         tests [variant]  five frames at final settings, timed -> tests/<variant>-<name>.png   (variants: final, volume, lit, bounce, s64, s128, two: see VARIANTS)
#         bench            tests on the final settings (five frames), then every other variant on two frames, then the flicker test: one turn on the machine
#         flicker [n]      24 renders of one held frame at final settings (a region only) and how much they differ from one to the next
#         faces            the face cut from the test frames and drawn 140 px tall -> tests/face-140.png
#         prerender        final settings with motion blur: seven timed frames (one a shot), head crops of frames 0 and 60, flicker at three places -> tests/prerender/
#         final a b        THE FINAL RENDER, frames a to b-1 -> final/NNNN.png, each frame's time added to final/times.csv; stops after 24 frames if they project over 3 hours
# The graph is synthetic and seeded: its fast road is laid out so that the cheapest path is a shallow U of five nodes, the shape of the robot's mouth.
import bpy, sys, os, math, random, heapq, time
import numpy as np
from mathutils import Vector, Quaternion, Matrix
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mascot_kiabot as kb

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
WHAT = ARGS[0] if ARGS else "data"
DIR = os.path.join(kb.WORK, "animatic"); FRAMES = os.path.join(DIR, "frames"); TESTS = os.path.join(kb.WORK, "tests")
FPS, N = 24, 432
SHOTS = [("lost, wide", 0, 36), ("lost", 36, 108), ("search", 108, 216), ("answer", 216, 252), ("path", 252, 324), ("world path", 324, 384), ("face", 384, 432)]   # name, first frame, one past the last
T_TAP, T_GOAL, T_FADE, T_PATH, STEP = 134, 222, 252, 262, 14   # the foot lands; the goal answers; what was explored fades; the path starts to light; frames per road of the path
Z = Vector((0, 0, 1))

# ---------------- moving things smoothly ----------------
def ease(t): t = min(1.0, max(0.0, t)); return t * t * t * (t * (6 * t - 15) + 10)   # starts and stops with no speed and no acceleration
def mix(a, b, t):
    if isinstance(a, dict): return {k: mix(a[k], b[k], t) for k in a}
    if isinstance(a, (tuple, list)): return tuple(mix(x, y, t) for x, y in zip(a, b))
    return a + (b - a) * t
def track(keys, f):
    """a value that goes through (frame, value) or (frame, value, how) keys; how: "in" speeds up into the key (a foot coming down), "out" slows into it, else both"""
    if f <= keys[0][0]: return keys[0][1]
    for a, b in zip(keys, keys[1:]):
        if f <= b[0]:
            t = (f - a[0]) / (b[0] - a[0]); how = b[2] if len(b) > 2 else ""; return mix(a[1], b[1], t * t if how == "in" else 1 - (1 - t) ** 2 if how == "out" else ease(t))
    return keys[-1][1]

def blend(vals, ws):
    """a weighted sum of numbers, or of tuples or tables of numbers"""
    v = vals[0]
    if isinstance(v, dict): return {k: blend([x[k] for x in vals], ws) for k in v}
    if isinstance(v, (tuple, list)): return tuple(blend([x[i] for x in vals], ws) for i in range(len(v)))
    return sum(x * w for x, w in zip(vals, ws))
def flow(keys, f):
    """like track, but the value flows through its keys without stopping at each one (a smooth curve through them); it stops only where two keys in a row are the same (a hold).
    A key marked "in" is still run into at speed (a foot coming down)."""
    if f <= keys[0][0]: return keys[0][1]
    if f >= keys[-1][0]: return keys[-1][1]
    i = next(k for k in range(len(keys) - 1) if f <= keys[k + 1][0]); a, b = keys[i], keys[i + 1]; s = (f - a[0]) / (b[0] - a[0]); dt = b[0] - a[0]
    if a[1] == b[1]: return a[1]
    if len(b) > 2 and b[2] == "in": return mix(a[1], b[1], s * s)
    p = keys[i - 1] if i > 0 else None; n = keys[i + 2] if i + 2 < len(keys) else None
    w0 = 0.0 if p is None or p[1] == a[1] else dt / (b[0] - p[0]); w1 = 0.0 if n is None or n[1] == b[1] or (len(n) > 2 and n[2] == "in") else dt / (n[0] - a[0])   # how much of the neighbours' slope is carried through each end
    h00, h10, h01, h11 = 2 * s ** 3 - 3 * s * s + 1, s ** 3 - 2 * s * s + s, -2 * s ** 3 + 3 * s * s, s ** 3 - s * s
    vals = [a[1], b[1]]; ws = [h00 - h11 * w1, h01 + h10 * w0]
    if w0: vals.append(p[1]); ws.append(-h10 * w0)
    if w1: vals.append(n[1]); ws.append(h11 * w1)
    return blend(vals, ws)

# ---------------- cameras: a pinhole of my own, so the matched cut can be worked out before anything is built ----------------
ASPECT = 16 / 9
def basis(pos, target): f = (Vector(target) - Vector(pos)).normalized(); r = f.cross(Z).normalized(); return r, r.cross(f), f
def project(P, pos, target, lens):
    """where a point lands in the frame: (0..1 across, 0..1 up)"""
    r, u, f = basis(pos, target); d = Vector(P) - Vector(pos); z = d.dot(f); return 0.5 + d.dot(r) / z * lens / 36, 0.5 + d.dot(u) / z * lens / 36 * ASPECT
def ground(uv, pos, target, lens, z=0.0):
    """the point of the floor that is seen at a place in the frame"""
    r, u, f = basis(pos, target); d = f + r * (uv[0] - 0.5) * 36 / lens + u * (uv[1] - 0.5) * 36 / lens / ASPECT; return Vector(pos) + d * ((z - pos[2]) / d.z)

# the close-up that the film ends on, at the frame of the cut: square on to the face, the mouth a little under the middle
FACE_Z = kb.HIP + kb.NECKZ + kb.HCEN.z + kb.ZF; C7 = dict(pos=(0, -0.285 - 2.6, FACE_Z - 0.055), target=(0, -0.285, FACE_Z - 0.055), lens=85)
MOUTH_W = [Vector((0, 0, kb.HIP + kb.NECKZ)) + kb.on_face(kb.MOUTH[n][0], kb.ZF + kb.MOUTH[n][1], 0.005) for n in kb.SMILE]   # the mouth's five nodes in the world, robot standing square and still
MOUTH_UV = [project(p, **C7) for p in MOUTH_W]
# the shot before it looks down on the floor from in front. Its last frame is placed so that five points of the floor sit exactly where the mouth's five nodes
# will be after the cut; those five points are where the fast road's nodes go. The camera's height is the one at which the robot fills 28% of the frame's height.
def world_cam(H, pitch=40.0, lens=40.0):
    p = math.radians(pitch); pos = Vector((0, 0, H)); target = pos + Vector((0, math.cos(p), -math.sin(p))); Q = [ground(uv, pos, target, lens) for uv in MOUTH_UV]
    off = -Q[0]; return dict(pos=tuple(pos + off), target=tuple(target + off), lens=lens), [q + off for q in Q]
ROBOT = [(0.1, -0.17, 0), (-0.1, -0.17, 0), (0, -0.03, 1.49), (0.33, -0.28, 0.72), (-0.33, -0.28, 0.72), (0.33, 0.22, 1.19), (-0.33, 0.22, 1.19)]   # toes, antenna tip, corners of the head: enough to say how tall it is in a frame
def tall(cam): v = [project(q, **cam)[1] for q in ROBOT]; return max(v) - min(v)
lo, hi = 1.5, 12.0
for _ in range(40):
    H = (lo + hi) / 2
    if tall(world_cam(H)[0]) > 0.275: lo = H
    else: hi = H
C6, U = world_cam(H)   # U: the five nodes of the fast road, the first under the robot

# ---------------- the graph and the search ----------------
GAP = (U[2] - U[1]).length
XB, YB0, YB1 = (U[0].x + U[4].x) / 2, U[1].y * 0.55, 1.7   # the gap: no road crosses the line x = XB between these two heights (a river with no bridge). The fast road passes just below its end.
def crosses(a, b):
    if (a.x - XB) * (b.x - XB) >= 0: return False
    return YB0 < a.y + (b.y - a.y) * (XB - a.x) / (b.x - a.x) < YB1
def pocket(p): return -1.0 < p.x < XB and YB0 < p.y < 1.5   # the ground on the robot's side of the gap, where the roads are quick and lead nowhere
U_SLOW = 1.45   # the road round the bottom of the gap: not the quickest road on the map, but the only good way across
def graph(seed):
    rnd = random.Random(seed); pos = {}; slow = lambda a, b: rnd.uniform(1.0, 1.12) if pocket(a) and pocket(b) else rnd.uniform(1.6, 2.6)   # how slow a road is: its cost is its length times this
    for i in range(-30, 31):
        for j in range(-30, 31):
            p = Vector((i * GAP + rnd.uniform(-0.16, 0.16) * GAP, j * GAP + rnd.uniform(-0.16, 0.16) * GAP, 0))
            if min((p - u).length for u in U) > 0.72 * GAP: pos[(i, j)] = p
    edges = {}
    for (i, j) in list(pos):
        for (a, b) in ((i + 1, j), (i, j + 1), (i + 1, j + 1), (i + 1, j - 1)):
            if (a, b) in pos and rnd.random() < (0.9 if a == i or b == j else 0.3) and not crosses(pos[(i, j)], pos[(a, b)]): edges[((i, j), (a, b))] = slow(pos[(i, j)], pos[(a, b)])
    for k, u in enumerate(U):
        pos[("U", k)] = u
        for q in sorted((q for q in pos if q[0] != "U"), key=lambda q: (pos[q] - u).length)[:4]:
            if not crosses(u, pos[q]): edges[(("U", k), q)] = slow(u, pos[q])
    for k in range(4): edges[(("U", k), ("U", k + 1))] = U_SLOW   # the road round the gap
    cost = {e: (pos[e[0]] - pos[e[1]]).length * f for e, f in edges.items()}; nb = {}
    for (u, v), c in cost.items(): nb.setdefault(u, []).append((v, c)); nb.setdefault(v, []).append((u, c))
    start, goal = ("U", 0), ("U", 4); h = lambda q: (pos[q] - pos[goal]).length; best = {start: 0.0}; came = {}; heap = [(h(start), start)]; opened = []; touched = {start: 0}; done = set()
    while heap:   # A*: always open the node whose cost so far plus straight-line distance to the goal is least
        f, u = heapq.heappop(heap)
        if u in done: continue
        done.add(u); opened.append(u)
        if u == goal: break
        for v, c in nb[u]:
            if best[u] + c < best.get(v, 1e9): best[v] = best[u] + c; came[v] = u; heapq.heappush(heap, (best[v] + h(v), v)); touched.setdefault(v, len(opened) - 1)   # touched: first seen while opening this node
    path = [goal]
    while path[-1] != start: path.append(came[path[-1]])
    return dict(pos=pos, edges=edges, cost=cost, opened=opened, touched=touched, path=path[::-1], total=best[goal], seed=seed)
TRIED = []
for SEED in range(400):
    G = graph(SEED); TRIED.append((G["path"] == [("U", k) for k in range(5)], len(G["opened"])))
    if TRIED[-1][0] and 10 <= TRIED[-1][1] <= 24: break
else: raise SystemExit(f"no seed gives the U as the cheapest path with a search of 10 to 24 nodes; U: {[tuple(round(c, 2) for c in u) for u in U]}; gap {GAP:.3f}; tried (is the U cheapest, nodes opened): {TRIED[:40]}")
K = len(G["opened"]); OPEN_AT = {q: (T_TAP + (212 - T_TAP) * i / (K - 2) if i < K - 1 else T_GOAL) for i, q in enumerate(G["opened"])}   # the frame each node is opened; the goal last
TOUCH_AT = {q: OPEN_AT[G["opened"][i]] + 2 for q, i in G["touched"].items()}
PATH_AT = [T_PATH - 4] + [T_PATH + STEP * (k + 1) for k in range(4)]   # the frame each node of the path turns gold

# ---------------- the robot's performance: keys it passes through; rig.pose() does the rest ----------------
E0 = kb.eye(); SAD = dict(L=kb.eye(w=0.044, h=0.056, lid=0.012, slope=-0.42), R=kb.eye(w=0.044, h=0.056, lid=0.012, slope=0.42)); ROUND = kb.eye(w=0.066, h=0.066, n=2.0, dz=0.01)   # SAD is worried: the top of each eye a straight lid tipped 23 degrees, high at the middle of the face
WIDE = kb.eye(w=0.056, h=0.07, n=2.2, dz=0.006); JOY = kb.eye(w=0.06, h=0.056, hbr=0.0, lift=0.03)
EYES = {"L": [(0, SAD["L"]), (104, SAD["L"]), (120, E0), (134, E0), (140, ROUND), (150, ROUND), (160, kb.eye(w=0.05, h=0.07, n=2.4, dz=0.012)), (216, kb.eye(w=0.05, h=0.07, n=2.4, dz=0.012)), (226, WIDE), (268, WIDE), (298, JOY), (432, JOY)],
        "R": [(0, SAD["R"]), (104, SAD["R"]), (120, E0), (134, E0), (140, ROUND), (150, ROUND), (160, kb.eye(w=0.042, h=0.058)), (216, kb.eye(w=0.042, h=0.058)), (226, WIDE), (268, WIDE), (298, JOY), (432, JOY)]}
BLINKS = (62, 96, 172, 244)   # the frame each blink is shut
REST = ((0.4, 0, -1), (0.12, -0.35, -1)); LIMP = ((0.25, 0.05, -1), (0.05, -0.15, -1)); UP = ((0.95, -0.15, 0.5), (0.55, -0.2, 1.0)); OUT = ((1.0, 0.1, 0.25), (0.6, -0.25, 0.75)); EASY = ((0.5, -0.05, -1), (0.25, -0.4, -0.8))
def mirror(a): return tuple((-x, y, z) for x, y, z in a)
ARM = {"L": [(0, LIMP), (112, LIMP), (126, ((0.7, -0.1, -0.7), (0.5, -0.3, -0.6))), (134, ((0.6, -0.1, -0.8), (0.4, -0.3, -0.7))), (141, OUT), (146, OUT), (162, ((0.45, -0.7, -0.5), (-0.3, -0.5, 0.6))), (216, ((0.45, -0.7, -0.5), (-0.3, -0.5, 0.6))),
              (230, ((0.8, -0.1, -0.5), (0.4, -0.3, -0.6))), (262, ((0.6, -0.1, -0.8), (0.3, -0.3, -0.8))), (272, ((0.3, -0.2, -1), (0.0, -0.6, -0.6))), (286, ((0.9, -0.15, 0.62), (0.5, -0.2, 1.0))), (296, UP), (340, UP), (372, EASY), (432, EASY)],
       "R": [(0, mirror(LIMP)), (112, mirror(LIMP)), (126, ((-0.75, -0.1, -0.6), (-0.6, -0.3, -0.5))), (134, ((-0.6, -0.1, -0.8), (-0.4, -0.3, -0.7))), (141, mirror(OUT)), (146, mirror(OUT)), (162, mirror(REST)), (216, mirror(REST)),
              (230, ((-0.8, -0.1, -0.5), (-0.4, -0.3, -0.6))), (262, ((-0.6, -0.1, -0.8), (-0.3, -0.3, -0.8))), (272, ((-0.3, -0.2, -1), (0.0, -0.6, -0.6))), (286, ((-0.9, -0.15, 0.62), (-0.5, -0.2, 1.0))), (296, mirror(UP)), (340, mirror(UP)), (372, mirror(EASY)), (432, mirror(EASY))]}
FOOT_L = (0.105, -0.07, 0.0, 12, 0); FOOT_R = (-0.105, -0.07, 0.0, -12, 0); TAP = (-0.03, -0.045, 0.013, -6, 0)   # where each foot is planted; where the right foot comes down on the node
FOOT = {"L": [(0, FOOT_L), (432, FOOT_L)],
        "R": [(0, FOOT_R), (118, FOOT_R), (123, (-0.085, -0.065, 0.045, -10, -12)), (128, (-0.04, -0.05, 0.08, -6, -6)), (T_TAP - 2, TAP, "in"), (T_TAP + 3, TAP), (T_TAP + 8, (-0.07, -0.055, 0.05, -9, -8)), (T_TAP + 13, FOOT_R, "in"), (432, FOOT_R)]}
TR = dict(
    head=[(0, (-6, -22, -4)), (30, (-5, 8, 2)), (40, (-5, 10, 2)), (46, (-10, 6, 2)), (58, (-2, 40, 5)), (66, (-2, 38, 5)), (72, (-8, 30, 3)), (86, (-3, -38, -5)), (94, (-3, -36, -5)), (104, (-16, 0, 0)), (118, (-18, 0, 0)), (128, (-20, -3, 0)),
          (T_TAP, (-15, -2, 0)), (140, (6, -4, 0)), (150, (-8, -28, -6)), (164, (-8, -30, -6)), (180, (-6, 30, 6)), (196, (-12, 34, 6)), (214, (-14, 32, 6)), (221, (-17, 28, 4)), (227, (8, 60, 3)), (240, (6, 52, 4)), (252, (6, 40, 4)), (268, (-6, 30, 0)),
          (290, (-4, 34, -4)), (306, (4, 20, 4)), (318, (8, 6, 3)), (324, (8, 6, 3)), (344, (-10, 24, 0)), (366, (2, 4, 0)), (380, (0, 0, 0)), (384, (0, 0, 0)), (398, (2, 0, 2)), (414, (1, 0, 1)), (432, (0, 0, 0))],
    yaw=[(0, 0), (216, 0), (222, -4), (236, 27), (242, 24), (252, 24), (300, 10), (324, 10), (372, 0), (432, 0)],
    lean=[(0, 4), (104, 6), (118, 8), (140, -5), (160, 3), (216, 2), (224, -3), (252, 0), (290, -4), (324, -3), (372, 0), (432, 0)],
    lift=[(0, -0.006), (114, -0.006), (122, -0.02), (127, -0.006), (T_TAP - 1, -0.006), (T_TAP + 2, -0.018), (141, 0.002), (150, -0.004), (216, -0.004), (224, -0.014), (234, -0.004), (252, -0.004), (270, -0.016), (286, 0.0), (296, -0.003), (324, -0.003), (372, 0.0), (432, 0.0)],
    neck=[(0, -0.01), (104, -0.012), (T_TAP, -0.01), (139, 0.04), (150, 0.01), (216, 0.012), (226, 0.035), (252, 0.02), (286, 0.03), (324, 0.02), (372, 0.0), (432, 0.0)],
    sq_body=[(0, 1), (114, 1), (122, 0.955), (127, 1.0), (T_TAP - 1, 1.0), (T_TAP + 2, 0.95), (140, 1.04), (147, 1.0), (218, 1.0), (224, 0.97), (232, 1.03), (240, 1.0), (262, 1.0), (270, 0.96), (284, 1.045), (294, 1.0), (384, 1.0), (396, 0.985), (404, 1.01), (412, 1.0), (432, 1.0)],
    sq_head=[(0, 1), (T_TAP, 1), (137, 0.96), (142, 1.05), (149, 1.0), (276, 1.0), (284, 1.04), (292, 0.985), (298, 1.0), (432, 1.0)],
    glow=[(0, 0.75), (T_TAP, 0.8), (140, 1.0), (252, 1.0), (300, 1.15), (432, 1.2)], bulb=[(0, 0.4), (T_TAP, 0.5), (138, 1.8), (152, 1.0), (T_GOAL, 1.0), (228, 2.2), (252, 1.6), (286, 2.4), (324, 1.8), (432, 1.6)],
    droop=[(0, (0.06, 0.03)), (T_TAP, (0.05, 0.03)), (142, (0.0, 0.0)), (216, (0.01, -0.03)), (228, (0.0, 0.0)), (432, (0.0, 0.005))])   # where the antenna tip rests: drooping when it is lost, upright later
MOUTHS = [(0, ["B1", "A1", "A2", "B3"]), (T_TAP + 2, ["A1", "A2", "B3", "B2", "B1", "A1"]), (158, ["B1", "B2", "A2"]), (T_FADE + 2, kb.SMILE)]   # the frame each mouth takes over; it is faded out and in round the change

def body_q(f): return kb.Q(Z, flow(TR["yaw"], f)) @ kb.Q(kb.X_, flow(TR["lean"], f))
def crown(f):
    """where the root of the antenna is in the world, and the head's turn there (for the antenna's lag)"""
    up, turn, tilt = flow(TR["head"], f); qh = body_q(f) @ (kb.Q(Z, turn) @ kb.Q(kb.X_, -up) @ kb.Q(kb.Y_, tilt))
    return Vector((0, 0, kb.HIP + flow(TR["lift"], f))) + body_q(f) @ Vector((0, 0, kb.NECKZ + flow(TR["neck"], f))) + qh @ Vector((0, kb.HCEN.y, kb.HCEN.z + kb.HC)), qh
def antenna():
    """the antenna tip as a weight on a spring: it lags behind what the head does and settles afterwards. Worked out once, for every frame."""
    out = []; x = Vector((0, 0)); v = Vector((0, 0)); sub = 8; dt = 1 / FPS / sub; w, zeta, k = 15.0, 0.22, 0.011
    for f in range(N):
        for s in range(sub):
            t = f + s / sub; a = (crown(t + 0.5)[0] - 2 * crown(t)[0] + crown(t - 0.5)[0]) * (FPS / 0.5) ** 2; loc = crown(t)[1].inverted() @ a   # the crown's acceleration, seen from the head
            goal = Vector((-k * loc.x, -k * loc.y)); acc = (goal - x) * w * w - v * 2 * zeta * w; v += acc * dt; x += v * dt
        d = flow(TR["droop"], f); out.append((max(-0.15, min(0.15, d[0] + x.x)), max(-0.15, min(0.15, d[1] + x.y))))
    return out
ANT = antenna()

def pose_at(f):
    po = {k: flow(TR[k], f) for k in ("head", "yaw", "lean", "lift", "neck", "sq_body", "sq_head", "glow", "bulb")}; po["ant"] = ANT[int(min(N - 1, max(0, round(f))))]; po["feet_world"] = True
    blink = min([abs(f - b) for b in BLINKS]); shut = 1.0 if blink >= 3 else 0.08 + 0.92 * ease(blink / 3)
    for s in "LR":
        e = dict(track(EYES[s], f)); e["h"] *= shut; e["lift"] *= shut; po["eye" + s] = e; po["arm" + s] = flow(ARM[s], f); po["foot" + s] = flow(FOOT[s], f)
    i = max(k for k, (t, r) in enumerate(MOUTHS) if f >= t); po["route"] = MOUTHS[i][1]; edge = min([abs(f - t) for t, r in MOUTHS[1:]]); po["mouth"] = ease(min(1.0, edge / 4))
    if MOUTHS[i][1] is kb.SMILE: po["route_p"] = min(4.0, max(0.0, (f - T_PATH) / STEP))   # the mouth is traced in step with the path on the floor
    return po

def camera_at(f):
    name, a, b = next(s for s in SHOTS if s[1] <= f < s[2]); t = ease((f - a) / (b - 1 - a))
    far6 = dict(pos=tuple(Vector(C6["pos"]) + Vector((-0.55, -0.2, 0.15))), target=tuple(Vector(C6["target"]) + Vector((-0.4, 0.0, 0.0))), lens=40)
    A, B = {"lost, wide": (dict(pos=(1.0, -13.6, 6.2), target=(0, 0, 0.8), lens=35), dict(pos=(0.7, -12.4, 5.6), target=(0, 0, 0.8), lens=35)),
            "lost": (dict(pos=(-0.45, -5.5, 1.35), target=(0, 0, 0.8), lens=40), dict(pos=(0.25, -5.1, 1.25), target=(0, 0, 0.82), lens=40)),
            "search": (dict(pos=(-1.6, -4.8, 2.6), target=(0.3, 0, 0.55), lens=35), dict(pos=(1.2, -5.5, 3.4), target=(0.6, -0.2, 0.45), lens=35)),
            "answer": (dict(pos=(-1.25, 3.5, 1.75), target=(0.9, -0.3, 0.6), lens=40), dict(pos=(-1.05, 3.15, 1.65), target=(1.0, -0.3, 0.6), lens=40)),
            "path": (dict(pos=(1.7, -4.9, 2.0), target=(0.55, -0.2, 0.6), lens=40), dict(pos=(1.15, -4.4, 1.75), target=(0.6, -0.2, 0.62), lens=40)),
            "world path": (far6, C6),
            "face": (C7, dict(pos=(0, -0.285 - 2.35, FACE_Z - 0.012), target=(0, -0.285, FACE_Z - 0.012), lens=85))}[name]   # the face push-in rises with the head so the crown keeps at least 4% of the frame above it (it was touching the top)
    if name == "face": t = ease((f - a) / 36)
    return name, mix(A, B, t)

# ---------------- light over time: cold grey-blue, then gold ----------------
COLD, GOLD = (0.5, 0.64, 1.0), (1.0, 0.6, 0.26)
def light_at(f):
    warm = ease((f - T_GOAL) / 30); out = ease((f - 408) / 20); glowup = ease((f - 300) / 30)   # from the middle of the path shot the gold haze comes in closer, so the look-down on the path stays warm   # how far the warm light has come up; how far everything has gone down at the very end
    return dict(glint=150 * (1 - 0.8 * out), key=420 * (1 - 0.7 * warm) * (1 - out), fill=70 * (1 - 0.5 * warm) * (1 - out), rim=520 * (1 - 0.35 * warm) * (1 - 0.6 * out), rim2=0.0 if 216 <= f < 252 else 380 * (1 - 0.35 * warm) * (1 - 0.6 * out), sun=900 * warm * (1 - out), lamp=14 * warm * (1 - 0.7 * out),
                search=2.5 * ease((f - T_TAP) / 60) * (1 - ease((f - T_FADE) / 20)), path=4.0 * ease((f - T_PATH) / 56) * (1 - 0.6 * out),
                sky=mix((0.016, 0.024, 0.042), (0.075, 0.042, 0.02), warm), horizon=mix((0.05, 0.068, 0.105), (0.34, 0.17, 0.065), warm), dim=1 - 0.94 * out, hnear=6.0 - 4.0 * glowup, hfar=19.0 - 11.0 * glowup)

# ---------------- the set ----------------
class Film:
    def __init__(self, sc, variant="final"):
        self.sc = sc; self.variant = variant; self.rig = kb.Rig(sc, plinth=False); self.haze = []; self.hazemr = []; self.things = []; pos = G["pos"]
        # the floor: black enamel; far away it goes over into the colour of the horizon, which stands in for fog and costs nothing
        floor = kb.principled("floor", **{"Base Color": (0.0025, 0.003, 0.0045, 1), "Roughness": 0.46, "Coat Weight": 0.35, "Coat Roughness": 0.3})[0]; self.hazed(floor, 6.0, 19.0)
        self.obj("floor", [(-300, -300, 0), (300, -300, 0), (300, 300, 0), (-300, 300, 0)], [(0, 1, 2, 3)], floor)
        # every node a brass stud, every road a brass strip let into the floor: the wider the strip, the faster (cheaper) the road
        brass = kb.principled("road brass", **{"Base Color": (0.8, 0.51, 0.16, 1), "Metallic": 1.0, "Roughness": 0.34})[0]; self.hazed(brass, 6.0, 19.0)
        near = [q for q in pos if pos[q].length < 5.0]; far = [q for q in pos if pos[q].length >= 5.0]
        for name, qs, seg, n in (("studs near", near, 28, 6), ("studs far", far, 8, 2)):
            V, F = kb.lathe([(0.028 * math.cos(math.pi / 2 * k / n), 0.012 * math.sin(math.pi / 2 * k / n)) for k in range(n + 1)], seg); self.many(name, V, F, [pos[q] for q in qs], brass, seg > 8)
        V, F = [], []
        for (u, v), slow in G["edges"].items(): self.strip(V, F, pos[u], pos[v], self.width(slow), 0.002)
        self.obj("roads", V, F, brass)
        # what the search lights: one mesh over the nodes and roads it touches, each with its own brightness, set every frame
        lit = kb.principled("lit", **{"Base Color": (0, 0, 0, 1), "Emission Strength": 1.0})[0]; nt = lit.node_tree; at = nt.nodes.new("ShaderNodeAttribute"); at.attribute_name = "glow"
        nt.links.new(at.outputs["Color"], next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED").inputs["Emission Color"])
        if variant != "lit": lit.cycles.emission_sampling = "NONE"   # the lit nodes are seen and mirrored, but the light they throw comes from a few lamps instead (see the "lit" variant for the other way)
        V, F, self.el, self.kind = [], [], [], []; dome = kb.lathe([(0.05 * math.cos(math.pi / 2 * k / 6), 0.02 * math.sin(math.pi / 2 * k / 6)) for k in range(7)], 24)
        def add(kind, n0): self.el += [len(self.kind)] * (len(V) - n0); self.kind.append(kind)
        for q in G["touched"]: n0 = len(V); b = len(V); V += [Vector(p) + pos[q] for p in dome[0]]; F += [tuple(b + i for i in f) for f in dome[1]]; add(("node", q), n0)
        seen = set(G["touched"]); onpath = set(zip(G["path"], G["path"][1:]))
        for (u, v), slow in G["edges"].items():
            if u in seen and v in seen and (u, v) not in onpath and (v, u) not in onpath: n0 = len(V); self.strip(V, F, pos[u], pos[v], self.width(slow) + 0.014, 0.0045); add(("road", u, v), n0)
        for k in range(4):   # the path's roads are cut into twelve pieces each, so the gold can run along them
            a, b = pos[("U", k)], pos[("U", k + 1)]
            for j in range(12): n0 = len(V); self.strip(V, F, a + (b - a) * j / 12, a + (b - a) * (j + 1) / 12, 0.062, 0.006); add(("path", k, j), n0)
        self.lit = self.obj("lit", V, F, lit); self.glow = self.lit.data.color_attributes.new(name="glow", type="FLOAT_COLOR", domain="POINT"); self.el = np.array(self.el)
        # the sky, and a real fog for the "volume" variant
        w = bpy.data.worlds.new("sky"); w.use_nodes = True; nt = w.node_tree; self.bg = next(n for n in nt.nodes if n.type == "BACKGROUND"); sc.world = w
        tc = nt.nodes.new("ShaderNodeTexCoord"); sep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Generated"], sep.inputs[0]); mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs[2].default_value = 0.42; nt.links.new(sep.outputs[2], mr.inputs[0])
        self.ramp = nt.nodes.new("ShaderNodeValToRGB"); nt.links.new(mr.outputs[0], self.ramp.inputs[0]); nt.links.new(self.ramp.outputs[0], self.bg.inputs[0])
        self.fog = None
        if variant == "volume":
            m = bpy.data.materials.new("fog"); m.use_nodes = True; nt = m.node_tree; out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
            for n in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]: nt.nodes.remove(n)
            self.fog = nt.nodes.new("ShaderNodeVolumeScatter"); self.fog.inputs["Density"].default_value = 0.035; self.fog.inputs["Anisotropy"].default_value = 0.4; nt.links.new(self.fog.outputs[0], out.inputs["Volume"])
            V = [(x, y, z) for z in (0, 14) for x, y in ((-60, -60), (60, -60), (60, 60), (-60, 60))]; self.obj("fog", V, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], m)
        # lamps: a cold key high on the left, a low fill, a rim behind; then the warm ones: the answering light out beyond the goal, a lamp over the goal, the glow of the search, the glow of the path
        self.L = {}
        def lamp(name, kind, loc, color, size, target=(0, 0, 0.8), who="all", size_y=None):
            L = bpy.data.lights.new(name, kind); L.color = color
            if kind == "AREA" and size_y: L.shape = "RECTANGLE"; L.size = size; L.size_y = size_y
            elif kind == "AREA": L.shape = "DISK"; L.size = size
            else: L.shadow_soft_size = size
            o = bpy.data.objects.new(name, L); sc.collection.objects.link(o); o.location = loc; o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler(); self.L[name] = L
            if who != "all":   # who a lamp falls on. "robot": not the floor (there it was a white glare). "noglass": not the face glass (there a big soft lamp is a flat slab; the glass gets one thin glint instead)
                c = bpy.data.collections.new(name + " lights these")
                for q in [q for k, q in self.rig.P.items() if not (who.endswith("noglass") and k == "glass")] + (self.things if who.startswith("all") else []): c.objects.link(q)
                o.light_linking.receiver_collection = c
        g = U[4]; d = (g - U[0]).normalized()
        lamp("key", "AREA", (-2.6, -3.4, 3.6), COLD, 2.2, who="all-noglass"); lamp("fill", "AREA", (3.0, -3.0, 0.9), (0.6, 0.72, 1.0), 3.0, who="robot-noglass"); lamp("rim", "AREA", (1.1, 3.0, 2.7), (0.78, 0.86, 1.0), 1.4, (0, 0, 0.95), "robot")
        lamp("rim2", "AREA", (-1.4, 2.6, 1.3), (0.78, 0.86, 1.0), 1.2, (0, 0, 0.55), "robot")   # a low rim from behind on the other side, for the legs and the body's left edge against the dark floor; off in the answer shot, whose camera is behind the robot
        lamp("glint", "AREA", (-2.3, -3.3, 2.5), (0.92, 0.95, 1.0), 0.1, (0, 0, 0.95), "robot", 2.6)   # a tall thin lamp: one curved glint down the face glass and the enamel
        lamp("sun", "AREA", tuple(g + d * 5.5 + Vector((0, -1.2, 2.2))), GOLD, 3.0, (0, 0, 0.85), "robot-noglass"); lamp("lamp", "POINT", tuple(g + Vector((0, 0, 0.35))), GOLD, 0.12)
        lamp("search", "POINT", (0.3, -0.5, 0.5), (1.0, 0.5, 0.1), 0.3); lamp("path", "POINT", tuple((U[1] + U[3]) / 2 + Vector((0, -0.3, 0.5))), GOLD, 0.3)
        cam = bpy.data.cameras.new("cam"); self.cam = bpy.data.objects.new("cam", cam); sc.collection.objects.link(self.cam); sc.camera = self.cam; cam.sensor_width = 36; cam.clip_end = 2000

    def obj(self, name, V, F, mat):
        me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in V], [], F); me.materials.append(mat); me.update(); o = bpy.data.objects.new(name, me); self.sc.collection.objects.link(o); self.things.append(o); return o
    def many(self, name, V, F, places, mat, smooth):
        V = np.array(V, np.float32); n = len(V); allv = (V[None] + np.array([tuple(p) for p in places], np.float32)[:, None]).reshape(-1, 3); allf = [tuple(i * n + k for k in f) for i in range(len(places)) for f in F]
        o = self.obj(name, allv.tolist(), allf, mat)
        if smooth: o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    def strip(self, V, F, a, b, w, z):
        d = (b - a).normalized(); n = Vector((-d.y, d.x, 0)) * w / 2; i = len(V); V += [a - n + Z * z, b - n + Z * z, b + n + Z * z, a + n + Z * z]; F.append((i, i + 1, i + 2, i + 3))
    def width(self, slow): return 0.012 + 0.034 * (2.6 - slow) / 1.6   # a road's width shows its cost: 0.046 for the fast road, 0.012 for the slowest
    def hazed(self, m, near, far):
        nt = m.node_tree; out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"); surf = out.inputs["Surface"].links[0].from_socket
        geo = nt.nodes.new("ShaderNodeNewGeometry"); ln = nt.nodes.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"; nt.links.new(geo.outputs["Position"], ln.inputs[0])
        mr = nt.nodes.new("ShaderNodeMapRange"); mr.interpolation_type = "SMOOTHSTEP"; mr.inputs[1].default_value = near; mr.inputs[2].default_value = far; nt.links.new(ln.outputs["Value"], mr.inputs[0])
        em = nt.nodes.new("ShaderNodeEmission"); mx = nt.nodes.new("ShaderNodeMixShader"); nt.links.new(mr.outputs[0], mx.inputs[0]); nt.links.new(surf, mx.inputs[1]); nt.links.new(em.outputs[0], mx.inputs[2]); nt.links.new(mx.outputs[0], out.inputs["Surface"]); self.haze.append(em); self.hazemr.append(mr)

    def brightness(self, f):
        """how bright each lit node and road is at this frame: (red, green, blue), which is also its colour"""
        amber, gold = np.array((1.0, 0.45, 0.04)), np.array((1.0, 0.62, 0.18)); fade = 1 - 0.88 * ease((f - T_FADE) / 18); out = 1 - 0.75 * ease((f - 408) / 20); rows = []
        def up(t0, n=5): x = (f - t0) / n; return 0.0 if x <= 0 else ease(x) * (1 + 0.5 * math.sin(math.pi * min(1.0, x / 2)) * (1 if x < 2 else 0))   # comes up eased, a little over, and settles
        for k in self.kind:
            if k[0] == "node":
                q = k[1]; c = amber * (0.5 * up(TOUCH_AT[q], 4) + (3.0 * up(OPEN_AT[q]) if q in OPEN_AT else 0)) * fade
                if q[0] == "U":
                    c = c + gold * 5.0 * up(PATH_AT[q[1]], 6)
                    if q[1] == 4: c = c + gold * 3.0 * up(T_GOAL, 12)
            elif k[0] == "road":
                a, b = k[1], k[2]; t = max(OPEN_AT.get(a, 1e9), OPEN_AT.get(b, 1e9)); c = amber * (0.25 * up(max(TOUCH_AT[a], TOUCH_AT[b]), 4) + (1.2 * up(t) if t < 1e8 else 0)) * fade
            else: c = gold * 4.5 * up(T_PATH + STEP * (k[1] + k[2] / 12), 3)
            rows.append(c * out)
        return np.array(rows, np.float32)

    def apply(self, f):
        """everything at frame f: the robot, the lit graph, the lamps, the sky, the camera"""
        self.rig.pose(pose_at(f)); c = self.brightness(f)[self.el]; self.glow.data.foreach_set("color", np.concatenate([c, np.ones((len(c), 1), np.float32)], 1).ravel()); self.lit.data.update()
        li = light_at(f)
        for k in ("key", "fill", "rim", "rim2", "glint", "sun", "lamp", "search", "path"): self.L[k].energy = li[k]
        e = self.ramp.color_ramp.elements; e[0].color = (*[v * li["dim"] for v in li["horizon"]], 1); e[1].color = (*[v * li["dim"] for v in li["sky"]], 1)
        for em in self.haze: em.inputs[0].default_value = (*[v * li["dim"] for v in li["horizon"]], 1)
        for mr in self.hazemr: mr.inputs[1].default_value = li["hnear"]; mr.inputs[2].default_value = li["hfar"]
        if self.fog: self.fog.inputs["Color"].default_value = (*mix((0.6, 0.72, 1.0), (1.0, 0.82, 0.6), ease((f - T_GOAL) / 30)), 1)
        name, cam = camera_at(f); self.cam.location = cam["pos"]; self.cam.rotation_euler = (Vector(cam["target"]) - Vector(cam["pos"])).to_track_quat("-Z", "Y").to_euler(); self.cam.data.lens = cam["lens"]
        self.sc.frame_set(int(f)); bpy.context.view_layer.update(); return name, cam

# ---------------- rendering ----------------
TESTFRAMES = (("tense", 60), ("spread", 176), ("turn", 238), ("path", 302), ("face", 400))   # the five frames that are timed at final settings
VARIANTS = dict(final=dict(samples=96), volume=dict(samples=96), lit=dict(samples=96), bounce=dict(samples=96, bounces=(3, 2, 6)), s64=dict(samples=64), s128=dict(samples=128))
def settings(sc, w, h, samples, bounces=(6, 4, 8), noise=0.02):
    r = sc.render; r.engine = "CYCLES"; r.resolution_x = w; r.resolution_y = h; r.resolution_percentage = 100; r.film_transparent = False; r.use_persistent_data = True
    r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGB"; r.image_settings.color_depth = "8"; r.dither_intensity = 1.0
    cy = sc.cycles; cy.samples = samples; cy.use_adaptive_sampling = True; cy.adaptive_threshold = noise; cy.use_denoising = True
    cy.max_bounces, cy.glossy_bounces, cy.transmission_bounces = bounces; cy.volume_bounces = 0; cy.caustics_reflective = False; cy.caustics_refractive = False; cy.sample_clamp_indirect = 5.0
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences; prefs.compute_device_type = "METAL"; prefs.get_devices()
        for d in prefs.devices: d.use = True
        cy.device = "GPU"
    except Exception as e: print("device:", e)
    try: sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception as e: print("view:", e)
def final_settings(sc):
    """the final render's settings: 128 samples, adaptive to 0.01, indirect light clamped at 1.0, denoised, plus albedo and normal passes for the denoiser and motion blur with a half-frame shutter"""
    settings(sc, 1920, 1080, VARIANTS["final"]["samples"]); cy = sc.cycles; r = sc.render
    try: cy.denoiser = "OPENIMAGEDENOISE"; cy.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception as e: print("denoiser:", e)
    r.use_motion_blur = True; r.motion_blur_shutter = 0.5; cy.use_animated_seed = True; r.dither_intensity = 1.0
    cy.samples = 128; cy.adaptive_threshold = 0.01; cy.sample_clamp_indirect = 1.0   # chosen on the flicker test (tests/prerender/numbers.txt, setting g): the clamp is what cut the flicker
LINEAR_KEYS = True
def linear(idb):
    """every key of this datablock's animation straight, not eased: eased keys left the stalk 16% of the way through its bend at the shutter's ends while the bulb went further"""
    ad = idb.animation_data
    if not ad or not ad.action: return
    try:
        from bpy_extras.anim_utils import action_get_channelbag_for_slot; fcs = action_get_channelbag_for_slot(ad.action, ad.action_slot).fcurves
    except Exception: fcs = ad.action.fcurves
    for fc in fcs:
        for k in fc.keyframe_points: k.interpolation = "LINEAR"
def frame_final(F, f):
    """pose frame f for a final render: the robot's parts and the camera are keyed at f-1, f and f+1 (held at the cut, so nothing is smeared across it) so Cycles can blur them;
    the eyes, the mouth and the antenna stalk are redrawn shapes and are not blurred"""
    objs = list(F.rig.P.values()) + [F.cam]; a, b = next((s[1], s[2]) for s in SHOTS if s[1] <= f < s[2]); snap = {}
    for o in objs: o.animation_data_clear()
    F.cam.data.animation_data_clear(); st = F.rig.P["stalk"]; st.shape_key_clear(); bend = {}
    for t in (f - 1, f, f + 1):
        F.apply(min(b - 1, max(a, t))); bend[t] = [v.co.copy() for v in st.data.vertices]; snap[t] = ([(tuple(o.location), tuple(o.rotation_quaternion), tuple(o.rotation_euler), tuple(o.scale)) for o in objs], F.cam.data.lens)
    for t, (rows, lens) in snap.items():
        for o, (l, q, e, sc_) in zip(objs, rows):
            o.location = l; o.rotation_quaternion = q; o.rotation_euler = e; o.scale = sc_
            o.keyframe_insert("location", frame=t); o.keyframe_insert("rotation_quaternion" if o.rotation_mode == "QUATERNION" else "rotation_euler", frame=t); o.keyframe_insert("scale", frame=t)
        F.cam.data.lens = lens; F.cam.data.keyframe_insert("lens", frame=t)
    nm, cam = F.apply(f)
    if all(len(v) == len(st.data.vertices) for v in bend.values()):   # the antenna stalk bends: its shape at f-1 and f+1 as shape keys, keyed, so it blurs with the bulb on its tip
        st.shape_key_add(name="Basis")
        for t, kn in ((f - 1, "before"), (f + 1, "after")):
            k = st.shape_key_add(name=kn, from_mix=False)
            for i, co in enumerate(bend[t]): k.data[i].co = co
        ks = st.data.shape_keys.key_blocks
        for t, wb, wa in ((f - 1, 1.0, 0.0), (f, 0.0, 0.0), (f + 1, 0.0, 1.0)):
            ks["before"].value = wb; ks["after"].value = wa; ks["before"].keyframe_insert("value", frame=t); ks["after"].keyframe_insert("value", frame=t)
        if LINEAR_KEYS: linear(st.data.shape_keys)
    if LINEAR_KEYS:
        for o in objs: linear(o)
        linear(F.cam.data)
    F.sc.frame_set(int(f))
    d = F.cam.data.dof; d.use_dof = True; d.aperture_fstop = 2.0; d.focus_distance = (F.rig.P["head"].matrix_world @ kb.HCEN - Vector(cam["pos"])).length   # focus on the head
    return nm, cam
def shoot(sc, path): sc.render.filepath = path; t0 = time.time(); bpy.ops.render.render(write_still=True); return time.time() - t0
def new_film(variant="final"): bpy.ops.wm.read_homefile(use_empty=True); sc = bpy.context.scene; sc.render.fps = FPS; t0 = time.time(); F = Film(sc, variant); print(f"built the set and the robot in {time.time() - t0:.1f}s"); return sc, F

# ---------------- pictures of numbers ----------------
FONT = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111", "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001001001001", "8": "111101111101111", "9": "111101111001111", ".": "000000000000010", "-": "000000111000000", " ": "000000000000000"}
def text(img, x, y, s, col=(0.78, 0.8, 0.84), k=2):
    for ch in s:
        g = FONT.get(ch, FONT[" "])
        for i in range(15):
            if g[i] == "1": img[y + (i // 3) * k:y + (i // 3 + 1) * k, x + (i % 3) * k:x + (i % 3 + 1) * k] = col
        x += 4 * k
def plot(path, series, cuts=(), w=1400, h=440):
    """lines over the frames of the film. series: (colour, values, or None where there is nothing to draw). The marks down the side are the largest and smallest values; the faint uprights are the cuts."""
    img = np.ones((h, w, 3), np.float32) * kb.INK; L, R, T, B = 110, w - 20, 16, h - 34; vals = [v for c, ys in series for v in ys if v is not None]; lo, hi = min(vals + [0.0]), max(vals + [1e-9]); n = max(len(ys) for c, ys in series)
    px = lambda i: L + (R - L) * i / (n - 1); py = lambda v: B - (B - T) * (v - lo) / (hi - lo if hi > lo else 1.0)
    img[T:B, L] = img[T:B, R] = img[T, L:R] = img[B, L:R] = (0.3, 0.33, 0.4)
    for c in cuts: img[T:B, int(px(c))] = (0.2, 0.23, 0.3)
    if lo < 0 < hi: img[int(py(0)), L:R] = (0.3, 0.33, 0.4)
    for col, ys in series:
        for i in range(len(ys) - 1):
            if ys[i] is None or ys[i + 1] is None: continue
            m = int(max(abs(px(i + 1) - px(i)), abs(py(ys[i + 1]) - py(ys[i])))) + 1
            for q in range(m + 1): x = int(px(i) + (px(i + 1) - px(i)) * q / m); y = int(py(ys[i]) + (py(ys[i + 1]) - py(ys[i])) * q / m); img[max(0, y - 1):y + 1, x:x + 2] = col
    text(img, 6, T, f"{hi:.4f}"); text(img, 6, B - 10, f"{lo:.4f}")
    for q in range(0, n, 48): text(img, int(px(q)) - 8, B + 8, str(q))
    kb.save(path, img[::-1])

# ---------------- the checks that need no render ----------------
def data():
    sc, F = new_film(); rows = []; pen = []; t0 = time.time(); P = F.rig.P
    for f in range(N):
        name, cam = F.apply(f); pts = [o.matrix_world @ Vector(c) for o in P.values() for c in o.bound_box]; v = [min(1.0, max(0.0, project(p, **cam)[1])) for p in pts]
        head = P["head"].matrix_world; toward = (Vector(cam["pos"]) - head @ kb.HCEN).normalized(); face = math.degrees(math.acos(max(-1.0, min(1.0, (head.to_quaternion() @ Vector((0, -1, 0))).dot(toward)))))
        clips = kb.clip_check(P); pen.append(f"frame {f:3d} ({name}): {clips or 'none'}" + (f"  leg stretched {F.rig.stretched:.4f}" if F.rig.stretched > 1e-4 else ""))
        rows.append(dict(f=f, shot=name, cam=cam["pos"], tall=max(v) - min(v), face=face, footL=tuple(P["soleL"].matrix_world.translation), footR=tuple(P["soleR"].matrix_world.translation), clips=len(clips)))
    print(f"went through {N} frames in {time.time() - t0:.0f}s")
    open(os.path.join(DIR, "penetration.txt"), "w").write("\n".join(pen) + "\n"); bad = [p for p in pen if not p.endswith("none")]
    print("PENETRATION: frames with parts cutting into each other or a stretched leg:", len(bad)); [print("  ", b) for b in bad[:12]]
    with open(os.path.join(DIR, "data.csv"), "w") as fh:
        fh.write("frame,shot,cam_x,cam_y,cam_z,robot_share_of_frame_height,face_angle_to_camera_deg,footL_x,footL_y,footL_z,footR_x,footR_y,footR_z,pairs_cutting\n")
        for r in rows: fh.write(",".join([str(r["f"]), r["shot"].replace(",", "")] + [f"{v:.6f}" for v in (*r["cam"], r["tall"], r["face"], *r["footL"], *r["footR"])] + [str(r["clips"])]) + "\n")
    # the beat table
    with open(os.path.join(DIR, "beats.txt"), "w") as fh:
        fh.write("shot | first frame | last frame | starts (s) | ends (s) | length (s)\n")
        for name, a, b in SHOTS: fh.write(f"{name} | {a} | {b - 1} | {a / FPS:.2f} | {b / FPS:.2f} | {(b - a) / FPS:.2f}\n")
        fh.write(f"total | 0 | {N - 1} | 0.00 | {N / FPS:.2f} | {sum(b - a for n, a, b in SHOTS) / FPS:.2f}\n")
    print(open(os.path.join(DIR, "beats.txt")).read())
    # the camera: where it is, how fast, how hard it speeds up, shot by shot (a cut is not a move)
    cuts = [a for n, a, b in SHOTS[1:]]; pos = [Vector(r["cam"]) for r in rows]; speed = [None] * N; acc = [None] * N
    for n, a, b in SHOTS:
        for f in range(a + 1, b): speed[f] = (pos[f] - pos[f - 1]).length * FPS
        for f in range(a + 2, b): acc[f] = (speed[f] - speed[f - 1]) * FPS
        s = [v for v in speed[a:b] if v is not None]; c = [abs(v) for v in acc[a:b] if v is not None]; jump = max([abs(acc[f] - acc[f - 1]) for f in range(a + 3, b)] + [0])
        print(f"CAMERA {n}: top speed {max(s):.3f} units/s, hardest speeding up or slowing {max(c):.3f} units/s2, biggest change of that between two frames {jump:.3f}")
    plot(os.path.join(DIR, "plot-camera-position.png"), [((0.95, 0.45, 0.4), [p.x for p in pos]), ((0.5, 0.85, 0.5), [p.y for p in pos]), ((0.45, 0.65, 1.0), [p.z for p in pos])], cuts)
    plot(os.path.join(DIR, "plot-camera-speed.png"), [((0.95, 0.71, 0.42), speed)], cuts); plot(os.path.join(DIR, "plot-camera-acceleration.png"), [((0.95, 0.71, 0.42), acc)], cuts)
    # the feet: a foot is planted when it is on the floor (or on the node it taps) and the animation holds it; while planted it must not move
    for s in "LR":
        p = [Vector(r["foot" + s]) for r in rows]; planted = [flow(FOOT[s], f) == flow(FOOT[s], f - 1) and flow(FOOT[s], f)[2] < 0.02 for f in range(N)]; planted[0] = True
        drift = [(p[f] - p[f - 1]).length for f in range(1, N) if planted[f] and planted[f - 1]]
        print(f"FOOT {s}: planted for {sum(planted)} of {N} frames; while planted it moves at most {max(drift) * 1000:.4f} thousandths of a unit between frames (the robot is 1.49 units tall)")
        plot(os.path.join(DIR, f"plot-foot-{s}.png"), [((0.95, 0.45, 0.4), [q.x for q in p]), ((0.5, 0.85, 0.5), [q.y for q in p]), ((0.45, 0.65, 1.0), [q.z for q in p]), ((0.5, 0.5, 0.55), [-0.02 if q else None for q in planted])], cuts)
    # how big the robot is in the frame, and how much of the film its face is toward the camera
    for n, a, b in SHOTS: t = [r["tall"] for r in rows[a:b]]; print(f"SIZE {n}: the robot is {min(t) * 100:.0f}% to {max(t) * 100:.0f}% of the frame's height")
    toward = sum(r["face"] < 60 for r in rows); back = max((sum(1 for r in rows[a:b] if r["face"] > 100) for n, a, b in SHOTS))
    print(f"FACE: within 60 degrees of the camera for {toward} of {N} frames ({toward / N * 100:.0f}%); its back is to the camera (over 100 degrees) for at most {back / FPS:.2f}s in one shot")
    plot(os.path.join(DIR, "plot-robot-size.png"), [((0.95, 0.71, 0.42), [r["tall"] for r in rows]), ((0.5, 0.5, 0.55), [0.25] * N)], cuts)
    # the matched cut: the path's five nodes in the last frame before the cut against the mouth's five nodes in the first frame after it
    a = [project(u + Z * 0.01, **camera_at(383)[1]) for u in U]; F.apply(384); m = [project(P["head"].matrix_world @ kb.on_face(kb.MOUTH[n][0], kb.ZF + kb.MOUTH[n][1], 0.005), **camera_at(384)[1]) for n in kb.SMILE]
    off = max(max(abs(p[0] - q[0]), abs(p[1] - q[1]) / ASPECT) for p, q in zip(a, m)); ang = lambda p: [math.degrees(math.atan2((p[i + 1][1] - p[i][1]) / ASPECT, p[i + 1][0] - p[i][0])) for i in range(4)]
    print(f"MATCHED CUT: 5 nodes against 5; the furthest a node is from its partner is {off * 100:.3f}% of the frame's width; the four roads' angles differ by at most {max(abs(x - y) for x, y in zip(ang(a), ang(m))):.3f} degrees")
    print("  path on the floor, in the frame:", [(round(p[0], 4), round(p[1], 4)) for p in a]); print("  mouth, in the frame:            ", [(round(p[0], 4), round(p[1], 4)) for p in m])

# ---------------- sound: made here from nothing but sine waves, to the same frame numbers as the picture ----------------
def sound(path):
    import wave
    sr = 48000; n = sr * N // FPS; out = np.zeros((n, 2)); tau = 2 * math.pi
    def put(sig, frame, pan=0.0):
        i = int(frame / FPS * sr); m = min(len(sig), n - i); a = (pan + 1) * math.pi / 4
        if m > 0: out[i:i + m, 0] += sig[:m] * math.cos(a); out[i:i + m, 1] += sig[:m] * math.sin(a)
    def pluck(f, amp=0.42, dur=1.1): t = np.arange(int(dur * sr)) / sr; return amp * np.exp(-t * 5.0) * (1 - np.exp(-t * 350)) * (np.sin(tau * f * t) + 0.3 * np.sin(2 * tau * f * t) + 0.1 * np.sin(3 * tau * f * t))
    def pad(fs, dur, amp, attack=0.7, release=1.2):
        t = np.arange(int(dur * sr)) / sr; env = np.clip(t / attack, 0, 1) * np.clip((dur - t) / release, 0, 1); return amp * env * sum(np.sin(tau * f * t) + 0.5 * np.sin(tau * f * 1.003 * t) for f in fs) / len(fs)
    def thump(): t = np.arange(int(0.4 * sr)) / sr; return 0.8 * np.exp(-t * 13) * np.sin(tau * np.cumsum(50 + 75 * np.exp(-t * 28)) / sr)
    def tick(): t = np.arange(int(0.05 * sr)) / sr; return 0.07 * np.exp(-t * 130) * np.sin(tau * 2637 * t)
    A = [220.0, 261.63, 293.66, 329.63, 392.0, 440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]   # A minor pentatonic, climbing: one note for each node the search opens, in the order it opens them
    put(thump(), T_TAP)
    for i, q in enumerate(G["opened"]): put(pluck(A[i % len(A)]), OPEN_AT[q], max(-0.7, min(0.7, G["pos"][q].x / 2.5 - 0.4)))
    for q, i in G["touched"].items():
        if q not in OPEN_AT: put(tick(), TOUCH_AT[q], max(-0.7, min(0.7, G["pos"][q].x / 2.5 - 0.4)))
    put(pad([1760.0, 1864.66], T_GOAL / FPS + 1.0, 0.02, 1.5, 2.0), 0)                       # a thin, uneasy high tone while it is lost
    put(pad([220.0, 329.63], (T_PATH - T_GOAL) / FPS + 1.2, 0.16, 0.5, 1.2), T_GOAL)        # the far node answers: a held fifth
    for k, f in enumerate([261.63, 329.63, 392.0, 523.25, 659.25]): put(pluck(f, 0.5, 1.6), PATH_AT[k], -0.5 + 0.25 * k)   # the five nodes of the path: the same notes, now a major chord
    put(pad([130.81, 196.0, 261.63, 329.63, 392.0, 523.25], (N - PATH_AT[4]) / FPS, 0.3, 0.9, 1.6), PATH_AT[4])   # the path lands: the chord, warm, fading with the picture
    put(pad([65.41, 98.0], (N - T_GOAL) / FPS, 0.1, 2.5, 1.6), T_GOAL)                        # a low warm bed under the second half
    peak = float(np.abs(out).max()); out *= 0.89 / peak; w = wave.open(path, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((out * 32767).astype("<i2").tobytes()); w.close()
    print(f"SOUND wrote {path}: {n / sr:.3f}s, {sr} Hz, two channels; raw peak was {peak:.2f}, scaled so the loudest sample is 0.89 of full scale (no clipping)")

if __name__ == "__main__":
    for d in (DIR, FRAMES, TESTS): os.makedirs(d, exist_ok=True)
    print(f"GRAPH: seed {G['seed']}, {len(G['pos'])} nodes, {len(G['edges'])} roads; A* opened {K} nodes and touched {len(G['touched'])}; the cheapest path has {len(G['path'])} nodes and costs {G['total']:.3f}; nodes are {GAP:.3f} apart; world camera {H:.2f} high")
    if WHAT == "data": data(); sys.exit()
    FIN = len(ARGS) > 1 and ARGS[1] == "final"; SRC = os.path.join(kb.WORK, "final") if FIN else FRAMES; DST = SRC if FIN else DIR   # "sheets final" / "video final": the finished frames
    if WHAT == "sheets":
        fr = [kb.load(os.path.join(SRC, f"{f:04d}.png"))[..., :3] for f in range(0, N, 6)]
        if FIN: fr = [kb.shrink(x, 270, 480) for x in fr]
        for k in range(3): kb.save(os.path.join(DST, f"sheet-{k + 1}.png"), np.concatenate([np.concatenate(fr[k * 24 + r * 6:k * 24 + r * 6 + 6], 1) for r in range(3, -1, -1)], 0))
        sys.exit()
    if WHAT == "sound": sound(os.path.join(DIR, "cheapest-path.wav")); sys.exit()
    if WHAT == "video":
        bpy.ops.wm.read_homefile(use_empty=True); sc = bpy.context.scene; r = sc.render; r.fps = FPS; r.resolution_x, r.resolution_y, r.resolution_percentage = (1920, 1080, 100) if FIN else (480, 270, 200); sc.frame_start, sc.frame_end = 1, N   # the small frames are shown twice their size
        se = sc.sequence_editor_create(); strips = se.strips if hasattr(se, "strips") else se.sequences; st = strips.new_image("animatic", os.path.join(SRC, "0000.png"), 1, 1)
        for f in range(1, N): st.elements.append(f"{f:04d}.png")
        wav = os.path.join(DIR, "cheapest-path.wav")
        if os.path.exists(wav): strips.new_sound("sound", wav, 2, 1); r.ffmpeg.audio_codec = "AAC"; r.ffmpeg.audio_bitrate = 192   # the sound is put beside the picture and Blender muxes the two
        print("VIDEO containers on offer:", [i.identifier for i in bpy.types.FFmpegSettings.bl_rna.properties["format"].enum_items]); print("VIDEO codecs on offer:", [i.identifier for i in bpy.types.FFmpegSettings.bl_rna.properties["codec"].enum_items])
        print("VIDEO sound codecs on offer:", [i.identifier for i in bpy.types.FFmpegSettings.bl_rna.properties["audio_codec"].enum_items])
        try: r.image_settings.media_type = "VIDEO"
        except Exception as e: print("media type:", e)
        r.image_settings.file_format = "FFMPEG"; r.ffmpeg.format = "MPEG4"; r.ffmpeg.codec = "H264"; r.ffmpeg.constant_rate_factor = "HIGH"; r.ffmpeg.gopsize = 12; r.filepath = os.path.join(SRC, "cheapest-path.mp4") if FIN else os.path.join(DIR, "cheapest-path-animatic.mp4")
        try: sc.view_settings.view_transform = "Standard"
        except Exception as e: print("view:", e)
        bpy.ops.render.render(animation=True); print("VIDEO wrote", r.filepath, os.path.getsize(r.filepath) if os.path.exists(r.filepath) else "(not found: look for a numbered name beside it)"); sys.exit()
    if WHAT == "faces":   # no render: the head cut out of each final-settings test frame and drawn 140 px tall
        sc, F = new_film(); out = []
        for name, f in TESTFRAMES:
            nm, cam = F.apply(f); im = kb.load(os.path.join(TESTS, f"final-{name}.png"))[..., :3]; h, w = im.shape[:2]; head = F.rig.P["head"]
            uv = [project(head.matrix_world @ Vector(c), **cam) for c in head.bound_box]; x0, x1 = max(0, int(min(q[0] for q in uv) * w)), min(w, int(max(q[0] for q in uv) * w) + 1)
            y0, y1 = max(0, int(min(q[1] for q in uv) * h)), min(h, int(max(q[1] for q in uv) * h) + 1); crop = im[y0:y1, x0:x1]; print(f"FACES {name}: the head is {y1 - y0} px tall in the full-HD frame")
            out.append(kb.shrink(crop, 140, max(1, round(crop.shape[1] * 140 / crop.shape[0]))))
        c = np.ones((200, sum(o.shape[1] for o in out) + 30 * (len(out) + 1), 3), np.float32) * kb.INK; x = 30
        for o in out: c[30:170, x:x + o.shape[1]] = o; x += o.shape[1] + 30
        kb.save(os.path.join(TESTS, "face-140.png"), c); sys.exit()
    kb.take_turn()
    try:
        if WHAT == "animatic":
            a, b = int(ARGS[1]), int(ARGS[2]); sc, F = new_film(); settings(sc, 480, 270, 12, (4, 3, 6), 0.05); t0 = time.time()
            for f in range(a, b): F.apply(f); shoot(sc, os.path.join(FRAMES, f"{f:04d}.png"))
            print(f"ANIMATIC frames {a} to {b - 1} in {time.time() - t0:.0f}s, {(time.time() - t0) / (b - a):.2f}s a frame")
        if WHAT == "peek":   # a few frames side by side, for a quick look: peek 10 60 170 ...
            sc, F = new_film(); settings(sc, 480, 270, 12, (4, 3, 6), 0.05); fr = []
            for f in [int(x) for x in ARGS[1:]]: F.apply(f); shoot(sc, os.path.join(DIR, "peek.png")); fr.append(kb.load(os.path.join(DIR, "peek.png"))[..., :3])
            rows = [np.concatenate(fr[i:i + 4] + [np.zeros_like(fr[0])] * (4 - len(fr[i:i + 4])), 1) for i in range(0, len(fr), 4)]; kb.save(os.path.join(DIR, "peek.png"), np.concatenate(rows[::-1], 0))
        if WHAT in ("tests", "bench"):   # tests <variant> [two]: one variant; bench: the final settings on all five frames, then each other variant on two of them, then the flicker test
            runs = [(ARGS[1] if len(ARGS) > 1 else "final", len(ARGS) > 2)] if WHAT == "tests" else [("final", False)] + [(v, True) for v in ("volume", "lit", "bounce", "s64", "s128")]
            for v, two in runs:
                opt = VARIANTS[v]; sc, F = new_film(v); settings(sc, 1920, 1080, opt["samples"], opt.get("bounces", (6, 4, 8))); times = []
                for name, f in (TESTFRAMES[1], TESTFRAMES[3]) if two else TESTFRAMES:
                    nm, cam = F.apply(f); d = F.cam.data.dof; d.use_dof = True; d.aperture_fstop = 2.0; d.focus_distance = (F.rig.P["head"].matrix_world @ kb.HCEN - Vector(cam["pos"])).length   # focus on the head, as the final will
                    dt = shoot(sc, os.path.join(TESTS, f"{v}-{name}.png")); times.append(dt); print(f"TEST {v} {name} (frame {f}): {dt:.1f}s")
                print(f"TEST {v}: mean {sum(times) / len(times):.1f}s a frame over {len(times)} frames, so {N} frames would take {sum(times) / len(times) * N / 60:.0f} minutes (aim 158, ceiling 240)")
        if WHAT in ("flicker", "bench"):
            n = int(ARGS[1]) if WHAT == "flicker" and len(ARGS) > 1 else VARIANTS["final"]["samples"]; sc, F = new_film(); settings(sc, 1920, 1080, n); F.apply(300); r = sc.render; r.use_border = True; r.use_crop_to_border = True
            r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = 0.30, 0.55, 0.05, 0.30; fr = []
            for k in range(24): sc.cycles.seed = k; shoot(sc, os.path.join(TESTS, f"flicker-{k:02d}.png")); fr.append(kb.load(os.path.join(TESTS, f"flicker-{k:02d}.png"))[..., :3] * 255)
            d = [float(np.abs(fr[k + 1] - fr[k]).mean()) for k in range(23)]; print(f"FLICKER at {n} samples, frame 300 held, a 480 x 270 region of floor and legs: mean change from one frame to the next {sum(d) / 23:.3f} of 255 (largest {max(d):.3f})")
            kb.save(os.path.join(TESTS, f"flicker-{n}-first-and-last.png"), np.concatenate([fr[0], fr[23]], 1) / 255)
        if WHAT == "prerender":   # the approval agent's evidence before the final render: timed final frames with motion blur, head crops of frames 0 and 60, flicker at three places
            PR = os.path.join(TESTS, "prerender"); os.makedirs(PR, exist_ok=True); sc, F = new_film(); final_settings(sc); log = []
            PICK = (("lost-wide", 0), ("tense", 60), ("spread", 176), ("answer", 238), ("path", 302), ("world-path", 354), ("face", 400)); times = {}
            for name, f in PICK:
                nm, cam = frame_final(F, f); path = os.path.join(PR, f"final-{f:04d}-{name}.png"); dt = shoot(sc, path); times[nm] = dt; log.append(f"TIME {name} (frame {f}, shot {nm}): {dt:.1f}s with motion blur")
                if f in (0, 60):   # the head cut out of the full-HD frame at its own pixels, with a margin
                    im = kb.load(path)[..., :3]; h, w = im.shape[:2]; head = F.rig.P["head"]; uv = [project(head.matrix_world @ Vector(c), **cam) for c in head.bound_box]
                    x0, x1, y0, y1 = min(q[0] for q in uv) * w, max(q[0] for q in uv) * w, min(q[1] for q in uv) * h, max(q[1] for q in uv) * h; m = 0.25 * (y1 - y0)
                    kb.save(os.path.join(PR, f"crop-{f:04d}-face.png"), im[max(0, int(y0 - m)):min(h, int(y1 + m)), max(0, int(x0 - m)):min(w, int(x1 + m))]); log.append(f"CROP frame {f}: head {int(y1 - y0)} px tall")
            tot = sum(times[n] * (b - a) for n, a, b in SHOTS) / 60; log.append(f"PROJECTED: each shot's timed frame times its length: {tot:.0f} minutes for {N} frames (aim 158, stop at 180, ceiling 240)")
            for name, f, box in (("tense", 60, (0.40, 0.65, 0.15, 0.40)), ("search", 176, (0.30, 0.55, 0.30, 0.55)), ("face", 400, (0.30, 0.55, 0.30, 0.55))):
                frame_final(F, f); r = sc.render; r.use_border = True; r.use_crop_to_border = True; r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = box; fr = []
                for k in range(24): sc.cycles.seed = k; p = os.path.join(PR, f"flicker-{name}-{k:02d}.png"); shoot(sc, p); fr.append(kb.load(p)[..., :3] * 255); os.remove(p) if 0 < k < 23 else None
                d = [float(np.abs(fr[k + 1] - fr[k]).mean()) for k in range(23)]; log.append(f"FLICKER {name} (frame {f} held, a 480 x 270 region, 24 seeds): mean change {sum(d) / 23:.3f} of 255, largest {max(d):.3f}; threshold 0.8")
                r.use_border = False; r.use_crop_to_border = False
            print("\n".join(log)); open(os.path.join(PR, "numbers.txt"), "w").write("\n".join(log) + "\n")
        if WHAT == "final":   # final a b: frames a to b-1 at final settings; every frame's time is logged; after 24 frames, stops if the projection is over three hours
            OUT = os.path.join(kb.WORK, "final"); os.makedirs(OUT, exist_ok=True); a, b = int(ARGS[1]), int(ARGS[2]); sc, F = new_film(); final_settings(sc); done = []
            for f in range(a, b):
                if os.path.exists(os.path.join(OUT, f"{f:04d}.png")): continue   # resumable: frames already finished are kept
                frame_final(F, f); dt = shoot(sc, os.path.join(OUT, f"{f:04d}.png")); done.append(dt); open(os.path.join(OUT, "times.csv"), "a").write(f"{f},{dt:.2f}\n"); print(f"FINAL frame {f}: {dt:.1f}s")
                if len(done) == 24 and sum(done) / 24 * N / 60 > 180: print(f"FINAL STOPPED: {sum(done) / 24:.1f}s a frame projects {sum(done) / 24 * N / 60:.0f} minutes, over three hours"); break
    finally: kb.give_turn()
