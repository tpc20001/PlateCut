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
    from geom import exact_bbox
    bx0, by0, _, _ = exact_bbox(part['through'])          # 跟排版用的精確外框對齊
    return [(x - bx0, y - by0) for x, y in best[1]]


def outline_fine(part):
    """跟 outline 一樣，但圓弧切到 0.01 以內（真外形排版算距離用）."""
    import geom
    best = max((geom.fine(lp) for lp in part['through']), key=lambda q: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1]))), default=None)
    if not best or len(best) < 3: return None
    bx0, by0, _, _ = geom.exact_bbox(part['through'])
    return [(x - bx0, y - by0) for x, y in best]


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
    m = limit if limit > 0 else float('inf')           # limit＝0：全部都算（給驗算用）
    bq = (min(x for x, _ in Q) - m, min(y for _, y in Q) - m, max(x for x, _ in Q) + m, max(y for _, y in Q) + m)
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


_MEMO = {}
SAFE = 0.01                                               # 互扣／錯位的安全餘量（mm）


def _memo(name, key, fn):
    k = (name, key)
    if k not in _MEMO:
        if len(_MEMO) > 200: _MEMO.clear()
        _MEMO[k] = fn()
    return _MEMO[k]


def _key(polys, *a): return (tuple(tuple((round(x, 4), round(y, 4)) for x, y in P) for P in polys),) + tuple(round(v, 4) for v in a)


def best_pair(pts, w, h, S, r=None):
    """A（0°）＋B（180°）最緊的一組 → {'dx', 'dy', 'w', 'h'}（B 的 bbox 左下角相對 A）或 None（算過的會記住）."""
    S = S + SAFE                                          # 外形是折線近似圓弧，多留一點
    if not pts: return None
    return _memo('pair', _key([pts], w, h, S), lambda: _best_pair(pts, w, h, S, r))


def _best_pair(pts, w, h, S, r=None):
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


# ------------------------------------------------------------------ 錯位排列（lattice）：同一排用真的外形靠近、下一排可以錯開
def place_poly(pts, rot, mx, my, w=None, h=None):
    """零件外框轉 rot（0／90／180／270，繞原點），再把轉完的 bbox 左下角搬到 (mx, my).
    有給 w、h（精確外框的寬高）就用外框對齊（跟排版一樣），沒給就用多邊形自己的範圍."""
    d = rot % 360
    R = {0: lambda x, y: (x, y), 90: lambda x, y: (-y, x), 180: lambda x, y: (-x, -y), 270: lambda x, y: (y, -x)}[d]
    q = [R(x, y) for x, y in pts]
    if w is not None: x0, y0 = {0: (0, 0), 90: (-h, 0), 180: (-w, -h), 270: (0, -w)}[d]
    else: x0 = min(x for x, _ in q); y0 = min(y for _, y in q)
    return [(x - x0 + mx, y - y0 + my) for x, y in q]


def _forbid(RA, RB, kd):
    """B 往上錯開 kd 列時，B 不能放的 dx 區間."""
    f = []
    for k, ivb in RB.items():
        iva = RA.get(k + kd)
        if not iva: continue
        for a0, a1 in iva:
            for b0, b1 in ivb: f.append([a0 - b1, a1 - b0])
    return _merge(f)


def _free(F, x, eps=1e-9):
    return not any(a + eps < x < b - eps for a, b in F)


def lattice(polys, uw, uh, S, r=None):
    """一個單位（一顆或一對）的外框們 → {'px', 'dy', 'sx'}：同一排間隔 px、排距 dy、每排往右錯開 sx；比方框排列密才回傳（算過的會記住）."""
    S = S + SAFE
    return _memo('lat', _key(polys, uw, uh, S), lambda: _lattice(polys, uw, uh, S, r))


def lat_positions(L, uw, uh, Wd, Hd):
    """錯位排列在 Wd × Hd 裡的單位左下角."""
    out = []; j = 0
    while j * L['dy'] + uh <= Hd + 1e-6:
        x = (j * L['sx']) % L['px']
        if x + uw > Wd + 1e-6 and x - L['px'] >= -1e-9: x -= L['px']
        while x + uw <= Wd + 1e-6:
            out.append((x, j * L['dy'])); x += L['px']
        j += 1
    return out


def _lattice(polys, uw, uh, S, r=None):
    r = r or max(0.25, min(uw, uh) / 120)
    rows = {}; ys = []
    for P in polys:
        R, y0 = raster(P, r, S / 2 + 0.02); ys.append((R, y0))
    base = min(y0 for _, y0 in ys)
    for R, y0 in ys:                                       # 合成一個點陣（同一個 y 基準）
        off = int(round((y0 - base) / r))
        for k, iv in R.items(): rows.setdefault(k + off, []).extend([list(x) for x in iv])
    U = {k: _merge(v) for k, v in rows.items()}
    F0 = _forbid(U, U, 0)
    px = min((b for a, b in F0 if a < 1e-9 < b), default=None)
    if px is None or px > uw + S + 1e-6: px = uw + S
    m = 2                                                  # 隔兩格、三格也不能碰到
    while m * px < uw + S + 1e-6:
        if not _free(F0, m * px): px = uw + S; break
        m += 1
    best = None
    for kd in range(1, int(math.ceil((uh + S) / r)) + 1):
        dy = kd * r
        if dy >= uh + S - 1e-6: break
        if 3 * dy < uh + S: continue                       # 隔三排以上一定碰不到才用（只驗算隔一、兩排）
        F = []
        for m in range(-3, 4): F += [[a + m * px, b + m * px] for a, b in _forbid(U, U, kd)]
        F = _merge(F)
        cands = sorted({0.0} | {round(b % px, 6) for a, b in F} | {round(a % px, 6) for a, b in F})
        for sx in cands:
            if not all(_free(F, sx + m * px) for m in (-1, 0, 1)): continue
            F2 = []                                        # 隔一排也要檢查
            for m in range(-3, 4): F2 += [[a + m * px, b + m * px] for a, b in _forbid(U, U, 2 * kd)]
            if not _free(_merge(F2), (2 * sx) % px) or not _free(_merge(F2), (2 * sx) % px - px): continue
            best = {'px': round(px, 4), 'dy': round(dy, 4), 'sx': round(sx, 4)}; break
        if best: break
    if not best: best = {'px': round(px, 4), 'dy': round(uh + S, 4), 'sx': 0.0}     # 上下排不能更近：照一般排距，只用左右靠近
    if best['px'] >= uw + S - 1e-6 and best['dy'] >= uh + S - 1e-6: return None
    # 精確驗算：3×3 鄰居的真外形距離 ≥ 間距
    extra = [(k * best['px'], 0) for k in range(2, 6) if k * best['px'] < uw + S]
    for (dx, dy) in extra + [(best['px'], 0), (best['sx'], best['dy']), (best['sx'] - best['px'], best['dy']), (best['sx'] + best['px'], best['dy']),
                     (2 * best['sx'] % best['px'], 2 * best['dy']), ((2 * best['sx'] % best['px']) - best['px'], 2 * best['dy'])]:
        for P in polys:
            for Q in polys:
                if min_dist(P, [(x + dx, y + dy) for x, y in Q], S) < S - 1e-6: return None
    return best


# ------------------------------------------------------------------ 真外形排版（不同零件混排）：十字、三角形的空角可以讓別的零件伸進去
def _bits(pts, w, h, r, infl):
    """外框 → 每一列一串 [(起格, 格數)]（已外擴 infl、往外取整＝保守）；列、格都從 bbox 左下角往外 pad 格算起."""
    rows, y0 = raster(pts, r, infl)
    pad = int(math.ceil((infl + r) / r)) + 2
    out = {}
    for k, iv in rows.items():
        out[k + pad] = [(int(math.floor(a / r)) + pad, int(math.ceil(b / r)) - int(math.floor(a / r)) + 1) for a, b in iv]
    return out, pad


def _dil(o, n):
    """bit x＝1：從 x 開始連續 n 格裡面有被佔到."""
    k = 1
    while k < n:
        s = min(k, n - k); o |= o >> s; k += s
    return o


class _Sheet:
    def __init__(self, UW, UH, r):
        self.W, self.H, self.r, self.occ, self.cache, self.X, self.Y, self.pl = UW, UH, r, {}, {}, 0.0, 0.0, []

    def find(self, sh, wx, wy):
        """這個形狀放哪裡，整片用掉的方形（X × Y）最小 → (分數, x 格, y 格) 或 None."""
        bits, w, h = sh['bits'], sh['w'], sh['h']; r = self.r
        nx, ny = int(math.floor((self.W - w) / r + 1e-6)), int(math.floor((self.H - h) / r + 1e-6))
        if nx < 0 or ny < 0: return None
        full = (1 << (nx + 1)) - 1; best = None; occ, cache = self.occ, self.cache
        for j in range(ny + 1):
            Y = max(self.Y, j * r + h)
            if best and (max(self.X, w) + wx) * (Y + wy) >= best[0]: break
            bad = 0
            for k, iv in bits:
                o = occ.get(j + k)
                if not o: continue
                for a, n in iv:
                    key = (j + k, n); d = cache.get(key)
                    if d is None: d = cache[key] = _dil(o, n)
                    bad |= d >> a
                if bad & full == full: break
            ok = full & ~bad
            if not ok: continue
            i = (ok & -ok).bit_length() - 1
            s = (max(self.X, i * r + w) + wx) * (Y + wy) + 1e-3 * (i * r + j * r)
            if best is None or s < best[0]: best = (s, i, j)
        return best

    def put(self, sh, i, j):
        for k, iv in sh['bits']:
            o = self.occ.get(j + k, 0)
            for a, n in iv: o |= ((1 << n) - 1) << (a + i)
            self.occ[j + k] = o
        ch = {j + k for k, _ in sh['bits']}
        for key in [q for q in self.cache if q[0] in ch]: del self.cache[key]
        self.X = max(self.X, i * self.r + sh['w']); self.Y = max(self.Y, j * self.r + sh['h'])
        self.pl.append([sh, i * self.r, j * self.r])


def _far(P, Q, S):
    """兩個外框（已經放好位置）距離夠不夠 S."""
    a, b = P[1], Q[1]
    if a[2] + S <= b[0] or b[2] + S <= a[0] or a[3] + S <= b[1] or b[3] + S <= a[1]: return True
    if point_in(P[0][0], Q[0]) or point_in(Q[0][0], P[0]): return False
    x0, y0, x1, y1 = max(a[0], b[0]) - S, max(a[1], b[1]) - S, min(a[2], b[2]) + S, min(a[3], b[3]) + S      # 只有兩個外框重疊的那一塊才可能太近
    def segs(R):
        out = []; u = R[-1]
        for v in R:
            sx0, sx1 = (u[0], v[0]) if u[0] < v[0] else (v[0], u[0]); sy0, sy1 = (u[1], v[1]) if u[1] < v[1] else (v[1], u[1])
            if sx1 >= x0 and sx0 <= x1 and sy1 >= y0 and sy0 <= y1: out.append((sx0, sy0, sx1, sy1, u, v))
            u = v
        return out
    B = segs(Q[0]); lim = S - 1e-6
    for ax0, ay0, ax1, ay1, u, v in segs(P[0]):
        ax0 -= S; ay0 -= S; ax1 += S; ay1 += S
        for t in B:
            if t[2] >= ax0 and t[0] <= ax1 and t[3] >= ay0 and t[1] <= ay1 and _seg_dist(u, v, t[4], t[5]) < lim: return False
    return True


def point_in(p, Q): return bool(sum(1 for x in _xs_at(Q, p[1]) if x > p[0]) % 2)


def _settle(pl, S):
    """點陣留下的小空隙：用真外形往下、往左再靠緊（每一步都驗算）；回傳有沒有全部合格."""
    def at(sh, x, y): return ([(px + x, py + y) for px, py in sh['pts']], (x, y, x + sh['w'], y + sh['h']))
    G = [at(*p) for p in pl]
    ok = lambda i, g: all(_far(g, G[j], S) for j in range(len(G)) if j != i)
    for i in range(len(pl)):
        if not ok(i, G[i]): return False
    for _ in range(3):
        moved = 0.0
        for i in sorted(range(len(pl)), key=lambda i: pl[i][1] + pl[i][2]):
            for ux, uy in ((1, 0), (0, 1)):
                for st in (4.0, 2.0, 1.0, 0.5, 0.25, 0.1):
                    while True:
                        s = min(st, pl[i][1] if ux else pl[i][2])
                        if s < 0.02: break
                        x, y = pl[i][1] - ux * s, pl[i][2] - uy * s; g = at(pl[i][0], x, y)
                        if not ok(i, g): break
                        pl[i][1], pl[i][2], G[i] = x, y, g; moved += s
        if moved < 0.3: break
    return True


def used_box(sheets):
    """每一片用掉的方形面積加起來（sheets：[[(x0, y0, x1, y1), …], …]，原點＝可以排的左下角）."""
    return sum(max(r[2] for r in s) * max(r[3] for r in s) for s in sheets if s)


def pack(parts, L, W, M, S, rot_ok=True, tries=None):
    """不同零件用真外形混排。parts：[{'id', 'w', 'h', 'qty', 'rot', 'pts'}] → [{'placements': [(id, x, y, rot)]}] 或 None（有放不下的、或零件太多）."""
    parts = [dict(p, pts=p.get('ptsf') or p.get('pts')) for p in parts]; n = sum(p['qty'] for p in parts)
    if n < 2 or n > 60 or any(not p.get('pts') for p in parts): return None
    key = tuple((p['id'], p['qty'], bool(p.get('rot', True)), _key([p['pts']], p['w'], p['h'])) for p in parts) + (L, W, M, S, rot_ok, tries)
    return _memo('pack', key, lambda: _pack(parts, L - 2 * M, W - 2 * M, M, S + 0.02 + SAFE, rot_ok, tries, n))


def _pack(parts, UW, UH, M, S, rot_ok, tries, n):
    import random
    r = max(1.0, math.sqrt(UW * UH) / 400)
    shapes = {}
    for p in parts:
        shapes[p['id']] = []
        for rot in ((0, 90, 180, 270) if rot_ok and p.get('rot', True) else (0,)):
            w, h = (p['w'], p['h']) if rot % 180 == 0 else (p['h'], p['w'])
            if w > UW + 1e-6 or h > UH + 1e-6: continue
            pts = place_poly(p['pts'], rot, 0, 0, p['w'], p['h']); b, _ = _bits(pts, w, h, r, S / 2 + 0.02)
            shapes[p['id']].append({'id': p['id'], 'rot': rot, 'w': w, 'h': h, 'pts': pts, 'bits': sorted(b.items(), key=lambda t: -sum(q[1] for q in t[1]))})
        if not shapes[p['id']]: return None
    area = {p['id']: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p['pts'], p['pts'][1:] + p['pts'][:1]))) / 2 for p in parts}
    items = [p for p in parts for _ in range(p['qty'])]
    orders = [sorted(items, key=k) for k in (lambda p: -p['w'] * p['h'], lambda p: -max(p['w'], p['h']), lambda p: -area[p['id']], lambda p: -min(p['w'], p['h']))]
    rnd = random.Random(7); tries = tries or max(4, min(40, 240 // n))          # 固定種子：同樣的零件每次排出來都一樣
    best = None; seen = set()
    for t in range(tries):
        if t < len(orders): od = orders[t]
        else:                                             # 從目前最好的順序換兩個位置，或整個打散
            od = list(best[2]) if t % 3 else rnd.sample(items, n)
            if t % 3: a, b = rnd.randrange(n), rnd.randrange(n); od.insert(b, od.pop(a))
        wx, wy = ((0, 0), (0, UH), (UW, 0))[t % 3 if t >= len(orders) else 0]    # 有時候偏好扁的、有時候偏好窄的
        k = (tuple(p['id'] for p in od), wx, wy)
        if k in seen: continue
        seen.add(k)
        S_ = []
        for p in od:
            for sh in S_ + [None]:
                if sh is None: sh = _Sheet(UW, UH, r); S_.append(sh)
                c = [(f, q) for q in shapes[p['id']] for f in [sh.find(q, wx, wy)] if f]
                if c: f, q = min(c, key=lambda t: t[0]); sh.put(q, f[1], f[2]); break
            else: return None
            if best and len(S_) > best[0][0]: break
        else:
            sc = (len(S_), sum(s.X * s.Y for s in S_))
            if best is None or sc < best[0]: best = (sc, S_, od)
    if not best: return None
    for s in best[1]:
        if not _settle(s.pl, S): return None
    return [{'placements': [(q['id'], M + x, M + y, q['rot']) for q, x, y in sorted(s.pl, key=lambda t: (round(t[2], 1), t[1]))], 'shape': True} for s in best[1]]
