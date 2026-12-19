"""Draws every picture of Gus: the sprite sheets, the frame maps, the icon and the README GIFs.

    python source/art/draw_gus.py            everything
    python source/art/draw_gus.py walk nap   only those moves

It needs Python 3 and Pillow. Building the program does not.

Gus is a puppet: one set of parts, and a move only says where each part goes. His body is a real box seen from
one fixed angle, so the screen, the vents, the disk slot and the shoes all share the same perspective. His face is
drawn in the plane of the screen: it goes wherever the screen goes and can never end up anywhere else.

Units are final pixels. (0, 0) is the floor between the feet and up is negative. Everything is drawn facing
right; the left-facing sheets are mirror images.
"""
import math
import os
import sys
from multiprocessing import Pool
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
MOVES = os.path.join(HERE, "..", "moves")
GIFS = os.path.join(HERE, "..", "..", "animated")

INK, FRONT, TOPSIDE, SIDE, SIDE_DARK, TRIM = "#3a2f2a", "#efe3c8", "#fbf4e2", "#cdb98f", "#b7a177", "#a08b62"
FRONT_SHADE, GROOVE, WHITE = "#d9c9a4", "#cbb88f", "#ffffff"
LIMB, LIMB_FAR, RIM = "#dcc9a0", "#c4ae80", "#8d7a5b"
GLASS, GLARE, GLASS_OFF, GLARE_OFF = "#e2f4ea", "#f3fcf6", "#a9c2ba", "#b9cec7"
MOUTH, TONGUE, BLUE, DUST = "#7a2f3a", "#f08a8a", "#4f8fe0", "#e6ddcf"
LIGHTS = dict(on="#57c46a", sleep="#f0b13c", error="#e8503f", off="#5a4a40")
LINE = 2.3                                  # outline thickness
STEP = 3.2                                  # floor covered per walking picture: must match Step in Gus.cs
SIZE = 1.07                                 # makes him 125 pixels tall
MS = 40
LEFT, TOP, RIGHT, BOTTOM = -112, -225, 112, 44   # the paper each picture is drawn on
TAU = 2 * math.pi


# ------------------------------------------------------------------ small maths

def lerp(a, b, t): return a + (b - a) * t
def clamp(t): return max(0.0, min(1.0, t))
def ease(t): t = clamp(t); return t * t * (3 - 2 * t)
def bump(t, a, b): return math.sin(math.pi * clamp((t - a) / (b - a)))      # rises from 0 to 1 and falls back, between a and b
def mix(a, b, t): return tuple(lerp(p, q, t) for p, q in zip(a, b))


def keys(t, *pairs):
    """Smoothly follow (time, value) pairs."""
    if t <= pairs[0][0]: return pairs[0][1]
    for (t0, v0), (t1, v1) in zip(pairs, pairs[1:]):
        if t <= t1:
            k = ease((t - t0) / (t1 - t0)); return mix(v0, v1, k) if isinstance(v0, tuple) else lerp(v0, v1, k)
    return pairs[-1][1]


def bezier(*p, n=16):
    out = []
    for i in range(n + 1):
        q = list(p)
        while len(q) > 1: q = [mix(a, b, i / n) for a, b in zip(q, q[1:])]
        out.append(q[0])
    return out


def oval(cx, cy, rx, ry, a0=0, a1=360, n=40):
    return [(cx + rx * math.cos(math.radians(lerp(a0, a1, i / n))), cy + ry * math.sin(math.radians(lerp(a0, a1, i / n)))) for i in range(n + 1)]


def rounded(x0, y0, x1, y1, r):
    return oval(x1 - r, y0 + r, r, r, -90, 0, 7) + oval(x1 - r, y1 - r, r, r, 0, 90, 7) + oval(x0 + r, y1 - r, r, r, 90, 180, 7) + oval(x0 + r, y0 + r, r, r, 180, 270, 7)


def hull(points):
    """The outline of a rubber band around the points."""
    out = []; p = sorted(set(points))
    for q in (p, p[::-1]):
        h = []
        for c in q:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (c[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (c[0] - h[-2][0]) <= 0: h.pop()
            h.append(c)
        out += h[:-1]
    return out


class Place:
    """Where a part sits: move, turn, stretch. `a @ b` puts b inside a."""
    def __init__(self, a=1, b=0, c=0, d=1, e=0, f=0): self.m = (a, b, c, d, e, f)
    def __call__(self, p): a, b, c, d, e, f = self.m; return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)
    def __matmul__(self, o):
        a, b, c, d, e, f = self.m; A, B, C, D, E, F = o.m
        return Place(a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)
    @staticmethod
    def at(x, y, turn=0, sx=1, sy=1):
        r = math.radians(turn); return Place(math.cos(r) * sx, math.sin(r) * sx, -math.sin(r) * sy, math.cos(r) * sy, x, y)


class Paper:
    """Draws big, then shrinks, which is what makes the edges smooth."""
    def __init__(self, scale=1.0, rough=6):
        self.k = scale * rough; self.out = (round((RIGHT - LEFT) * scale), round((BOTTOM - TOP) * scale))
        self.im = Image.new("RGBA", (self.out[0] * rough, self.out[1] * rough), (0, 0, 0, 0)); self.d = ImageDraw.Draw(self.im)

    def px(self, pts, where): return [((x - LEFT) * self.k, (y - TOP) * self.k) for x, y in map(where, pts)]

    def line(self, pts, w, colour, where=Place()):
        q = self.px(pts, where); r = w * self.k / 2
        if len(q) > 1: self.d.line(q, fill=colour, width=max(1, round(2 * r)))
        for x, y in q: self.d.ellipse((x - r, y - r, x + r, y + r), fill=colour)

    def shape(self, pts, colour, where=Place(), edge=LINE, inside=None):
        """A filled shape with an outline. `inside()` paints details that cannot spill over the edge."""
        q = self.px(pts, where); self.d.polygon(q, fill=colour)
        if inside:
            mask = Image.new("L", self.im.size, 0); ImageDraw.Draw(mask).polygon(q, fill=255)
            keep = self.im; self.im = keep.copy(); self.d = ImageDraw.Draw(self.im); inside()
            keep.paste(self.im, (0, 0), mask); self.im = keep; self.d = ImageDraw.Draw(keep)
        if edge: self.line(pts + pts[:1], edge, INK, where)

    def tube(self, pts, w, colour, where=Place()): self.line(pts, w + 2 * LINE * .85, INK, where); self.line(pts, w, colour, where)
    def done(self): return self.im.resize(self.out, Image.LANCZOS)


# ------------------------------------------------------------------ the box, and the angle it is seen from

WIDE, HIGH, DEEP = 70, 84, 52
REST, STRIDE = 27, 46                       # degrees he is turned away from you: standing, and walking
CP, SP = math.cos(math.radians(11)), math.sin(math.radians(11))      # you look down on him a little


def aim(yaw):
    """Turn him. Every plane of the box, and everything drawn in it, follows."""
    global CT, ST, SIDE_PLANE, TOP_PLANE
    CT, ST = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    SIDE_PLANE = Place(ST, CT * SP, 0, CP, -WIDE / 2 * CT, WIDE / 2 * ST * SP); TOP_PLANE = Place(CT, -ST * SP, ST, CT * SP, 0, -HIGH * CP)


def see(x, y, z): return (x * CT + z * ST, y * CP + (-x * ST + z * CT) * SP)        # where a 3D point shows on paper
def front_plane(z=DEEP / 2): return Place(CT, -ST * SP, 0, CP, z * ST, z * CT * SP)
aim(REST)

# Where every part is when Gus just stands there. A move changes some of these and leaves the rest alone.
STAND = dict(
    yaw=REST, x=0, y=0, turn=0, sx=1, sy=1, pivot=(0, 0),                   # all of him; pivot is what he turns and stretches around
    lift=19.5, lean=0, shift=0, bx=1, by=1,                       # the box on its legs, and its own stretch
    near=(0, 0, 0), far=(0, 0, 0), apart=16, sit=0, perch=0,   # shoes: how far ahead, how high, tipped up; sit 1 = out in front, perch 1 = hanging over an edge
    hand=(-48, -14), bend=5, handF=(50, -15), bendF=-5,           # hands, from the middle of the bottom of the box; bend is how far the elbow sticks out
    face=(0, 0), blink=0, asleep=False, mouth="smile", talk=1,    # the eyes never change shape: they only blink or sleep
    light="on", disk=None,                                        # disk None = in the slot, else x, y, turn, flatness, width
    zs=(), dust=(), stars=(), notes=(), streaks=(),
)


def draw(p, scale=1.0, rough=6, flip=False):
    """flip: this picture will be mirrored, so write letters and notes backwards now."""
    g = Paper(scale, rough); s = dict(STAND); s.update(p); px, py = s["pivot"]; aim(s["yaw"])
    whole = Place.at(s["x"] + px, s["y"] + py, s["turn"], s["sx"], s["sy"]) @ Place.at(-px, -py) @ Place.at(0, 0, 0, SIZE, SIZE)
    floor = whole @ Place.at(0, -5.5); body = floor @ Place.at(s["shift"], -s["lift"], s["lean"], s["bx"], s["by"])
    for x, y, n in s["streaks"]: g.tube([(x, y), (x, y - n)], 1.6, WHITE)
    for x, y, r in s["dust"]: puff(g, x, y, r)

    arm(g, body, see(WIDE / 2 - 2, -35, 0), s["handF"], s["bendF"], -1, LIMB_FAR)       # the far arm comes from behind the box
    if max(s["sit"], s["perch"]) < .4: shoes(g, s, floor, body)
    box(g, s, body)
    if max(s["sit"], s["perch"]) >= .4: shoes(g, s, floor, body)
    if s["disk"]: disk(g, body, *s["disk"])
    arm(g, body, SIDE_PLANE((1, -35)), s["hand"], s["bend"], 1, LIMB)                   # the near arm grows straight out of the side panel

    for x, y, r, t in s["stars"]:
        if r > .8: g.shape([(x + (r if i % 2 == 0 else r * .45) * math.sin(math.radians(t + i * 36)), y - (r if i % 2 == 0 else r * .45) * math.cos(math.radians(t + i * 36))) for i in range(10)], "#ffd84a", edge=1.7)
    m = -1 if flip else 1
    for x, y, r in s["notes"]:
        if r > .25: n = Place.at(x, y, -8 * m, r * m, r); stem = [(3, 0), (3, -13), (8, -10)]; g.line(stem, 4.6 * r, INK, n); g.shape(oval(0, 0, 4, 3.2), BLUE, n, 2 * r); g.line(stem, 1.8 * r, BLUE, n)
    for x, y, r in s["zs"]:
        if r > .25: n = Place.at(x, y, -8 * m, r * m, r); z = [(-4, -5), (4, -5), (-4, 5), (4, 5)]; g.line(z, 2.6 * r + 3, INK, n); g.line(z, 2.6 * r, WHITE, n)
    return g.done()


def box(g, s, body):
    f, side, top = body @ front_plane(), body @ SIDE_PLANE, body @ TOP_PLANE; outline = rounded(-WIDE / 2, -HIGH, WIDE / 2, 0, 6); h = HIGH
    def shell():
        g.shape([(-WIDE, -DEEP), (WIDE, -DEEP), (WIDE, DEEP), (-WIDE / 2, DEEP), (-WIDE / 2, -DEEP)], TOPSIDE, top, 0)
        g.shape([(-DEEP / 2 - 9, -h - 2), (-DEEP / 2 + 10, -h - 2), (-DEEP / 2 + 10, 4), (-DEEP / 2 - 9, 4)], SIDE_DARK, side, 0)
        for i in range(5): g.line([(-14 + i * 5.5, -h + 9), (-14 + i * 5.5, -h + 21)], 1.9, INK, side)      # cooling slots
        g.line([(-DEEP / 2, -9), (DEEP / 2, -9)], 1.5, TRIM, side); g.shape(rounded(-17, -13, 15, 1, 4), FRONT_SHADE, top, 1.7)    # the carrying handle
    g.shape(hull([front_plane()(p) for p in outline] + [front_plane(-DEEP / 2)(p) for p in outline]), SIDE, body, inside=shell)
    def panel():
        g.shape([(a * .975 - .8, b * .975 - 1.6) for a, b in outline], FRONT, f, 0); g.line([(-31, -70), (-31, -77), (-27, -80.3)], 2.2, WHITE, f)
        g.line([(-WIDE / 2, -9), (WIDE / 2, -9)], 1.5, GROOVE, f); g.line([(4, -18), (26, -18)], 3.6, INK, f)
        if not s["disk"]: g.line([(6.5, -18), (23.5, -18)], 1.5, BLUE, f)                                  # the disk, seen edge-on in its slot
        g.shape(oval(-25, -18, 2.2, 2.2), LIGHTS[s["light"]], f, 1.5)
    g.shape(outline, FRONT_SHADE, f, inside=panel)
    g.shape(rounded(-28, -78, 28, -27, 7), RIM, f, inside=lambda: face(g, s, body @ front_plane(DEEP / 2 - 4)))     # the glass is set 4 deep into the front


def face(g, s, glass):
    off = s["asleep"]; g.shape(rounded(-27.5, -77, 27.5, -28, 7), GLASS_OFF if off else GLASS, glass, 1.6); g.shape([(-26, -58), (-26, -75), (-6, -75)], GLARE_OFF if off else GLARE, glass, 0)
    f = glass @ Place.at(s["face"][0], -54 + s["face"][1]); b = s["blink"]
    for x in (-13, 13):
        if off or b > .8: g.line(bezier((x - 4.5, -1.5), (x - 2, 1.6), (x + 2, 1.6), (x + 4.5, -1.5)), 2.3, INK, f)
        else: g.shape(oval(x, -1 + 1.2 * b, 2.9, 4.4 * (1 - .8 * b)), INK, f, 0)
    m, t = s["mouth"], s["talk"]
    if m == "smile": g.line(bezier((-7, 8), (-4, 13.5), (4, 13.5), (7, 8)), 2.3, INK, f)
    elif m == "small": g.line(bezier((-4.5, 10), (-2, 12.4), (2, 12.4), (4.5, 10)), 2.3, INK, f)
    elif m == "frown": g.line(bezier((-6, 13.5), (-3, 8.6), (3, 8.6), (6, 13.5)), 2.3, INK, f)
    elif m == "wobble": g.line([(-7 + i, 10.5 + 1.8 * math.sin(i * 1.35)) for i in range(15)], 2.2, INK, f)
    elif m == "laugh": g.shape(bezier((-7.5, 7.5), (-3, 8.5), (3, 8.5), (7.5, 7.5)) + bezier((7.5, 7.5), (6, 8 + 11 * t), (-6, 8 + 11 * t), (-7.5, 7.5))[1:], MOUTH, f, 1.9, lambda: g.shape(oval(0, 7 + 10.5 * t, 4.6, 3.2), TONGUE, f, 0))
    elif m == "o": g.shape(oval(0, 12.5, 4.5, 5.6 * t), MOUTH, f, 1.9, lambda: g.shape(oval(0, 12.5 + 5 * t, 4.4, 2.8), TONGUE, f, 0))


def arm(g, body, shoulder, hand, bend, thumb, colour):
    """One smooth limb with a mitten on the end: no ball joints, no sockets."""
    (ax, ay), (bx, by) = shoulder, hand; n = math.hypot(bx - ax, by - ay) or 1; mid = ((ax + bx) / 2 - (by - ay) / n * bend, (ay + by) / 2 + (bx - ax) / n * bend)
    curve = bezier(shoulder, mid, hand, n=18); m = body @ Place.at(bx, by, math.degrees(math.atan2(by - mid[1], bx - mid[0])))
    if thumb > 0: thumb = max(-1, min(1, 3 * (.35 - math.sin(math.atan2(by - mid[1], bx - mid[0])))))      # near hand: the thumb is always on the side he faces
    th = bezier((-1, thumb * 2), (2, thumb * 7), (5, thumb * 7.6), n=8); palm = oval(2.5, 0, 6.2, 5.2)
    g.line(th, 7.6, INK, m); g.shape(palm, colour, m, 2 * LINE * .85); g.tube(curve, 6, colour, body); g.line(th, 3.6, colour, m); g.shape(palm, colour, m, 0)


FOOT_W, FOOT_H, TOE, HEEL = 11.3, 6.6, 8, -5.4   # a foot is a small copy of the body: a box with its own top, side and front

def shoes(g, s, floor, body):
    """Feet with the same corners, the same angle and the same light as the box above them. They tip about the ankle."""
    sit, perch = s["sit"], s["perch"]; w, h = FOOT_W / 2, FOOT_H
    for who, sign, front, top, side in (("far", 1, LIMB_FAR, LIMB, TRIM), ("near", -1, LIMB, "#eddfbf", SIDE_DARK)):
        ahead, up, tip = s[who]; c, k = math.cos(math.radians(tip)), math.sin(math.radians(tip)); X = sign * lerp(s["apart"], 19, sit); Z = ahead + 27 * sit + 27 * perch
        def at(x, y, z): y += h; z += 1; return see(X + x, y * c - z * k - h - up, y * k + z * c - 1 + Z)
        def shows(nx, ny, nz): ny, nz = ny * c - nz * k, ny * k + nz * c; return -nx * ST * CP - ny * SP + nz * CT * CP > .02      # does this face look at you?
        rim = rounded(-w, -h, w, 0, 2.2); block = hull([at(x, y, TOE) for x, y in rim] + [at(x, y, HEEL) for x, y in rim])
        faces = [((0, -1, 0), top, [(-w, -h, HEEL), (w, -h, HEEL), (w, -h, TOE), (-w, -h, TOE)]), ((0, 1, 0), TRIM, [(-w, 0, HEEL), (w, 0, HEEL), (w, 0, TOE), (-w, 0, TOE)]),
                 ((-1, 0, 0), side, [(-w, -h, HEEL), (-w, -h, TOE), (-w, 0, TOE), (-w, 0, HEEL)]), ((0, 0, 1), front, [(-w, -h, TOE), (w, -h, TOE), (w, 0, TOE), (-w, 0, TOE)])]
        def paint():
            for normal, colour, corners in faces:
                if shows(*normal): g.shape([at(*q) for q in corners], colour, floor, 0)
            if shows(0, 0, 1): g.line([at(-w, -h, TOE), at(-w, 0, TOE)], 1.1, INK, floor); g.line([at(-w, -h, TOE), at(w, -h, TOE)], 1.1, INK, floor)    # the front edges, as on the body
        hip = whole_point(floor, body, see(sign * 15, -2 - 2 * perch, lerp(0, DEEP / 2 + perch, max(sit, perch)))); ankle = at(0, -h + .5, -1); leg = bezier(hip, ((hip[0] + ankle[0]) / 2 + (1 if up > 1 else 0), (hip[1] + ankle[1]) / 2), ankle, n=8)
        g.line(leg, 6.4 + 2 * LINE * .85, INK, floor); g.line(block + block[:1], 2 * LINE * .85, INK, floor); on_top = shows(0, -1, 0)
        if not on_top: g.line(leg, 6.4, front, floor)
        g.shape(block, front, floor, 0, paint)
        if on_top: g.line(leg, 6.4, front, floor)                 # the leg stands on the foot; tipped right up, the foot hides it


def whole_point(floor, body, p):
    """A point given on the body, as seen from the floor."""
    x, y = body(p); a, b, c, d, e, f = floor.m; q = a * d - b * c; x -= e; y -= f; return ((d * x - c * y) / q, (a * y - b * x) / q)


def disk(g, body, x, y, turn, flat, wide):
    if wide < .08: return
    k = body @ Place.at(x, y, turn, wide, flat)
    g.shape([(-10, -10), (7.5, -10), (10, -7.5), (10, 10), (-10, 10)], BLUE, k, inside=lambda: (g.shape([(-5, -10), (5, -10), (5, -3.5), (-5, -3.5)], "#dfe6ee", k, 0), g.shape([(-6.5, 1), (6.5, 1), (6.5, 10), (-6.5, 10)], WHITE, k, 0), g.line([(-3.5, 4.5), (3.5, 4.5)], 1.3, BLUE, k)))


def puff(g, x, y, r):
    if r < .6: return
    for e, c in ((1.5, INK), (0, DUST)):
        for a, b, k in [(-.62, .12, .62), (.6, .16, .58), (-.1, -.32, .72), (.05, .3, .6)]: g.shape(oval(x + a * r, y + b * r, k * r + e, k * r + e, n=20), c, edge=0)


# ------------------------------------------------------------------ the moves: t runs from 0 to 1, i is the picture number

def idle(t, i):
    b = math.sin(t * TAU)
    return dict(by=1 + .012 * b, bx=1 - .006 * b, blink=max(bump(t, .60, .68), bump(t, .72, .79)), hand=(-48 - .8 * b, -14 - 1.2 * b), handF=(50 + .8 * b, -15 - 1.2 * b))


def look(t, i):
    d = keys(t, (.06, 0), (.16, -1), (.42, -1), (.54, 1), (.84, 1), (.95, 0)); b = math.sin(t * TAU)
    return dict(face=(5 * d, -1.5 * abs(d)), lean=2.6 * d, blink=max(bump(t, .43, .53), bump(t, .85, .94)), by=1 + .012 * b, mouth="small" if abs(d) > .5 else "smile", hand=(-48, -14 + 3 * d), handF=(50, -15 - 3 * d))


def wave(t, i):
    up = keys(t, (0, 0), (.16, 1), (.84, 1), (1, 0)); w = math.sin((t - .16) / .68 * TAU * 3) if .16 < t < .84 else 0
    return dict(hand=mix((-48, -14), (-57 + 8 * w, -76 - 2 * abs(w)), up), bend=lerp(5, -9, up), lean=2.5 * up + w, by=1 + .015 * up, mouth="laugh" if up > .35 else "smile", talk=.8 + .2 * abs(w), blink=bump(t, .44, .54))


def dance(t, i):
    s = math.sin(t * TAU * 2); hop = abs(s); land = (1 - hop) ** 3
    return dict(shift=6 * s, lift=18 + 8 * hop, lean=6.5 * s, by=1 + .05 * hop - .07 * land, bx=1 - .03 * hop + .05 * land, near=(3 * s, 9 * max(0, s), 18 * max(0, s)), far=(3 * s, 9 * max(0, -s), 18 * max(0, -s)),
                hand=(-58, -46 - 24 * s), handF=(60, -46 + 24 * s), bend=-8 * s, bendF=-8 * s, mouth="laugh", talk=.7 + .3 * hop, blink=land if .4 < t < .6 else 0,
                notes=[(62 + 5 * math.sin(q * TAU), -98 - 36 * q, 1.05 * math.sin(math.pi * q) ** .6) for q in (t, (t + .5) % 1)])


DROP = 23                                   # how far his shoes hang below the edge he sits on: must match Hang in Gus.cs
SITTING = dict(perch=1, lift=1, y=0, near=(0, -DROP, -8), far=(0, -DROP, -8), hand=(-47, -5), handF=(49, -8), bend=5, bendF=-5)


def lower(k):
    """Standing at 0, sitting at 1."""
    return {n: mix(STAND[n], v, k) if isinstance(v, tuple) else lerp(STAND[n], v, k) for n, v in SITTING.items() if n not in ("near", "far")}


def legs(k):
    shoe = keys(k, (0, (0, 0, 0)), (.4, (0, 5, 22)), (1, (0, -DROP, -8))); return dict(near=shoe, far=shoe)


def sitdown(t, i):
    k = keys(t, (0, 0), (.62, 1), (1, 1)); q = keys(t, (0, 1), (.2, 1.04), (.66, .93), (.85, 1.02), (1, 1)); return dict(lower(k), **legs(k), sy=q, sx=2 - q, mouth="small" if t < .8 else "smile", blink=bump(t, .45, .85))


def standup(t, i):
    k = keys(t, (0, 1), (.28, 1), (.8, 0), (1, 0)); q = keys(t, (0, 1), (.28, .93), (.66, 1.05), (.86, .98), (1, 1)); return dict(lower(k), **legs(k), sy=q, sx=2 - q, mouth="small" if .1 < t < .8 else "smile")


def sit(t, i):
    b, k = math.sin(t * TAU), math.sin(t * TAU * 2); d = keys(t, (.30, 0), (.38, 1), (.60, 1), (.68, 0))
    return dict(SITTING, by=1 + .012 * b, bx=1 - .006 * b, lean=1.6 * b, near=(3 * k, -DROP + 2.5 * max(0, k), -8 + 20 * k), far=(-3 * k, -DROP + 2.5 * max(0, -k), -8 - 20 * k), hand=(-47, -5 - .8 * b), handF=(49, -8 - .8 * b), face=(4 * d, -2 * d), blink=max(bump(t, .31, .38), bump(t, .84, .91)))


def nap(t, i):
    b = math.sin(t * TAU)
    return dict(SITTING, asleep=True, light="sleep", by=1 + .018 * b, bx=1 - .01 * b, lean=-2 + .7 * b, mouth="o", talk=.42 + .22 * b, face=(0, 1.5), hand=(-47, -5 - b), handF=(49, -8 - b),
                zs=[(44 + 22 * q + 3 * math.sin(q * TAU), -96 - 44 * q, 1.15 * math.sin(math.pi * q) ** .7) for q in ((t + j / 3) % 1 for j in range(3))])


def teeter(t, i):
    a = keys(t, (0, 0), (.14, 1), (.84, 1), (1, 0)); w = t * TAU * 4; c, s = math.cos(w), math.sin(w); sway = keys(t, (0, 0), (.2, 12), (.4, 2), (.58, 14), (.76, 3), (1, 0))
    return dict(turn=sway, pivot=(20, -3), near=(0, sway * .25, -10 * a), hand=mix((-48, -14), (-58 + 8 * c, -44 + 22 * s), a), handF=mix((50, -15), (60 + 7 * c, -46 - 22 * s), a), bend=5 - 5 * a + 10 * a * s, bendF=-5 + 5 * a + 10 * a * s, mouth="wobble" if a > .3 else "smile", face=(3 * a, 2 * a))


def air(t, i):
    s, c = math.sin(t * TAU), math.cos(t * TAU)
    return dict(turn=3.5 * s, pivot=(0, -60), lift=21, by=1.04, bx=.98, near=(-4 + 4 * s, 2 + 4 * max(0, c), -24 + 14 * s), far=(3 - 4 * s, 2 + 4 * max(0, -c), 20 + 14 * s), hand=(-60 + 2 * c, -72 + 7 * s), handF=(63 - 2 * c, -74 - 7 * s), bend=-9, bendF=9,
                mouth="o", talk=.9 + .12 * math.sin(t * TAU * 2), streaks=[(-91, -100 - 5 * c, 20), (93, -106 + 5 * c, 18), (-62, -136 + 4 * s, 13)])


def dangle(t, i):
    s = math.sin(t * TAU); k = math.sin(t * TAU * 2)
    return dict(turn=8 * s, pivot=(0, -118), lift=22, by=1.03, bx=.985, lean=1.5 * math.sin(t * TAU - .9), near=(-3 * s, 2 + 3 * max(0, k), -22 + 10 * k), far=(-3 * s, 2 + 3 * max(0, -k), -14 - 10 * k), hand=(-53, -12 + 4 * k), handF=(55, -12 - 4 * k), mouth="o", talk=.62 + .08 * k, blink=bump(t, .44, .54), face=(0, -2))


def land(t, i):
    q = keys(t, (0, 1.04), (.10, .74), (.34, 1.07), (.54, .96), (.74, 1.015), (1, 1)); low = clamp((1 - q) / .26)
    return dict(sy=q, sx=1 + (1 - q) * .5, near=(-5 * low, 0, 0), far=(5 * low, 0, 0), hand=keys(t, (0, (-60, -70)), (.12, (-60, -22)), (.36, (-56, -38)), (.65, (-48, -14)), (1, (-48, -14))), handF=keys(t, (0, (63, -72)), (.12, (62, -22)), (.36, (58, -38)), (.65, (50, -15)), (1, (50, -15))),
                bend=keys(t, (0, -8), (.12, 3), (.36, 0), (.65, 5)), bendF=keys(t, (0, 8), (.12, -3), (.36, 0), (.65, -5)), blink=1 if t < .22 else bump(t, .66, .80), mouth="wobble" if t < .22 else "o" if t < .5 else "smile", talk=.6, dust=[(d * (42 + 34 * ease(t * 2.2)), -10 - 3 * t, 7.5 * (1 - clamp(t * 2)) + .1) for d in (-1, 1)] if t < .5 else ())


CRASH_N = 118
HIT = 8
SLOT, ON_HEAD = front_plane()((15, -18)), (-13, -HIGH * CP + 1)


def crash(t, i):
    """Lands flat and the disk shoots out of the slot onto his head. A dizzy sit, then up, and he puts the disk back in. The screen stays on the front all the way through."""
    q = keys(i, (0, .58), (3, .63), (8, 1.08), (12, .94), (17, 1), (CRASH_N, 1)); low = clamp((1 - q) / .42); up = keys(i, (66, 0), (76, 1)); spring = keys(i, (66, 1), (70, .88), (76, 1.06), (81, .98), (86, 1))
    sway = math.sin((i - 14) / 26 * TAU) * keys(i, (12, 0), (22, 1), (50, 1), (60, 0)); sit = 1 - up if i >= 66 else 1
    grab, push, rest = (-21, -87), (SLOT[0] - 1, SLOT[1] + 1), (-48, -14)
    hand = keys(i, (0, (-62, -14)), (5, (-62, -12)), (12, (-52, -12)), (18, (-46, -7)), (66, (-46, -7)), (76, rest), (79, rest), (86, grab), (88, grab), (94, (-50, -52)), (101, (SLOT[0] - 12, SLOT[1] + 2)), (104, push), (106, push), (113, rest))
    pose = dict(sit=sit, lift=lerp(8, 19.5, up), y=-5 * sit, near=(0, 0, lerp(38, 0, up)), far=(0, 0, lerp(38, 0, up)), sy=q * spring, sx=1 + (1 - q) * .5 + (1 - spring) * .5, lean=4 * sway,
                hand=hand, bend=keys(i, (76, 5), (86, -13), (94, -9), (101, 7), (106, 7), (113, 5)), handF=keys(i, (0, (65, -14)), (12, (54, -13)), (18, (48, -10)), (66, (48, -10)), (76, (50, -15))), light="error" if i < 104 and i // 5 % 2 == 0 else "off" if i < 104 else "on")
    if i < 4: pose["disk"] = None if i < 2 else (SLOT[0] + 8, SLOT[1] - 4, 10, 1, .6)
    elif i < 20: k = (i - 4) / 16; pose["disk"] = (lerp(SLOT[0] + 10, ON_HEAD[0], k), lerp(SLOT[1] - 8, ON_HEAD[1], k) - 150 * k * (1 - k), lerp(20, -366, k), lerp(1, .36, ease(k * 3 - 2)), 1)
    elif i < 88: pose["disk"] = (ON_HEAD[0], ON_HEAD[1] - 5 * bump(i, 20, 25), -6 + 5 * math.sin(i * .9) * keys(i, (20, 1), (32, 0)), .36, 1)
    elif i < 105: k = ease((i - 88) / 6); pose["disk"] = (hand[0] + lerp(2, 9, k), hand[1] + lerp(0, -3, k), lerp(-6, 0, k), lerp(.36, 1, k) * keys(i, (97, 1), (102, .5)), keys(i, (101, 1), (105, 0)))
    if i < 10: pose.update(blink=1, mouth="wobble")
    elif i < 54: pose.update(mouth="wobble", face=(1.5 * sway, 0), blink=bump(i, 30, 34))
    elif i < 66: pose.update(mouth="small", blink=max(bump(i, 54, 59), bump(i, 60, 65)))
    elif i < 80: pose.update(mouth="frown")
    elif i < 104: pose.update(mouth="small", face=keys(i, (80, (0, 0)), (85, (0, -3)), (90, (0, -3)), (98, (2, 3)), (103, (2, 3))))
    else: pose.update(mouth="smile", face=keys(i, (104, (2, 3)), (109, (0, 0))), blink=bump(i, 108, 114))
    if i < 13: pose["dust"] = [(d * (52 + k * 12 + 2.0 * i), -12 - k * 4 - .5 * i, (10 - k * 2.5) * (1 - i / 13)) for d in (-1, 1) for k in (0, 1)]
    if 18 <= i < 56:
        size = 6 * keys(i, (18, 0), (22, 1), (50, 1), (56, 0)); pose["stars"] = [(44 * math.cos(a), -124 + 8 * math.sin(a), size * (1 + .22 * math.sin(a)), i * 9) for a in [i / 26 * TAU + k * TAU / 3 for k in range(3)]]
    return pose


def walk(t, i):
    """Shoes and hands swing along the way the box points, so they get the box's perspective."""
    reach = STEP * 4 / (math.sin(math.radians(STRIDE)) * SIZE)      # a planted shoe slides back across the paper exactly as fast as the window moves forward
    def foot(q):
        q %= 1
        if q < .5: return (reach - 4 * reach * q, 0, 0)
        k = (q - .5) * 2; return (-reach + 2 * reach * ease(k), 7.5 * math.sin(math.pi * k), 24 * math.sin(math.pi * k) * (1.9 * k - 1))
    def swing(x, a):
        """An arm swung a degrees forward from the shoulder: the elbow trails behind, the forearm reaches ahead. Gives the hand and the bend."""
        u, f = math.radians(a - 18), math.radians(a + 38); ey, ez = -35 + 14 * math.cos(u), 14 * math.sin(u)
        sh, e, h = see(x, -35, 0), see(x, ey, ez), see(x, ey + 14 * math.cos(f), ez + 14 * math.sin(f))
        dx, dy = h[0] - sh[0], h[1] - sh[1]; return h, 1.5 * ((e[0] - (sh[0] + h[0]) / 2) * -dy + (e[1] - (sh[1] + h[1]) / 2) * dx) / math.hypot(dx, dy)
    s, up = math.cos(t * TAU), abs(math.sin(t * TAU)); aim(STRIDE); (hand, bend), (handF, bendF) = swing(-WIDE / 2 - 3, -30 * s), swing(WIDE / 2 + 3, 30 * s)
    return dict(yaw=STRIDE, y=-2, near=foot(t), far=foot(t + .5), lift=18.5 + 2.5 * up, lean=1 + 1.6 * math.sin(t * TAU), by=1 + .02 * up - .01,
                hand=hand, handF=handF, bend=bend, bendF=bendF)


def turn(k, i):
    """From standing (0) to the first step of the walk (1)."""
    w, e = walk(0, 0), ease(k); pose = {n: mix(STAND[n], v, e) if isinstance(v, tuple) else lerp(STAND[n], v, e) for n, v in w.items()}
    for n, high in (("near", 0), ("far", 5)): pose[n] = (pose[n][0], high * math.sin(math.pi * e), 0)
    return pose


def turnout(t, i): return turn((i + 1) / 6, i)
def turnback(t, i): return turn(1 - (i + 1) / 6, i)


def push(t, i):
    """Wind up, then shove with both hands. The shove lands on picture HIT: must match Hit in Gus.cs."""
    yaw = keys(i, (0, STRIDE), (5, 58), (14, 58), (21, REST)); k = keys(i, (0, 0), (5, -1), (HIT, 1), (13, 1), (20, 0))
    return dict(yaw=yaw, y=-2 * clamp((21 - i) / 6), lean=(9 if k > 0 else 8) * k, shift=keys(i, (0, 0), (5, -6), (HIT, 14), (13, 14), (20, 0)), near=(keys(i, (0, 0), (5, 0), (HIT, 15), (14, 15), (20, 0)), 5 * bump(i, 5, HIT) + 4 * bump(i, 14, 20), 0),
                hand=keys(i, (0, (-40, -10)), (5, (4, -19)), (HIT, (60, -25)), (13, (60, -25)), (20, (-48, -14))), bend=keys(i, (0, 5), (5, 12), (HIT, 3), (13, 3), (20, 5)), handF=keys(i, (0, (46, -15)), (5, (44, -26)), (HIT, (72, -31)), (13, (72, -31)), (20, (50, -15))), bendF=-3,
                mouth="small" if i < 7 else "laugh" if i < 17 else "smile", talk=.9)


def shoved(t, i):
    """Knocked back on his heels, arms going round. The program slides him backwards."""
    k = keys(i, (0, 0), (3, 1), (12, .75), (20, 0)); w = i * .95; c, s = math.cos(w), math.sin(w)
    return dict(turn=-16 * k, pivot=(-16, -2), near=(5 * k, 0, 10 * k), far=(9 * k, 3 * k, 16 * k), hand=mix((-48, -14), (-57 + 8 * c, -46 + 20 * s), k), handF=mix((50, -15), (60 + 7 * c, -50 - 20 * s), k), bend=5 * (1 - k) + 9 * k * s, bendF=-5 * (1 - k) + 9 * k * s,
                sx=1 - .08 * bump(i, 0, 5), mouth="o" if i < 13 else "frown", talk=1, face=(-2.5 * k, 0), blink=max(bump(i, -2, 4), bump(i, 18, 23)), dust=[(26 + 7 * j + 2.5 * i, -9 - 3 * j - .4 * i, (6 - 1.6 * j) * (1 - i / 14)) for j in (0, 1)] if 2 < i < 14 else ())


ALL = dict(idle=(idle, 50, "loop"), look=(look, 50, "loop"), wave=(wave, 48, "once"), dance=(dance, 40, "loop"), nap=(nap, 60, "loop"), teeter=(teeter, 30, "once"), air=(air, 16, "loop"),
           dangle=(dangle, 30, "loop"), land=(land, 24, "once"), crash=(crash, CRASH_N, "once"), walk=(walk, 16, "loop"), sitdown=(sitdown, 14, "once"), sit=(sit, 75, "loop"), standup=(standup, 14, "once"), turnout=(turnout, 5, "once"), turnback=(turnback, 5, "once"), push=(push, 22, "once"), shoved=(shoved, 28, "once"))


def poses(name):
    f, n, kind = ALL[name]; return [f(i / (n if kind == "loop" else n - 1), i) for i in range(n)]


# ------------------------------------------------------------------ writing the files

def sheet(name, frames, kind):
    """Cut each picture down to what is on it, and pack them in rows 1024 wide. dx, dy are measured from between the feet."""
    x = y = row = 0; cells = []
    for im in frames:
        box = im.getbbox(); c = im.crop(box)
        assert box[0] > 0 and box[1] > 0 and box[2] < im.width and box[3] < im.height, name + " runs off the paper"
        if x + c.width > 1024: x = 0; y += row + 1; row = 0
        cells.append((c, x, y, box[0] + LEFT, box[1] + TOP)); x += c.width + 1; row = max(row, c.height)
    out = Image.new("RGBA", (1024, y + row), (0, 0, 0, 0))
    for c, cx, cy, _, _ in cells: out.paste(c, (cx, cy))
    out.save(os.path.join(MOVES, name + ".png"), optimize=True)
    with open(os.path.join(MOVES, name + ".txt"), "w", newline="\n") as f:
        f.write(kind + "\n" + "".join("%d %d %d %d %d %d %d\n" % (cx, cy, c.width, c.height, dx, dy, MS) for c, cx, cy, dx, dy in cells))


def sheets(name):
    kind = ALL[name][2]; p = poses(name); right = [draw(q) for q in p]; sheet(name + "R", right, kind)
    left = [draw(q, flip=True) if q.get("zs") or q.get("notes") else im for q, im in zip(p, right)]
    sheet(name + "L", [im.transpose(Image.FLIP_LEFT_RIGHT) for im in left], kind)         # the paper is as wide left of the feet as right, so the feet stay put


def gif(name, frames):
    """GIF has no half-see-through, so edges are cut clean."""
    b = [q for q in (f.getbbox() for f in frames) if q]; box = (min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[3] for q in b))
    frames = [f.crop(box) for f in frames]; some = frames[::max(1, len(frames) // 12)]; pile = Image.new("RGB", (some[0].width, some[0].height * len(some)), INK); out = []
    for k, f in enumerate(some): pile.paste(f, (0, k * f.height), f)
    pal = pile.quantize(255, method=Image.MEDIANCUT)
    for f in frames:
        base = Image.new("RGB", f.size, INK); base.paste(f, (0, 0), f); p = base.quantize(palette=pal, dither=Image.Dither.NONE)
        p.paste(255, (0, 0), f.getchannel("A").point(lambda a: 255 if a < 120 else 0)); out.append(p)
    out[0].save(os.path.join(GIFS, name + ".gif"), save_all=True, append_images=out[1:], duration=MS, loop=0, transparency=255, disposal=2, optimize=False)


def ledge(size, y, scale):
    """Something to sit on, for the GIFs only: in the program it is the taskbar or a window."""
    im = Image.new("RGBA", size, (0, 0, 0, 0)); ImageDraw.Draw(im).rectangle((0, round(y), size[0], round(y + 40 * scale)), fill="#33415c"); return im


def seated(name):
    out = []
    for p in poses(name): im = draw(p, 1.6, 4); bar = ledge(im.size, -TOP * 1.6, 1.6); bar.alpha_composite(im); out.append(bar)
    return out


def story():
    """One little life for the top of the README: drop in, crash, put the disk back, wave, dance, sit, walk off."""
    W, H, S = 420, 255, 1.5; out = []; bar = ledge((round(W * S), round(H * S)), (H - 40) * S, S); x = 150.0; cache = {}
    def put(name, i, x, y=0):
        if (name, i) not in cache: cache[name, i] = draw(poses(name)[i], S, 4)
        im = Image.new("RGBA", bar.size, (0, 0, 0, 0)); im.paste(cache[name, i], (round((x + LEFT) * S), round((H - 40 + y + TOP) * S))); out.append(Image.alpha_composite(bar, im))
    for k in range(11): put("air", k % 16, x, -240 * (1 - (k / 11) ** 2))
    for name, n in (("crash", CRASH_N), ("wave", 48), ("dance", 80), ("sitdown", 14), ("sit", 75), ("standup", 14)):
        for k in range(n): put(name, k % ALL[name][1], x)
    k = 0
    for k in range(5): put("turnout", k, x)
    k = 0
    while x < W + 75: put("walk", k % 16, x); x += STEP; k += 1
    return out + [bar] * 6


def icon():
    im = draw({}, 4, 3); b = im.getbbox(); n = max(b[2] - b[0], b[3] - b[1]) + 8; sq = Image.new("RGBA", (n, n), (0, 0, 0, 0)); sq.paste(im.crop(b), ((n - b[2] + b[0]) // 2, n - 4 - b[3] + b[1]))
    sq.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, "..", "gus.ico"), sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])


def make(job):
    what, name = job
    if what == "icon": icon()
    elif what == "sheet": sheets(name)
    else: gif(name, story() if name == "story" else seated(name) if name in ("sitdown", "sit", "standup", "nap") else [draw(p, 1.6, 4) for p in poses(name)])
    return what + " " + name


def main():
    os.makedirs(MOVES, exist_ok=True); os.makedirs(GIFS, exist_ok=True)
    quiet = ("turnout", "turnback")                          # too short to be worth a GIF
    jobs = [("gif", "story"), ("sheet", "crash"), ("gif", "crash"), ("icon", "gus")] + [(w, n) for n in ALL if n != "crash" for w in ("sheet", "gif") if w == "sheet" or n not in quiet]
    if sys.argv[1:]: jobs = [j for j in jobs if j[1] in sys.argv[1:]]
    with Pool(min(6, os.cpu_count() or 1)) as pool:
        for done in pool.imap_unordered(make, jobs, 1): print(done)


if __name__ == "__main__": main()
