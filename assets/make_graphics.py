"""Generate the repository graphics (logo, banner, concept diagram) as SVG.

The cell pattern in every graphic is a real 1-bit hologram: each cell of an
8x8 surface is ON when the phase of a spherical wave from the focal point,
measured at that cell, falls in the positive half-cycle. Run:

    python assets/make_graphics.py
"""
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CYAN, MAG, AMBER = "#22d3ee", "#a78bfa", "#fbbf24"
BG0, BG1 = "#0b1020", "#141a33"
FONT = "Segoe UI, Inter, Helvetica, Arial, sans-serif"


def hologram(n, pitch, focus, wl):
    """1-bit phase-conjugate pattern for a focus at (fx, fy, fz) in cell units."""
    fx, fy, fz = focus
    c = (n - 1) / 2
    bits = []
    for r in range(n):
        row = []
        for q in range(n):
            x, y = (q - c) * pitch, (r - c) * pitch
            d = math.sqrt((x - fx) ** 2 + (y - fy) ** 2 + fz ** 2)
            row.append(math.cos(2 * math.pi * d / wl) > 0)
        bits.append(row)
    return bits


def defs():
    return f"""<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{BG1}"/><stop offset="1" stop-color="{BG0}"/>
  </linearGradient>
  <linearGradient id="on" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="{MAG}"/>
  </linearGradient>
  <radialGradient id="spot">
    <stop offset="0" stop-color="#ffffff"/>
    <stop offset="0.25" stop-color="{AMBER}"/>
    <stop offset="1" stop-color="{AMBER}" stop-opacity="0"/>
  </radialGradient>
  <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
    <feGaussianBlur stdDeviation="3" result="b"/>
    <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
</defs>"""


def surface(x0, y0, size, n, bits, gap=0.14):
    p = size / n
    out = [f'<rect x="{x0-6:.1f}" y="{y0-6:.1f}" width="{size+12:.1f}" height="{size+12:.1f}" '
           f'rx="10" fill="#0f172a" stroke="#334155" stroke-width="1.5"/>']
    for r in range(n):
        for q in range(n):
            x, y = x0 + q * p + p * gap / 2, y0 + r * p + p * gap / 2
            w = p * (1 - gap)
            if bits[r][q]:
                out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{w:.1f}" rx="{w*0.18:.1f}" fill="url(#on)"/>')
            else:
                out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{w:.1f}" rx="{w*0.18:.1f}" '
                           f'fill="#1e293b" stroke="#334155" stroke-width="1"/>')
    return "\n".join(out)


def logo():
    n = 8
    bits = hologram(n, 1.0, (0.6, -0.4, 2.2), 2.6)
    s = 256
    body = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s} {s}" width="{s}" height="{s}">', defs(),
            f'<rect width="{s}" height="{s}" rx="48" fill="url(#bg)"/>',
            surface(38, 38, 180, n, bits)]
    # converging wavefronts onto the focal spot
    fx, fy = 176, 150
    for i, rad in enumerate((70, 52, 34)):
        body.append(f'<circle cx="{fx}" cy="{fy}" r="{rad}" fill="none" stroke="{AMBER}" '
                    f'stroke-opacity="{0.25 + 0.2*i:.2f}" stroke-width="3" stroke-dasharray="22 10" '
                    f'transform="rotate({-30*i} {fx} {fy})"/>')
    body.append(f'<circle cx="{fx}" cy="{fy}" r="26" fill="url(#spot)"/>')
    body.append(f'<circle cx="{fx}" cy="{fy}" r="6" fill="#fff" filter="url(#glow)"/>')
    body.append("</svg>")
    return "\n".join(body)


def banner():
    W, H = 1280, 400
    n = 8
    bits = hologram(n, 1.0, (0.6, -0.4, 2.2), 2.6)
    b = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">', defs(),
         f'<rect width="{W}" height="{H}" rx="24" fill="url(#bg)"/>']
    # faint grid
    for x in range(0, W, 40):
        b.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{H}" stroke="#1e293b" stroke-width="1"/>')
    for y in range(0, H, 40):
        b.append(f'<line x1="0" y1="{y}" x2="{W}" y2="{y}" stroke="#1e293b" stroke-width="1"/>')
    # surface on the left, waves converging to a user point on the right
    sx, sy, sz = 70, 70, 260
    b.append(surface(sx, sy, sz, n, bits))
    ux, uy = 1130, 250
    for i in range(9):
        rad = 60 + i * 95
        op = 0.55 - i * 0.055
        b.append(f'<path d="M {ux - rad*math.cos(0.42):.1f} {uy - rad*math.sin(0.42):.1f} '
                 f'A {rad} {rad} 0 0 0 {ux - rad*math.cos(0.42):.1f} {uy + rad*math.sin(0.42):.1f}" '
                 f'fill="none" stroke="url(#on)" stroke-width="3" stroke-opacity="{max(op,0.08):.2f}"/>')
    b.append(f'<circle cx="{ux}" cy="{uy}" r="46" fill="url(#spot)"/>')
    b.append(f'<circle cx="{ux}" cy="{uy}" r="9" fill="#fff" filter="url(#glow)"/>')
    b.append(f'<text x="{ux}" y="{uy+78}" text-anchor="middle" font-family="{FONT}" font-size="18" fill="#cbd5e1">focal point (x, y, depth, t)</text>')
    # title
    b.append(f'<text x="380" y="168" font-family="{FONT}" font-size="76" font-weight="800" fill="#f8fafc">Holo<tspan fill="{CYAN}">Stare</tspan></text>')
    b.append(f'<text x="384" y="214" font-family="{FONT}" font-size="26" fill="#cbd5e1">A 5G antenna that focuses on a point in space — not a direction</text>')
    tags = [("4D near-field focusing", CYAN), ("5G n78 · 3.5 GHz", MAG), ("1-bit reflectarray", AMBER)]
    x = 384
    for t, c in tags:
        w = 18 + len(t) * 10.4
        b.append(f'<rect x="{x}" y="244" width="{w:.0f}" height="36" rx="18" fill="none" stroke="{c}" stroke-width="2"/>')
        b.append(f'<text x="{x + w/2:.0f}" y="268" text-anchor="middle" font-family="{FONT}" font-size="17" fill="{c}">{t}</text>')
        x += w + 14
    b.append("</svg>")
    return "\n".join(b)


def concept():
    """Side-by-side: angle-only beam vs holographic focus with two users on one ray."""
    W, H = 1200, 460
    b = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">', defs(),
         f'<rect width="{W}" height="{H}" rx="20" fill="url(#bg)"/>']

    def panel(ox, title, sub, holo):
        b.append(f'<text x="{ox+20}" y="48" font-family="{FONT}" font-size="26" font-weight="700" fill="#f8fafc">{title}</text>')
        b.append(f'<text x="{ox+20}" y="78" font-family="{FONT}" font-size="17" fill="#94a3b8">{sub}</text>')
        ax, ay = ox + 40, 270
        b.append(f'<rect x="{ax-8}" y="{ay-110}" width="16" height="220" rx="4" fill="url(#on)"/>')
        u1 = (ox + 300, 225)
        ang = math.atan2(u1[1] - ay, u1[0] - ax)
        u2 = (ox + 500, round(ay + (ox + 500 - ax) * math.tan(ang)))
        if not holo:
            for spread, op in ((0.16, 0.18), (0.10, 0.28), (0.05, 0.45)):
                L = 560
                p1 = (ax + L*math.cos(ang - spread), ay + L*math.sin(ang - spread))
                p2 = (ax + L*math.cos(ang + spread), ay + L*math.sin(ang + spread))
                b.append(f'<polygon points="{ax},{ay} {p1[0]:.0f},{p1[1]:.0f} {p2[0]:.0f},{p2[1]:.0f}" fill="{CYAN}" fill-opacity="{op}"/>')
        else:
            for (ux, uy), col in ((u1, CYAN), (u2, MAG)):
                for i in range(6):
                    b.append(f'<path d="M {ax} {ay-105+42*i} Q {(ax+ux)/2:.0f} {(ay-105+42*i+uy)/2:.0f} {ux} {uy}" '
                             f'fill="none" stroke="{col}" stroke-opacity="0.35" stroke-width="2"/>')
                b.append(f'<circle cx="{ux}" cy="{uy}" r="30" fill="url(#spot)"/>')
        for (ux, uy), lab in ((u1, "user A"), (u2, "user B")):
            b.append(f'<circle cx="{ux}" cy="{uy}" r="8" fill="#fff"/>')
            b.append(f'<text x="{ux}" y="{uy+32}" text-anchor="middle" font-family="{FONT}" font-size="15" fill="#e2e8f0">{lab}</text>')
        b.append(f'<line x1="{ax}" y1="{ay}" x2="{ox+560}" y2="{ay + (ox+560-ax)*math.tan(ang):.0f}" stroke="#64748b" stroke-dasharray="6 6"/>')
        verdict = ("Same angle → one beam → users interfere (~0 dB SINR)" if not holo
                   else "Different depth → separate focal spots → both get full rate")
        col = "#f87171" if not holo else "#4ade80"
        b.append(f'<text x="{ox+20}" y="{H-30}" font-family="{FONT}" font-size="17" font-weight="600" fill="{col}">{verdict}</text>')

    panel(0, "Conventional MIMO beam", "steers a direction (azimuth, elevation)", False)
    b.append(f'<line x1="600" y1="30" x2="600" y2="{H-30}" stroke="#334155" stroke-width="2"/>')
    panel(600, "HoloStare focus", "focuses on a point (x, y, depth), refreshed every slot", True)
    b.append("</svg>")
    return "\n".join(b)


if __name__ == "__main__":
    for name, fn in (("logo.svg", logo), ("banner.svg", banner), ("concept.svg", concept)):
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
            f.write(fn())
        print("wrote", name)
