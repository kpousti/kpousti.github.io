# The pictures the page needs for Kia-bot. One command rebuilds the whole kiabot/ folder:
#   /Applications/Blender.app/Contents/MacOS/Blender -b --python blender/mascot_page.py            (renders, about 5 minutes on the GPU, then builds)
#   /Applications/Blender.app/Contents/MacOS/Blender -b --python blender/mascot_page.py -- build   (no render: builds from the renders already in film/src/mascot/page/raw/)
# Makes, all cut to ONE shared box at ONE scale (the feet's lowest row on the bottom edge, the body's centre line at the same x in every picture):
#   kiabot/hero.webp, delighted.webp, curious.webp, lost.webp   the figure alone on a see-through background
#   kiabot/walk.webp                                            the walk cycle as one sprite sheet: the frames left to right, each one box wide
# (The film is not on the page since 2026-12-06: Kia chose the walk instead. Its file stays in film/src/mascot/final/.)
# and proof pictures in film/src/mascot/page/. Every pose is rendered here with the stills' own studio (kb.stage: same camera, lights, materials),
# no plinth, no ground, no depth of field. The walk is on the spot (a treadmill): the page moves the picture by TRAVEL per cycle so the planted foot stays put.
import bpy, os, sys, math, shutil, time
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
sys.argv = sys.argv[:1]   # mascot_kiabot reads its own arguments from the command line; it gets none here
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mascot_kiabot as kb

DRAFT = "draft" in ARGS   # -- draft: small and noisy, everything into film/src/mascot/page/draft/, nothing into kiabot/ (for looking at the motion)
OUT = os.path.join(kb.ROOT, "kiabot"); PAGE = os.path.join(kb.WORK, "page"); RAW = os.path.join(PAGE, "raw")
if DRAFT: OUT = PAGE = RAW = os.path.join(kb.WORK, "page", "draft")
for d in (OUT, PAGE, RAW): os.makedirs(d, exist_ok=True)
PX, SPP, SPP_WALK, TALL = (400, 16, 16, 200) if DRAFT else (1040, 192, 128, 360)   # render size and samples (the stills' own), the box's height in the page's pictures
BG = np.array([0x0b, 0x0c, 0x0e], np.float32) / 255   # the page's colour, for the proof pictures

# ---------------- the poses ----------------
SAD = dict(L=kb.eye(w=0.044, h=0.056, lid=0.012, slope=-0.42), R=kb.eye(w=0.044, h=0.056, lid=0.012, slope=0.42))   # the film's worried eyes
STILLS = {n: n for n in ("hero", "delighted", "curious")}
STILLS["lost"] = dict(head=(-17, 10, 7), lean=6, lift=-0.006, neck=-0.014, ant=(0.06, 0.03), glow=0.8, bulb=0.4, sq_body=0.985,   # the film's first shots: head and shoulders down
                      armL=((0.25, 0.05, -1), (0.05, -0.15, -1)), armR=((-0.25, 0.05, -1), (-0.05, -0.15, -1)), eyeL=SAD["L"], eyeR=SAD["R"], route=["B1", "A1", "A2", "B3"])

N = 12                    # frames in one walk cycle
YAW, HEAD_TURN = 64, -24  # the body faces between the camera and screen right; the head turns back toward the camera so the face reads (about 12 degrees off the camera)
STRIDE, C = 0.13, 0.035   # how far a planted foot travels back in one step (body units; the robot is 1.49 tall), and the middle of its travel (under the hip)
LIFT_FOOT = 0.05         # how high a foot is lifted at mid-swing
def ease(s): return s * s * (3 - 2 * s)
# The walk is toward screen right but in a three-quarter view, so a planted foot sliding back on a level floor would also drift up the screen (it goes away from
# the camera). The page moves the picture only sideways, so the planted foot is slid back along a floor tipped just enough that it keeps one screen height:
# there is no floor in the picture, so nobody sees the tip, and on the page the foot stands still. TIP is that slope (height per unit of travel), worked out from the stills' camera.
def screen_y(p):
    a, e, d = math.radians(28), math.radians(10), 4.35; t = Vector((0, 0, 0.74)); cam = t + d * Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    f = (t - cam).normalized(); r = f.cross(Vector((0, 0, 1))).normalized(); u = r.cross(f); q = Vector(p) - cam; return q.dot(u) / q.dot(f)
FWD = Vector((math.sin(math.radians(YAW)), -math.cos(math.radians(YAW)), 0)); SIDE = Vector((math.cos(math.radians(YAW)), math.sin(math.radians(YAW)), 0))   # world: where it walks to, and its left
def planted(side, fy, z): return SIDE * (side * 0.1) - FWD * (fy - 0.07) + Vector((0, 0, z))   # body space (x, -0.07 + fy, z) turned to the walk's heading
TIP = -(screen_y(planted(1, C + 1e-3, 0)) - screen_y(planted(1, C - 1e-3, 0))) / 2e-3 / ((screen_y(planted(1, C, 1e-3)) - screen_y(planted(1, C, -1e-3))) / 2e-3)
def foot(p, side):
    """one foot at phase p (0 to 1), in the world: planted and carried back under the body for the first half, then lifted and swung forward. (x, y, z, yaw, pitch)"""
    p %= 1.0
    if p < 0.5: fy = C - STRIDE / 2 + STRIDE * p / 0.5; lift = 0.0; pitch = 0.0   # straight and even: the page moves the picture at the same even speed, so this foot stands still on the page
    else: s = (p - 0.5) / 0.5; fy = C + STRIDE / 2 - STRIDE * ease(s); lift = LIFT_FOOT * math.sin(math.pi * s) ** 1.3; pitch = -14 * math.sin(2 * math.pi * s)   # toe down as it leaves, heel down as it lands
    w = planted(side, fy, TIP * (fy - (C + STRIDE / 2)) + lift); return (w.x, w.y, w.z, YAW + side * 10, pitch)
def walk(k):
    t = k / N; w = 2 * math.pi * t; bob = -math.cos(2 * w)   # bob: -1 at each foot's landing (t = 0, 0.5), +1 in mid-stride
    s = -math.cos(w)                                          # left arm: back when the left foot lands, forward half a cycle later (opposite to its leg)
    lag = math.radians(80)                                    # the antenna answers the body's sway and bob a quarter-cycle late, so it trails
    return dict(yaw=YAW + 3 * math.sin(w), lean=5, roll=2.2 * math.sin(w), lift=-0.016 + 0.006 * bob, neck=0.004 * bob, sq_body=1.0 + 0.012 * bob, head=(1 - 2 * bob, HEAD_TURN - 3 * math.sin(w), -2 * math.sin(w)),
                ant=(0.03 * math.sin(w - lag), 0.012 - 0.018 * math.cos(2 * w - lag)), route=kb.SMILE, eyeL=kb.eye(dz=0.004), eyeR=kb.eye(dz=0.004),
                armL=((0.36, -0.8 * s, -1), (0.1, -0.4 - 0.8 * s, -1)), armR=((-0.36, 0.8 * s, -1), (-0.1, -0.4 + 0.8 * s, -1)),
                footL=foot(t, 1), footR=foot(t + 0.5, -1), feet_world=True)
ALL = list(STILLS.items()) + [(f"walk{k:02d}", walk(k)) for k in range(N)]

# ---------------- render ----------------
def render_all():
    kb.take_turn(); t0 = time.time()
    try:
        bpy.ops.wm.read_homefile(use_empty=True); sc = bpy.context.scene; rig = kb.Rig(sc, plinth=False); rig.pose("hero"); kb.stage(sc, rig.P, None, 28); bpy.context.view_layer.update(); bad = []
        for name, pose in ALL:
            rig.pose(pose); bpy.context.view_layer.update(); clips = kb.clip_check(rig.P)
            if clips or rig.stretched > 1e-4: bad.append((name, clips, rig.stretched))
            print(f"POSE {name}: parts cutting into each other: {clips or 'none'}; leg stretched past its length by {max(0.0, rig.stretched):.4f}", flush=True)
            kb.render(sc, os.path.join(RAW, name + ".png"), PX, SPP_WALK if name.startswith("walk") else SPP)
        print(f"RENDER {len(ALL)} pictures in {time.time() - t0:.0f}s; poses with a problem: {bad or 'none'}")
        cam = sc.camera; pt = lambda p: world_to_camera_view(sc, cam, Vector(p)); trail = []
        for k in range(N // 2 + 1):   # the left foot's sole through its whole stance (frames 0 to N/2), as the camera sees it
            rig.pose(walk(k)); bpy.context.view_layer.update(); q = pt(rig.P["soleL"].matrix_world.translation); trail.append((q.x, q.y))
        mid = pt((0, 0, kb.HIP)); np.save(os.path.join(RAW, "geometry.npy"), np.array([c for xy in trail for c in xy] + [mid.x, mid.y], np.float64))   # render's 0-1 frame, y up
    finally: kb.give_turn()

# ---------------- build ----------------
def webp(path, img, quality):
    h, w, c = img.shape; im = bpy.data.images.new("kb page", w, h, alpha=(c == 4)); a = np.ones((h, w, 4), np.float32); a[..., :c] = np.clip(img, 0, 1)
    im.pixels.foreach_set(a.ravel()); im.filepath_raw = path; im.file_format = "WEBP"; im.save(quality=quality); bpy.data.images.remove(im); print("wrote", path, f"{w}x{h}", os.path.getsize(path), "bytes"); return os.path.getsize(path)
def on_bg(fig, py, px):
    """premultiplied figure laid on the page colour, with a margin of the same colour"""
    c = np.ones((fig.shape[0] + 2 * py, fig.shape[1] + 2 * px, 3), np.float32) * BG; c[py:py + fig.shape[0], px:px + fig.shape[1]] = fig[..., :3] + BG * (1 - fig[..., 3:4]); return c
def build():
    pics = {n: kb.load(os.path.join(RAW, n + ".png")) for n, _ in ALL}
    seen = np.max([p[..., 3] for p in pics.values()], 0) > 0.02; rows = np.where(seen.max(1))[0]; cols = np.where(seen.max(0))[0]   # ONE box that holds every pose and every walk frame
    r0, r1, c0, c1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1; k = TALL / (r1 - r0); wide = round((c1 - c0) * k)   # rows are counted from the bottom (Blender's order), so r0 is the feet's lowest row
    small = {}
    for n, p in pics.items():
        p = p[r0:r1, c0:c1].copy(); p[..., :3] *= p[..., 3:4]; small[n] = kb.shrink(p, TALL, wide)   # shrink with colour already multiplied by coverage, so edges do not pick up a fringe
    def straight(s): s = s.copy(); s[..., :3] = np.where(s[..., 3:4] > 1e-4, s[..., :3] / np.maximum(s[..., 3:4], 1e-4), 0); return s
    sizes = {n: webp(os.path.join(OUT, n + ".webp"), straight(small[n]), 90) for n in STILLS}
    sheet = np.concatenate([small[f"walk{k_:02d}"] for k_ in range(N)], 1); sizes["walk"] = webp(os.path.join(OUT, "walk.webp"), straight(sheet), 72)
    g = np.load(os.path.join(RAW, "geometry.npy")); to_box = lambda u, v: ((u * PX - c0) * k, (v * PX - r0) * k)   # 0-1 render frame -> box pixels (x from the left, y from the bottom)
    tr = [to_box(g[2 * i], g[2 * i + 1]) for i in range(N // 2 + 1)]; Mc = to_box(g[-2], g[-1])
    A = tr[0]; B = (tr[0][0] + 2 * (tr[-1][0] - tr[0][0]), tr[0][1] + 2 * (tr[-1][1] - tr[0][1]))   # a stance is half a cycle
    steps = [tr[i + 1][0] - tr[i][0] for i in range(len(tr) - 1)]; print(f"STANCE the planted foot, frame by frame across the box: {[round(x, 2) for x in steps]} px; up and down: {[round(y - tr[0][1], 2) for x, y in tr]} px")
    print(f"BOX {wide}x{TALL} (from {c1 - c0}x{r1 - r0} render pixels at {PX}); the feet's lowest row is the bottom edge")
    print(f"CYCLE {N} frames; in one cycle a planted foot moves {B[0] - A[0]:.2f} px across the box = {(B[0] - A[0]) / TALL:.4f} of the box height to the right (and {B[1] - A[1]:+.2f} px = {(B[1] - A[1]) / TALL:+.4f} of the box height up)")
    print(f"CENTRE the body's centre line is at x = {Mc[0]:.1f} px = {Mc[0] / wide:.4f} of the box width")
    print("SIZES " + ", ".join(f"{n} {s / 1024:.1f} KB" for n, s in sizes.items()))
    # proof: the cycle in a row at 100 and 200 px tall, the lost pose beside the hero, on the page's colour
    for h in (100, 200):
        w = round(wide * h / TALL); fr = [kb.shrink(small[f"walk{k_:02d}"], h, w) for k_ in range(N)]
        kb.save(os.path.join(PAGE, f"walk-{h}.png"), np.concatenate([on_bg(f, 10, 6) for f in fr], 1))
        kb.save(os.path.join(PAGE, f"lost-hero-{h}.png"), np.concatenate([on_bg(kb.shrink(small[n], h, w), 10, 10) for n in ("hero", "lost")], 1))

if __name__ == "__main__":
    if "build" not in ARGS: render_all()
    build()
    if DRAFT: sys.exit()
