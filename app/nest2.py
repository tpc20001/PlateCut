"""兩個一組互扣（參考 PlateNest 的想法，自己寫的）.

同一個零件：A 不動（0°），B 轉 180°，找兩個合起來外框最小的位置。
C 形、L 形、梯形這類零件，兩個扣在一起可以比一顆一顆排省很多。
  1) 外形轉成點陣（每一列存幾段 x 區間），外擴「間距的一半」→ 兩個點陣不重疊＝距離夠
  2) 每個上下錯開量 dy：算出 B 不能放的 dx 區間 → 可以放的邊界就是候選
  3) 挑外框面積最小的；最後用真的外形算最短距離驗算（保證 ≥ 間距）
"""
import math


def outline(part):
    """零件的外框多邊形（零件座標，bbox 左下角搬到 (0, 0)）."""
    from step2d import loop_poly, poly_area
    best = None
    for lp in part['through']:
        pts = loop_poly(lp, 6)
        if len(pts) >= 3:
            a = abs(poly_area(pts))
            if best is None or a > best[0]: best = (a, pts)
    if not best: return None
    bx0, by0 = part['bbox'][0], part['bbox'][1]
    return [(x - bx0, y - by0) for x, y in best[1]]


def rot180(pts, w, h):
    return [(w - x, h - y) for x, y in pts]


def _xs_at(pts, y):
    """水平線 y 跟多邊形的交點 x（排好）."""
    xs = []; n = len(pts)
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        if (y0 <= y < y1) or (y1 <= y < y0):
            xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    xs.sort(); return xs


def _merge(iv):
    iv.sort(); out = []
    for a, b in iv:
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    return out


def raster(pts, r, infl):
    """點陣：rows[k]＝第 k 列（y 從 -infl 起，每列 r）的 x 區間，已經外擴 infl（保守）."""
    ys = [p[1] for p in pts]; y0, y1 = min(ys), max(ys)
    nb = int(math.ceil((y1 - y0) / r)) + 1
    base = []
    for k in range(nb):
        yb = y0 + k * r; iv = []
        for y in (yb, yb + r * 0.5, yb + r * 0.999):     # 一列取三條線，聯集
            xs = _xs_at(pts, min(max(y, y0 + 1e-9), y1 - 1e-9))
            iv += [[xs[i], xs[i + 1]] for i in range(0, len(xs) - 1, 2)]
        for x, y in pts:                                  # 頂點落在這一列
            if yb <= y <= yb + r: iv.append([x, x])
        base.append(_merge(iv))
    # 外擴：上下 m 列、左右照圓的寬度
    m = int(math.ceil(infl / r)); rows = {}
    for k, iv in enumerate(base):
        if not iv: continue
        for d in range(-m - 1, m + 2):
            dy = max(0.0, abs(d) * r - r)
            if dy > infl: continue
            ex = math.sqrt(max(0.0, infl * infl - dy * dy)) + r * 0.5
            rows.setdefault(k + d, []).extend([[a - ex, b + ex] for a, b in iv])
    return {k: _merge(v) for k, v in rows.items()}, y0


def _seg_dist(p, q, a, b):
    """兩線段最短距離."""
    def pd(p, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]; L = dx * dx + dy * dy
        t = 0 if L == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
        return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)
    def cross(o, a, b): return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    d1, d2, d3, d4 = cross(a, b, p), cross(a, b, q), cross(p, q, a), cross(p, q, b)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)): return 0.0
    return min(pd(p, a, b), pd(q, a, b), pd(a, p, q), pd(b, p, q))


def min_dist(P, Q, limit):
    """兩個多邊形外框的最短距離（< limit 就提早回傳）；一個在另一個裡面＝0."""
    from step2d import point_in_poly
    if point_in_poly(P[0], Q) or point_in_poly(Q[0], P): return 0.0
    bq = (min(x for x, _ in Q) - limit, min(y for _, y in Q) - limit, max(x for x, _ in Q) + limit, max(y for _, y in Q) + limit)
    best = float('inf'); nP, nQ = len(P), len(Q)
    for i in range(nP):
        a, b = P[i], P[(i + 1) % nP]
        if max(a[0], b[0]) < bq[0] or min(a[0], b[0]) > bq[2] or max(a[1], b[1]) < bq[1] or min(a[1], b[1]) > bq[3]: continue
        for j in range(nQ):
            d = _seg_dist(a, b, Q[j], Q[(j + 1) % nQ])
            if d < best:
                best = d
                if best < limit - 1e-6: return best
    return best


def best_pair(pts, w, h, S, r=None):
    """A（0°）＋B（180°）最緊的一組 → {'dx', 'dy', 'w', 'h'}（B 的 bbox 左下角相對 A）或 None."""
    if not pts or w <= 0 or h <= 0: return None
    r = r or max(0.25, min(w, h) / 120)
    B = rot180(pts, w, h)
    RA, ya = raster(pts, r, S / 2 + 0.02)
    RB, yb = raster(B, r, S / 2 + 0.02)
    cands = []
    nd = int(math.ceil((h + S) / r))
    for kd in range(-nd, nd + 1):                         # B 往上錯開 kd 列
        dy = kd * r
        forb = []
        for k, ivb in RB.items():
            iva = RA.get(k + kd)
            if not iva: continue
            for a0, a1 in iva:
                for b0, b1 in ivb: forb.append([a0 - b1, a1 - b0])
        if not forb: continue
        forb = _merge(forb)
        for a, b in forb:                                 # 貼著不能放的區間兩邊
            for dx in (a, b):
                x0, x1 = min(0, dx), max(w, dx + w); y0_, y1_ = min(0, dy), max(h, dy + h)
                pw, ph = x1 - x0, y1_ - y0_
                if pw < 2 * w + S - 1e-6 or ph < 2 * h + S - 1e-6:      # 只要比「並排」還緊的
                    cands.append((pw * ph, max(pw, ph), dx, dy, pw, ph))
    cands.sort()
    side = min((2 * w + S) * h, w * (2 * h + S))          # 兩顆並排的外框面積
    for area, _, dx, dy, pw, ph in cands[:60]:
        if area >= side * 0.97: break                     # 沒有比並排省 3% 以上就不用
        Bq = [(x + dx, y + dy) for x, y in B]
        if min_dist(pts, Bq, S) >= S - 1e-6:
            return {'dx': round(dx, 4), 'dy': round(dy, 4), 'w': round(pw, 4), 'h': round(ph, 4), 'ox': round(-min(0, dx), 4), 'oy': round(-min(0, dy), 4)}
    return None
