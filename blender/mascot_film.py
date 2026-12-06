# Three ideas for Kia-bot's hidden 20-second film, each as three rough key frames (tense, the turn, warm) on one sheet.
# Everything is built here from nothing (the robot by mascot_kiabot.py, the sets below); no file is read.
#
#   /Applications/Blender.app/Contents/MacOS/Blender -b --python blender/mascot_film.py -- <what> [samples]
#   what: a | b | c    one idea's sheet: mascot/concept/film-idea-<a|b|c>.png (three frames of 960 x 540, stacked)
#         all          the three sheets
#         time [n]     one frame of each idea at 1920 x 1080 and n samples (160 if not given), timed, to estimate a 480-frame render (pictures in film/src/mascot/)
#   a  "Dawn patrol"        on the dashboard before dawn in fog; sunrise over the water
#   b  "The cheapest path"  lost in a dark graph; a real A* search lights the cheapest path home
#   c  "Bell curve"         inside the Galton board as steel balls rain; they settle into a real binomial pile
import bpy, sys, os, math, random, heapq, time
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mascot_kiabot as kb

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
WHAT = ARGS[0] if ARGS else "all"; SAMPLES = int(ARGS[1]) if len(ARGS) > 1 else 56

# ---------------- small helpers ----------------
def obj(sc, name, V, F, mat, loc=(0, 0, 0), smooth=True):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in V], [], F)
    if smooth: me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat); me.update(); o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); o.location = loc; return o
def copy(sc, o, loc, scale=1.0): c = bpy.data.objects.new(o.name, o.data); sc.collection.objects.link(c); c.location = loc; c.scale = (scale,) * 3; return c
def box(sc, name, lo, hi, mat):
    (x0, y0, z0), (x1, y1, z1) = lo, hi; V = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    return obj(sc, name, V, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat, smooth=False)
def mat(name, color, rough=0.5, metal=0.0, **kw): return kb.principled(name, **{"Base Color": (*color, 1), "Roughness": rough, "Metallic": metal, **kw})[0]
def emit(name, color, strength): return kb.principled(name, **{"Base Color": (0, 0, 0, 1), "Emission Color": (*color, 1), "Emission Strength": strength})[0]
def ball(r, seg=32): return kb.lathe(kb.capsule(0, r, n=10), seg)
def fog(sc, lo, hi, density, color, aniso=0.45):
    m = bpy.data.materials.new("fog"); m.use_nodes = True; nt = m.node_tree; out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    for n in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]: nt.nodes.remove(n)
    v = nt.nodes.new("ShaderNodeVolumeScatter"); v.inputs["Color"].default_value = (*color, 1); v.inputs["Density"].default_value = density; v.inputs["Anisotropy"].default_value = aniso
    nt.links.new(v.outputs[0], out.inputs["Volume"]); return box(sc, "fog", lo, hi, m)
def look(o, target): o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()
def lamp(sc, kind, loc, power, color, size=1.0, target=(0, 0, 0.8), spot=None):
    L = bpy.data.lights.new(kind.lower(), kind); L.energy = power; L.color = color
    if kind == "AREA": L.shape = "DISK"; L.size = size
    elif kind == "SUN": L.angle = size
    else: L.shadow_soft_size = size
    if spot: L.spot_size = math.radians(spot); L.spot_blend = 0.5
    o = bpy.data.objects.new(kind.lower(), L); sc.collection.objects.link(o); o.location = loc; look(o, target); return o
def camera(sc, loc, target, lens=40, fstop=None):
    c = bpy.data.cameras.new("cam"); o = bpy.data.objects.new("cam", c); sc.collection.objects.link(o); sc.camera = o; o.location = loc; look(o, target); c.lens = lens; c.sensor_width = 36; c.clip_end = 5000
    if fstop: c.dof.use_dof = True; c.dof.focus_distance = (Vector(target) - Vector(loc)).length; c.dof.aperture_fstop = fstop
def world(sc, zenith, horizon, strength=1.0, height=0.35):
    """a sky that goes from one colour at the horizon to another overhead"""
    w = bpy.data.worlds.new("sky"); w.use_nodes = True; nt = w.node_tree; bg = next(n for n in nt.nodes if n.type == "BACKGROUND"); sc.world = w; bg.inputs[1].default_value = strength
    tc = nt.nodes.new("ShaderNodeTexCoord"); sep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange"); mr.inputs[1].default_value = 0.0; mr.inputs[2].default_value = height; nt.links.new(sep.outputs[2], mr.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB"); e = ramp.color_ramp.elements; e[0].color = (*horizon, 1); e[1].color = (*zenith, 1); nt.links.new(mr.outputs[0], ramp.inputs[0]); nt.links.new(ramp.outputs[0], bg.inputs[0])
def robot(sc, base, **over):
    """Kia-bot in one of its poses, changed where the shot needs it; it stands at the origin"""
    kb.POSES["film"] = dict(kb.POSES[base], **over); P = kb.build(sc, "film", plinth=False); print("film pose", base, "parts cutting into each other:", kb.clip_check(P) or "none"); return P
def shoot(sc, path, samples, w=960, h=540):
    r = sc.render; r.engine = "CYCLES"; r.resolution_x = w; r.resolution_y = h; r.resolution_percentage = 100; r.film_transparent = False; r.filepath = path
    r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGB"; r.image_settings.color_depth = "8"; r.dither_intensity = 1.0
    cy = sc.cycles; cy.samples = samples; cy.use_adaptive_sampling = True; cy.adaptive_threshold = 0.02; cy.use_denoising = True
    cy.max_bounces = 6; cy.glossy_bounces = 4; cy.transmission_bounces = 6; cy.volume_bounces = 0; cy.caustics_reflective = False; cy.caustics_refractive = False; cy.sample_clamp_indirect = 5.0
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences; prefs.compute_device_type = "METAL"; prefs.get_devices()
        for d in prefs.devices: d.use = True
        cy.device = "GPU"
    except Exception as e: print("device:", e)
    try: sc.view_settings.view_transform = "AgX"; sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception as e: print("view:", e)
    t0 = time.time(); bpy.ops.render.render(write_still=True); dt = time.time() - t0; print(f"rendered {os.path.basename(path)} {w}x{h} {samples}spp in {dt:.1f}s"); return dt

# ---------------- a: Dawn patrol ----------------
# Kia-bot sits on the dashboard with its back to the windscreen, facing the driver. Fog, then the sun comes up over the water behind it.
def idea_a(sc, k):
    SUN = Vector((-0.242, 0.970, 0.0))   # where the sun comes up, seen from the car
    V, F = kb.superq(16, 5.2, 0.7, 5, 28); obj(sc, "dash", V, F, mat("dash", (0.012, 0.012, 0.014), 0.5), (2, 1.6, -0.7))
    for i in range(10): box(sc, "vent", (-7 + 1.7 * i, 5.0, -0.06), (-5.7 + 1.7 * i, 5.7, 0.012), mat("vent", (0.003, 0.003, 0.003), 0.35))
    box(sc, "bonnet", (-40, 7.2, -2.7), (50, 46, -2.5), mat("bonnet", (0.004, 0.005, 0.008), 1.0, **{"Specular IOR Level": 0.0}))   # matt: a glossy one mirrored the sun as a hard white bar
    m, nt, b = kb.principled("sea", **{"Base Color": (0.006, 0.02, 0.035, 1), "Roughness": 0.36});   # rough enough that the sun's path on the water is a soft column, not a hard white bar tc = kb.node(nt, "ShaderNodeTexCoord"); mp = kb.node(nt, "ShaderNodeMapping"); mp.inputs["Scale"].default_value = (0.012, 0.11, 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"]); nz = kb.node(nt, "ShaderNodeTexNoise", Scale=1.0, Detail=5.0); nt.links.new(mp.outputs[0], nz.inputs["Vector"])
    bp = kb.node(nt, "ShaderNodeBump", Strength=0.7, Distance=1.0); nt.links.new(nz.outputs[0], bp.inputs["Height"]); nt.links.new(bp.outputs[0], b.inputs["Normal"]); box(sc, "sea", (-3000, 46, -9), (3000, 6000, -8.8), m)
    camera(sc, (1.75, -3.7, 1.25), (0.5, 0.0, 0.8), 45, 4.0)
    if k == 0:   # tense: before dawn, fog, the car dark, its eyes the only warm thing
        world(sc, (0.02, 0.032, 0.06), (0.035, 0.05, 0.085), 1.0); fog(sc, (-60, -12, -10), (70, 400, 30), 0.05, (0.6, 0.72, 0.9))
        lamp(sc, "AREA", (-3, -2, 5), 420, (0.5, 0.66, 1.0), 4.0)
        robot(sc, "sleepy", yaw=24, head=(-6, -12, -9), lean=4, lift=0, neck=-0.008, ant=(0.07, 0.03), glow=0.8, bulb=0.5, route=["A1", "A2", "A3"],
              eyeL=dict(w=0.04, h=0.05), eyeR=dict(w=0.04, h=0.05))
    if k == 1:   # the turn: a first warm band on the horizon; it looks over its shoulder
        world(sc, (0.02, 0.035, 0.075), (0.22, 0.1, 0.06), 1.0, 0.12); fog(sc, (-60, -12, -10), (70, 400, 30), 0.03, (0.7, 0.74, 0.86))
        lamp(sc, "AREA", (-3, -2, 5), 380, (0.5, 0.66, 1.0), 4.0); lamp(sc, "AREA", tuple(SUN * 60 + Vector((0, 0, 1.0))), 5200, (1.0, 0.45, 0.16), 26.0)
        robot(sc, "curious", yaw=24, head=(7, -62, 3), lean=-2, neck=0.03, ant=(-0.04, 0.05), bulb=1.6, route=["A2", "B1", "B2", "A2"], eyeL=dict(w=0.046, h=0.06), eyeR=dict(w=0.046, h=0.06),
              armL=((0.3, 0, -1), (0.12, -0.35, -1)), armR=((-0.5, -0.4, -0.6), (-0.2, -0.6, 0.6)))
    if k == 2:   # warm: the sun is up over the water, light floods the dash; it turns back to the driver, delighted
        world(sc, (0.05, 0.11, 0.3), (0.8, 0.3, 0.07), 0.8, 0.3); fog(sc, (-60, -12, -10), (70, 400, 30), 0.0045, (1.0, 0.72, 0.42), 0.75)
        d = (SUN + Vector((0, 0, 0.06))).normalized(); lamp(sc, "SUN", tuple(d * 500), 4.5, (1.0, 0.45, 0.15), 0.03, (0, 0, 0.8)); obj(sc, "sun", *ball(8), emit("sun", (1.0, 0.4, 0.08), 14.0), tuple(d * 600))
        lamp(sc, "AREA", (3.5, -5, 0.6), 160, (1.0, 0.7, 0.45), 5.0)   # the lit cabin throwing warm light back
        robot(sc, "delighted", yaw=24, head=(9, 6, 5))

# ---------------- b: The cheapest path ----------------
# A dark plain of road nodes. A real A* search runs from where it stands to the far light; what it explores glows, and the cheapest path lights up.
def graph(seed=7, n=17, gap=2.3):
    rnd = random.Random(seed); pos = {(i, j): Vector(((i - 5) * gap + rnd.uniform(-0.6, 0.6), (j - 3) * gap + rnd.uniform(-0.6, 0.6), 0)) for i in range(n) for j in range(n)}; pos[(5, 3)] = Vector((0, 0, 0))
    edges = {}
    for (i, j) in pos:
        for (a, b) in ((i + 1, j), (i, j + 1), (i + 1, j + 1)):
            if (a, b) in pos and rnd.random() < 0.86: edges[((i, j), (a, b))] = (pos[(i, j)] - pos[(a, b)]).length * rnd.uniform(1.0, 2.6)   # the cost of a road: its length times how slow it is
    nb = {}
    for (u, v), c in edges.items(): nb.setdefault(u, []).append((v, c)); nb.setdefault(v, []).append((u, c))
    start, goal = (5, 3), (14, 13); h = lambda u: (pos[u] - pos[goal]).length; best = {start: 0.0}; came = {}; heap = [(h(start), start)]; order = []
    while heap:   # A*: always open the node whose cost so far plus straight-line distance to the goal is least
        f, u = heapq.heappop(heap)
        if u in order: continue
        order.append(u)
        if u == goal: break
        for v, c in nb.get(u, []):
            if best[u] + c < best.get(v, 1e9): best[v] = best[u] + c; came[v] = u; heapq.heappush(heap, (best[v] + h(v), v))
    path = [goal]
    while path[-1] != start: path.append(came[path[-1]])
    print(f"A*: {len(pos)} nodes, {len(edges)} roads, opened {len(order)} nodes, cheapest path has {len(path)} nodes and costs {best[goal]:.1f}"); return pos, edges, order, path[::-1]
def idea_b(sc, k):
    pos, edges, order, path = graph(); goal = pos[path[-1]]
    box(sc, "floor", (-80, -60, -0.3), (120, 140, 0.0), mat("floor", (0.004, 0.005, 0.007), 0.22, **{"Coat Weight": 1.0}))
    seen = set(order[:int(len(order) * (0.0, 0.38, 1.0)[k])]); lit = set(path) if k == 2 else set()
    stud = obj(sc, "node", *ball(0.13, 20), mat("node", (0.8, 0.51, 0.16), 0.3, 1.0), (0, 0, -100)); studs = {"dim": stud}
    studs["seen"] = obj(sc, "node seen", *ball(0.15, 20), emit("seen", (1.0, 0.45, 0.04), (0, 1.3, 0.5)[k]), (0, 0, -100)); studs["lit"] = obj(sc, "node lit", *ball(0.15, 20), emit("lit", (1.0, 0.6, 0.15), 6.0), (0, 0, -100))
    for u, p in pos.items(): copy(sc, studs["lit" if u in lit else "seen" if u in seen else "dim"], (p.x, p.y, 0.02))
    road = {"dim": emit("road", (0.25, 0.4, 0.7), 0.05), "seen": emit("road seen", (1.0, 0.45, 0.04), (0, 0.35, 0.12)[k]), "lit": emit("road lit", (1.0, 0.62, 0.18), 6.0)}; onpath = set(zip(path, path[1:])) | set(zip(path[1:], path))
    for (u, v) in edges:
        kind = "lit" if k == 2 and (u, v) in onpath else "seen" if (u in seen and v in seen) else "dim"; a, b = pos[u], pos[v]; d = (b - a).normalized(); n = Vector((-d.y, d.x, 0)) * (0.07 if kind == "lit" else 0.03)
        obj(sc, "road", [a - n + Vector((0, 0, 0.012)), b - n + Vector((0, 0, 0.012)), b + n + Vector((0, 0, 0.012)), a + n + Vector((0, 0, 0.012))], [(0, 1, 2, 3)], road[kind], smooth=False)
    to = (goal - Vector((0, 0, 0))).normalized(); yaw = math.degrees(math.atan2(to.x, -to.y))   # the way from the robot to the goal, as a turn of its body
    if k == 0:   # tense: one cold light, a plain of dead nodes going off into fog; it has no idea which way
        world(sc, (0.004, 0.006, 0.012), (0.01, 0.014, 0.024), 1.0); fog(sc, (-80, -60, 0), (120, 140, 30), 0.03, (0.55, 0.68, 0.95)); lamp(sc, "SPOT", (-1.5, -1, 11), 9000, (0.6, 0.75, 1.0), 0.4, (0, 0, 0), 38)
        camera(sc, (-3.6, -7.6, 4.2), (1.2, 1.2, 0.4), 30); robot(sc, "startled", yaw=-20, head=(12, -25, -6), lift=0, lean=-5, footL=(0, 0, 0, 12, 0))
    if k == 1:   # the turn: the search spreads out from its feet in amber; it has found the direction
        world(sc, (0.004, 0.006, 0.012), (0.012, 0.014, 0.02), 1.0); fog(sc, (-80, -60, 0), (120, 140, 30), 0.022, (0.7, 0.72, 0.85)); lamp(sc, "SPOT", (-1.5, -1, 11), 5000, (0.6, 0.75, 1.0), 0.4, (0, 0, 0), 38)
        lamp(sc, "AREA", tuple(goal + Vector((0, 0, 3))), 600, (1.0, 0.55, 0.22), 3.0, (0, 0, 0.6)); lamp(sc, "AREA", (-3, -5, 3), 110, (0.75, 0.82, 1.0), 3.0)
        camera(sc, (-3.6, -7.6, 4.2), (1.2, 1.2, 0.4), 30); robot(sc, "curious", yaw=100, head=(4, -40, 8), lean=6, ant=(0.0, -0.06), bulb=2.0, route=["A1", "B1", "B2", "A3"])
    if k == 2:   # warm: the cheapest path burns gold all the way to a warm light; it walks, looking back at us
        world(sc, (0.008, 0.009, 0.016), (0.1, 0.045, 0.02), 1.0, 0.2); fog(sc, (-80, -60, 0), (120, 140, 30), 0.011, (1.0, 0.85, 0.7), 0.6)
        lamp(sc, "AREA", tuple(goal + Vector((0, 0, 3.5))), 14000, (1.0, 0.6, 0.26), 4.0, (0, 0, 0.6)); obj(sc, "home", *ball(1.4), emit("home", (1.0, 0.55, 0.2), 7.0), tuple(goal + Vector((0, 0, 1.6))))
        lamp(sc, "AREA", (-4, -6, 3), 40, (1.0, 0.8, 0.6), 4.0)
        back = Vector((0, 0, 0)) - to * 6.5 + Vector((-to.y, to.x, 0)) * 3.2; camera(sc, (back.x, back.y, 1.5), tuple(to * 6 + Vector((0, 0, 0.9))), 32)
        robot(sc, "delighted", yaw=yaw, head=(6, -72, 8), lean=6, lift=0, armL=((0.3, -0.9, -0.3), (0.1, -0.8, 0.5)), armR=((-0.3, 0.8, -0.6), (-0.1, 0.3, -1)), footL=(0, 0, 0, 8, 0), footR=(0, 0, 0, -8, 0))

# ---------------- c: Bell curve ----------------
# Inside the Galton board. Each ball's eight left-or-right choices (one per row of pegs) are drawn fairly and its bin counted, so the pile is a real binomial one.
# In these stills the balls are only placed, in the air or in their bin; nothing bounces yet.
def idea_c(sc, k):
    rnd = random.Random(11); ROWS, GAP, N, YB, R = 8, 1.6, 120, 1.7, 0.25   # YB: how far behind the robot the board stands; R: a ball
    drops = [sum(rnd.random() < 0.5 for _ in range(ROWS)) for _ in range(N)]; landed = drops[:int(N * (0.07, 0.55, 1.0)[k])]
    counts = [landed.count(b) for b in range(ROWS + 1)]; print("Galton: landed", len(landed), "of", N, "counts per bin", counts)
    brass = mat("brass", (0.8, 0.51, 0.16), 0.28, 1.0); steel = mat("steel", (0.62, 0.65, 0.7), 0.18, 1.0); enamel = mat("wall", (0.004, 0.005, 0.007), 0.5)
    box(sc, "wall", (-40, YB + 1.25, -1), (40, YB + 1.6, 40), enamel); box(sc, "ledge", (-40, -30, -0.4), (40, YB + 1.6, 0.0), mat("ledge", (0.01, 0.01, 0.012), 0.35))
    peg = obj(sc, "peg", *kb.lathe(kb.capsule(1.0, 0.17, n=8), 20), brass, (0, 0, -100)); peg.rotation_euler = (math.pi / 2, 0, 0)
    for r in range(ROWS):
        for i in range(r + 1): c = copy(sc, peg, ((i - r / 2) * GAP, YB + 0.2, 7.2 + (ROWS - 1 - r) * 1.3)); c.rotation_euler = (math.pi / 2, 0, 0)
    for j in range(ROWS + 2): box(sc, "divider", ((j - 4.5) * GAP - 0.05, YB + 0.25, 0.0), ((j - 4.5) * GAP + 0.05, YB + 1.25, 6.4), brass)
    b0 = obj(sc, "ball", *ball(R), steel, (0, 0, -100))
    for b, c in enumerate(counts):
        for q in range(c): copy(sc, b0, ((b - 4) * GAP + (-0.5, 0.0, 0.5)[q % 3] + rnd.uniform(-0.02, 0.02), YB + 0.74 + rnd.uniform(-0.2, 0.2), R + 0.45 * (q // 3) + (0.0, 0.22, 0.0)[q % 3]))
    for q in range((16, 9, 1)[k]):   # balls still in the air
        z = rnd.uniform(2.5, 15); copy(sc, b0, (rnd.uniform(-4.5, 4.5) * (1 if z < 7 else (16 - z) / 9), YB + rnd.uniform(0.35, 0.95) if q % 3 else rnd.uniform(-2.5, -0.9), z))
    camera(sc, (2.3, -5.6, 0.95), (0.2, 1.0, 2.5), 24, 5.6)
    if k == 0:   # tense: dark, a hard cold light from far above through the pegs, steel coming down all round it
        world(sc, (0.003, 0.004, 0.008), (0.006, 0.008, 0.014), 1.0); fog(sc, (-40, -30, 0), (40, YB + 1.25, 40), 0.012, (0.6, 0.72, 1.0)); lamp(sc, "SPOT", (1.5, -2.5, 30), 170000, (0.6, 0.76, 1.0), 0.6, (0, 0.3, 0), 40)
        copy(sc, b0, (0.75, -0.5, 2.3)); robot(sc, "startled", yaw=10, head=(24, 8, -6), neck=0.06)
    if k == 1:   # the turn: it has stopped ducking and is watching where they land; the first warm light comes off the pile
        world(sc, (0.003, 0.004, 0.008), (0.008, 0.009, 0.014), 1.0); fog(sc, (-40, -30, 0), (40, YB + 1.25, 40), 0.011, (0.75, 0.76, 0.9)); lamp(sc, "SPOT", (1.5, -2.5, 30), 120000, (0.65, 0.78, 1.0), 0.6, (0, 0.3, 0), 40)
        lamp(sc, "AREA", (0, 0.2, 0.5), 260, (1.0, 0.62, 0.3), 4.0, (0, YB + 1.2, 2.5))
        robot(sc, "curious", yaw=150, head=(10, 55, -12), lean=-4, neck=0.03, armL=((0.3, 0, -1), (0.12, -0.35, -1)), armR=((-0.3, 0, -1), (-0.12, -0.35, -1)), eyeL=dict(w=0.05, h=0.068), eyeR=dict(w=0.05, h=0.068))
    if k == 2:   # warm: the last ball is down; the pile is the bell curve, and the curve itself lights up cream along the wall
        world(sc, (0.006, 0.006, 0.01), (0.02, 0.014, 0.01), 1.0); fog(sc, (-40, -30, 0), (40, YB + 1.25, 40), 0.008, (1.0, 0.88, 0.72), 0.5)
        sig = math.sqrt(ROWS) / 2 * GAP; peak = N * GAP / (sig * math.sqrt(math.tau))   # the normal curve the counts are expected to follow: balls in the middle bin
        pts = [Vector((x, YB + 1.18, R + 0.25 + 0.15 * peak * math.exp(-x * x / (2 * sig * sig)))) for x in [-8.4 + 0.2 * i for i in range(85)]]   # three balls to a layer, 0.45 a layer
        obj(sc, "curve", *kb.tube(pts, 0.05, 10), emit("curve", (1.0, 0.82, 0.55), 22.0))
        lamp(sc, "AREA", (0, 0.4, 9), 2600, (1.0, 0.76, 0.48), 9.0, (0, 0.2, 0)); lamp(sc, "AREA", (4, -6, 3), 260, (1.0, 0.7, 0.42), 5.0, (0, 0, 1)); lamp(sc, "SPOT", (1.5, -2.5, 30), 30000, (0.7, 0.8, 1.0), 0.6, (0, 0.3, 0), 40)
        robot(sc, "delighted", yaw=14, head=(11, 2, 5))

IDEAS = {"a": idea_a, "b": idea_b, "c": idea_c}
def frame(idea, k, samples, w=960, h=540):
    bpy.ops.wm.read_homefile(use_empty=True); sc = bpy.context.scene; IDEAS[idea](sc, k); path = os.path.join(kb.WORK, f"film_{idea}{k + 1}_{w}.png"); dt = shoot(sc, path, samples, w, h); return kb.load(path)[..., :3], dt

if __name__ == "__main__":
    os.makedirs(kb.OUT, exist_ok=True); os.makedirs(kb.WORK, exist_ok=True); kb.take_turn()
    try:
        for idea in ("abc" if WHAT in ("all", "time") else WHAT):
            if WHAT == "time":
                n = int(ARGS[1]) if len(ARGS) > 1 else 160; img, dt = frame(idea, 2, n, 1920, 1080)
                print(f"TIME idea {idea}: one 1920x1080 frame at {n} samples took {dt:.1f}s, so 480 frames would take {dt * 480 / 60:.0f} minutes (the limit is 180, which is 22.5s a frame)"); continue
            f = [frame(idea, k, SAMPLES)[0] for k in range(3)]; gap = np.ones((8, 960, 3), np.float32) * kb.INK
            kb.save(os.path.join(kb.OUT, f"film-idea-{idea}.png"), np.concatenate([f[2], gap, f[1], gap, f[0]], 0))   # pictures are held bottom row first, so the first frame goes last
    finally: kb.give_turn()
