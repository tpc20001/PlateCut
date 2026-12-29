"""挖槽刀路：平行環切（距離場等高線）／雙向／單向.

平行環切：把口袋（刀心可以走的範圍：外圈＋島）放到格子上，算每一點到邊的距離，
取距離 = step、2·step、3·step… 的等高線當一圈一圈的刀路。島、分岔、窄的地方都自然處理。
最後一圈（距離 0）就是精修邊，由 cam 另外切。
純 Python（網頁版 Pyodide 也能跑），同一個形狀算過就記住。
"""
import math

_CACHE = {}
INF = 1e20


def _pip_rows(pls, x0, y0, h, nx, ny):
    """每一列：哪些格點在口袋裡（奇偶規則：外圈裡、島外）."""
    rows = []
    for j in range(ny):
        y = y0 + j * h
        xs = []
        for pl in pls:
            m = len(pl)
            for i in range(m):
                (xa, ya), (xb, yb) = pl[i], pl[(i + 1) % m]
                if (ya > y) != (yb > y): xs.append(xa + (y - ya) * (xb - xa) / (yb - ya))
        xs.sort()
        row = bytearray(nx)
        for k in range(0, len(xs) - 1, 2):
            a = max(0, int(math.ceil((xs[k] - x0) / h))); b = min(nx - 1, int(math.floor((xs[k + 1] - x0) / h)))
            for i in range(a, b + 1): row[i] = 1
        rows.append(row)
    return rows


def _edt1_safe(f, n):
    # 簡單可靠版：先把開頭的 INF 跳過
    idx = [q for q in range(n) if f[q] < INF]
    if not idx: return [INF] * n
    v = []; z = []
    for q in idx:
        fq = f[q] + q * q
        while v:
            p = v[-1]; s = (fq - (f[p] + p * p)) / (2.0 * (q - p))
            if s <= z[-1]: v.pop(); z.pop(); continue
            v.append(q); z.append(s); break
        if not v: v.append(q); z.append(-INF)
    z.append(INF); d = [0.0] * n; k = 0
    for q in range(n):
        while z[k + 1] < q: k += 1
        p = v[k]; d[q] = (q - p) * (q - p) + f[p]
    return d


def _field(pls, h):
    xs = [p[0] for pl in pls for p in pl]; ys = [p[1] for pl in pls for p in pl]
    x0, y0 = min(xs) - 2 * h, min(ys) - 2 * h
    nx = int((max(xs) - x0) / h) + 3; ny = int((max(ys) - y0) / h) + 3
    inside = _pip_rows(pls, x0, y0, h, nx, ny)
    # 到「外面格點」的距離（格點單位平方）
    col = [[0.0] * ny for _ in range(nx)]
    for i in range(nx):
        f = [INF if inside[j][i] else 0.0 for j in range(ny)]
        col[i] = _edt1_safe(f, ny)
    D = []
    for j in range(ny):
        f = [col[i][j] for i in range(nx)]
        r = _edt1_safe(f, nx)
        D.append([(math.sqrt(v) - 0.5) * h if inside[j][i] else -h for i, v in enumerate(r)])
    return D, inside, x0, y0, nx, ny


# ---- marching squares 表：角 0 左下、1 右下、2 右上、3 左上；邊 0 下、1 右、2 上、3 左。每段方向讓「高」的那邊在左手邊
_CORN = [(0, 0), (1, 0), (1, 1), (0, 1)]
_EMID = [(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)]
_EDGE_CORN = [(0, 1), (1, 2), (2, 3), (3, 0)]


def _orient(ea, eb, corner, high):
    """一段從邊 ea 到邊 eb；corner（被切開的那個角）在 high 那邊 → 回傳 (起點邊, 終點邊)，讓高處在左."""
    (ax, ay), (bx, by) = _EMID[ea], _EMID[eb]; cx, cy = _CORN[corner]
    left = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0
    return (ea, eb) if left == high else (eb, ea)


def _build():
    tab = {}
    for c in range(1, 15):
        if c in (5, 10): continue
        hi = [(c >> k) & 1 for k in range(4)]
        es = [e for e, (a, b) in enumerate(_EDGE_CORN) if hi[a] != hi[b]]
        # 被切開的單獨那個角（1 個高或 1 個低的情況），兩高兩低就拿 es[0] 邊上的高角
        if sum(hi) in (1, 3):
            k = hi.index(1) if sum(hi) == 1 else hi.index(0); high = sum(hi) == 1
        else:
            a, b = _EDGE_CORN[es[0]]; k = a if hi[a] else b; high = True
        tab[c] = [_orient(es[0], es[1], k, high)]
    sad = {}
    for c in (5, 10):
        hi = [(c >> k) & 1 for k in range(4)]
        for center_high in (False, True):
            # 中間高：低的角各自被切開；中間低：高的角各自被切開
            prs = []
            for k in range(4):
                if hi[k] == (0 if center_high else 1):
                    es = [e for e, (a, b) in enumerate(_EDGE_CORN) if k in (a, b)]
                    prs.append(_orient(es[0], es[1], k, bool(hi[k])))
            sad[(c, center_high)] = prs
    return tab, sad


_TAB, _SAD = _build()


def _contours(D, lev, x0, y0, h, nx, ny):
    """Marching squares：距離 = lev 的等高線 → 封閉點列."""
    segs = {}
    def key(i, j, e):            # 格子邊的編號（共用）
        return (i, j, e)
    def pt(i, j, e):
        if e == 0: a, b, pa, pb = D[j][i], D[j][i + 1], (i, j), (i + 1, j)
        elif e == 1: a, b, pa, pb = D[j][i + 1], D[j + 1][i + 1], (i + 1, j), (i + 1, j + 1)
        elif e == 2: a, b, pa, pb = D[j + 1][i], D[j + 1][i + 1], (i, j + 1), (i + 1, j + 1)
        else: a, b, pa, pb = D[j][i], D[j + 1][i], (i, j), (i, j + 1)
        t = (lev - a) / (b - a) if b != a else 0.5
        return (x0 + (pa[0] + (pb[0] - pa[0]) * t) * h, y0 + (pa[1] + (pb[1] - pa[1]) * t) * h)
    def ek(i, j, e):            # 邊的全域鍵
        if e == 0: return ('h', i, j)
        if e == 2: return ('h', i, j + 1)
        if e == 3: return ('v', i, j)
        return ('v', i + 1, j)
    nxt = {}
    P = {}
    for j in range(ny - 1):
        r0, r1 = D[j], D[j + 1]
        for i in range(nx - 1):
            c = (r0[i] > lev) | ((r0[i + 1] > lev) << 1) | ((r1[i + 1] > lev) << 2) | ((r1[i] > lev) << 3)
            if c == 0 or c == 15: continue
            if c == 5 or c == 10: pairs = _SAD[(c, (r0[i] + r0[i + 1] + r1[i] + r1[i + 1]) / 4 > lev)]
            else: pairs = _TAB[c]
            for a, b in pairs:
                ka, kb = ek(i, j, a), ek(i, j, b)
                if ka not in P: P[ka] = pt(i, j, a)
                if kb not in P: P[kb] = pt(i, j, b)
                nxt[ka] = kb                  # 走向：a → b（高處在左）
    out = []
    seen = set()
    for k0 in list(nxt.keys()):
        if k0 in seen: continue
        loop = []; k = k0
        while k is not None and k not in seen:
            seen.add(k); loop.append(P[k]); k = nxt.get(k)
        if len(loop) >= 4 and k == k0: out.append(loop)
    return out


def _simplify(pts, tol):
    """Douglas-Peucker（封閉）."""
    if len(pts) < 5: return pts
    def dp(a, b):
        if b <= a + 1: return [a]
        (xa, ya), (xb, yb) = pts[a], pts[b % len(pts)]
        dx, dy = xb - xa, yb - ya; L = math.hypot(dx, dy) or 1e-12
        best, bi = -1, a
        for i in range(a + 1, b):
            x, y = pts[i]
            d = abs((x - xa) * dy - (y - ya) * dx) / L
            if d > best: best, bi = d, i
        if best > tol: return dp(a, bi) + dp(bi, b)
        return [a]
    n = len(pts); far = max(range(n), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
    idx = dp(0, far) + dp(far, n)
    return [pts[i] for i in idx]


def rings(pls, step, ccw=True, max_cells=160000):
    """口袋刀心範圍（點列：外圈＋島）→ 由內到外的環（每環是點列，封閉；不含距離 0 的精修邊）."""
    xs = [p[0] for pl in pls for p in pl]; ys = [p[1] for pl in pls for p in pl]
    if not xs: return []
    W, H = max(xs) - min(xs), max(ys) - min(ys)
    h = max(step / 6.0, math.sqrt(max(W * H, 1e-6) / max_cells), 0.02)
    key = (round(step, 4), ccw, tuple((round(x - min(xs), 3), round(y - min(ys), 3)) for pl in pls for x, y in pl))
    hit = _CACHE.get(key)
    if hit is not None:
        dx, dy = min(xs), min(ys)
        return [[(x + dx, y + dy) for x, y in r] for r in hit]
    D, inside, x0, y0, nx, ny = _field(pls, h)
    mx = max(max(r) for r in D)
    out = []; k = 1
    while k * step < mx - h * 0.3 and k < 400:
        for lp in _contours(D, k * step, x0, y0, h, nx, ny):
            lp = _simplify(lp, min(0.01, h * 0.15))
            if len(lp) < 3: continue
            a = sum(lp[i][0] * lp[(i + 1) % len(lp)][1] - lp[(i + 1) % len(lp)][0] * lp[i][1] for i in range(len(lp)))
            if (a > 0) != ccw: lp = lp[::-1]
            out.append((k, lp))
        k += 1
    out.sort(key=lambda t: -t[0])                 # 最裡面（距離最大）先
    res = [lp for _, lp in out]
    dx, dy = min(xs), min(ys)
    _CACHE[key] = [[(x - dx, y - dy) for x, y in r] for r in res]
    if len(_CACHE) > 400: _CACHE.clear()
    return res


# ---- 圈跟圈之間：直線會撞到島 → 在口袋裡面繞過去（不抬刀）
_FCACHE = {}


def _field_for(pls):
    xs = [p[0] for pl in pls for p in pl]; ys = [p[1] for pl in pls for p in pl]
    dx, dy = min(xs), min(ys)
    key = tuple((round(x - dx, 3), round(y - dy, 3)) for pl in pls for x, y in pl)
    f = _FCACHE.get(key)
    if f is None:
        rel = [[(x - dx, y - dy) for x, y in pl] for pl in pls]
        W, H = max(xs) - dx, max(ys) - dy
        h = max(0.1, math.sqrt(max(W * H, 1e-6) / 15000))
        D, inside, x0, y0, nx, ny = _field(rel, h)
        f = (D, x0, y0, h, nx, ny); _FCACHE[key] = f
        if len(_FCACHE) > 200: _FCACHE.clear()
    return f, dx, dy


def route(pls, a, b, ok):
    """在口袋（刀心範圍）裡從 a 走到 b 的路線（點列，不含 a、含 b）；ok(p, q) 判斷直線能不能走。找不到回傳 None."""
    import heapq
    (D, x0, y0, h, nx, ny), dx, dy = _field_for(pls)
    def node(p):
        i = int(round((p[0] - dx - x0) / h)); j = int(round((p[1] - dy - y0) / h))
        best = None
        for jj in range(j - 2, j + 3):
            for ii in range(i - 2, i + 3):
                if 0 <= ii < nx and 0 <= jj < ny and D[jj][ii] > h * 0.3:
                    d = (ii - i) ** 2 + (jj - j) ** 2
                    if best is None or d < best[0]: best = (d, ii, jj)
        return None if best is None else (best[1], best[2])
    s, t = node(a), node(b)
    if s is None or t is None: return None
    pt = lambda n: (x0 + n[0] * h + dx, y0 + n[1] * h + dy)
    openq = [(0.0, s)]; g = {s: 0.0}; par = {s: None}; R2 = math.sqrt(2)
    while openq:
        _, n = heapq.heappop(openq)
        if n == t: break
        for di, dj, c in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, R2), (1, -1, R2), (-1, 1, R2), (-1, -1, R2)):
            m = (n[0] + di, n[1] + dj)
            if not (0 <= m[0] < nx and 0 <= m[1] < ny) or D[m[1]][m[0]] <= h * 0.3: continue
            ng = g[n] + c
            if ng < g.get(m, 1e18):
                g[m] = ng; par[m] = n
                heapq.heappush(openq, (ng + math.hypot(m[0] - t[0], m[1] - t[1]), m))
    if t not in par: return None
    path = []; n = t
    while n is not None: path.append(pt(n)); n = par[n]
    path = [a] + path[::-1][1:-1] + [b]
    # 拉直：能直接看到的點就跳過去
    out = [a]; i = 0
    while i < len(path) - 1:
        j = len(path) - 1
        while j > i + 1 and not ok(path[i], path[j]): j -= 1
        if not ok(path[i], path[j]): return None
        out.append(path[j]); i = j
    return out[1:]
