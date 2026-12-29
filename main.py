#!/usr/bin/env python3
"""One image: a cat who definitely didn't touch the sofa.

Pure-stdlib cartoon renderer (no PIL, no assets, no network).
Draws at 2x and box-downsamples for anti-aliased edges, then writes
/output/entry.png (800x800) with a hand-rolled PNG encoder.
The gag is staged for thumbnail reading: big teal sofa on the left,
big orange cat sitting primly beside it on the right, wide innocent
eyes looking away -- while claw tears, bursting stuffing, a toppled
cushion, a cat-shaped dent, fur and paw prints tell the truth.
"""
import math
import os
import struct
import zlib

W = 800
SS = 2
IW = W * SS


def C(hexs):
    return bytes((int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16)))


WALL = C("#f3e2c7")
WALL2 = C("#ecd3ac")
FLOOR = C("#b5794e")
FLOOR2 = C("#a56a41")
RUG = C("#e0a83c")
RUG2 = C("#c98f2b")
TEAL = C("#1f7a78")
TEAL_D = C("#145c5e")
TEAL_L = C("#2e9791")
TEAL_XD = C("#0e4448")
CREAM = C("#fff6e3")
STUFF = C("#fdfaf0")
STUFF_S = C("#d9d2bd")
ORANGE = C("#f08a2e")
ORANGE_D = C("#c96a1c")
ORANGE_L = C("#ffb15e")
INK = C("#2b2118")
PINK = C("#f2a0a8")
WHITE = C("#ffffff")
RED = C("#c94f42")


class Canvas:
    def __init__(self):
        self.rows = [bytearray(WALL * IW) for _ in range(IW)]

    def span(self, y, x0, x1, col):
        if y < 0 or y >= IW:
            return
        x0 = max(0, int(x0))
        x1 = min(IW, int(x1))
        if x1 > x0:
            self.rows[y][x0 * 3:x1 * 3] = col * (x1 - x0)

    def rect(self, x0, y0, x1, y1, col):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self.span(y, x0 * SS, x1 * SS, col)

    def ellipse(self, cx, cy, rx, ry, col):
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            t = (yy / SS - cy) / ry
            if abs(t) >= 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span(yy, (cx - dx) * SS, (cx + dx) * SS, col)

    def rrect(self, x0, y0, x1, y1, r, col):
        for yy in range(int(y0 * SS), int(y1 * SS) + 1):
            y = yy / SS
            inset = 0.0
            if y < y0 + r:
                d = y0 + r - y
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            elif y > y1 - r:
                d = y - (y1 - r)
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            self.span(yy, (x0 + inset) * SS, (x1 - inset) * SS, col)

    def poly(self, pts, col):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            xs = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, xs[i] * SS, xs[i + 1] * SS, col)

    def line(self, x0, y0, x1, y1, w, col):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(2, int(dist / max(1.0, w * 0.4)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, w / 2, w / 2, col)

    def curve(self, pts, w, col):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], w, col)

    def arc(self, cx, cy, rx, ry, a0, a1, w, col):
        steps = 60
        prev = None
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], w, col)
            prev = p


def stuffing(cv, cx, cy, s):
    """A puff of sofa stuffing: shaded blobs with a pale top."""
    for dx, dy, r in [(-0.7, 0.25, 0.55), (0.0, -0.3, 0.75), (0.75, 0.2, 0.6),
                      (-0.25, 0.45, 0.6), (0.4, 0.5, 0.5)]:
        cv.ellipse(cx + dx * s, cy + dy * s + 3, r * s, r * s * 0.82, STUFF_S)
    for dx, dy, r in [(-0.7, 0.25, 0.55), (0.0, -0.3, 0.75), (0.75, 0.2, 0.6),
                      (-0.25, 0.45, 0.6), (0.4, 0.5, 0.5)]:
        cv.ellipse(cx + dx * s, cy + dy * s, r * s, r * s * 0.82, STUFF)


FRAY = C("#e8f3d8")   # pale torn-fabric rim: makes tears pop on teal


def claw_tear(cv, x, y, length, angle_deg, gap=17):
    """Three parallel tapered claw slashes, dark slit with stuffing inside.

    Each slash is a pointed lens shape (wide in the middle, sharp at both
    ends) so it reads as torn fabric at thumbnail size, not as a squiggle.
    Revision: a pale frayed rim is drawn outside the dark slit and the
    stuffing core is widened, so the tear contrasts with the teal fabric
    even when the whole image is shrunk to a thumbnail; short fray ticks
    stick out of the rim like pulled threads.
    """
    a = math.radians(angle_deg)
    px, py = math.cos(a), math.sin(a)
    qx, qy = -py, px
    for k, shrink in ((-1, 0.82), (0, 1.0), (1, 0.9)):
        ox, oy = x + qx * gap * k, y + qy * gap * k
        ln = length * shrink
        # fray ticks first, so the rim covers their roots
        for t in (0.22, 0.42, 0.62, 0.82):
            bx, by = ox + px * ln * t, oy + py * ln * t
            for sgn in (-1, 1):
                cv.line(bx, by, bx + qx * 13 * sgn - px * 4,
                        by + qy * 13 * sgn - py * 4, 2.6, FRAY)
        for half_w, col in ((9.5, FRAY), (7.0, TEAL_XD), (4.2, STUFF)):
            pts = []
            for i in range(9):                    # one edge, tip to tip
                t = i / 8
                w = half_w * math.sin(math.pi * t) ** 0.7
                pts.append((ox + px * ln * t + qx * w,
                            oy + py * ln * t + qy * w))
            for i in range(7, -1, -1):            # back along the other edge
                t = i / 8
                w = half_w * math.sin(math.pi * t) ** 0.7
                pts.append((ox + px * ln * t - qx * w,
                            oy + py * ln * t - qy * w))
            cv.poly(pts, col)


def fur_tuft(cv, x, y, s=1.0):
    for dx, dy in [(-9, 2), (-3, -5), (4, -4), (10, 3)]:
        cv.line(x, y, x + dx * s, y + dy * s, 3.2, ORANGE_L)


def paw_print(cv, x, y, s, col):
    cv.ellipse(x, y, 11 * s, 9 * s, col)
    for dx, dy in [(-13, -11), (-4.5, -15), (4.5, -15), (13, -11)]:
        cv.ellipse(x + dx * s, y + dy * s, 4.6 * s, 6 * s, col)


def draw():
    cv = Canvas()
    # --- room -------------------------------------------------------------
    cv.rect(0, 560, 800, 800, FLOOR)
    for i in range(6):
        cv.rect(0, 560 + i * 42, 800, 564 + i * 42, FLOOR2)
    cv.rect(0, 548, 800, 562, WALL2)              # skirting
    cv.ellipse(400, 712, 360, 74, RUG)            # rug
    cv.ellipse(400, 712, 322, 60, RUG2)
    cv.ellipse(400, 712, 288, 48, RUG)
    # crooked picture frame (someone has been climbing)
    cv.poly([(118, 92), (268, 66), (292, 196), (142, 224)], INK)
    cv.poly([(132, 104), (256, 82), (276, 188), (152, 210)], C("#bcd8d2"))
    cv.ellipse(205, 140, 34, 26, C("#f6c453"))    # little sun in the picture
    cv.poly([(140, 206), (205, 150), (272, 184)], TEAL)
    # hanging plant, one leaf torn off
    cv.line(700, 0, 700, 62, 4, INK)
    cv.poly([(664, 62), (736, 62), (722, 112), (678, 112)], RED)
    for ang in (-55, -25, 0, 28, 58):
        a = math.radians(ang - 90)
        cv.line(700, 66, 700 + 52 * math.cos(a), 66 + 52 * math.sin(a), 9, TEAL)
        cv.ellipse(700 + 56 * math.cos(a), 66 + 56 * math.sin(a), 13, 8, TEAL_L)
    cv.ellipse(648, 690, 16, 7, TEAL)             # fallen leaf

    # --- sofa -------------------------------------------------------------
    cv.ellipse(330, 668, 300, 30, C("#8a5a36"))   # shadow
    # back
    cv.rrect(66, 262, 566, 520, 46, TEAL_D)
    cv.rrect(82, 278, 550, 512, 40, TEAL)
    # back cushions
    cv.rrect(104, 296, 316, 486, 30, TEAL_L)
    cv.rrect(328, 296, 532, 486, 30, TEAL_L)
    cv.line(322, 306, 322, 480, 6, TEAL_D)
    # cat-shaped dent pressed into the left back cushion: a shallow
    # impression (mid-tone, stitched edge, fur inside), not a second cat
    DENT = C("#23807c")
    cv.ellipse(212, 432, 60, 50, DENT)
    cv.ellipse(212, 362, 38, 34, DENT)
    cv.poly([(182, 340), (188, 308), (206, 330)], DENT)
    cv.poly([(242, 340), (236, 308), (218, 330)], DENT)
    cv.arc(258, 456, 32, 20, -40, 130, 12, DENT)     # dent tail curl
    for ang in range(0, 360, 24):                    # dashed stitching
        a = math.radians(ang)
        cv.ellipse(212 + 66 * math.cos(a), 432 + 56 * math.sin(a), 3, 3, TEAL_D)
    # seat cushions (right one askew, sliding off)
    cv.rrect(96, 478, 322, 572, 26, TEAL)
    cv.poly([(330, 486), (540, 462), (552, 548), (340, 574)], TEAL)
    cv.poly([(330, 486), (540, 462), (544, 492), (334, 516)], TEAL_L)
    cv.line(110, 540, 308, 540, 5, TEAL_D)           # cushion front seams
    cv.line(348, 542, 540, 518, 5, TEAL_D)
    # base + arms
    cv.rrect(66, 540, 566, 652, 30, TEAL_D)
    cv.rrect(52, 408, 150, 656, 42, TEAL)
    cv.rrect(482, 408, 580, 656, 42, TEAL)
    cv.ellipse(101, 424, 49, 30, TEAL_L)
    cv.ellipse(531, 424, 49, 30, TEAL_L)
    cv.rect(96, 648, 122, 682, INK)
    cv.rect(508, 648, 534, 682, INK)
    # THE EVIDENCE: claw tears on the arm nearest the cat + back cushion
    claw_tear(cv, 498, 452, 86, 62)
    claw_tear(cv, 388, 318, 96, 55)
    claw_tear(cv, 128, 500, 70, 68, gap=14)
    stuffing(cv, 540, 522, 30)
    stuffing(cv, 452, 392, 24)
    stuffing(cv, 108, 566, 20)
    # loose thread trailing from the torn arm toward the cat
    cv.curve([(566, 540), (596, 566), (588, 596), (618, 618), (646, 612)],
             3.5, CREAM)
    # toppled cushion on the floor, stuffing spilling out
    cv.poly([(392, 622), (540, 596), (574, 672), (424, 700)], TEAL_D)
    cv.poly([(404, 630), (532, 606), (560, 664), (432, 688)], TEAL_L)
    claw_tear(cv, 452, 626, 62, 40, gap=13)
    stuffing(cv, 556, 688, 26)
    stuffing(cv, 420, 706, 18)
    # fur absolutely everywhere on the sofa
    for x, y in [(150, 330), (280, 460), (360, 350), (500, 320), (200, 530),
                 (430, 520), (120, 450), (520, 470), (310, 300), (240, 380)]:
        fur_tuft(cv, x, y)
    # paw prints marching from the sofa to the cat
    for x, y, s in [(560, 700, 0.9), (600, 722, 1.0), (640, 700, 0.9)]:
        paw_print(cv, x, y, s, C("#8a5a36"))

    # --- the cat: sitting primly beside it, innocence itself --------------
    cx = 672
    cv.ellipse(cx, 742, 104, 22, C("#8a5a36"))    # shadow
    # tail curled neatly around the front, striped
    cv.arc(cx, 700, 96, 44, 8, 172, 30, ORANGE)
    for ang in (28, 58, 88, 118, 148):
        a = math.radians(ang)
        x, y = cx + 96 * math.cos(a), 700 + 44 * math.sin(a)
        cv.line(x - 4, y - 13, x + 4, y + 13, 9, ORANGE_D)
    # body: upright pear
    cv.ellipse(cx, 612, 88, 118, INK)
    cv.ellipse(cx, 610, 82, 112, ORANGE)
    cv.ellipse(cx, 648, 46, 72, CREAM)            # chest
    for dy in (-52, -18, 22, 54):                # short side stripes
        cv.line(cx - 76, 610 + dy, cx - 52, 616 + dy, 8, ORANGE_D)
        cv.line(cx + 76, 610 + dy, cx + 52, 616 + dy, 8, ORANGE_D)
    # front legs pressed together, paws side by side like a choirboy
    cv.rrect(cx - 34, 606, cx - 4, 726, 14, ORANGE)
    cv.rrect(cx + 4, 606, cx + 34, 726, 14, ORANGE)
    cv.line(cx, 616, cx, 716, 5, ORANGE_D)
    cv.ellipse(cx - 19, 728, 22, 13, ORANGE_L)
    cv.ellipse(cx + 19, 728, 22, 13, ORANGE_L)
    for dx in (-26, -19, -12, 12, 19, 26):        # toe beans lines
        cv.line(cx + dx, 720, cx + dx, 732, 3, ORANGE_D)
    # a tuft of stuffing still stuck to the left paw (oops)
    stuffing(cv, cx - 30, 712, 11)
    # head
    cv.poly([(cx - 74, 452), (cx - 62, 356), (cx - 14, 420)], INK)
    cv.poly([(cx + 74, 452), (cx + 62, 356), (cx + 14, 420)], INK)
    cv.poly([(cx - 64, 442), (cx - 56, 378), (cx - 24, 422)], ORANGE)
    cv.poly([(cx + 64, 442), (cx + 56, 378), (cx + 24, 422)], ORANGE)
    cv.poly([(cx - 56, 430), (cx - 50, 396), (cx - 32, 424)], PINK)
    cv.poly([(cx + 56, 430), (cx + 50, 396), (cx + 32, 424)], PINK)
    cv.ellipse(cx, 472, 86, 78, INK)
    cv.ellipse(cx, 470, 80, 72, ORANGE)
    for dx in (-30, 0, 30):                      # forehead stripes
        cv.line(cx + dx, 402, cx + dx, 428, 8, ORANGE_D)
    cv.ellipse(cx, 508, 44, 32, CREAM)            # muzzle
    # huge innocent eyes, gazing up and AWAY from the sofa
    for ex in (cx - 36, cx + 36):
        cv.ellipse(ex, 464, 22, 26, WHITE)
        cv.ellipse(ex + 9, 450, 11, 14, INK)      # pupils up-right: elsewhere
        cv.ellipse(ex + 13, 444, 4.5, 5.5, WHITE)
        cv.arc(ex + 2, 428, 20, 12, 195, 345, 6, ORANGE_D)  # raised innocent brows
    cv.poly([(cx - 9, 496), (cx + 9, 496), (cx, 507)], PINK)   # nose
    cv.arc(cx - 11, 506, 11, 9, 15, 160, 4, INK)  # tiny prim mouth
    cv.arc(cx + 11, 506, 11, 9, 20, 165, 4, INK)
    cv.ellipse(cx - 58, 500, 15, 9, PINK)         # blush: butter wouldn't melt
    cv.ellipse(cx + 58, 500, 15, 9, PINK)
    for sgn in (-1, 1):                           # whiskers, perfectly tidy
        for dy, tilt in [(-8, -14), (2, 0), (12, 14)]:
            cv.line(cx + sgn * 34, 500 + dy, cx + sgn * 96, 500 + dy + tilt,
                    3.5, WHITE)
    # Revision evidence: a torn scrap of teal sofa fabric trapped under
    # the left paw, frayed edges out -- the suspect is literally sitting
    # on the proof. Drawn over the paws so it reads at thumbnail size.
    cv.poly([(cx - 58, 702), (cx - 8, 688), (cx + 4, 732), (cx - 42, 748)],
            TEAL_XD)
    cv.poly([(cx - 52, 704), (cx - 12, 694), (cx - 2, 728), (cx - 38, 740)],
            TEAL)
    for fx, fy in [(cx - 56, 700), (cx - 30, 692), (cx - 46, 744)]:
        cv.line(fx, fy, fx - 9, fy - 7, 3, FRAY)
    claw_tear(cv, cx - 40, 702, 38, 38, gap=11)
    stuffing(cv, cx - 14, 734, 10)
    # Two big nervous sweat drops: the face says innocent, the sweat
    # says otherwise. Bold blue on the cream wall for thumbnail contrast.
    for dx, dy, s in [(104, 428, 1.0), (94, 492, 0.68)]:
        cv.poly([(cx + dx, dy - 30 * s), (cx + dx - 13 * s, dy + 8 * s),
                 (cx + dx + 13 * s, dy + 8 * s)], C("#2e7fb8"))
        cv.ellipse(cx + dx, dy + 10 * s, 14 * s, 15 * s, C("#57b7e8"))
        cv.ellipse(cx + dx - 5 * s, dy + 4 * s, 4.5 * s, 7 * s, WHITE)
    # a sprung sofa spring boinging out of the seat cushion
    spring = [(452 + (14 if i % 2 else -14), 560 - i * 11) for i in range(6)]
    cv.curve([(452, 566)] + spring, 5, C("#9aa3a8"))
    cv.ellipse(466, 492, 9, 9, RED)              # its button, popped clean off
    # stuffing stuck on one ear -- the final giveaway
    stuffing(cv, cx + 58, 372, 13)
    # and a halo, worn at a very slight, very suspicious tilt
    cv.arc(cx - 6, 338, 44, 13, 0, 360, 7, C("#f6c453"))
    fur_tuft(cv, cx - 70, 640)
    return cv


def downsample(cv):
    out = []
    for y in range(W):
        r0, r1 = cv.rows[2 * y], cv.rows[2 * y + 1]
        row = bytearray(W * 3)
        for x in range(W):
            i = 6 * x
            j = 3 * x
            row[j] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3]) >> 2
            row[j + 1] = (r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4]) >> 2
            row[j + 2] = (r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5]) >> 2
        out.append(bytes(row))
    return out


def write_png(path, rows):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = "/output" if os.path.isdir("/output") else "."
    os.makedirs(out_dir, exist_ok=True)
    size = write_png(os.path.join(out_dir, "entry.png"), downsample(draw()))
    print(f"wrote entry.png {W}x{W} {size} bytes")


if __name__ == "__main__":
    main()
