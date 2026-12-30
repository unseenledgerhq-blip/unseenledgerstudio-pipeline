"""l_iso: the place itself, in 3D-style isometric, with a cartoon shopper acting out the story (format v2, 2026-12-30).

Why: the niche's near-1M Shorts (Zack D. Films 26-37M, "This was designed" 650-760K on 8K subs) make the VIEWER
the subject and show the real place in 3D with people in it, while our dark emoji-and-cards frames looked like
the daily AI clones stuck under 100 views. So every v2 scene draws ONE persistent world (floor, shelves, counters,
sofas, bins as shaded 3D blocks with one clean outline) and a flat-cartoon character (look A: big eyes, rounded
body, limbs that swing, reach and point) who does exactly what the narration says, when it says it.

Script (module "ledger", format 2):
  "world": {"floor": {"w": 12, "d": 12}, "walls": true,
            "props":  [{"id", "kind": box|shelf|sofa|bed|bin|plant|counter|door|arrow|treadmill|rack|hotdog, "x","y","w","d","h",
                        "color", "dir": [dx, dy] (arrow only)}],
            "actors": {"you": {"x","y", "shirt", "hair", "skin", "cart": bool, "hidden": bool, "role"}}}
  scene: {"painter": "l_iso", "cam": [x, y, zoom], "q": "QUESTION SAID IN THIS SCENE" (optional),
          "lines": [...], "beats": [events]}
Events (each lands when its "say" word is spoken; "at": seconds into the scene instead):
  walk   {who, path: [[x,y],...], trail: bool, speed}     walks the path, legs and arms swinging, footsteps
  jog    {who, dur}                                        runs on the spot (a treadmill)
  crowd  {id, x, y, cols, rows, gap, scale}                a block of small, varied people pops in one by one
  leave  {id}                                              that crowd walks off (fades, or to "leave_to")
  dim    {id}                                              all but the crowd's first "lit" people turn grey
  face   {who, dir: 1|-1}                                  turns
  emote  {who, face: happy|confused|surprised|sad|neutral, mark: "?"|"!"|""}
  pick   {who, color}                                      reaches out, an item drops into the cart
  enter  {who}                                             a hidden actor pops in
  note   {text, sx, sy (0..1 of frame), style: note|big|bad|answer, keep: bool}   on-screen text (said: rule 23)
  strike {on: note text}                                   a red line strikes a note (the wrong first guess)
  coins  {path: [[x,y],...]}                               gold coins stream along a path (the money, seen)
  glow   {id}                                              a prop's outline lights up gold (stays)
  xmark  {x, y}                                            a red X on the floor (a way that is closed)
  ticker {from, to, dur, sx, sy}                           a number (a year) counting from one value to another
  cam    {x, y, zoom, dur} or {on: actor, zoom, off}       smooth eased camera move (never shake); "on" follows
         an actor so close-ups (zoom 1.8-2.4) keep them big in frame. A scene's "cam" may also be {on, zoom}.
Earlier scenes' beats are replayed to their end state, so the world keeps building and nothing resets.

Owner's render rules: every size scales from the frame (W, H) and the camera zoom, never fixed pixels; key
things stay out of the bottom 20% and right 15%; camera moves are eased dollies and pans, no shake, no zoom
punch, no flash. Motion comes from the characters and objects.
"""

from __future__ import annotations

import math

import cairo

import layout as LY
import sync
from draw import H, W, back_out, ease, ease_out, lerp, rrect, text, text_size
from topics import generic as g

INK = (0.13, 0.11, 0.16)
GOLD = (0.99, 0.78, 0.22)
RED = (0.90, 0.24, 0.22)
WHITE = (1.0, 1.0, 1.0)
PAL = {
    "blue": (0.20, 0.45, 0.80), "yellow": (0.99, 0.82, 0.20), "red": (0.88, 0.30, 0.27),
    "green": (0.36, 0.70, 0.42), "teal": (0.22, 0.66, 0.68), "orange": (0.97, 0.58, 0.22),
    "purple": (0.55, 0.42, 0.78), "pink": (0.95, 0.55, 0.65), "grey": (0.70, 0.72, 0.76),
    "wood": (0.83, 0.64, 0.42), "cream": (0.96, 0.92, 0.84), "white": (0.97, 0.97, 0.97),
    "brown": (0.45, 0.30, 0.20), "black": (0.18, 0.17, 0.20), "navy": (0.16, 0.22, 0.42),
    "skin1": (0.98, 0.80, 0.66), "skin2": (0.85, 0.62, 0.45), "skin3": (0.55, 0.38, 0.27),
    "blond": (0.95, 0.80, 0.42),
}
FLOOR = (0.93, 0.86, 0.74)
WALL_L, WALL_R = (0.80, 0.88, 0.95), (0.70, 0.80, 0.90)
SKY_T, SKY_B = (0.99, 0.95, 0.88), (0.98, 0.86, 0.72)
WALK_SPEED = 2.4            # world units per second
LAND = 0.10                 # a move starts this long before its word
CAM_EASE = 0.8              # seconds to glide from the last scene's framing to this one's
TEXT_EVENTS = ("note",)


def col(name, default="grey"):
    if isinstance(name, (list, tuple)):
        return tuple(name)
    return PAL.get(name or default, PAL[default])


def shade(c3, k):
    return tuple(max(0.0, min(1.0, v * k)) for v in c3) if k <= 1 else tuple(v + (1 - v) * (k - 1) for v in c3)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


# ------------------------------------------------------------------ camera / projection

class Cam:
    """Isometric projection. cx, cy: world point at the frame's focus; zoom 1 = a 12x12 floor fills the width."""

    def __init__(self, cx, cy, zoom):
        self.cx, self.cy, self.zoom = cx, cy, zoom
        self.u = W * 0.085 * zoom              # one world unit, in pixels (scales with the frame)
        self.ox, self.oy = W * 0.5, H * 0.52

    def p(self, x, y, z=0.0):
        dx, dy = x - self.cx, y - self.cy
        return (self.ox + (dx - dy) * 0.866 * self.u, self.oy + (dx + dy) * 0.5 * self.u - z * self.u)


def cam_target(ev, cur, state):
    """A cam beat's framing: fixed x/y, or "on": an actor (the camera follows them, so they fill the frame)."""
    a = state["actors"].get(ev.get("on", "")) if state else None
    if a is not None:
        dx, dy = ev.get("off", [0, 0])
        return [a["x"] - 0.5 + dx, a["y"] - 0.5 + dy, ev.get("zoom", cur[2])]
    return [ev.get("x", cur[0]), ev.get("y", cur[1]), ev.get("zoom", cur[2])]


def cam_at(st, prev, here, moves, state=None):
    """Glide from the previous scene's framing to this one's, then any cam beats in this scene (eased)."""
    k = ease(clamp(st.t / CAM_EASE))
    if isinstance(here, dict):
        here = cam_target(here, list(prev), state)
    cur = [lerp(a, b, k) for a, b in zip(prev, here)]
    for t0, ev in moves:
        d = ev.get("dur", 0.9)
        k = ease(clamp((st.t - t0) / d))
        if k <= 0:
            continue
        tgt = cam_target(ev, cur, state)
        cur = [lerp(a, b, k) for a, b in zip(cur, tgt)]
    drift = 1 + 0.025 * ease(clamp(st.t / max(st.dur, 0.1)))   # a slow steady push, never a punch
    return Cam(cur[0], cur[1], cur[2] * drift)


# ------------------------------------------------------------------ drawing helpers

def face_path(c, pts):
    c.move_to(*pts[0])
    for q in pts[1:]:
        c.line_to(*q)
    c.close_path()


def soft(c, fill, y0, y1, alpha=1.0, k0=1.12, k1=0.9):
    """A soft top-to-bottom gradient of one colour (the owner's preferred look: no flat fills)."""
    g2 = cairo.LinearGradient(0, y0, 0, max(y1, y0 + 1))
    g2.add_color_stop_rgba(0, *shade(fill, k0), alpha)
    g2.add_color_stop_rgba(1, *shade(fill, k1), alpha)
    c.set_source(g2)


def fill_stroke(c, pts, fill, lw, alpha=1.0, edge=INK):
    face_path(c, pts)
    ys = [q[1] for q in pts]
    soft(c, fill, min(ys), max(ys), alpha)
    c.fill_preserve()
    c.set_source_rgba(*edge, alpha)
    c.set_line_width(lw)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.stroke()


def iso_box(c, cam, x, y, w, d, h, base, z=0.0, lw=None, glow=0.0):
    """A solid block: lit top, mid left face (y+d), dark right face (x+w); one clean outline."""
    lw = lw or cam.u * 0.045
    P = cam.p
    top = [P(x, y, z + h), P(x + w, y, z + h), P(x + w, y + d, z + h), P(x, y + d, z + h)]
    left = [P(x, y + d, z), P(x + w, y + d, z), P(x + w, y + d, z + h), P(x, y + d, z + h)]
    right = [P(x + w, y, z), P(x + w, y + d, z), P(x + w, y + d, z + h), P(x + w, y, z + h)]
    fill_stroke(c, left, shade(base, 0.86), lw)
    fill_stroke(c, right, shade(base, 0.68), lw)
    fill_stroke(c, top, shade(base, 1.18), lw)
    if glow > 0:
        for f in (top, left, right):
            face_path(c, f)
            c.set_source_rgba(*GOLD, 0.9 * glow)
            c.set_line_width(lw * 2.4)
            c.stroke()
    return top, left, right


def on_face(cam, x, y, w, d, h, side, a, b):
    """Point on a box's visible face: side 'L' = the y+d face (a along x), 'R' = the x+w face (a along y)."""
    if side == "L":
        return cam.p(x + a * w, y + d, b * h)
    return cam.p(x + w, y + a * d, b * h)


def products(c, cam, pr, side, rows=3):
    """Shelf goods: rows of little coloured packs on a visible face."""
    x, y, w, d, h = pr["x"], pr["y"], pr["w"], pr["d"], pr["h"]
    span = w if side == "L" else d
    n = max(2, int(span * 2.2))
    cols = [PAL[k] for k in ("red", "yellow", "teal", "orange", "purple", "green", "pink", "blue")]
    seed = int(abs(x * 7 + y * 13)) + (0 if side == "L" else 3)
    for r in range(rows):
        b0, b1 = (r + 0.18) / rows, (r + 0.78) / rows
        for i in range(n):
            a0, a1 = (i + 0.12) / n, (i + 0.88) / n
            q = [on_face(cam, x, y, w, d, h, side, a0, b0), on_face(cam, x, y, w, d, h, side, a1, b0),
                 on_face(cam, x, y, w, d, h, side, a1, b1), on_face(cam, x, y, w, d, h, side, a0, b1)]
            fill_stroke(c, q, cols[(seed + i * 3 + r * 5) % len(cols)], cam.u * 0.02)


def prop(c, cam, pr, glow=0.0):
    k = pr.get("kind", "box")
    x, y = pr["x"], pr["y"]
    w, d, h = pr.get("w", 1), pr.get("d", 1), pr.get("h", 1)
    base = col(pr.get("color"), "wood")
    if k == "shelf":
        iso_box(c, cam, x, y, w, d, h, base, glow=glow)
        products(c, cam, pr, "L")
        products(c, cam, pr, "R")
    elif k == "sofa":
        iso_box(c, cam, x, y, w, d, h * 0.45, base, glow=glow)
        iso_box(c, cam, x, y, w * 0.28, d, h, shade(base, 0.95))                 # back rest
        iso_box(c, cam, x + w * 0.28, y, w * 0.72, d * 0.18, h * 0.7, shade(base, 0.92))   # arm
        iso_box(c, cam, x + w * 0.28, y + d * 0.82, w * 0.72, d * 0.18, h * 0.7, shade(base, 0.92))
    elif k == "bed":
        iso_box(c, cam, x, y, w, d, h * 0.5, col("wood"), glow=glow)
        iso_box(c, cam, x + w * 0.05, y + d * 0.05, w * 0.9, d * 0.9, h * 0.25, base, z=h * 0.5)
        iso_box(c, cam, x + w * 0.05, y + d * 0.1, w * 0.18, d * 0.8, h * 0.18, WHITE, z=h * 0.75)
    elif k == "bin":
        iso_box(c, cam, x, y, w, d, h, base, glow=glow)
        cols = [PAL[n] for n in ("red", "yellow", "teal", "orange", "pink", "green")]
        n = 3
        for i in range(n):
            for j in range(n):
                s = 0.24
                iso_box(c, cam, x + w * (0.08 + i * 0.3), y + d * (0.08 + j * 0.3), w * s, d * s, h * 0.28,
                        cols[(i * 2 + j + int(x)) % len(cols)], z=h, lw=cam.u * 0.025)
    elif k == "plant":
        iso_box(c, cam, x + w * 0.25, y + d * 0.25, w * 0.5, d * 0.5, h * 0.35, col("brown"))
        cx, cy = cam.p(x + w / 2, y + d / 2, h * 0.85)
        r = cam.u * 0.55 * w
        for dx, dy, rr in ((0, 0, 1.0), (-0.45, 0.2, 0.7), (0.45, 0.25, 0.7)):
            c.arc(cx + dx * r, cy + dy * r, r * rr, 0, 2 * math.pi)
            c.set_source_rgb(*shade(col("green"), 1.0 - 0.1 * rr))
            c.fill_preserve()
            c.set_source_rgb(*INK)
            c.set_line_width(cam.u * 0.04)
            c.stroke()
    elif k == "treadmill":                               # belt, posts and a console
        iso_box(c, cam, x, y, w, d, 0.18, col("black"), glow=glow)
        iso_box(c, cam, x + w * 0.82, y + d * 0.1, w * 0.06, d * 0.08, 0.95, col("grey"))
        iso_box(c, cam, x + w * 0.82, y + d * 0.82, w * 0.06, d * 0.08, 0.95, col("grey"))
        iso_box(c, cam, x + w * 0.78, y + d * 0.05, w * 0.2, d * 0.9, 0.16, base, z=0.95)
    elif k == "rack":                                    # dumbbell rack
        iso_box(c, cam, x, y, w, d, h * 0.55, col("grey"), glow=glow)
        for i in range(max(2, int(d * 3))):
            px, py = cam.p(x + w * 0.5, y + d * (i + 0.5) / max(2, int(d * 3)), h * 0.62)
            c.arc(px, py, cam.u * 0.1, 0, 2 * math.pi)
            c.set_source_rgb(*col("black"))
            c.fill()
    elif k == "hotdog":                                  # a big hot dog on a tray (food court)
        px, py = cam.p(x, y, pr.get("z", 0.95))
        L = cam.u * 0.55 * pr.get("s", 1.0)
        c.save()
        c.translate(px, py)
        c.rotate(-0.25)
        rrect(c, -L, -L * 0.22, 2 * L, L * 0.44, L * 0.22)
        soft(c, (0.93, 0.70, 0.40), -L * 0.22, L * 0.22)
        c.fill_preserve()
        c.set_source_rgb(*INK)
        c.set_line_width(cam.u * 0.035)
        c.stroke()
        rrect(c, -L * 1.12, -L * 0.13, 2.24 * L, L * 0.26, L * 0.13)
        soft(c, (0.80, 0.30, 0.20), -L * 0.13, L * 0.13)
        c.fill_preserve()
        c.set_source_rgb(*INK)
        c.stroke()
        c.move_to(-L * 0.8, 0)
        for i in range(8):
            c.line_to(-L * 0.8 + (i + 1) * L * 0.2, (-1) ** i * L * 0.06)
        c.set_source_rgb(*col("yellow"))
        c.set_line_width(cam.u * 0.045)
        c.stroke()
        c.restore()
    elif k == "door":
        iso_box(c, cam, x, y, w, d, h, base, glow=glow)
    elif k == "arrow":                                   # a floor decal arrow (IKEA-style path arrows)
        dx, dy = pr.get("dir", [1, 0])
        L = math.hypot(dx, dy) or 1
        dx, dy = dx / L, dy / L
        nx, ny = -dy, dx
        s = pr.get("w", 0.6)
        pts = [(x - dx * s * 0.5 + nx * s * 0.18, y - dy * s * 0.5 + ny * s * 0.18),
               (x + dx * s * 0.1 + nx * s * 0.18, y + dy * s * 0.1 + ny * s * 0.18),
               (x + dx * s * 0.1 + nx * s * 0.4, y + dy * s * 0.1 + ny * s * 0.4),
               (x + dx * s * 0.55, y + dy * s * 0.55),
               (x + dx * s * 0.1 - nx * s * 0.4, y + dy * s * 0.1 - ny * s * 0.4),
               (x + dx * s * 0.1 - nx * s * 0.18, y + dy * s * 0.1 - ny * s * 0.18),
               (x - dx * s * 0.5 - nx * s * 0.18, y - dy * s * 0.5 - ny * s * 0.18)]
        face_path(c, [cam.p(px, py, 0.01) for px, py in pts])
        c.set_source_rgba(*col(pr.get("color"), "yellow"), 0.95)
        c.fill()
    else:                                                # box / counter
        iso_box(c, cam, x, y, w, d, h, base, glow=glow)


def floor(c, cam, world):
    fl = world.get("floor", {})
    fw, fd = fl.get("w", 12), fl.get("d", 12)
    grad = cairo.LinearGradient(0, 0, 0, H)
    grad.add_color_stop_rgb(0, *SKY_T)
    grad.add_color_stop_rgb(1, *SKY_B)
    c.set_source(grad)
    c.paint()
    base = col(fl.get("color"), "cream") if fl.get("color") else FLOOR
    lw = cam.u * 0.045
    if world.get("walls", True):
        wh = fl.get("wall_h", 2.6)
        fill_stroke(c, [cam.p(0, 0, 0), cam.p(fw, 0, 0), cam.p(fw, 0, wh), cam.p(0, 0, wh)], WALL_R, lw)
        fill_stroke(c, [cam.p(0, 0, 0), cam.p(0, fd, 0), cam.p(0, fd, wh), cam.p(0, 0, wh)], WALL_L, lw)
    fill_stroke(c, [cam.p(0, 0), cam.p(fw, 0), cam.p(fw, fd), cam.p(0, fd)], base, lw)
    c.set_line_width(cam.u * 0.012)
    c.set_source_rgba(*shade(base, 0.85), 0.8)
    for i in range(1, int(fw)):
        c.move_to(*cam.p(i, 0))
        c.line_to(*cam.p(i, fd))
    for j in range(1, int(fd)):
        c.move_to(*cam.p(0, j))
        c.line_to(*cam.p(fw, j))
    c.stroke()


# ------------------------------------------------------------------ the character (look A)

def capsule(c, x0, y0, x1, y1, r, fill, lw):
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.move_to(x0, y0)
    c.line_to(x1, y1)
    c.set_source_rgb(*INK)
    c.set_line_width(2 * r + 2 * lw)
    c.stroke()
    c.move_to(x0, y0)
    c.line_to(x1, y1)
    c.set_source_rgb(*fill)
    c.set_line_width(2 * r)
    c.stroke()


def person(c, cam, a, t):
    """A flat cartoon person standing on world point (a.x, a.y). Size follows the camera, so it never pops."""
    if a["alpha"] <= 0:
        return
    fx, fy = cam.p(a["x"], a["y"])
    Hp = cam.u * 2.3 * a.get("scale", 1.0)
    lw = Hp * 0.012
    dirn = a["dir"]
    walk = a["walk"]                      # 0 standing .. 1 walking
    ph = a["phase"]
    sw = math.sin(ph) * 0.5 * walk
    bob = abs(math.sin(ph)) * 0.03 * walk
    sq = a.get("squash", 0.0)
    skin, shirt, hair = col(a.get("skin"), "skin1"), col(a.get("shirt"), "yellow"), col(a.get("hair"), "brown")
    pants = col(a.get("pants"), "navy")
    c.save()
    c.translate(fx, fy)
    pk = back_out(a["alpha"]) if a["alpha"] < 1 else 1.0
    c.scale(pk * (1 + sq * 0.06), pk * (1 - sq * 0.08))
    c.save()                                              # floor shadow
    c.scale(1, 0.32)
    c.arc(0, 0, Hp * 0.24, 0, 2 * math.pi)
    c.set_source_rgba(0, 0, 0, 0.16)
    c.fill()
    c.restore()
    c.translate(0, -bob * Hp)
    hip = -0.46 * Hp
    leg = 0.42 * Hp
    for s, phs in ((-1, sw), (1, -sw)):                   # legs
        hx = s * 0.075 * Hp
        capsule(c, hx, hip, hx + math.sin(phs) * leg, hip + math.cos(phs) * leg, Hp * 0.045, pants, lw)
        c.save()
        c.translate(hx + math.sin(phs) * leg + dirn * Hp * 0.03, hip + math.cos(phs) * leg)
        c.scale(1, 0.6)
        c.arc(0, 0, Hp * 0.055, 0, 2 * math.pi)
        c.set_source_rgb(*INK)
        c.fill()
        c.restore()
    # body
    bx0, bx1, by0, by1 = -0.17 * Hp, 0.17 * Hp, -0.84 * Hp, -0.42 * Hp
    r = 0.09 * Hp
    c.new_sub_path()
    c.arc(bx1 - r, by0 + r, r, -math.pi / 2, 0)
    c.arc(bx1 - r * 0.6, by1 - r * 0.6, r * 0.6, 0, math.pi / 2)
    c.arc(bx0 + r * 0.6, by1 - r * 0.6, r * 0.6, math.pi / 2, math.pi)
    c.arc(bx0 + r, by0 + r, r, math.pi, 3 * math.pi / 2)
    c.close_path()
    soft(c, shirt, by0, by1, k0=1.15, k1=0.82)
    c.fill_preserve()
    c.set_source_rgb(*INK)
    c.set_line_width(lw * 2)
    c.stroke()
    if a.get("role") == "boss":                           # a tie
        face_path(c, [(0, -0.82 * Hp), (0.035 * Hp, -0.74 * Hp), (0, -0.56 * Hp), (-0.035 * Hp, -0.74 * Hp)])
        c.set_source_rgb(*RED)
        c.fill()
    # arms: swing, or reach toward a target (reach 0..1)
    arm = 0.34 * Hp
    reach = a.get("reach", 0.0)
    for s in (-1, 1):
        sx, sy = s * 0.16 * Hp, -0.78 * Hp
        ang = -sw * s * 0.9 + s * 0.12
        if s == dirn and reach > 0:
            ang = lerp(ang, -dirn * 1.9, reach)
        if a.get("shrug") and a["shrug"] > 0:
            ang = lerp(ang, s * 2.2, a["shrug"])
        ex, ey = sx + math.sin(ang) * arm * (1 if s > 0 else 1), sy + math.cos(ang) * arm
        capsule(c, sx, sy, ex, ey, Hp * 0.04, shirt, lw)
        c.arc(ex, ey, Hp * 0.045, 0, 2 * math.pi)
        c.set_source_rgb(*skin)
        c.fill_preserve()
        c.set_source_rgb(*INK)
        c.set_line_width(lw * 1.5)
        c.stroke()
    # head: big, round, softly lit (Gus fish-style: rounded appealing shapes, big bright eyes)
    hy = -1.05 * Hp
    hr = 0.205 * Hp
    look = a.get("look", 0.0)
    hx = dirn * 0.015 * Hp
    c.arc(hx, hy, hr, 0, 2 * math.pi)
    rg = cairo.RadialGradient(hx - hr * 0.35, hy - hr * 0.4, hr * 0.1, hx, hy, hr * 1.05)
    rg.add_color_stop_rgb(0, *shade(skin, 1.12))
    rg.add_color_stop_rgb(1, *shade(skin, 0.9))
    c.set_source(rg)
    c.fill_preserve()
    c.set_source_rgb(*INK)
    c.set_line_width(lw * 2)
    c.stroke()
    c.new_sub_path()                                      # hair cap with a soft sheen
    c.arc(hx, hy, hr, math.pi * 1.1, math.pi * 1.9)
    c.curve_to(hx + hr * 0.4, hy - hr * 0.5, hx - hr * 0.4, hy - hr * 0.5, hx - hr * 0.95, hy - hr * 0.31)
    c.close_path()
    soft(c, hair, hy - hr, hy - hr * 0.3, k0=1.25, k1=0.9)
    c.fill_preserve()
    c.set_source_rgb(*INK)
    c.stroke()
    face = a.get("face", "neutral")
    ex = hx + dirn * 0.035 * Hp + look * 0.02 * Hp
    blink = 0.15 if (t * 0.7 + a["x"]) % 3.1 < 0.12 else 1.0
    big = 1.2 if face == "surprised" else 1.0
    iris = col(a.get("eyes"), "brown") if a.get("eyes") else (0.36, 0.22, 0.12)
    for s_ in (-1, 1):
        cx, cy = ex + s_ * 0.085 * Hp, hy + 0.035 * Hp
        c.save()
        c.translate(cx, cy)
        c.scale(1, blink)
        c.save()
        c.scale(0.9, 1.08)
        c.arc(0, 0, 0.07 * Hp * big, 0, 2 * math.pi)
        c.restore()
        c.set_source_rgb(*WHITE)
        c.fill_preserve()
        c.set_source_rgb(*INK)
        c.set_line_width(lw * 1.4)
        c.stroke()
        px, py = dirn * 0.017 * Hp + look * 0.01 * Hp, 0.008 * Hp
        c.arc(px, py, 0.044 * Hp, 0, 2 * math.pi)              # coloured iris
        ig = cairo.RadialGradient(px, py - 0.02 * Hp, 0.005 * Hp, px, py, 0.044 * Hp)
        ig.add_color_stop_rgb(0, *shade(iris, 1.5))
        ig.add_color_stop_rgb(1, *shade(iris, 0.8))
        c.set_source(ig)
        c.fill()
        c.arc(px, py, 0.024 * Hp, 0, 2 * math.pi)
        c.set_source_rgb(*INK)
        c.fill()
        c.arc(px - 0.016 * Hp, py - 0.018 * Hp, 0.014 * Hp, 0, 2 * math.pi)   # bright highlights
        c.arc(px + 0.016 * Hp, py + 0.016 * Hp, 0.006 * Hp, 0, 2 * math.pi)
        c.set_source_rgb(*WHITE)
        c.fill()
        c.restore()
        by = cy - 0.1 * Hp * big
        tilt = {"confused": 0.035 * s_, "sad": -0.03 * s_, "surprised": 0.0, "happy": 0.0}.get(face, 0.0)
        lift = {"surprised": -0.025, "happy": -0.01}.get(face, 0.0) * Hp
        c.move_to(cx - 0.045 * Hp, by + lift - tilt * Hp * (1 if face != "confused" else s_))
        c.line_to(cx + 0.045 * Hp, by + lift + tilt * Hp * (1 if face != "confused" else -s_))
        c.set_source_rgb(*INK)
        c.set_line_width(lw * 2.4)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.stroke()
        c.save()                                          # soft cheeks
        c.translate(cx + s_ * 0.03 * Hp, cy + 0.085 * Hp)
        c.scale(1, 0.6)
        c.arc(0, 0, 0.032 * Hp, 0, 2 * math.pi)
        c.restore()
        c.set_source_rgba(0.95, 0.45, 0.45, 0.32)
        c.fill()
    mx, my = ex, hy + 0.125 * Hp
    c.set_source_rgb(*INK)
    c.set_line_width(lw * 2)
    if face == "happy":
        c.arc(mx, my - 0.02 * Hp, 0.05 * Hp, 0.15 * math.pi, 0.85 * math.pi)
        c.stroke()
    elif face == "surprised":
        c.save()
        c.translate(mx, my)
        c.scale(1, 1.3)
        c.arc(0, 0, 0.025 * Hp, 0, 2 * math.pi)
        c.restore()
        c.fill()
    elif face == "sad":
        c.arc(mx, my + 0.04 * Hp, 0.04 * Hp, 1.15 * math.pi, 1.85 * math.pi)
        c.stroke()
    elif face == "confused":
        c.move_to(mx - 0.04 * Hp, my + 0.01 * Hp)
        c.curve_to(mx - 0.01 * Hp, my - 0.02 * Hp, mx + 0.01 * Hp, my + 0.03 * Hp, mx + 0.04 * Hp, my)
        c.stroke()
    else:
        c.move_to(mx - 0.03 * Hp, my)
        c.line_to(mx + 0.03 * Hp, my)
        c.stroke()
    mark = a.get("mark")
    if mark:
        mk = a.get("mark_k", 1.0)
        for j, ch in enumerate(mark if mark != "?" else "??"):
            ox = (j - 0.5) * 0.22 * Hp if len(mark if mark != "?" else "??") > 1 else 0
            yy = hy - hr - 0.2 * Hp - 0.04 * Hp * math.sin(t * 5 + j)
            size = Hp * 0.24 * back_out(clamp(mk))
            if size > 1:
                text(c, ch, hx + ox, yy, size, fill=GOLD if ch == "!" else WHITE, stroke=INK, sw=size * 0.16)
    c.restore()


def cart(c, cam, a):
    """A shopping cart rolling in front of its shopper, holding what was picked."""
    if not a.get("cart") or a["alpha"] <= 0:
        return
    ax, ay = a["x"], a["y"]
    # the cart sits 0.55 units ahead along the facing direction on screen (dir +1: screen right = +x -y)
    off = 0.75 * a["dir"]
    x, y = ax + off * 0.7, ay - off * 0.7
    w = d = 0.62
    base = (0.80, 0.82, 0.86)
    c.save()
    iso_box(c, cam, x - w / 2, y - d / 2, w, d, 0.5, base, z=0.12, lw=cam.u * 0.03)
    for (px, py) in ((x - w / 2, y + d / 2), (x + w / 2, y + d / 2), (x + w / 2, y - d / 2)):
        qx, qy = cam.p(px, py, 0.05)
        c.arc(qx, qy, cam.u * 0.06, 0, 2 * math.pi)
        c.set_source_rgb(*INK)
        c.fill()
    for i, it in enumerate(a.get("items", [])):
        k = clamp(it[1])
        zz = 0.62 + 0.12 * (i // 3) + (1 - ease_out(k)) * 1.2
        ii = i % 3
        iso_box(c, cam, x - w / 2 + 0.05 + ii * 0.18, y - d / 2 + 0.14, 0.16, 0.28, 0.15, col(it[0]), z=zz,
                lw=cam.u * 0.02)
    c.restore()


# ------------------------------------------------------------------ timing and state

def _words(st):
    sc = st.sc
    if sc.get("_words") is None:
        sc["_words"] = sync.word_times(sc.get("lines", []), st.sstart, sc.get("sdur") or [1.5] * len(st.sstart))
    return sc["_words"]


def when(st, ev):
    if "at" in ev:
        return float(ev["at"])
    say = ev.get("say", "")
    hit = sync.spoken_at(say, _words(st)) if say and sync.keys(say) else None
    if say and hit is None:                  # a short word the text matcher ignores ("why", "so"): exact match
        want = say.lower().strip(".,!?;:'\"")
        for w, t in _words(st):
            if w.lower().strip(".,!?;:'\"") == want:
                hit = (t, w)
                break
    if say and hit is None:
        raise ValueError(f"l_iso beat says {say!r} but scene lines never say it")
    t = (hit[0] - LAND) if hit else st.sstart[0] + 0.3
    return max(0.0, t)


def path_len(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def along(pts, s):
    """Point at distance s along a polyline, and its direction."""
    for a, b in zip(pts, pts[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if s <= L or b is pts[-1]:
            k = clamp(s / L) if L else 1.0
            return (lerp(a[0], b[0], k), lerp(a[1], b[1], k)), (b[0] - a[0], b[1] - a[1])
        s -= L
    return tuple(pts[-1]), (1, 0)


def screen_dir(dx, dy):
    sx = dx - dy
    return 1 if sx >= 0 else -1


def new_state(world):
    acts = {}
    for k, a in (world.get("actors") or {}).items():
        acts[k] = dict(a, x=a["x"], y=a["y"], dir=a.get("dir", 1), walk=0.0, phase=0.0, face="neutral",
                       alpha=0.0 if a.get("hidden") else 1.0, items=[], reach=0.0, shrug=0.0, squash=0.0,
                       mark="", mark_k=0.0)
    return {"actors": acts, "notes": [], "trails": [], "coins": [], "glow": {}, "crowds": {}, "pops": [], "xmarks": [], "ticker": None}


def apply(state, ev, t0, t, scene_end, st=None, prior=False):
    """Apply one event at local time t (t0 = its start). prior=True: it already finished in an earlier scene."""
    kind = ev.get("do") or ev.get("kind")
    A = state["actors"]
    el = 99.0 if prior else t - t0
    if el < 0:
        return
    a = A.get(ev.get("who", ""))
    if kind == "walk" and a is not None:
        pts = [[a["x"], a["y"]]] + [list(p) for p in ev["path"]]
        L = path_len(pts)
        dur = ev.get("dur") or L / ev.get("speed", WALK_SPEED)
        if not prior:
            dur = max(0.4, min(dur, scene_end - t0 - 0.15))
        k = clamp(el / dur) if dur else 1.0
        (x, y), (dx, dy) = along(pts, L * ease_inout_walk(k))
        a["x"], a["y"] = x, y
        if k < 1:
            a["dir"] = screen_dir(dx, dy)
            a["walk"] = min(1.0, el / 0.15)
            a["phase"] = el * 9.0
            if st is not None:
                steps = int(el * 9.0 / math.pi)
                if steps != int(max(0, el - 1 / 30) * 9.0 / math.pi):
                    st.cues.append((st.t, "step"))
        else:
            a["walk"] = 0.0
            a["squash"] = max(0.0, 1 - (el - dur) / 0.25) if el - dur < 0.25 else 0.0
            a["dir"] = screen_dir(dx, dy) if dx or dy else a["dir"]
        if ev.get("trail"):
            state["trails"].append((pts, k if not prior else 1.0, ev.get("color", "red")))
    elif kind == "jog" and a is not None:              # runs on the spot (a treadmill), for "dur" seconds
        d = ev.get("dur", 99.0)
        on = prior and d >= 99 or (not prior and el < d)
        a["walk"] = 1.0 if on else 0.0
        a["phase"] = el * 11.0 if not prior else 0.0
        if ev.get("dir"):
            a["dir"] = ev["dir"]
    elif kind == "crowd":                              # a block of small people pops in, one by one
        state["crowds"][ev["id"]] = {"ev": ev, "p": 99.0 if prior else el, "leave": None, "dim": None}
        if st is not None and not prior and 0 < el < 1.2 and int(el * 8) != int(max(0, el - 1 / 30) * 8):
            st.cues.append((st.t, "pop"))
    elif kind == "dim":                                # all but the first "lit" of that crowd turn grey
        cr = state["crowds"].get(ev["id"])
        if cr is not None:
            cr["dim"] = 99.0 if prior else el
    elif kind == "leave":                              # that crowd turns and walks off, fading
        cr = state["crowds"].get(ev["id"])
        if cr is not None:
            cr["leave"] = 99.0 if prior else el
    elif kind == "face" and a is not None:
        a["dir"] = ev.get("dir", -a["dir"])
    elif kind == "emote" and a is not None:
        a["face"] = ev.get("face", a["face"])
        a["mark"] = ev.get("mark", "")
        a["mark_k"] = clamp(el / 0.3)
        if ev.get("shrug"):
            a["shrug"] = 0.0 if prior else math.sin(clamp(el / 1.1) * math.pi)
    elif kind == "pick" and a is not None:
        r = 0.0 if prior else math.sin(clamp(el / 0.6) * math.pi)
        a["reach"] = max(a["reach"], r)
        if el >= 0.35:
            a["items"].append([ev.get("color", "red"), 1.0 if prior else (el - 0.35) / 0.35])
            if not prior and el < 1.3:
                state["pops"].append((a, el - 0.35, ev.get("pop", "+1")))
        if st is not None and st.at(t0 + 0.6):
            st.cues.append((st.t, "boop"))
    elif kind == "enter" and a is not None:
        a["alpha"] = clamp(el / 0.35)
        if st is not None and st.at(t0):
            st.cues.append((st.t, "pop"))
    elif kind == "note":
        state["notes"] = [n for n in state["notes"] if n["text"] != ev["text"]]
        state["notes"].append({"text": ev["text"], "p": 1.0 if prior else clamp(el / 0.35), "ev": ev,
                               "strike": 0.0, "t0": t0, "prior": prior})
        if st is not None and st.at(t0):
            st.cues.append((st.t, "thunk" if ev.get("style") == "big" else "pop"))
    elif kind == "strike":
        for n in state["notes"]:
            if n["text"] == ev["on"]:
                n["strike"] = 1.0 if prior else clamp(el / 0.3)
        if st is not None and st.at(t0):
            st.cues.append((st.t, "slap"))
    elif kind == "coins":
        state["coins"].append((ev["path"], 99.0 if prior else el, ev.get("n", 14)))
        if st is not None and not prior and 0 < el < 2.2 and int(el * 6) != int(max(0, el - 1 / 30) * 6):
            st.cues.append((st.t, "coin"))
    elif kind == "xmark":                              # a red X on the floor (a way that is closed)
        state["xmarks"].append((ev["x"], ev["y"], 1.0 if prior else clamp(el / 0.3)))
        if st is not None and st.at(t0):
            st.cues.append((st.t, "slap"))
    elif kind == "ticker":                             # a year (or any count) running from a to b
        state["ticker"] = (ev, 99.0 if prior else el)
    elif kind == "glow":
        state["glow"][ev["id"]] = 1.0 if prior else clamp(el / 0.4)


def ease_inout_walk(k):
    """Walks start and stop gently (a person, not a robot)."""
    return k * k * (3 - 2 * k) * 0.35 + k * 0.65


# ------------------------------------------------------------------ the painter

def corner_logo(c):
    size = H * 0.020
    s = "UNSEEN LEDGER"
    e = text_size(c, s, size, "Black")
    x, y = W * 0.05, H * 0.035
    pw, ph = e.x_advance + size * 1.2, size * 1.8
    c.save()
    rrect(c, x, y, pw, ph, ph / 2)
    c.set_source_rgba(*INK, 0.78)
    c.fill()
    text(c, s, x + pw / 2, y + ph * 0.5 + size * 0.36, size, fill=GOLD, stroke=None, sw=0, weight="Black")
    c.restore()
    LY.add(c, "corner logo", "text", x, y, x + pw, y + ph)


def question(c, st, q):
    """The hook question, big at the top, landing on its words (rule 23)."""
    t0 = g.cue(st, q, 0.0)
    p = clamp((st.t - t0) / 0.3)
    if p <= 0:
        return
    lines, size = g.wrap2(c, q.replace(" ", "  "), H * 0.05, W * 0.80, "Black", H * 0.03)
    lines = [ln.replace("  ", " ") for ln in lines]
    y0 = H * 0.115
    k = back_out(p)
    c.save()
    c.translate(W * 0.5, y0)
    c.scale(k, k)
    for i, ln in enumerate(lines):
        text(c, ln.replace(" ", "  "), 0, i * size * 1.12 + size * 0.36, size, fill=WHITE, stroke=INK, sw=size * 0.18,
             weight="Black")
    c.restore()
    hgt = len(lines) * size * 1.12
    LY.add(c, "question", "text", W * 0.08, y0 - size * 0.6, W * 0.92, y0 + hgt, vis=p)


def draw_note(c, st, n):
    ev = n["ev"]
    style = ev.get("style", "note")
    bg = {"note": WHITE, "big": GOLD, "bad": (0.98, 0.93, 0.90), "answer": (0.10, 0.48, 0.30)}[style]
    fg = WHITE if style == "answer" else INK
    size = H * (0.05 if style in ("big", "answer") else 0.04)
    x, y = W * ev.get("sx", 0.5), H * ev.get("sy", 0.2)
    r = g.pop_pill(c, x, y, n["text"], n["p"], f"note {n['text']}", size=size, max_w=W * 0.78, bg=bg, fg=fg,
                   weight="Black")
    if r and n["strike"] > 0:
        pw, ph = r
        k = n["strike"]
        c.move_to(x - pw / 2 - size * 0.2, y + ph * 0.1)
        c.line_to(x - pw / 2 - size * 0.2 + (pw + size * 0.4) * k, y - ph * 0.1)
        c.set_source_rgb(*RED)
        c.set_line_width(size * 0.16)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.stroke()


def draw_trail(c, cam, pts, k, colr):
    L = path_len(pts)
    end = L * ease_inout_walk(k)
    s, step = 0.0, 0.32
    c.set_source_rgba(*col(colr), 0.85)
    while s < end:
        (x, y), _ = along(pts, s)
        px, py = cam.p(x, y, 0.01)
        c.save()
        c.translate(px, py)
        c.scale(1, 0.5)
        c.arc(0, 0, cam.u * 0.07, 0, 2 * math.pi)
        c.restore()
        c.fill()
        s += step


def draw_coins(c, cam, path, el, n, t):
    pts = [list(p) for p in path]
    L = path_len(pts)
    for i in range(n):
        k = clamp((el - i * 0.12) / 1.4)
        if k <= 0:
            continue
        (x, y), _ = along(pts, L * ease(k))
        hop = math.sin(k * math.pi) * 0.9
        pile = 0.0 if k < 1 else 0.08 * i
        px, py = cam.p(x + (0.05 * (i % 3) if k >= 1 else 0), y, 0.2 + hop + pile)
        r = cam.u * 0.16
        c.save()
        c.translate(px, py)
        c.scale(abs(math.cos(t * 6 + i)) * 0.6 + 0.4 if k < 1 else 1.0, 1)
        c.arc(0, 0, r, 0, 2 * math.pi)
        c.set_source_rgb(*GOLD)
        c.fill_preserve()
        c.set_source_rgb(*INK)
        c.set_line_width(cam.u * 0.03)
        c.stroke()
        c.restore()
        if k >= 1:
            text(c, "$", px, py + r * 0.4, r * 1.1, fill=(0.75, 0.52, 0.05), stroke=None, sw=0)


SHIRTS = ("purple", "yellow", "teal", "red", "orange", "green", "blue", "pink")
HAIRS = ("brown", "black", "blond", "brown", "black")
SKINS = ("skin1", "skin2", "skin3")


def crowd_people(cr, t):
    """The crowd's people as actor dicts (small, varied, staggered pop-in; walking off when told to leave)."""
    ev = cr["ev"]
    cols, rows, gap = ev.get("cols", 6), ev.get("rows", 4), ev.get("gap", 0.55)
    out = []
    n = cols * rows
    for i in range(n):
        r, q = divmod(i, cols)
        k = clamp((cr["p"] - i * (1.0 / n)) / 0.25)
        a = {"x": ev["x"] + q * gap + (0.12 if r % 2 else 0), "y": ev["y"] + r * gap, "dir": ev.get("dir", -1),
             "walk": 0.0, "phase": 0.0, "face": ev.get("face", "neutral"), "alpha": k, "scale": ev.get("scale", 0.5),
             "shirt": SHIRTS[(i * 3) % len(SHIRTS)], "hair": HAIRS[i % len(HAIRS)], "skin": SKINS[(i * 2) % 3],
             "mark": "", "reach": 0.0}
        lit = ev.get("lit") if cr.get("dim") is not None else None
        if lit is not None and i >= lit and clamp(cr["dim"] / 0.4) > (i % 7) / 7.0:                 # the ones who don't fit / don't come: greyed out
            a.update(shirt=(0.74, 0.74, 0.78), hair=(0.62, 0.62, 0.66), skin=(0.86, 0.86, 0.88))
        if lit is not None and i < lit and cr["leave"] is not None:
            out.append(a)
            continue
        if cr["leave"] is not None:
            lv = cr["leave"] - (i % cols) * 0.05
            if lv > 0:
                dx, dy = ev.get("leave_dir", [0, 1])
                if ev.get("leave_to"):                   # walk to a spot (home) and stay there
                    tx, ty = ev["leave_to"]
                    tx, ty = tx + (q % 3) * 0.5, ty + (i // 3 % 3) * 0.5
                    k2 = ease(clamp(lv / 1.6))
                    a.update(x=lerp(a["x"], tx, k2), y=lerp(a["y"], ty, k2), walk=1.0 if lv < 1.6 else 0.0,
                             phase=lv * 9, dir=screen_dir(tx - a["x"], ty - a["y"]))
                    out.append(a)
                    continue
                m = min(lv, 1.6) * 1.6
                a.update(x=a["x"] + dx * m, y=a["y"] + dy * m, walk=1.0 if lv < 1.6 else 0.0, phase=lv * 9,
                         dir=screen_dir(dx, dy), alpha=k * clamp(1 - (lv - 0.8) / 0.8))
        out.append(a)
    return out


@g.checked
def l_iso(c, st):
    sc = st.sc
    world = sc["_world"]
    state = new_state(world)
    for ev in sc.get("_prior", []):                    # earlier scenes, at their end state
        apply(state, ev, 0, 0, 0, prior=True)
    state["notes"] = [n for n in state["notes"] if n["ev"].get("keep")]
    state["ticker"], state["pops"], state["xmarks"] = None, [], []   # these belong to their own scene
    timed = sorted(((when(st, ev), ev) for ev in sc.get("beats", [])), key=lambda p: p[0])
    for ev in sc.get("beats", []):                     # every text is logged against its word (rule 23)
        if (ev.get("do") or ev.get("kind")) == "note":
            g.cue(st, ev["text"], when(st, ev))
    moves = [(t0, ev) for t0, ev in timed if (ev.get("do") or ev.get("kind")) == "cam"]
    for t0, ev in timed:
        if (ev.get("do") or ev.get("kind")) != "cam":
            apply(state, ev, t0, st.t, st.dur, st=st)
    cam = cam_at(st, sc.get("_prev_cam") or [6, 6, 1], sc["cam"], moves, state)
    floor(c, cam, world)
    for pts, k, colr in state["trails"]:
        draw_trail(c, cam, pts, k, colr)
    for pr in world.get("props", []):
        if pr.get("kind") == "arrow":
            prop(c, cam, pr)
    items = []
    for pr in world.get("props", []):
        if pr.get("kind") != "arrow":
            items.append((pr["x"] + pr.get("w", 1) + pr["y"] + pr.get("d", 1) - 0.4, "prop", pr))
    for name, a in state["actors"].items():
        items.append((a["x"] + a["y"] + 0.5, "actor", a))
    for cr in state["crowds"].values():
        for a in crowd_people(cr, st.T):
            if a["alpha"] > 0:
                items.append((a["x"] + a["y"] + 0.5, "actor", a))
    for _, kind, obj in sorted(items, key=lambda p: p[0]):
        if kind == "prop":
            prop(c, cam, obj, glow=state["glow"].get(obj.get("id"), 0.0) * (0.6 + 0.4 * math.sin(st.T * 4)))
        else:
            if obj["dir"] < 0:
                cart(c, cam, obj)
                person(c, cam, obj, st.T)
            else:
                person(c, cam, obj, st.T)
                cart(c, cam, obj)
    for path, el, n in state["coins"]:
        draw_coins(c, cam, path, el, n, st.T)
    for x, y, k in state["xmarks"]:
        px, py = cam.p(x, y, 0.05)
        r = cam.u * 0.45 * back_out(k)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        for lw, colr in ((r * 0.5, WHITE), (r * 0.3, RED)):
            c.set_source_rgb(*colr)
            c.set_line_width(lw)
            c.move_to(px - r, py - r * 0.5)
            c.line_to(px + r, py + r * 0.5)
            c.move_to(px + r, py - r * 0.5)
            c.line_to(px - r, py + r * 0.5)
            c.stroke()
    for a, el, label in state["pops"]:
        if 0 <= el < 0.95:
            off = 0.75 * a["dir"]
            px, py = cam.p(a["x"] + off * 0.7, a["y"] - off * 0.7, 1.0 + el * 0.9)
            size = cam.u * 0.42
            text(c, label, px, py, size, fill=GOLD, stroke=INK, sw=size * 0.18,
                 alpha=clamp(1 - (el - 0.6) / 0.35))
    if state["ticker"]:
        ev, el = state["ticker"]
        a0, a1, d = ev["from"], ev["to"], ev.get("dur", 2.0)
        v = int(round(lerp(a0, a1, ease(clamp(el / d)))))
        size = H * 0.06
        text(c, ev.get("fmt", "{}").format(v), W * ev.get("sx", 0.5), H * ev.get("sy", 0.29), size, fill=WHITE, stroke=INK, sw=size * 0.2)
        LY.add(c, "ticker", "text", W * 0.3, H * ev.get("sy", 0.29) - size, W * 0.7, H * ev.get("sy", 0.29) + size * 0.2)
    corner_logo(c)
    if sc.get("q"):
        question(c, st, sc["q"])
    for n in state["notes"]:
        draw_note(c, st, n)


def visual_texts(sc):
    out = [sc.get("q")] if sc.get("q") else []
    out += [ev["text"] for ev in sc.get("beats", []) if (ev.get("do") or ev.get("kind")) == "note"]
    return out


def prepare_scenes(script):
    """Give every l_iso scene the world, the earlier scenes' beats, and the previous scene's framing."""
    world = script.get("world")
    prior, prev_cam = [], None
    for sc in script["scenes"]:
        if sc.get("painter") != "l_iso":
            continue
        if not world:
            raise ValueError("l_iso needs a script-level \"world\"")
        if not sc.get("cam"):
            raise ValueError("l_iso scene needs \"cam\": [x, y, zoom]")
        said = {w.lower().strip(".,!?;:'\"") for w, _ in
                sync.word_times(sc.get("lines", []), [0.0] * len(sc.get("lines", [])), [1.0] * len(sc.get("lines", [])))}
        for ev in sc.get("beats", []):
            if ev.get("say") and ev["say"].lower().strip(".,!?;:'\"") not in said and not sync.keys(ev["say"]):
                raise ValueError(f"l_iso: beat word {ev['say']!r} is not in its scene's lines")
        sc["_world"] = world
        sc["_prior"] = list(prior)
        state = new_state(world)
        for ev in prior:
            apply(state, ev, 0, 0, 0, prior=True)
        here = sc["cam"]
        if isinstance(here, dict):
            here = cam_target(here, list(prev_cam or [6, 6, 1]), state)
        sc["_prev_cam"] = prev_cam or here
        prior += [ev for ev in sc.get("beats", []) if (ev.get("do") or ev.get("kind")) != "cam"]
        state = new_state(world)
        for ev in prior:
            apply(state, ev, 0, 0, 0, prior=True)
        last = here
        for ev in sc.get("beats", []):
            if (ev.get("do") or ev.get("kind")) == "cam":
                last = cam_target(ev, last, state)
        prev_cam = last
