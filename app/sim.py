"""把 NC 檔讀成「一段一段的移動＋時間」，給畫面上的模擬用（不用太精細：圓弧切成小段）."""
import math, re

RX = re.compile(r'([GXYZIJFMST])(-?[\d.]+)')


def parse(text, rapid=5000.0, tool_dia=1.49):
    x = y = 0.0; z = 50.0; mode = 0; f = 1000.0
    moves = []          # [x, y, z, t, kind]  kind: 0=G0 1=切削
    t = 0.0; zmin = 0.0; bb = [1e9, 1e9, -1e9, -1e9]; n = 0; started = False
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s[0] in '%(O': continue
        w = {}; gs = []
        for k, v in RX.findall(s):
            if k == 'G': gs.append(int(float(v)))
            else: w[k] = float(v)
        for g in gs:
            if g in (0, 1, 2, 3): mode = g
        if 'F' in w: f = max(w['F'], 1.0)
        if not any(k in w for k in 'XYZ'): continue
        nx, ny, nz = w.get('X', x), w.get('Y', y), w.get('Z', z)
        if not started:
            x, y = nx, ny; started = True
            moves.append([round(x, 3), round(y, 3), round(nz, 3), 0.0, 0]); z = nz; continue
        if mode in (2, 3) and ('I' in w or 'J' in w):
            cx, cy = x + w.get('I', 0), y + w.get('J', 0); r = math.hypot(x - cx, y - cy)
            a0 = math.atan2(y - cy, x - cx); a1 = math.atan2(ny - cy, nx - cx); d = a1 - a0
            if mode == 3:
                while d <= 1e-9: d += 2 * math.pi
            else:
                while d >= -1e-9: d -= 2 * math.pi
            k = max(2, int(abs(d) * r / 0.4))
            for i in range(1, k + 1):
                px, py = cx + r * math.cos(a0 + d * i / k), cy + r * math.sin(a0 + d * i / k)
                pz = z + (nz - z) * i / k
                L = abs(d) * r / k; t += L / f * 60
                moves.append([round(px, 3), round(py, 3), round(pz, 3), round(t, 3), 1])
        else:
            L = math.sqrt((nx - x) ** 2 + (ny - y) ** 2 + (nz - z) ** 2)
            t += L / (rapid if mode == 0 else f) * 60
            moves.append([round(nx, 3), round(ny, 3), round(nz, 3), round(t, 3), 0 if mode == 0 else 1])
        x, y, z = nx, ny, nz
        if z < 0 and mode != 0:
            zmin = min(zmin, z); bb = [min(bb[0], x), min(bb[1], y), max(bb[2], x), max(bb[3], y)]
    return {'moves': moves, 'time': round(t, 1), 'zmin': zmin, 'bbox': bb, 'dia': tool_dia}
