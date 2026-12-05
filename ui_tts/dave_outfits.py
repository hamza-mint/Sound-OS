"""Dave's outfits: mariachi, pharaoh and clown.

Same style as Dave himself: flat colors, soft shapes, no outlines, a little shine. Each outfit is
drawn in up to three layers, so it sits on him the right way round:

    back   behind his head (the clown's wig)
    body   on his body, over his arms (the poncho, the collar, the clown suit)
    front  on his head, over his face (sombrero, headdress, clown nose)

No Qt in here: everything is drawn with the same "pen" as the rest of Dave. To add an outfit, write
three small functions like the ones below, add its name to OUTFITS and fill in the tables at the end.
"""

import math

# ---------- colors ----------
STRAW = (236, 196, 98)
STRAW_DARK = (196, 150, 62)
STRAW_LIGHT = (250, 224, 150)
RED = (214, 58, 54)
RED_DARK = (160, 36, 40)
GOLD = (246, 198, 66)
GOLD_DARK = (204, 148, 36)
CREAM = (250, 240, 214)
TEAL = (38, 168, 160)
BLUE = (44, 94, 176)
TURQ = (70, 200, 192)
CLOWN_RED = (236, 52, 46)
CLOWN_YELLOW = (252, 208, 52)
CLOWN_BLUE = (62, 132, 232)
CLOWN_GREEN = (74, 196, 112)
CLOWN_PINK = (244, 120, 170)
WHITE = (255, 255, 255)

SANTA_RED = (212, 36, 48)
SANTA_RED_DARK = (150, 22, 36)
FUR = (252, 250, 246)
FUR_SHADE = (222, 224, 232)
BELT_BLACK = (36, 32, 40)
TAN = (204, 172, 122)
TAN_DARK = (150, 118, 80)
TAN_LIGHT = (224, 194, 146)
BROWN = (96, 66, 42)
SILVER = (206, 210, 220)
FEDORA = (66, 68, 80)
FEDORA_DARK = (34, 35, 42)
FEDORA_LIGHT = (96, 98, 112)
NAVY = (32, 48, 98)
NAVY_DARK = (18, 28, 64)
NAVY_LIGHT = (52, 74, 138)
SHIRT = (248, 248, 252)
SHIRT_SHADE = (214, 218, 232)
TIE = (216, 40, 54)
TIE_DARK = (152, 24, 38)
BLK = (30, 31, 37)
BLK_SHADE = (13, 13, 17)
BLK_LIGHT = (52, 54, 64)
BLK_SHEEN = (74, 77, 90)
BEARD = (44, 31, 27)
BEARD_LIGHT = (96, 72, 60)


def _arc(cx, cy, rx, ry, a0, a1, n=28):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
             cy + ry * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def _puff(pen, cx, cy, r, color):
    """A round flat blob with a little shine, the building block of the wig."""
    pen.ell(cx, cy, r, r, color)
    pen.ell(cx - r * 0.35, cy - r * 0.38, r * 0.38, r * 0.3, WHITE + (85,), rot=-0.6)


def _dome_band(cx, cy, rx, ry, y0, y1, n=7):
    """A horizontal slice (y0 < y1 <= cy) of the top half of an ellipse, as a polygon."""
    left, right = [], []
    for i in range(n + 1):
        y = y0 + (y1 - y0) * i / n
        w = rx * math.sqrt(max(0.0, 1 - ((y - cy) / ry) ** 2))
        left.append((cx - w, y))
        right.append((cx + w, y))
    return left + right[::-1]


# =====================================================================
#  MARIACHI: sombrero + poncho
# =====================================================================
def _rot(pts, a, ox=0.0, oy=-48.0):
    """Turn points by angle a around (ox, oy): used to tip the sombrero to one side."""
    c, s = math.cos(a), math.sin(a)
    return [(ox + (x - ox) * c - (y - oy) * s, oy + (x - ox) * s + (y - oy) * c) for x, y in pts]


def _ell_pts(cx, cy, rx, ry, n=40):
    return _arc(cx, cy, rx, ry, 0, 2 * math.pi, n)


def mariachi_body(pen, body, body2, t, arms=None):
    """The poncho: a cloth that sits on his shoulders, slopes out over his arms, hangs in a point at
    the front and has a neck opening and a fringe. His hands come out from underneath."""
    SIDE = 64                                         # half width at the shoulders
    def top(dx):                                      # the shoulder line: from the neck out over the arm
        dx = abs(dx)
        return 186 if dx <= 20 else 186 + 22 * (min(dx, SIDE) - 20) / (SIDE - 20)
    def hem(dx):                                      # the bottom edge: a point at the front, higher at the sides
        return 244 - 31 * min(abs(dx), SIDE) / SIDE

    xs = [-SIDE + 4 * i for i in range(int(2 * SIDE / 4) + 1)]
    def band(o0, o1, col):                            # a stripe that follows the hem, o0..o1 above it
        up = [(210 + x, max(top(x), hem(x) - o1)) for x in xs]
        dn = [(210 + x, max(top(x), hem(x) - o0)) for x in reversed(xs)]
        pen.poly(up + dn, col)

    band(0, 120, RED)                                  # the cloth
    band(0, 5, TEAL)
    band(5, 7, CREAM)
    band(13, 15, CREAM)
    band(15, 21, GOLD)
    band(21, 23, CREAM)
    for x in range(-56, 57, 14):                       # little diamonds on the red stripe
        cy = hem(x) - 10
        pen.poly([(210 + x, cy - 3.6), (210 + x + 3.4, cy), (210 + x, cy + 3.6), (210 + x - 3.4, cy)], CREAM)
    # fringe along the hem
    for x in range(-SIDE, SIDE + 1, 6):
        y = hem(x)
        pen.stroke([(210 + x, y), (210 + x * 1.03, y + 7)], 3.2, CREAM if (x // 6) % 2 else RED_DARK)
    # neck opening with a trim
    pen.poly([(197, 186), (223, 186), (210, 207)], body)
    pen.stroke([(196, 187), (210, 208), (224, 187)], 3.2, GOLD)


def mariachi_front(pen, body, body2, t):
    """The sombrero: a tall crown on a wide brim whose edges curl up, tipped to one side.
    The top of the crown is at about y = -92 (see HAT_TOP)."""
    A = -0.09                                          # how far the hat is tipped

    def P(pts):
        return _rot(pts, A)

    def lower(x):                                      # front edge of the brim: lowest in the middle, curling up
        return -35 - 29 * (abs(x) / 100) ** 2.2

    def back(x):                                       # far edge of the brim
        return -60 - 5 * (abs(x) / 100) ** 2

    xs = [-100 + 5 * i for i in range(41)]
    front = [(x, lower(x)) for x in xs]
    rear = [(x, back(x)) for x in reversed(xs)]
    # the brim: a shallow bowl. Its thickness first, then the top side, then the shade near the crown
    pen.poly(P([(x, y + 4.5) for x, y in front] + rear), STRAW_DARK)
    pen.poly(P(front + rear), STRAW)
    inner = [(x * 0.62, back(x * 0.62) + 4 + 0.35 * (lower(x * 0.62) - back(x * 0.62))) for x in xs]
    inner_f = [(x * 0.62, lower(x * 0.62) - 5 - 2 * (abs(x) / 100)) for x in reversed(xs)]
    pen.poly(P(inner + inner_f), STRAW_DARK)           # the inside of the bowl, in shade
    pen.stroke(P([(x, lower(x) - 1.2) for x in xs]), 2.6, GOLD)              # gold edging on the front rim
    for x in range(-84, 85, 14):                                             # small studs along the rim
        pen.ell(*P([(x, lower(x) - 6.4)])[0], 1.7, 1.7, RED)
    # the crown: tall, slightly narrower at the top, with a rounded tip
    def w(y):                                         # half width of the crown at height y
        return 40 - (-45 - y) * 0.3226
    crown = ([(-40, -45), (-30, -76)] + _arc(0, -76, 30, 16, math.pi, 2 * math.pi, 22) +
             [(30, -76), (40, -45), (22, -41.5), (0, -40.5), (-22, -41.5)])
    pen.poly(P(crown), STRAW)
    pen.poly(P([(-w(-48), -48), (w(-48), -48), (w(-58.5), -58.5), (-w(-58.5), -58.5)]), RED)     # hat band
    pen.poly(P([(-w(-48), -48), (w(-48), -48), (w(-49.6), -49.6), (-w(-49.6), -49.6)]), RED_DARK)
    for i in range(-3, 4):
        x = i * 9.4
        pen.ell(*P([(x, -53.2)])[0], 2.3, 2.3, GOLD)
    pen.stroke(P([(-w(-60), -60), (w(-60), -60)]), 1.8, GOLD)
    pen.ell(*P([(-12, -83)])[0], 9.5, 4.6, STRAW_LIGHT + (210,), rot=-0.45 + A)      # shine


# =====================================================================
# =====================================================================
#  PHARAOH: striped headdress, cobra and broad collar
# =====================================================================
def pharaoh_body(pen, body, body2, t, arms=None):
    """The broad collar: bands of gold, blue and turquoise around his neck."""
    layers = [(46, 28, GOLD), (40, 23, BLUE), (34, 18, TURQ), (28, 13, GOLD), (22, 8, body)]
    for rx, ry, col in layers:
        pen.poly(_arc(210, 194, rx, ry, 0, math.pi, 30), col)
    for i in range(7):                                                              # little beads
        a = math.pi * (0.1 + 0.8 * i / 6)
        pen.ell(210 + 43 * math.cos(a), 194 + 25.5 * math.sin(a), 2.1, 2.1, GOLD_DARK)


def pharaoh_front(pen, body, body2, t):
    """The headdress: a striped cap, two striped cloths beside his face and a cobra. Top at y = -59."""
    # side cloths (drawn first so the cap sits on top of them)
    def xi(y):
        return 50 + (y + 33) * 0.03
    def xo(y):
        return 70 + (y + 33) * 0.11
    for k, (ya, yb) in enumerate([(-33 + 8 * i, -33 + 8 * i + 8) for i in range(12)]):
        col = GOLD if k % 2 == 0 else BLUE
        for sg in (-1, 1):
            pen.poly([(sg * xi(ya), ya), (sg * xo(ya), ya), (sg * xo(yb), yb), (sg * xi(yb), yb)], col)
    # cap: horizontal stripes on a dome
    edges = [-59 + 5.2 * i for i in range(6)] + [-33]
    for k in range(len(edges) - 1):
        pen.poly(_dome_band(0, -33, 64, 26, edges[k], edges[k + 1]), GOLD if k % 2 == 0 else BLUE)
    pen.rrect(-64, -38.5, 64, -30, 3.2, GOLD)                                       # forehead band
    pen.rrect(-64, -35.6, 64, -33.2, 1.0, GOLD_DARK)
    pen.ell(-30, -52, 14, 3.6, WHITE + (90,), rot=-0.25)                            # shine
    # cobra on the forehead
    pen.ell(0, -41, 5.6, 9.5, GOLD_DARK)
    pen.ell(0, -42, 4.0, 7.8, (58, 170, 102))
    pen.ell(0, -47.5, 3.3, 3.3, GOLD)
    pen.ell(0, -47, 1.1, 1.1, RED_DARK)


# =====================================================================
#  CLOWN: rainbow wig, red nose, ruffle collar and a spotty suit
# =====================================================================
def clown_back(pen, body, body2, t):
    """The wig, behind his head."""
    wig = [(-69, -22, 22, CLOWN_RED), (-75, 11, 19, CLOWN_YELLOW), (-63, 33, 14, CLOWN_BLUE),
           (69, -22, 22, CLOWN_BLUE), (75, 11, 19, CLOWN_GREEN), (63, 33, 14, CLOWN_PINK),
           (-32, -56, 19, CLOWN_YELLOW), (32, -56, 19, CLOWN_GREEN), (0, -62, 17, CLOWN_RED)]
    for cx, cy, r, col in wig:
        _puff(pen, cx, cy, r, col)


def clown_body(pen, body, body2, t, arms=None):
    """The spotty suit and the ruffle collar."""
    pen.ell(210, 207, 40, 32, CLOWN_YELLOW)
    for cx, cy, r, col in [(188, 216, 5.5, CLOWN_RED), (232, 216, 5.5, CLOWN_BLUE), (197, 232, 5, CLOWN_BLUE),
                           (223, 232, 5, CLOWN_RED), (176, 202, 4.5, CLOWN_GREEN), (244, 202, 4.5, CLOWN_GREEN)]:
        pen.ell(cx, cy, r, r, col)
    for i in range(9):                                                              # ruffle
        a = math.pi * i / 8
        cx, cy = 210 + 35 * math.cos(a), 191 + 13 * math.sin(a)
        pen.ell(cx, cy, 9, 9, WHITE if i % 2 == 0 else (214, 232, 255))


def clown_front(pen, body, body2, t):
    """Red nose and round red cheeks."""
    for sg in (-1, 1):
        pen.ell(sg * 38, 12, 8.8, 6.4, CLOWN_RED + (215,))
    pen.ell(0, 2, 6.2, 6.2, CLOWN_RED)
    pen.ell(-2, 0, 2.0, 1.7, WHITE + (190,))



# =====================================================================
#  helpers for coats
# =====================================================================
def _sleeves(pen, arms, color, cuff, cuff_w=17.5, w=16.8):
    """Sleeves over his arms, ending in a cuff just before his hands. `arms` = where the hands are."""
    if not arms:
        return
    for sx, (hx, hy) in zip((178, 242), arms):
        sy = 204
        p1 = (sx + (hx - sx) * 0.78, sy + (hy - sy) * 0.78)
        p2 = (sx + (hx - sx) * 0.9, sy + (hy - sy) * 0.9)
        pen.stroke([(sx, sy), p1], w, color)
        pen.stroke([p1, p2], cuff_w, cuff)


def _coat(pen, color, shade):
    """The body of a coat or jacket, drawn like Dave's own body: a shaded one under a lighter one."""
    pen.ell(210, 210, 40, 33, shade)
    pen.ell(210, 207, 40, 32, color)


# =====================================================================
#  SANTA: hat, beard, red coat with a belt
# =====================================================================
def santa_body(pen, body, body2, t, arms=None):
    _coat(pen, SANTA_RED, SANTA_RED_DARK)
    _sleeves(pen, arms, SANTA_RED, FUR, cuff_w=19.5)
    # fur along the bottom edge of the coat
    pen.poly(_arc(210, 207, 40, 32, 0.16 * math.pi, 0.84 * math.pi, 20) +
             _arc(210, 202, 36, 25.5, 0.84 * math.pi, 0.16 * math.pi, 20), FUR)
    pen.rrect(172, 217, 248, 227, 3.2, BELT_BLACK)                       # belt
    pen.rrect(201, 214.5, 219, 229.5, 2.6, GOLD)                         # buckle
    pen.rrect(205.2, 218.5, 214.8, 225.5, 1.4, BELT_BLACK)
    pen.ell(210, 205, 2.3, 2.3, BELT_BLACK)                              # button
    for i in range(7):                                                   # fur collar
        cx = -36 + 12 * i
        pen.ell(210 + cx, 195 + cx * cx / 160, 8.6, 8.6, FUR)
    for i in range(5):
        cx = -24 + 12 * i
        pen.ell(210 + cx, 200 + cx * cx / 160, 5.2, 5.2, FUR_SHADE)


def santa_front(pen, body, body2, t):
    """A fluffy beard, and the red hat that flops over to one side. The hat's top is near y = -96."""
    # beard (drawn first so the hat's fur band can overlap its edge)
    for cx, cy, r in [(-54, 8, 10.5), (54, 8, 10.5), (-47, 24, 12.5), (47, 24, 12.5), (-34, 36, 14),
                      (34, 36, 14), (-17, 45, 15.5), (17, 45, 15.5), (0, 49, 16)]:
        pen.ell(cx, cy, r, r, FUR)
    for cx, cy, r in [(-24, 42, 6), (22, 44, 5), (0, 52, 5), (-40, 30, 5), (40, 31, 5)]:
        pen.ell(cx, cy, r, r, FUR_SHADE)
    # hat: a cone that bends over to the right, from a fur band
    P0, P1, P2 = (0.0, -52.0), (-6.0, -98.0), (76.0, -60.0)
    left, right = [], []
    n = 22
    for i in range(n + 1):
        u = i / n
        x = (1 - u) ** 2 * P0[0] + 2 * u * (1 - u) * P1[0] + u * u * P2[0]
        y = (1 - u) ** 2 * P0[1] + 2 * u * (1 - u) * P1[1] + u * u * P2[1]
        dx = 2 * (1 - u) * (P1[0] - P0[0]) + 2 * u * (P2[0] - P1[0])
        dy = 2 * (1 - u) * (P1[1] - P0[1]) + 2 * u * (P2[1] - P1[1])
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln, dx / ln
        w = 7 + 44 * (1 - u) ** 1.15
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    pen.poly(left + right[::-1], SANTA_RED)
    pen.ell(-24, -74, 10, 4.6, WHITE + (70,), rot=-0.85)                 # shine
    pen.rrect(-61, -62, 61, -41, 10, FUR)                                # fur band
    pen.rrect(-61, -48, 61, -41, 5, FUR_SHADE)
    pen.ell(P2[0], P2[1], 10.5, 10.5, FUR)                               # pompom
    pen.ell(P2[0] - 3.5, P2[1] - 3.8, 4, 3, WHITE + (160,), rot=-0.6)


# =====================================================================
#  NOIR: trench coat and fedora
# =====================================================================
def noir_body(pen, body, body2, t, arms=None):
    _coat(pen, TAN, TAN_DARK)
    _sleeves(pen, arms, TAN, BROWN, cuff_w=17.8)
    # white shirt and a thin black tie between the lapels
    pen.poly([(198, 190), (222, 190), (210, 216)], SHIRT)
    pen.ell(210, 197, 3.6, 3.2, BELT_BLACK)
    pen.poly([(207.6, 199), (212.4, 199), (213.6, 212), (210, 217), (206.4, 212)], BELT_BLACK)
    # the big collar, standing up
    pen.poly([(181, 193), (200, 186), (209, 214), (194, 216)], TAN_LIGHT)
    pen.poly([(239, 193), (220, 186), (211, 214), (226, 216)], TAN_LIGHT)
    pen.poly([(194, 216), (209, 214), (206, 210), (196, 208)], TAN_DARK)
    pen.poly([(226, 216), (211, 214), (214, 210), (224, 208)], TAN_DARK)
    pen.stroke([(183, 193), (195, 213)], 1.8, TAN_DARK)
    pen.stroke([(237, 193), (225, 213)], 1.8, TAN_DARK)
    # belt tied in a knot, buttons
    pen.rrect(172, 220, 248, 229, 2.8, BROWN)
    pen.rrect(203, 218.5, 217, 230.5, 2.0, SILVER)
    pen.rrect(206.4, 221.8, 213.6, 227.2, 1.2, BROWN)
    pen.poly([(226, 226), (233, 226), (235, 238), (228, 236.5)], BROWN)
    pen.ell(226, 224.5, 4.8, 3.9, BROWN)
    for x in (196, 224):
        pen.ell(x, 233, 2.2, 2.2, TAN_DARK)


def noir_front(pen, body, body2, t):
    """The fedora: a dented crown with a dark band on a brim that tilts a little. Top is near y = -92."""
    A = 0.08
    def P(pts):
        return _rot(pts, A)
    pen.poly(P(_ell_pts(0, -43.5, 70, 11)), FEDORA_DARK)                  # underside / thickness of the brim
    pen.poly(P(_ell_pts(0, -47, 70, 11)), FEDORA)                         # brim
    pen.stroke(P(_arc(0, -47, 68.5, 9.6, 0.02 * math.pi, 0.98 * math.pi, 30)), 1.8, FEDORA_LIGHT)   # front edge shine
    pen.poly(P(_ell_pts(0, -48, 38, 6.4)), FEDORA_DARK + (140,))          # shade where the crown meets the brim
    crown = [(-34, -46), (-31, -74), (-23, -89), (-10, -92), (0, -85), (10, -92), (23, -89), (31, -74), (34, -46),
             (18, -42.5), (0, -41.5), (-18, -42.5)]
    pen.poly(P(crown), FEDORA)
    pen.poly(P([(-6.5, -91.5), (0, -85), (6.5, -91.5), (0, -88)]), FEDORA_DARK)         # the dent on top
    pen.poly(P([(-34.3, -46), (34.3, -46), (33.4, -58), (-33.4, -58)]), FEDORA_DARK)    # hat band
    pen.ell(*P([(-19, -76)])[0], 5, 11, FEDORA_LIGHT + (140,), rot=0.35 + A)            # shine on the crown


# =====================================================================
#  SUIT: navy suit, white shirt, red tie
# =====================================================================
def suit_body(pen, body, body2, t, arms=None):
    _coat(pen, NAVY, NAVY_DARK)
    _sleeves(pen, arms, NAVY, SHIRT, cuff_w=16.2, w=16.8)
    pen.poly([(196, 190), (224, 190), (210, 225)], SHIRT)                # white shirt
    pen.poly([(196, 190), (210, 200), (203, 207)], SHIRT_SHADE)          # collar
    pen.poly([(224, 190), (210, 200), (217, 207)], SHIRT_SHADE)
    pen.poly([(184, 192), (197, 189), (210, 225), (204, 229)], NAVY_LIGHT)    # lapels (mirror images)
    pen.poly([(236, 192), (223, 189), (210, 225), (216, 229)], NAVY_LIGHT)
    pen.stroke([(210, 227), (210, 238)], 1.4, NAVY_DARK)                 # where the jacket closes
    pen.ell(210, 199, 4.8, 4.2, TIE)                                     # tie
    pen.poly([(205.6, 201), (214.4, 201), (217, 214), (210, 224), (203, 214)], TIE)
    pen.poly([(210, 201), (214.4, 201), (217, 214), (210, 224)], TIE_DARK + (110,))
    pen.poly([(185, 217), (195, 215.5), (196, 220), (185, 221)], SHIRT)  # pocket square
    for y in (230.5, 235.5):                                             # buttons, centred on the middle line
        pen.ell(210, y, 2.1, 2.1, NAVY_LIGHT)


# =====================================================================
#  THE LEGEND: all-black suit with a mock-neck shirt, and a full beard
# =====================================================================
def legend_body(pen, body, body2, t, arms=None):
    _coat(pen, BLK, BLK_SHADE)
    _sleeves(pen, arms, BLK, BLK, cuff_w=17.0)
    pen.ell(184, 199, 9, 4.2, BLK_SHEEN + (120,), rot=0.5)                # light on the shoulders
    pen.ell(236, 199, 9, 4.2, BLK_SHEEN + (120,), rot=-0.5)
    # black shirt with a high mock neck, seen through the open jacket
    pen.poly([(198.5, 190), (221.5, 190), (220.5, 238), (199.5, 238)], (21, 22, 29))
    pen.rrect(197, 191, 223, 204, 5, (38, 40, 50))                        # the mock neck
    pen.stroke([(199.5, 203), (220.5, 203)], 1.2, (14, 15, 20))
    # belt with a small silver buckle
    pen.rrect(198.5, 223, 221.5, 231, 1.4, (8, 8, 10))
    pen.rrect(205.4, 221.8, 214.6, 232.2, 1.6, (190, 194, 204))
    pen.rrect(207.8, 224.4, 212.2, 229.6, 0.9, (30, 31, 36))
    # lapels (mirror images), jacket edges, pocket flap and buttons
    pen.poly([(185, 193), (197, 189), (201.5, 216), (193, 217)], BLK_LIGHT)
    pen.poly([(235, 193), (223, 189), (218.5, 216), (227, 217)], BLK_LIGHT)
    pen.stroke([(201.5, 216), (199.5, 238)], 1.6, BLK_SHADE)
    pen.stroke([(218.5, 216), (220.5, 238)], 1.6, BLK_SHADE)
    pen.rrect(176, 224, 189, 226.6, 1.0, BLK_SHADE)                       # pocket flap
    for y in (213, 227):                                                  # two buttons, one above the other
        pen.ell(194.5, y, 2.7, 2.7, BLK_LIGHT)
        pen.ell(194.5, y, 1.8, 1.8, BLK_SHADE)


def legend_front(pen, body, body2, t):
    """A full, neat beard that follows his jaw from sideburn to sideburn, and a short moustache."""
    # outer edge: down the side, around the chin and up the other side
    edge = [(-58, -14), (-59, 6), (-55, 23), (-46, 35), (-30, 43), (-12, 47), (0, 48), (12, 47), (30, 43), (46, 35),
            (55, 23), (59, 6), (58, -14)]
    # inner edge: along the lower part of his screen, a little inside it
    inner = [(51, -14), (51.5, 6), (47, 19), (36, 24.8), (20, 27.2), (0, 28), (-20, 27.2), (-36, 24.8), (-47, 19),
             (-51.5, 6), (-51, -14)]
    pen.poly(edge + inner, BEARD)
    for sg in (-1, 1):                                                    # hair texture, so it reads as a beard
        pen.stroke([(sg * 54, -4), (sg * 55, 8), (sg * 51.5, 20)], 1.5, BEARD_LIGHT)
        pen.stroke([(sg * 40, 33), (sg * 30, 37.5)], 1.5, BEARD_LIGHT)
        pen.stroke([(sg * 22, 38), (sg * 13, 41)], 1.5, BEARD_LIGHT)
        pen.stroke([(sg * 6, 34.5), (sg * 3, 38)], 1.4, BEARD_LIGHT)
    # moustache, above his mouth, and two strips down each side of his mouth that join it to the beard
    for sg in (-1, 1):
        pen.poly([(sg * 1.2, 8.0), (sg * 5.5, 6.8), (sg * 11, 8.4), (sg * 12, 11.0), (sg * 6, 10.4), (sg * 1.2, 11.2)], BEARD)
        pen.poly([(sg * 10.5, 8.6), (sg * 15.5, 9.8), (sg * 20.5, 16), (sg * 26, 29.5), (sg * 17.5, 30.5),
                  (sg * 14.4, 21.5), (sg * 12.9, 14.8), (sg * 10.0, 11.4)], BEARD)
        pen.stroke([(sg * 17, 14), (sg * 19.5, 22)], 1.3, BEARD_LIGHT)


# =====================================================================
#  The tables Dave reads
# =====================================================================
OUTFITS = ("none", "mariachi", "pharaoh", "clown", "santa", "noir", "suit", "legend")

BACK = {"clown": clown_back}
BODY = {"mariachi": mariachi_body, "pharaoh": pharaoh_body, "clown": clown_body,
        "santa": santa_body, "noir": noir_body, "suit": suit_body, "legend": legend_body}
FRONT = {"mariachi": mariachi_front, "pharaoh": pharaoh_front, "clown": clown_front,
         "santa": santa_front, "noir": noir_front, "legend": legend_front}

# Hats: where the top of the hat is (head drawing space). His antenna then comes out of the top of it.
HAT_TOP = {"mariachi": -92, "pharaoh": -59, "santa": -92, "noir": -92}
# ...and how far from the middle (the sombrero is tipped, so its tip is a little to the left)
HAT_X = {"mariachi": -4, "santa": 4, "noir": 3}

# Outfits that cover the glowing light on his chest (coats and the poncho do)
HIDES_CHEST = {"mariachi", "santa", "noir", "suit", "legend"}