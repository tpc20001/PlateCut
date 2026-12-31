"""把 NC 檔讀成「一段一段的移動＋時間」，給畫面上的模擬用（不用太精細：圓弧切成小段）."""
import math, re

RX = re.compile(r'([GXYZIJRFMST])(-?[\d.]+)')


def r_center(x, y, nx, ny, R, cw):
    """R 寫法的圓弧 → 圓心（R＞0：不超過半圈；R＜0：超過半圈）；弦比直徑長 → None."""
    dx, dy = nx - x, ny - y; c = math.hypot(dx, dy); r = abs(R)
    if c < 1e-9 or c > 2 * r + 1e-6: return None
    h = math.sqrt(max(0.0, r * r - c * c / 4)); mx, my = (x + nx) / 2, (y + ny) / 2
    ux, uy = -dy / c, dx / c                     # 弦的左手邊
    s = 1 if (R > 0) != cw else -1               # 逆時針＋短弧 → 圓心在左邊
    return (mx + s * h * ux, my + s * h * uy)


def parse(text, rapid=5000.0, tool_dia=1.49):
    x = y = 0.0; z = 50.0; mode = 0; f = 1000.0
    moves = []          # [x, y, z, t, kind(, 圓弧編號)]  kind: 0=G0 1=直線切削 2=圓弧切成的小段
    t = 0.0; zmin = 0.0; bb = [1e9, 1e9, -1e9, -1e9]; n = 0; started = False
    errs = []          # 機台（Mach3）會停下來報錯的行：G2/G3 卻沒有 I、J、R；直線卻有 I、J
    arcs = []          # 精確圓弧（量尺寸用）：[x0, y0, x1, y1, cx, cy, r, ccw, z]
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
        if started and ((mode in (2, 3)) != any(k in w for k in 'IJR')): errs.append(s[:60])
        nx, ny, nz = w.get('X', x), w.get('Y', y), w.get('Z', z)
        if not started:
            x, y = nx, ny; started = True
            moves.append([round(x, 3), round(y, 3), round(nz, 3), 0.0, 0]); z = nz; continue
        if mode in (2, 3) and 'R' in w and not ('I' in w or 'J' in w):
            c = r_center(x, y, nx, ny, w['R'], mode == 2)
            if c: w['I'], w['J'] = c[0] - x, c[1] - y
        if mode in (2, 3) and ('I' in w or 'J' in w):
            cx, cy = x + w.get('I', 0), y + w.get('J', 0); r = math.hypot(x - cx, y - cy)
            a0 = math.atan2(y - cy, x - cx); a1 = math.atan2(ny - cy, nx - cx); d = a1 - a0
            if mode == 3:
                while d <= 1e-9: d += 2 * math.pi
            else:
                while d >= -1e-9: d -= 2 * math.pi
            ai = -1
            if min(z, nz) < 0: arcs.append([round(x, 4), round(y, 4), round(nx, 4), round(ny, 4), round(cx, 4), round(cy, 4), round(r, 4), 1 if mode == 3 else 0, round(min(z, nz), 3)]); ai = len(arcs) - 1
            dth = 2 * math.acos(max(-1.0, 1 - 0.01 / r)) if r > 0.005 else math.pi      # 弦離圓弧最多 0.01（小圓才不會變多邊形）
            k = max(2, int(math.ceil(abs(d) / dth)), int(abs(d) * r / 1.5))
            for i in range(1, k + 1):
                px, py = cx + r * math.cos(a0 + d * i / k), cy + r * math.sin(a0 + d * i / k)
                pz = z + (nz - z) * i / k
                L = abs(d) * r / k; t += L / f * 60
                moves.append([round(px, 3), round(py, 3), round(pz, 3), round(t, 3), 2, ai])    # 2＝圓弧切成的小段；ai＝是 arcs 的第幾條（實體模擬照真的圓弧切，量尺寸也用 arcs）
        else:
            L = math.sqrt((nx - x) ** 2 + (ny - y) ** 2 + (nz - z) ** 2)
            t += L / (rapid if mode == 0 else f) * 60
            moves.append([round(nx, 3), round(ny, 3), round(nz, 3), round(t, 3), 0 if mode == 0 else 1])
        x, y, z = nx, ny, nz
        if z < 0 and mode != 0:
            zmin = min(zmin, z); bb = [min(bb[0], x), min(bb[1], y), max(bb[2], x), max(bb[3], y)]
    return {'moves': moves, 'arcs': arcs, 'time': round(t, 1), 'zmin': zmin, 'bbox': bb, 'dia': tool_dia, 'errs': errs[:5], 'nerr': len(errs)}
