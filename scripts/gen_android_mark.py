#!/usr/bin/env python3
"""The Roundtable mark as ONE even-odd path (no masks) for Android VectorDrawable.

Source of truth for the shape is frontend/public/icon.svg (mask-based). Android's
VectorDrawable can't express masks, so this script recomputes every knockout as
explicit boundary geometry — solving the circle/ellipse intersections numerically
and emitting exact arc segments, no polygon approximation. Outputs, in the CWD:
  single.svg                  render-check copy (same path, SVG wrapper)
  ic_launcher_foreground.xml  drop into roundtable-android res/drawable/
If the icon geometry ever changes, change it here AND in icon.svg/RoundtableMark.vue.

Even-odd parity plan (target: green where odd):
  table E .................. 1
  flank heads/bodies ....... disjoint from everything (bodies clipped to outside E)
  halo = (C∩E) + (T∩E) + (C∩T)   -- C = head halo circle, T = shoulder halo arc
      in C-only or T-only region: E+1 = 2 -> white
      in C∩T: E + C∩E + T∩E + C∩T = 4 -> white (the lens fixes the double-count)
  rim line ................. two 4-arc band segments clipped to OUTSIDE the halo
  front head ring .......... outer+inner circles (odd inside halo -> green ring)
  front body band .......... outer+inner tombstones (same)
"""
import math

EX, EY, ERX, ERY = 256.0, 326.0, 229.0, 89.0        # table ellipse E
RO_RX, RO_RY = 210.5, 81.5                          # rim outer offset ellipse
RI_RX, RI_RY = 197.5, 68.5                          # rim inner offset ellipse
HCX, HCY, HALO_R = 256.0, 266.0, 75.0               # head halo circle C
TCX, TCY, HALO_TR = 256.0, 436.0, 105.0             # shoulder halo circle T
HR, T_STROKE_R, T_W = 60.0, 90.0, 12.0              # front figure stroke geometry
BOTTOM = 645.0                                      # bleed clip

def bisect(f, lo, hi, n=90):
    flo = f(lo)
    for _ in range(n):
        mid = (lo + hi) / 2
        if (f(mid) > 0) == (flo > 0):
            lo, flo = mid, f(mid)
        else:
            hi = mid
    return (lo + hi) / 2

def in_ellipse(x, y, cx, cy, rx, ry):
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 - 1

def on_circle(cx, cy, r, phi):
    return (cx + r * math.cos(phi), cy + r * math.sin(phi))

def on_ell(t, rx, ry):
    return (EX + rx * math.cos(t), EY + ry * math.sin(t))

# --- halo junctions ---
# P1/P2: C crosses E (right/left of E's top).
phi_p = bisect(lambda p: in_ellipse(*on_circle(HCX, HCY, HALO_R, p), EX, EY, ERX, ERY),
               math.radians(-90), 0.0)
P1 = on_circle(HCX, HCY, HALO_R, phi_p)
P2 = (2 * EX - P1[0], P1[1])
# J1/J2: C crosses T (circle-circle, shared x-center).
dJ = TCY - HCY
aJ = (dJ * dJ - HALO_TR ** 2 + HALO_R ** 2) / (2 * dJ)
hJ = math.sqrt(HALO_R ** 2 - aJ * aJ)
J2 = (HCX + hJ, HCY + aJ)
J1 = (HCX - hJ, HCY + aJ)
# Q1/Q2: T crosses E (left/right of E's bottom).
phi_q = bisect(lambda p: in_ellipse(*on_circle(TCX, TCY, HALO_TR, p), EX, EY, ERX, ERY),
               math.radians(180), math.radians(250))
Q1 = on_circle(TCX, TCY, HALO_TR, phi_q)
Q2 = (2 * EX - Q1[0], Q1[1])

# --- rim band clipped to outside the halo ---
# Upper crossings: ring ellipses vs C; lower crossings: vs T. Solved on the
# ring-ellipse parameter, left side (t in (90°, 270°)), then mirrored.
def ell_cross(rx, ry, ccx, ccy, cr, lo_deg, hi_deg):
    t = bisect(lambda t: in_ellipse(*on_ell(t, rx, ry), ccx, ccy, cr, cr),
               math.radians(lo_deg), math.radians(hi_deg))
    return on_ell(t, rx, ry)

Uo = ell_cross(RO_RX, RO_RY, HCX, HCY, HALO_R, 180, 270)   # outer ellipse leaves C, upper-left
Ui = ell_cross(RI_RX, RI_RY, HCX, HCY, HALO_R, 180, 270)
Bo = ell_cross(RO_RX, RO_RY, TCX, TCY, HALO_TR, 180, 90)   # outer ellipse leaves T, lower-left
Bi = ell_cross(RI_RX, RI_RY, TCX, TCY, HALO_TR, 180, 90)

# Flank body verticals crossing E.
def e_upper_y(x):
    return EY - ERY * math.sqrt(max(0.0, 1 - ((x - EX) / ERX) ** 2))
yL_outer, yL_inner = e_upper_y(41), e_upper_y(177)

F = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")
def A(rx, ry, la, sw, p):
    return f"A{F(rx)} {F(ry)} 0 {la} {sw} {F(p[0])} {F(p[1])}"
def mirror(p):
    return (2 * EX - p[0], p[1])

sub = []
# Table ellipse.
sub.append(f"M{F(EX-ERX)} {F(EY)}" + A(ERX, ERY, 1, 1, (EX+ERX, EY)) + A(ERX, ERY, 1, 1, (EX-ERX, EY)) + "Z")
# Flank heads (tangent to shoulders: no overlap for even-odd).
for cx in (109.0, 403.0):
    sub.append(f"M{F(cx-45)} 107" + A(45, 45, 1, 1, (cx+45, 107)) + A(45, 45, 1, 1, (cx-45, 107)) + "Z")
# Flank bodies clipped to outside E (bottom edge rides E's upper boundary).
sub.append("M41 220" + A(68, 68, 0, 1, (177, 220)) + f"L177 {F(yL_inner)}"
           + A(ERX, ERY, 0, 0, (41, yL_outer)) + "Z")
sub.append("M471 220" + A(68, 68, 0, 0, (335, 220)) + f"L335 {F(yL_inner)}"
           + A(ERX, ERY, 0, 1, (471, yL_outer)) + "Z")
# Halo piece 1: C ∩ E — C's long lower arc, then E's short top arc back.
sub.append(f"M{F(P1[0])} {F(P1[1])}" + A(HALO_R, HALO_R, 1, 1, P2) + A(ERX, ERY, 0, 1, P1) + "Z")
# Halo piece 2: T ∩ E — shoulder arc over the apex, then E's bottom arc back.
sub.append(f"M{F(Q1[0])} {F(Q1[1])}" + A(HALO_TR, HALO_TR, 0, 1, Q2) + A(ERX, ERY, 0, 1, Q1) + "Z")
# Halo piece 3: C ∩ T lens (parity patch for the double-covered neck).
sub.append(f"M{F(J1[0])} {F(J1[1])}" + A(HALO_TR, HALO_TR, 0, 1, J2) + A(HALO_R, HALO_R, 0, 1, J1) + "Z")
# Rim band, left segment: outer ellipse down the left end, cap along T,
# inner ellipse back up, cap along C.
sub.append(f"M{F(Uo[0])} {F(Uo[1])}" + A(RO_RX, RO_RY, 0, 0, Bo)
           + A(HALO_TR, HALO_TR, 0, 0, Bi) + A(RI_RX, RI_RY, 0, 1, Ui)
           + A(HALO_R, HALO_R, 0, 0, Uo) + "Z")
# Rim band, right segment (mirror: sweeps flip).
sub.append(f"M{F(mirror(Uo)[0])} {F(mirror(Uo)[1])}" + A(RO_RX, RO_RY, 0, 1, mirror(Bo))
           + A(HALO_TR, HALO_TR, 0, 1, mirror(Bi)) + A(RI_RX, RI_RY, 0, 0, mirror(Ui))
           + A(HALO_R, HALO_R, 0, 1, mirror(Uo)) + "Z")
# Front head ring.
for r in (HR + T_W / 2, HR - T_W / 2):
    sub.append(f"M{F(HCX-r)} {F(HCY)}" + A(r, r, 1, 1, (HCX+r, HCY)) + A(r, r, 1, 1, (HCX-r, HCY)) + "Z")
# Front body band.
for r in (T_STROKE_R + T_W / 2, T_STROKE_R - T_W / 2):
    sub.append(f"M{F(TCX-r)} {F(BOTTOM)}L{F(TCX-r)} {F(TCY)}" + A(r, r, 0, 1, (TCX+r, TCY))
               + f"L{F(TCX+r)} {F(BOTTOM)}Z")

path = "".join(sub)
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 {int(BOTTOM)}">'
       f'<path fill="#15803d" fill-rule="evenodd" d="{path}"/></svg>')
open("single.svg", "w").write(svg)

S, CY_ART = 0.134, 238.5
TX, TY = 54 - 256 * S, 54 - CY_ART * S
drawable = f'''<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <!-- The Roundtable mark (three figures at an oval table), generated from the
         web icon's geometry (frontend/public/icon.svg in the roundtable repo)
         with every mask knockout recomputed as explicit even-odd subpaths,
         because VectorDrawable has no mask support. The table sits inside the
         adaptive-icon safe zone; the front figure bleeds off the bottom of any
         launcher mask, as in the source art. Regenerate with the web repo's
         scratch generator rather than editing coordinates by hand. -->
    <group
        android:scaleX="{S}"
        android:scaleY="{S}"
        android:translateX="{TX:.2f}"
        android:translateY="{TY:.2f}">
        <path
            android:fillColor="#34A877"
            android:fillType="evenOdd"
            android:pathData="{path}" />
    </group>
</vector>
'''
open("ic_launcher_foreground.xml", "w").write(drawable)
print("path bytes:", len(path))
