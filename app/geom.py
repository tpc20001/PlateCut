"""2D 幾何：直線／圓弧迴圈的刀具補正（偏移）、方向、裡外判斷.

段的格式（座標 (x, y)，mm）：
  ('L', p0, p1)                直線
  ('A', p0, p1, c, ccw)        圓弧（ccw=True 逆時針）
  ('C', c, r, ccw, start)      全圓（start＝下刀點）
補正規則：迴圈方向一律排成「材料在右手邊」，再往左偏移刀具半徑 → 順銑（主軸正轉 M3）。
  外框＝順時針（G2），孔＝逆時針（G3）。
"""
import math

EPS = 1e-7


def dist(a, b): return math.hypot(a[0] - b[0], a[1] - b[1])
def sub(a, b): return (a[0] - b[0], a[1] - b[1])
def add(a, b): return (a[0] + b[0], a[1] + b[1])
def mul(a, k): return (a[0] * k, a[1] * k)
def cross(a, b): return a[0] * b[1] - a[1] * b[0]
def dot(a, b): return a[0] * b[0] + a[1] * b[1]
def unit(a):
    L = math.hypot(a[0], a[1])
    return (a[0] / L, a[1] / L) if L > 1e-15 else (1.0, 0.0)


def ang(c, p): return math.atan2(p[1] - c[1], p[0] - c[0])


def sweep(a0, a1, ccw):
    d = a1 - a0
    if ccw:
        while d <= 1e-12: d += 2 * math.pi
        while d > 2 * math.pi + 1e-12: d -= 2 * math.pi
    else:
        while d >= -1e-12: d -= 2 * math.pi
        while d < -2 * math.pi - 1e-12: d += 2 * math.pi
    return d


def seg_start(s): return s[4] if s[0] == 'C' else s[1]
def seg_end(s): return s[4] if s[0] == 'C' else s[2]


def tangent(s, at_end):
    if s[0] == 'L': return unit(sub(s[2], s[1]))
    if s[0] == 'C':
        c, ccw, p = s[1], s[3], s[4]
    else:
        c, ccw = s[3], s[4]; p = s[2] if at_end else s[1]
    r = unit(sub(p, c))
    return (-r[1], r[0]) if ccw else (r[1], -r[0])


def seg_len(s):
    if s[0] == 'L': return dist(s[1], s[2])
    if s[0] == 'C': return 2 * math.pi * s[2]
    r = dist(s[1], s[3])
    return abs(sweep(ang(s[3], s[1]), ang(s[3], s[2]), s[4])) * r


def reverse(loop):
    out = []
    for s in reversed(loop):
        if s[0] == 'L': out.append(('L', s[2], s[1]))
        elif s[0] == 'A': out.append(('A', s[2], s[1], s[3], not s[4]))
        else: out.append(('C', s[1], s[2], not s[3], s[4]))
    return out


def fine(loop, sag=0.01):
    """迴圈 → 點列，弦離圓弧最多 sag（算零件距離用；大圓弧會自動切細）."""
    pts = []
    for s in loop:
        if s[0] == 'L': pts.append(s[1]); continue
        if s[0] == 'C': c, r, a0 = s[1], s[2], ang(s[1], s[4]); sw = 2 * math.pi * (1 if s[3] else -1)
        else: c = s[3]; a0 = ang(c, s[1]); sw = sweep(a0, ang(c, s[2]), s[4]); r = dist(s[1], c)
        k = max(2, math.ceil(abs(sw) / max(0.02, 2 * math.acos(max(-1.0, 1 - sag / max(r, sag))))) if r < 200 else math.ceil(abs(sw) / (2 * math.acos(1 - sag / r))))
        for i in range(k):
            t = a0 + sw * i / k; pts.append((c[0] + r * math.cos(t), c[1] + r * math.sin(t)))
    return pts


def poly(loop, deg=4):
    """迴圈 → 點列（不重複最後一點）."""
    pts = []
    for s in loop:
        if s[0] == 'L': pts.append(s[1])
        elif s[0] == 'C':
            c, r, ccw, st = s[1], s[2], s[3], s[4]
            a0 = ang(c, st); n = 90
            for i in range(n):
                t = a0 + (2 * math.pi * i / n) * (1 if ccw else -1)
                pts.append((c[0] + r * math.cos(t), c[1] + r * math.sin(t)))
        else:
            p0, p1, c, ccw = s[1], s[2], s[3], s[4]
            a0 = ang(c, p0); sw = sweep(a0, ang(c, p1), ccw); r = dist(p0, c)
            k = max(2, int(abs(math.degrees(sw)) / deg))
            for i in range(k):
                t = a0 + sw * i / k
                pts.append((c[0] + r * math.cos(t), c[1] + r * math.sin(t)))
    return pts


def area(loop):
    pts = poly(loop); a = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % len(pts)]
        a += x1 * y2 - x2 * y1
    return a / 2


def inside(p, pts):
    x, y = p; ins = False; n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            if x1 + (y - y1) * (x2 - x1) / (y2 - y1) > x: ins = not ins
    return ins


def bbox(loops):
    xs, ys = [], []
    for lp in loops:
        for x, y in poly(lp): xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


def transform(loop, dx=0.0, dy=0.0, rot90=False):
    """先轉（逆時針，繞原點；rot90＝True／False 或角度 0／90／180／270），再平移."""
    deg = rot_deg(rot90)
    def P(p):
        x, y = p
        if deg == 90: x, y = -y, x
        elif deg == 180: x, y = -x, -y
        elif deg == 270: x, y = y, -x
        return (round(x + dx, 6), round(y + dy, 6))
    out = []
    for s in loop:
        if s[0] == 'L': out.append(('L', P(s[1]), P(s[2])))
        elif s[0] == 'A': out.append(('A', P(s[1]), P(s[2]), P(s[3]), s[4]))
        else: out.append(('C', P(s[1]), s[2], s[3], P(s[4])))
    return out


def rotate_any(loop, deg):
    """任意角度旋轉（逆時針、繞原點）；圓弧方向不變."""
    if not deg: return list(loop)
    c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    P = lambda p: (round(p[0] * c - p[1] * sn, 6), round(p[0] * sn + p[1] * c, 6))
    out = []
    for s in loop:
        if s[0] == 'L': out.append(('L', P(s[1]), P(s[2])))
        elif s[0] == 'A': out.append(('A', P(s[1]), P(s[2]), P(s[3]), s[4]))
        else: out.append(('C', P(s[1]), s[2], s[3], P(s[4])))
    return out


def best_angle(pts):
    """外形點列 → 外框面積最小的轉角（0～90 度；凸包每條邊試一次）."""
    P = sorted(set((round(x, 4), round(y, 4)) for x, y in pts))
    if len(P) < 3: return 0.0
    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0: h.pop()
            h.append(p)
        return h
    H = half(P)[:-1] + half(P[::-1])[:-1]
    def area(a):
        c, s = math.cos(-a), math.sin(-a)
        xs = [x * c - y * s for x, y in H]; ys = [x * s + y * c for x, y in H]
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    best, ba = area(0.0), 0.0
    for i in range(len(H)):
        (x0, y0), (x1, y1) = H[i], H[(i + 1) % len(H)]
        a = math.atan2(y1 - y0, x1 - x0) % (math.pi / 2)
        ar = area(a)
        if ar < best * 0.97: best, ba = ar, a
    return -math.degrees(ba) if ba else 0.0


def exact_bbox(loops):
    """精確外框：圓弧經過 0°／90°／180°／270° 的點也算進去（折線近似會小一點點）."""
    xs, ys = [], []
    for lp in loops:
        for s in lp:
            if s[0] == 'L':
                xs += [s[1][0], s[2][0]]; ys += [s[1][1], s[2][1]]
            elif s[0] == 'C':
                c, r = s[1], s[2]; xs += [c[0] - r, c[0] + r]; ys += [c[1] - r, c[1] + r]
            else:
                p0, p1, c, ccw = s[1], s[2], s[3], s[4]; r = dist(p0, c)
                xs += [p0[0], p1[0]]; ys += [p0[1], p1[1]]
                a0 = ang(c, p0); sw = sweep(a0, ang(c, p1), ccw)
                for q in range(4):
                    a = q * math.pi / 2
                    d = (a - a0) % (2 * math.pi) if ccw else (a0 - a) % (2 * math.pi)
                    if d <= abs(sw) + 1e-12:
                        xs.append(c[0] + r * math.cos(a)); ys.append(c[1] + r * math.sin(a))
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


def rot_deg(rot):
    """擺放角度：True＝90、False／None＝0，其他照數字."""
    if rot is True: return 90
    if not rot: return 0
    return int(rot) % 360


def rot_bbox(bb, rot):
    """bbox 轉了以後的範圍（繞原點）."""
    x0, y0, x1, y1 = bb; d = rot_deg(rot)
    if d == 90: return (-y1, x0, -y0, x1)
    if d == 180: return (-x1, -y1, -x0, -y0)
    if d == 270: return (y0, -x1, y1, -x0)
    return (x0, y0, x1, y1)


def _circ3(a, b, c):
    """三點定圓 → (圓心, 半徑) 或 None."""
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12: return None
    ux = ((a[0] ** 2 + a[1] ** 2) * (b[1] - c[1]) + (b[0] ** 2 + b[1] ** 2) * (c[1] - a[1]) + (c[0] ** 2 + c[1] ** 2) * (a[1] - b[1])) / d
    uy = ((a[0] ** 2 + a[1] ** 2) * (c[0] - b[0]) + (b[0] ** 2 + b[1] ** 2) * (a[0] - c[0]) + (c[0] ** 2 + c[1] ** 2) * (b[0] - a[0])) / d
    return (ux, uy), math.hypot(a[0] - ux, a[1] - uy)


def _snap_c(p0, p1, c):
    """圓心挪到 p0、p1 的中垂線上：弧的頭尾到圓心一樣遠（不然補正後轉角弧會差 0.00x，NC 圓弧也會報錯）."""
    m = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2); dx, dy = p1[0] - p0[0], p1[1] - p0[1]; L = math.hypot(dx, dy)
    if L < 1e-9: return c
    n = (-dy / L, dx / L); t = (c[0] - m[0]) * n[0] + (c[1] - m[1]) * n[1]
    return (m[0] + n[0] * t, m[1] + n[1] * t)


def fit_arcs(loop, tol=0.005, nmin=4):
    """連續的小段直線剛好在同一個圓上（誤差 ≤ tol）→ 合成圓弧（B-spline、橢圓、雲形線切成的小段 → G2／G3，NC 比較短、機台走得順）."""
    # 先把共線的小段直線合成一條
    m = []
    for s in loop:
        if s[0] == 'L' and m and m[-1][0] == 'L':
            a0, a1, b1 = m[-1][1], m[-1][2], s[2]
            L = math.hypot(b1[0] - a0[0], b1[1] - a0[1])
            if L > 1e-9 and abs((a1[0] - a0[0]) * (b1[1] - a0[1]) - (a1[1] - a0[1]) * (b1[0] - a0[0])) / L <= tol * 0.2 and \
               (a1[0] - a0[0]) * (b1[0] - a1[0]) + (a1[1] - a0[1]) * (b1[1] - a1[1]) > 0:
                m[-1] = ('L', a0, b1); continue
        m.append(s)
    loop = m
    if len(loop) < nmin or sum(1 for s in loop if s[0] == 'L') < nmin: return loop
    out = []; i = 0; n = len(loop)
    while i < n:
        if loop[i][0] != 'L': out.append(loop[i]); i += 1; continue
        best = None; j = i + nmin - 1
        while j < n and all(loop[k][0] == 'L' for k in range(i, j + 1)):
            pts = [loop[i][1]] + [loop[k][2] for k in range(i, j + 1)]
            cr = _circ3(pts[0], pts[len(pts) // 3], pts[2 * len(pts) // 3])
            if not cr: break
            c, r = cr
            if r > 2000 or r < 0.05: break
            if any(abs(math.hypot(q[0] - c[0], q[1] - c[1]) - r) > tol for q in pts): break
            if any(r - math.sqrt(max(0.0, r * r - (math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) / 2) ** 2)) > 0.05 for k in range(len(pts) - 1)): break   # 弓高 ≤ 0.05：真的是小段切出來的曲線
            turns = [(pts[k + 1][0] - pts[k][0]) * (pts[k + 2][1] - pts[k + 1][1]) - (pts[k + 1][1] - pts[k][1]) * (pts[k + 2][0] - pts[k + 1][0]) for k in range(len(pts) - 2)]
            if not (all(v > 1e-12 for v in turns) or all(v < -1e-12 for v in turns)): break
            ccw = turns[0] > 0
            tot = sum(abs(sweep(ang(c, pts[k]), ang(c, pts[k + 1]), ccw)) for k in range(len(pts) - 1))
            if tot > 2 * math.pi + 1e-6: break
            best = (j, c, ccw, tot); j += 1
        if best:
            j, c, ccw, tot = best
            k = max(1, int(math.ceil(tot / (math.pi * 0.95))))                   # 一段弧不超過半圈：平均切
            cut = [i + round((j - i + 1) * q / k) for q in range(k + 1)]
            for q in range(k): p0_, p1_ = loop[cut[q]][1], loop[cut[q + 1] - 1][2]; out.append(('A', p0_, p1_, _snap_c(p0_, p1_, c), ccw))
            i = j + 1
        else: out.append(loop[i]); i += 1
    return out


# ------------------------------------------------------------------ 整理迴圈
def normalize_circle(loop):
    """兩段（或多段）同心同半徑的弧組成的圓 → 一個全圓."""
    if loop and all(s[0] == 'A' for s in loop):
        c = loop[0][3]; r = dist(loop[0][1], c); ccw = loop[0][4]
        if all(dist(s[3], c) < 1e-5 and abs(dist(s[1], c) - r) < 1e-5 and s[4] == ccw for s in loop):
            tot = sum(abs(sweep(ang(c, s[1]), ang(c, s[2]), ccw)) for s in loop)
            if abs(tot - 2 * math.pi) < 1e-3:
                return [('C', c, r, ccw, loop[0][1])]
    return loop


def chain(loop, tol=1e-4):
    """確保每段的終點＝下一段的起點（必要時把段反過來；STEP 已經是順好的，只修浮點誤差）."""
    out = list(loop)
    for i in range(len(out)):
        a = out[i]; b = out[(i + 1) % len(out)]
        if a[0] == 'C' or b[0] == 'C': continue
        e, s = seg_end(a), seg_start(b)
        if dist(e, s) < tol and dist(e, s) > 0:
            out[(i + 1) % len(out)] = (b[0], e) + tuple(b[2:])
    return out


def classify(loops):
    """穿透輪廓分外框／孔（看被幾個迴圈包住），回傳 [(loop, depth_level)]，偶數＝外框、奇數＝孔."""
    info = [(lp, poly(lp), abs(area(lp))) for lp in loops]
    res = []
    for i, (lp, pts, a) in enumerate(info):
        probe = pts[0]
        lvl = sum(1 for j, (lq, q, b) in enumerate(info) if j != i and b > a and inside(probe, q))
        res.append((lp, lvl))
    return res


def orient_material_right(loop, is_hole):
    """外框 → 順時針；孔 → 逆時針（材料都在右手邊）."""
    a = area(loop)
    want_ccw = is_hole
    if (a > 0) != want_ccw: loop = reverse(loop)
    return loop


# ------------------------------------------------------------------ 偏移
def _off_seg(s, d):
    """往左偏移 d。回傳新段或 None（圓弧縮到沒有）."""
    if s[0] == 'L':
        t = unit(sub(s[2], s[1])); n = (-t[1], t[0])
        return ('L', add(s[1], mul(n, d)), add(s[2], mul(n, d)))
    if s[0] == 'C':
        c, r, ccw, st = s[1], s[2], s[3], s[4]
        R = r - d if ccw else r + d
        if R < 1e-4: return None
        return ('C', c, R, ccw, add(c, mul(unit(sub(st, c)), R)))
    p0, p1, c, ccw = s[1], s[2], s[3], s[4]
    r = dist(p0, c); R = r - d if ccw else r + d
    if R < 1e-4: return None
    return ('A', add(c, mul(unit(sub(p0, c)), R)), add(c, mul(unit(sub(p1, c)), R)), c, ccw)


def _isect(a, b):
    """兩段（當成無限長直線／完整的圓）的交點."""
    def line(s): return s[1], unit(sub(s[2], s[1]))
    def circ(s):
        if s[0] == 'C': return s[1], s[2]
        return s[3], dist(s[1], s[3])
    if a[0] == 'L' and b[0] == 'L':
        p, u = line(a); q, v = line(b); den = cross(u, v)
        if abs(den) < 1e-12: return []
        t = cross(sub(q, p), v) / den
        return [add(p, mul(u, t))]
    if a[0] == 'L' or b[0] == 'L':
        L, C = (a, b) if a[0] == 'L' else (b, a)
        p, u = line(L); c, r = circ(C)
        f = sub(p, c); B = dot(f, u); Cc = dot(f, f) - r * r; disc = B * B - Cc
        if disc < -1e-9: return []
        disc = math.sqrt(max(disc, 0))
        return [add(p, mul(u, -B - disc)), add(p, mul(u, -B + disc))]
    c1, r1 = circ(a); c2, r2 = circ(b); D = dist(c1, c2)
    if D < 1e-12 or D > r1 + r2 + 1e-9 or D < abs(r1 - r2) - 1e-9: return []
    x = (D * D + r1 * r1 - r2 * r2) / (2 * D); h = math.sqrt(max(r1 * r1 - x * x, 0))
    e = unit(sub(c2, c1)); m = add(c1, mul(e, x)); n = (-e[1], e[0])
    return [add(m, mul(n, h)), add(m, mul(n, -h))]


def _with_end(s, p):
    if s[0] == 'L': return ('L', s[1], p)
    return ('A', s[1], p, s[3], s[4])


def _with_start(s, p):
    if s[0] == 'L': return ('L', p, s[2])
    return ('A', p, s[2], s[3], s[4])


def _valid(new, orig):
    """偏移／修剪後還是同方向、沒有翻過去."""
    if new is None: return False
    if new[0] == 'L':
        return dist(new[1], new[2]) > 1e-5 and dot(sub(new[2], new[1]), sub(orig[2], orig[1])) > 0
    if new[0] == 'A':
        sw_o = abs(sweep(ang(orig[3], orig[1]), ang(orig[3], orig[2]), orig[4]))
        sw_n = abs(sweep(ang(new[3], new[1]), ang(new[3], new[2]), new[4]))
        r = dist(new[1], new[3])
        return sw_n * r > 1e-5 and sw_n <= sw_o + 1e-6
    return True


def loop_ok(lp, tol=1e-3):
    """刀路驗算：每段圓弧頭尾在同一個半徑上、每一段都接得上."""
    if not lp: return False
    if len(lp) == 1 and lp[0][0] in 'LA': return False                     # 只有一段（直線或沒有閉合的弧）不是一圈
    for i, s in enumerate(lp):
        if s[0] == 'A' and abs(dist(s[1], s[3]) - dist(s[2], s[3])) > tol: return False
        if len(lp) > 1 and s[0] != 'C' and lp[i - 1][0] != 'C' and dist(seg_end(lp[i - 1]), seg_start(s)) > tol: return False
    return True


def drop_tiny(loop):
    """拿掉頭尾幾乎同一點的圓弧／直線（轉角接縫的 0.00x 小弧）。這種弧寫進 NC，控制器會當成「整圈」→ 在那裡多切一個圓！
    前後兩段接起來（前一段的終點＝下一段的起點）."""
    if len(loop) <= 1: return loop
    def tiny_arc(s):                       # 弦很短、而且是小角度的弧（轉角接縫）：四捨五入後控制器可能當成整圈
        return s[0] == 'A' and dist(s[1], s[2]) < 0.02 and abs(sweep(ang(s[3], s[1]), ang(s[3], s[2]), s[4])) < math.pi
    loop = [('L', s[1], s[2]) if tiny_arc(s) and dist(s[1], s[2]) >= 1e-4 else s for s in loop]
    out = [s for s in loop if not ((s[0] == 'A' and tiny_arc(s)) or (s[0] == 'L' and dist(s[1], s[2]) < 1e-4))]
    if not out or len(out) == len(loop): return out or loop
    fixed = []
    for i, s in enumerate(out):
        prev_end = seg_end(out[i - 1])
        if dist(seg_start(s), prev_end) > 1e-9:
            if s[0] == 'L': s = ('L', prev_end, s[2])
            elif s[0] == 'A': s = ('A', prev_end, s[2], s[3], s[4])
        fixed.append(s)
    return fixed


def offset_left(loop, d, _fallback=True):
    """整個迴圈往左偏移 d（含轉角補圓弧、重疊修剪、太小的段拿掉）。回傳 (新迴圈, 警告列表).
    d 可以是一個數字，或每一段各自的距離（list，負的＝往右／往外，給開放式口袋「切出去」用）.
    算完一定驗算（loop_ok）；不對就把這一圈切成細小直線再算一次；還不對就不出這一圈（不會輸出壞掉的刀路）."""
    res, warns = _offset_left(loop, d)
    if len(res) == 1 and res[0][0] == 'A' and dist(res[0][1], res[0][2]) < 1e-6:      # 頭尾同一點的單段圓弧＝整圓
        s = res[0]; res = [('C', s[3], dist(s[1], s[3]), s[4], s[1])]
    res = drop_tiny(res)
    DM = max(abs(x) for x in (d if isinstance(d, (list, tuple)) else [d])) if loop else 0
    ob = bbox([loop]); rb = bbox([res]) if res else ob; m_ = 2 * DM + 1.0
    inside = rb[0] >= ob[0] - m_ and rb[1] >= ob[1] - m_ and rb[2] <= ob[2] + m_ and rb[3] <= ob[3] + m_   # 刀路不能跑出零件外框太多
    if not res or (loop_ok(res) and inside): return res, warns
    if _fallback:
        D = list(d) if isinstance(d, (list, tuple)) else [d] * len(loop)
        segs, DD = [], []
        for k, s in enumerate(loop):
            pts = poly([s], 3)
            for a_, b_ in zip(pts, pts[1:]):
                if dist(a_, b_) > 1e-6: segs.append(('L', a_, b_)); DD.append(D[k])
        if len(segs) >= 3:
            r2, w2 = offset_left(segs, DD, False)
            if r2 and loop_ok(r2): return r2, w2 + ['ℹ 這一圈形狀比較複雜，補正改用細小直線段算']
    return [], warns + ['⚠ 這一圈補正算不出來（形狀太窄或太複雜），沒有加工，請檢查圖面']


def _offset_left(loop, d):
    warns = []
    D = list(d) if isinstance(d, (list, tuple)) else [d] * len(loop)
    d = max(D) if D else 0
    if len(loop) == 1 and loop[0][0] == 'C':
        s = _off_seg(loop[0], D[0])
        if s is None: return [], ['孔比刀還小，刀下不去']
        return [s], warns
    orig = list(loop); dropped = 0
    for _ in range(len(orig) + 2):
        offs = [_off_seg(s, D[k]) for k, s in enumerate(orig)]
        bad = [i for i, s in enumerate(offs) if s is None]
        if bad:
            dropped += sum(1 for i in bad if orig[i][0] == 'A')
            orig = [s for i, s in enumerate(orig) if i not in bad]; D = [x for i, x in enumerate(D) if i not in bad]
            if len(orig) < 2: return [], ['形狀比刀還窄，做不出來']
            continue
        n = len(offs); out_segs = list(offs); corners = {}; sharp_in = 0
        for i in range(n):
            j = (i + 1) % n
            a, b = out_segs[i], out_segs[j]
            ea, sb = seg_end(a), seg_start(b)
            if dist(ea, sb) < 1e-6:
                out_segs[j] = _with_start(b, ea); continue
            V = seg_end(orig[i])
            cr = cross(tangent(orig[i], True), tangent(orig[j], False))
            if (cr < -1e-9 or (abs(cr) < 1e-9 and dot(tangent(orig[i], True), tangent(orig[j], False)) < 0)) and abs(D[i] - D[j]) < 1e-9 and D[i] > 0:
                corners[i] = ('A', ea, sb, V, False)          # 右轉 → 外側補一段順時針圓弧
            else:
                if a[0] == 'L' or b[0] == 'L' or dist(a[3], b[3]) > 1e-6: sharp_in += 1
                xs = [p for p in _isect(a, b) if dist(p, V) <= 4 * max(abs(D[i]), abs(D[j])) + 1.0]   # 幾乎平行時交點會跑到很遠：不要
                if not xs:
                    corners[i] = ('L', ea, sb); continue
                mid = mul(add(ea, sb), 0.5)
                X = min(xs, key=lambda p: dist(p, mid))
                out_segs[i] = _with_end(out_segs[i], X); out_segs[j] = _with_start(out_segs[j], X)
        bad = [i for i in range(n) if not _valid(out_segs[i], offs[i])]
        if bad and len(orig) - len(bad) >= 2:
            dropped += sum(1 for i in bad if orig[i][0] == 'A')
            orig = [s for i, s in enumerate(orig) if i not in bad]; D = [x for i, x in enumerate(D) if i not in bad]
            continue
        res = []
        for i in range(n):
            if _valid(out_segs[i], offs[i]): res.append(out_segs[i])
            if i in corners:
                c = corners[i]
                if dist(c[1], c[2]) > 1e-6: res.append(c)
        res = _fix_chain(res)
        if self_intersects(res): warns.append('有地方比刀還窄，補正後的刀路自己交叉了，請看預覽')
        if (sharp_in + dropped) and d > 0:
            warns.append(f'ℹ {sharp_in + dropped} 個內角是尖角或 R 比刀小：自動讓刀過去，那裡會留下刀的圓角 R{d:g}，不會切到外形')
        return res, warns
    return [], ['補正算不出來']


def _fix_chain(segs):
    out = list(segs)
    for i in range(len(out)):
        a = out[i]; j = (i + 1) % len(out); b = out[j]
        if a[0] == 'C' or b[0] == 'C': continue
        e, s = seg_end(a), seg_start(b)
        if dist(e, s) > 1e-9:
            if dist(e, s) < 1e-3: out[j] = _with_start(b, e) if b[0] in 'LA' else b
    return out


def _seg_x(p1, p2, p3, p4):
    d1 = sub(p2, p1); d2 = sub(p4, p3); den = cross(d1, d2)
    if abs(den) < 1e-14: return False
    t = cross(sub(p3, p1), d2) / den; u = cross(sub(p3, p1), d1) / den
    return 1e-6 < t < 1 - 1e-6 and 1e-6 < u < 1 - 1e-6


def self_intersects(loop):
    pts = poly(loop, deg=6)
    n = len(pts)
    if n < 4 or n > 4000: return False
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1: continue
            if _seg_x(a, b, pts[j], pts[(j + 1) % n]): return True
    return False


def is_closed(loop, tol=1e-3):
    if not loop: return False
    if len(loop) == 1 and loop[0][0] == 'C': return True
    for i in range(len(loop)):
        if dist(seg_end(loop[i]), seg_start(loop[(i + 1) % len(loop)])) > tol: return False
    return True


def rotate_start(loop, pick='left'):
    """換下刀點：圓從最左邊開始（跟 Mastercam 一樣）；其他迴圈從最長的直線中間開始（沒有直線就第一段）."""
    if len(loop) == 1 and loop[0][0] == 'C':
        c, r, ccw = loop[0][1], loop[0][2], loop[0][3]
        return [('C', c, r, ccw, (c[0] - r, c[1]))]
    best = None
    for i, s in enumerate(loop):
        if s[0] == 'L' and (best is None or seg_len(s) > seg_len(loop[best])): best = i
    if best is None or seg_len(loop[best]) < 0.5: return loop
    s = loop[best]; m = mul(add(s[1], s[2]), 0.5)
    first = ('L', m, s[2]); last = ('L', s[1], m)
    return [first] + loop[best + 1:] + loop[:best] + [last]
