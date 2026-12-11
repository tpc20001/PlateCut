"""讀 DXF（2D）→ 一塊一塊的「區域」→ 使用者點區域選：保留／挖穿／挖槽（深度）→ 零件.

不用選線段：程式自己算所有線、弧的交點，把線段在交點切開，再找出每一塊封閉區域（像在圖上點「面」）。
  - 中間插了相切線、線沒斷開、線交叉、重複的線、小縫隙（≤ 0.02）都沒關係
  - 沒有圍起來的線（中心線、標註的尾巴）自動忽略
  - 預設：最外圈裡面＝保留（材料），裡面另外圍起來的＝挖穿（孔）；使用者可以改
  - 挖槽碰到零件外面的那一邊＝開放邊：刀會切出去，不留牆
DXF 沒有板厚：板厚＝板材厚度（畫面上填的）。
支援：LINE、ARC、CIRCLE、LWPOLYLINE（含凸度）、POLYLINE、SPLINE、ELLIPSE、INSERT（圖塊）。單位看 $INSUNITS（英吋會換成 mm）。
"""
import math, re
from step2d import Part2D, loop_poly, poly_area, point_in_poly, _bspline_eval

TOL = 1e-3      # 點合併
GAP = 0.02      # 小縫隙自動接起來
SKIP_LAYER = re.compile(r'(DIM|TEXT|CENTER|HIDDEN|PHANTOM|DEFPOINTS|標註|尺寸|中心|虛線|BORDER|TITLE)', re.I)
SKIP_LTYPE = re.compile(r'(CENTER|HIDDEN|PHANTOM|DASH|DOT|中心|虛線)', re.I)


# ------------------------------------------------------------------ 讀檔
def _pairs(text):
    L = text.splitlines(); out = []
    for i in range(0, len(L) - 1, 2):
        try: out.append((int(L[i].strip()), L[i + 1].strip()))
        except ValueError: continue
    return out


def _entities(pairs):
    """→ header, layers{name: ltype}, blocks{name: (base, [ent])}, entities[ent]；ent＝(type, [(code, val)])."""
    header, layers, blocks, ents = {}, {}, {}, []
    sec = None; cur = None; blk = None; var = None; table_ent = None
    i = 0
    while i < len(pairs):
        c, v = pairs[i]
        if c == 0 and v == 'SECTION':
            sec = pairs[i + 1][1] if i + 1 < len(pairs) else None; i += 2; cur = None; continue
        if c == 0 and v == 'ENDSEC':
            sec = None; cur = None; i += 1; continue
        if sec == 'HEADER':
            if c == 9: var = v
            elif var: header.setdefault(var, v)
        elif sec == 'TABLES':
            if c == 0: table_ent = {'type': v}
            elif table_ent is not None and table_ent.get('type') == 'LAYER':
                if c == 2: table_ent['name'] = v
                if c == 6: table_ent['lt'] = v
                if 'name' in table_ent: layers[table_ent['name']] = table_ent.get('lt', '')
        elif sec in ('ENTITIES', 'BLOCKS'):
            if c == 0:
                if v == 'BLOCK': blk = {'name': '', 'base': (0.0, 0.0), 'ents': [], 'hdr': True}; cur = None
                elif v == 'ENDBLK':
                    if blk: blocks[blk['name']] = (blk['base'], blk['ents'])
                    blk = None; cur = None
                else:
                    cur = (v, []); (blk['ents'] if blk is not None else ents).append(cur)
                    if blk is not None: blk['hdr'] = False
            elif blk is not None and blk['hdr']:
                if c == 2: blk['name'] = v
                elif c == 10: blk['base'] = (float(v), blk['base'][1])
                elif c == 20: blk['base'] = (blk['base'][0], float(v))
            elif cur is not None:
                cur[1].append((c, v))
        i += 1
    return header, layers, blocks, ents


def _g(kv, code, default=None, cast=float):
    for c, v in kv:
        if c == code:
            try: return cast(v)
            except ValueError: return default
    return default


def _all(kv, code, cast=float):
    out = []
    for c, v in kv:
        if c == code:
            try: out.append(cast(v))
            except ValueError: pass
    return out


def _bulge_arc(p0, p1, b):
    """LWPOLYLINE 的凸度 → ('A', c, r, p0, p1, ccw)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]; ch = math.hypot(dx, dy)
    if ch < 1e-12: return None
    off = ch * (1 - b * b) / (4 * b)
    c = ((p0[0] + p1[0]) / 2 - dy / ch * off, (p0[1] + p1[1]) / 2 + dx / ch * off)
    return ('A', c, math.hypot(p0[0] - c[0], p0[1] - c[1]), p0, p1, b > 0)


def _poly_prims(verts, closed):
    """verts: [(x, y, bulge)] → 線／弧."""
    out = []; n = len(verts)
    for i in range(n if closed else n - 1):
        x0, y0, b = verts[i]; x1, y1, _ = verts[(i + 1) % n]
        if abs(b) > 1e-9:
            a = _bulge_arc((x0, y0), (x1, y1), b)
            if a: out.append(a)
        elif math.hypot(x1 - x0, y1 - y0) > 1e-9: out.append(('L', (x0, y0), (x1, y1)))
    return out


def _ent_prims(t, kv, blocks, depth=0):
    """一個圖元 → 原始圖形（自己的座標）：('L', p0, p1)、('A', c, r, ps, pe, ccw)、('C', c, r)."""
    ez = _g(kv, 230, 1.0)
    out = []
    if t == 'LINE':
        out.append(('L', (_g(kv, 10, 0), _g(kv, 20, 0)), (_g(kv, 11, 0), _g(kv, 21, 0))))
        ez = 1.0
    elif t == 'CIRCLE':
        out.append(('C', (_g(kv, 10, 0), _g(kv, 20, 0)), _g(kv, 40, 0)))
    elif t == 'ARC':
        c = (_g(kv, 10, 0), _g(kv, 20, 0)); r = _g(kv, 40, 0); a0 = math.radians(_g(kv, 50, 0)); a1 = math.radians(_g(kv, 51, 360))
        out.append(('A', c, r, (c[0] + r * math.cos(a0), c[1] + r * math.sin(a0)), (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1)), True))
    elif t == 'LWPOLYLINE':
        verts = []; cur = None
        for c, v in kv:
            if c == 10: cur = [float(v), 0.0, 0.0]; verts.append(cur)
            elif c == 20 and cur: cur[1] = float(v)
            elif c == 42 and cur: cur[2] = float(v)
        out += _poly_prims([tuple(x) for x in verts], bool(int(_g(kv, 70, 0)) & 1))
    elif t == 'POLYLINE':
        fl = int(_g(kv, 70, 0))
        if fl & (16 | 64): return []
        out += _poly_prims(kv and getattr(kv, 'verts', []) or [], bool(fl & 1))
    elif t == 'SPLINE':
        deg = int(_g(kv, 71, 3)); knots = _all(kv, 40); w = _all(kv, 41)
        xs, ys = _all(kv, 10), _all(kv, 20)
        ctrl = [(x, y, 0.0) for x, y in zip(xs, ys)]
        pts = []
        if ctrl and len(knots) == len(ctrl) + deg + 1:
            t0, t1 = knots[deg], knots[len(ctrl)]
            N = max(24, 12 * len(ctrl))
            for i in range(N + 1):
                tt = min(t0 + (t1 - t0) * i / N, t1 - 1e-12) if i < N else t1 - 1e-12
                p = _bspline_eval(deg, ctrl, knots, w if len(w) == len(ctrl) else None, tt); pts.append((p[0], p[1]))
            pts[-1] = (xs[-1], ys[-1]) if not (int(_g(kv, 70, 0)) & 1) else pts[0]
        else:
            pts = list(zip(_all(kv, 11), _all(kv, 21)))
        out += [('L', a, b) for a, b in zip(pts, pts[1:]) if math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-9]
        ez = 1.0
    elif t == 'ELLIPSE':
        c = (_g(kv, 10, 0), _g(kv, 20, 0)); M = (_g(kv, 11, 1), _g(kv, 21, 0)); k = _g(kv, 40, 1)
        s0, s1 = _g(kv, 41, 0), _g(kv, 42, 2 * math.pi)
        if s1 <= s0: s1 += 2 * math.pi
        mn = (-M[1] * k, M[0] * k); N = max(16, int(72 * (s1 - s0) / (2 * math.pi)))
        pts = [(c[0] + M[0] * math.cos(s) + mn[0] * math.sin(s), c[1] + M[1] * math.cos(s) + mn[1] * math.sin(s)) for s in (s0 + (s1 - s0) * i / N for i in range(N + 1))]
        out += [('L', a, b) for a, b in zip(pts, pts[1:])]
        ez = _g(kv, 230, 1.0)
    elif t == 'INSERT' and depth < 8:
        name = _g(kv, 2, '', str)
        if name.upper().startswith(('*D', '*T')) or name not in blocks: return []
        base, bents = blocks[name]
        sx, sy = _g(kv, 41, 1.0), _g(kv, 42, 1.0); rot = math.radians(_g(kv, 50, 0.0)); ins = (_g(kv, 10, 0), _g(kv, 20, 0))
        cs, sn = math.cos(rot), math.sin(rot)
        M = (sx * cs, -sy * sn, sx * sn, sy * cs)
        for bt, bkv in bents:
            if _skip(bt, bkv, {}): continue
            for pr in _ent_prims(bt, bkv, blocks, depth + 1):
                out.append(_xf(pr, M, (ins[0] - (M[0] * base[0] + M[1] * base[1]), ins[1] - (M[2] * base[0] + M[3] * base[1]))))
    if ez < 0:      # OCS 朝下（鏡射）：x 反過來
        out = [_xf(p, (-1, 0, 0, 1), (0, 0)) for p in out]
    return out


def _xf(pr, M, T):
    """仿射轉換（含鏡射，鏡射時弧的方向反過來；不等比例縮放的弧改成小段直線）."""
    f = lambda p: (M[0] * p[0] + M[1] * p[1] + T[0], M[2] * p[0] + M[3] * p[1] + T[1])
    det = M[0] * M[3] - M[1] * M[2]; s = math.sqrt(abs(det))
    uni = abs(math.hypot(M[0], M[2]) - math.hypot(M[1], M[3])) < 1e-9
    if pr[0] == 'L': return ('L', f(pr[1]), f(pr[2]))
    if not uni:
        pts = _arc_pts(pr); return ('P', [f(p) for p in pts])
    if pr[0] == 'C': return ('C', f(pr[1]), pr[2] * s)
    return ('A', f(pr[1]), pr[2] * s, f(pr[3]), f(pr[4]), pr[5] if det > 0 else not pr[5])


def _arc_pts(pr, n=48):
    if pr[0] == 'C': c, r, a0, sw = pr[1], pr[2], 0.0, 2 * math.pi
    else:
        c, r = pr[1], pr[2]; a0 = math.atan2(pr[3][1] - c[1], pr[3][0] - c[0]); a1 = math.atan2(pr[4][1] - c[1], pr[4][0] - c[0])
        sw = (a1 - a0) % (2 * math.pi) if pr[5] else -((a0 - a1) % (2 * math.pi))
    return [(c[0] + r * math.cos(a0 + sw * i / n), c[1] + r * math.sin(a0 + sw * i / n)) for i in range(n + 1)]


def _skip(t, kv, layers):
    if _g(kv, 67, 0, int) == 1: return True                          # 圖紙空間
    lay = _g(kv, 8, '0', str); lt = _g(kv, 6, '', str) or layers.get(lay, '')
    return bool(SKIP_LAYER.search(lay) or SKIP_LTYPE.search(lt))


def read_prims(text):
    pairs = _pairs(text)
    # POLYLINE 後面跟著 VERTEX…SEQEND：先合起來
    header, layers, blocks, ents = _entities(pairs)
    def fold(L):
        out = []; cur = None
        for t, kv in L:
            if t == 'POLYLINE': cur = _KV(kv); out.append(('POLYLINE', cur))
            elif t == 'VERTEX' and cur is not None:
                if _g(kv, 70, 0, int) & 16: continue
                cur.verts.append((_g(kv, 10, 0), _g(kv, 20, 0), _g(kv, 42, 0)))
            elif t == 'SEQEND': cur = None
            else: out.append((t, kv))
        return out
    ents = fold(ents); blocks = {k: (b, fold(e)) for k, (b, e) in blocks.items()}
    u = {1: 25.4, 2: 304.8, 5: 10.0, 6: 1000.0, 8: 0.0000254, 9: 0.0254}.get(int(float(header.get('$INSUNITS', 4) or 4)), 1.0)
    prims = []
    for t, kv in ents:
        if _skip(t, kv, layers): continue
        prims += _ent_prims(t, kv, blocks)
    if u != 1.0: prims = [_xf(p, (u, 0, 0, u), (0, 0)) for p in prims]
    return prims, (u != 1.0)


class _KV(list):
    def __init__(self, kv): super().__init__(kv); self.verts = []


# ------------------------------------------------------------------ 幾何：統一成 線（p0,p1）／弧（c, r, a0, sw>0）
class Seg:
    __slots__ = ('k', 'p0', 'p1', 'c', 'r', 'a0', 'sw')

    def at(self, t):
        if self.k == 'L': return (self.p0[0] + (self.p1[0] - self.p0[0]) * t, self.p0[1] + (self.p1[1] - self.p0[1]) * t)
        a = self.a0 + self.sw * t; return (self.c[0] + self.r * math.cos(a), self.c[1] + self.r * math.sin(a))

    def length(self): return math.hypot(self.p1[0] - self.p0[0], self.p1[1] - self.p0[1]) if self.k == 'L' else self.r * self.sw

    def bbox(self):
        if self.k == 'L': return (min(self.p0[0], self.p1[0]), min(self.p0[1], self.p1[1]), max(self.p0[0], self.p1[0]), max(self.p0[1], self.p1[1]))
        pts = [self.p0, self.p1]
        for q in range(8):
            a = q * math.pi / 2
            if self._has(a): pts.append((self.c[0] + self.r * math.cos(a), self.c[1] + self.r * math.sin(a)))
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))

    def _has(self, a, eps=1e-9):
        return (a - self.a0) % (2 * math.pi) <= self.sw + eps

    def tpar(self, a):      # 角度 → 0..1（可以稍微超出）
        d = (a - self.a0) % (2 * math.pi)
        if d > self.sw + (2 * math.pi - self.sw) / 2: d -= 2 * math.pi
        return d / self.sw


def mk_line(p0, p1):
    s = Seg(); s.k = 'L'; s.p0, s.p1 = p0, p1; return s


def mk_arc(c, r, a0, sw):
    s = Seg(); s.k = 'A'; s.c, s.r, s.a0, s.sw = c, r, a0, sw
    s.p0 = s.at(0); s.p1 = s.at(1); return s


def to_segs(prims):
    out = []
    for p in prims:
        if p[0] == 'L':
            if math.hypot(p[2][0] - p[1][0], p[2][1] - p[1][1]) > TOL: out.append(mk_line(p[1], p[2]))
        elif p[0] == 'P':
            out += [mk_line(a, b) for a, b in zip(p[1], p[1][1:]) if math.hypot(a[0] - b[0], a[1] - b[1]) > TOL]
        elif p[0] == 'C':
            if p[2] > TOL: out += [mk_arc(p[1], p[2], 0.0, math.pi), mk_arc(p[1], p[2], math.pi, math.pi)]
        else:
            c, r, ps, pe, ccw = p[1], p[2], p[3], p[4], p[5]
            if r <= TOL: continue
            if not ccw: ps, pe = pe, ps
            a0 = math.atan2(ps[1] - c[1], ps[0] - c[0]); a1 = math.atan2(pe[1] - c[1], pe[0] - c[0])
            sw = (a1 - a0) % (2 * math.pi)
            if sw < 1e-9: sw = 2 * math.pi
            if sw * r <= TOL: continue
            if sw > math.pi * 1.5:
                out += [mk_arc(c, r, a0, sw / 2), mk_arc(c, r, a0 + sw / 2, sw / 2)]
            else: out.append(mk_arc(c, r, a0, sw))
    return out


def _isects(a, b, g):
    """a、b 的交點 → [(ta, tb)]（g＝縫隙容許，參數可以稍微超出 0～1）."""
    res = []
    if a.k == 'L' and b.k == 'L':
        d1 = (a.p1[0] - a.p0[0], a.p1[1] - a.p0[1]); d2 = (b.p1[0] - b.p0[0], b.p1[1] - b.p0[1])
        L1, L2 = math.hypot(*d1), math.hypot(*d2)
        den = d1[0] * d2[1] - d1[1] * d2[0]; w = (b.p0[0] - a.p0[0], b.p0[1] - a.p0[1])
        if abs(den) < 1e-12 * L1 * L2 or abs(den) / (L1 * L2) < 1e-9:
            # 平行：同一直線上 → 端點互相落在對方上
            if abs(w[0] * d1[1] - w[1] * d1[0]) / L1 > TOL: return res
            for p, s1, s2 in ((b.p0, a, b), (b.p1, a, b)):
                t = ((p[0] - a.p0[0]) * d1[0] + (p[1] - a.p0[1]) * d1[1]) / (L1 * L1)
                if -1e-9 < t < 1 + 1e-9: res.append((t, 0.0 if p is b.p0 else 1.0))
            for p in (a.p0, a.p1):
                t = ((p[0] - b.p0[0]) * d2[0] + (p[1] - b.p0[1]) * d2[1]) / (L2 * L2)
                if -1e-9 < t < 1 + 1e-9: res.append((0.0 if p is a.p0 else 1.0, t))
            return res
        ta = (w[0] * d2[1] - w[1] * d2[0]) / den; tb = (w[0] * d1[1] - w[1] * d1[0]) / den
        ea, eb = g / L1, g / L2
        if -ea <= ta <= 1 + ea and -eb <= tb <= 1 + eb: res.append((ta, tb))
        return res
    if a.k == 'A' and b.k == 'L': return [(y, x) for x, y in _isects(b, a, g)]
    if a.k == 'L':
        d = (a.p1[0] - a.p0[0], a.p1[1] - a.p0[1]); L = math.hypot(*d); f = (a.p0[0] - b.c[0], a.p0[1] - b.c[1])
        A = d[0] ** 2 + d[1] ** 2; B = 2 * (f[0] * d[0] + f[1] * d[1]); C = f[0] ** 2 + f[1] ** 2 - b.r ** 2
        disc = B * B - 4 * A * C
        # 相切（距離差 ≤ 容許）也算一點
        dperp = abs(f[0] * d[1] - f[1] * d[0]) / L
        if disc < 0:
            if abs(dperp - b.r) > TOL: return res
            ts = [-B / (2 * A)]
        else:
            sq = math.sqrt(disc); ts = [(-B - sq) / (2 * A), (-B + sq) / (2 * A)]
            if sq / (2 * A) * L < TOL: ts = [-B / (2 * A)]
        for t in ts:
            if -g / L <= t <= 1 + g / L:
                p = a.at(t); tb = b.tpar(math.atan2(p[1] - b.c[1], p[0] - b.c[0]))
                if -g / b.length() <= tb <= 1 + g / b.length(): res.append((t, tb))
        return res
    # 弧 × 弧
    dx, dy = b.c[0] - a.c[0], b.c[1] - a.c[1]; d = math.hypot(dx, dy)
    if d < TOL and abs(a.r - b.r) < TOL:      # 同一個圓：端點互相落在對方上
        for p, tb in ((b.p0, 0.0), (b.p1, 1.0)):
            ta = a.tpar(math.atan2(p[1] - a.c[1], p[0] - a.c[0]))
            if -1e-9 < ta < 1 + 1e-9: res.append((ta, tb))
        for p, ta in ((a.p0, 0.0), (a.p1, 1.0)):
            tb = b.tpar(math.atan2(p[1] - b.c[1], p[0] - b.c[0]))
            if -1e-9 < tb < 1 + 1e-9: res.append((ta, tb))
        return res
    if d < 1e-12 or d > a.r + b.r + TOL or d < abs(a.r - b.r) - TOL: return res
    x = (d * d + a.r * a.r - b.r * b.r) / (2 * d); h2 = a.r * a.r - x * x; h = math.sqrt(max(0.0, h2))
    base = (a.c[0] + dx * x / d, a.c[1] + dy * x / d)
    pts = [base] if h < TOL / 2 else [(base[0] - dy * h / d, base[1] + dx * h / d), (base[0] + dy * h / d, base[1] - dx * h / d)]
    for p in pts:
        ta = a.tpar(math.atan2(p[1] - a.c[1], p[0] - a.c[0])); tb = b.tpar(math.atan2(p[1] - b.c[1], p[0] - b.c[0]))
        if -g / a.length() <= ta <= 1 + g / a.length() and -g / b.length() <= tb <= 1 + g / b.length(): res.append((ta, tb))
    return res


class _Snap:
    """點合併：距離 ≤ tol 的當成同一點."""
    def __init__(self, tol): self.tol = tol; self.grid = {}; self.pts = []

    def id(self, p):
        k = (round(p[0] / self.tol), round(p[1] / self.tol))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self.grid.get((k[0] + dx, k[1] + dy), ()):
                    q = self.pts[i]
                    if math.hypot(p[0] - q[0], p[1] - q[1]) <= self.tol: return i
        self.pts.append(p); self.grid.setdefault(k, []).append(len(self.pts) - 1); return len(self.pts) - 1


# ------------------------------------------------------------------ 平面切割 → 區域
class Regions:
    """edges：[(u, v, seg)]（seg 從 u 到 v）；faces：[{'he': [(edge, dir)], 'area', 'poly', 'pt'}]."""

    def __init__(self, segs, gap=GAP):
        self.gap = gap
        self.warn = []
        n = len(segs)
        # 1) 端點小縫隙：端點靠得很近的先合在一起
        sn = _Snap(gap)
        for s in segs: sn.id(s.p0); sn.id(s.p1)
        # 2) 交點
        cuts = [[0.0, 1.0] for _ in range(n)]
        bbs = [s.bbox() for s in segs]
        order = sorted(range(n), key=lambda i: bbs[i][0])
        for ii, i in enumerate(order):
            bi = bbs[i]
            for j in order[ii + 1:]:
                bj = bbs[j]
                if bj[0] > bi[2] + gap: break
                if bj[1] > bi[3] + gap or bj[3] < bi[1] - gap: continue
                for ta, tb in _isects(segs[i], segs[j], gap):
                    cuts[i].append(min(1.0, max(0.0, ta))); cuts[j].append(min(1.0, max(0.0, tb)))
        # 3) 切開、合併點
        sp = _Snap(TOL * 5); raw = []
        for i, s in enumerate(segs):
            ts = sorted(set(round(t, 9) for t in cuts[i]))
            for t0, t1 in zip(ts, ts[1:]):
                if (t1 - t0) * s.length() <= TOL: continue
                a, b = s.at(t0), s.at(t1)
                # 端點貼到 GAP 合併後的位置
                a = sn.pts[sn.id(a)] if math.hypot(*_sub(sn.pts[sn.id(a)], a)) <= gap else a
                b = sn.pts[sn.id(b)] if math.hypot(*_sub(sn.pts[sn.id(b)], b)) <= gap else b
                u, v = sp.id(a), sp.id(b)
                if u == v: continue
                sub = mk_line(a, b) if s.k == 'L' else mk_arc(s.c, s.r, s.a0 + s.sw * t0, s.sw * (t1 - t0))
                raw.append((u, v, sub))
        self.P = sp.pts
        # 4) 重複的邊拿掉（同樣兩點、同樣中點）
        seen = {}; edges = []
        for u, v, s in raw:
            m = s.at(0.5); key = (min(u, v), max(u, v), round(m[0] / (TOL * 5)), round(m[1] / (TOL * 5)))
            if key in seen: continue
            seen[key] = 1; edges.append((u, v, s))
        # 5) 沒圍起來的線（一端沒接東西）一直剪掉
        alive = [True] * len(edges); deg = {}
        for u, v, _ in edges: deg[u] = deg.get(u, 0) + 1; deg[v] = deg.get(v, 0) + 1
        inc = {}
        for k, (u, v, _) in enumerate(edges): inc.setdefault(u, []).append(k); inc.setdefault(v, []).append(k)
        stack = [p for p, d in deg.items() if d == 1]; pruned = 0
        while stack:
            p = stack.pop()
            if deg.get(p, 0) != 1: continue
            for k in inc[p]:
                if alive[k]:
                    alive[k] = False; pruned += 1
                    u, v, _ = edges[k]; deg[u] -= 1; deg[v] -= 1
                    q = v if u == p else u
                    if deg[q] == 1: stack.append(q)
                    break
        self.edges = [e for k, e in enumerate(edges) if alive[k]]
        self.open_lines = pruned
        self._faces()

    # 半邊：(k, 0)＝u→v，(k, 1)＝v→u
    def _dir(self, k, d):
        u, v, s = self.edges[k]
        if s.k == 'L':
            t = (s.p1[0] - s.p0[0], s.p1[1] - s.p0[1]) if d == 0 else (s.p0[0] - s.p1[0], s.p0[1] - s.p1[1])
            return math.atan2(t[1], t[0]), 0.0
        a = s.a0 if d == 0 else s.a0 + s.sw
        if d == 0: return math.atan2(math.cos(a), -math.sin(a)), 1.0 / s.r
        return math.atan2(-math.cos(a), math.sin(a)), -1.0 / s.r

    def _faces(self):
        out = {}
        for k, (u, v, s) in enumerate(self.edges):
            out.setdefault(u, []).append((k, 0)); out.setdefault(v, []).append((k, 1))
        self.out = {}
        for p, L in out.items():
            keyed = []
            for h in L:
                th, kk = self._dir(*h); keyed.append((th, kk, h))
            keyed.sort(key=lambda x: (x[0], x[1]))
            # 角度幾乎一樣（相切）→ 用曲率分先後（已經排過）；把接近 -π 的跟 π 視為同一個角度：簡單處理
            self.out[p] = [h for *_, h in keyed]
        used = set(); faces = []
        for k in range(len(self.edges)):
            for d in (0, 1):
                if (k, d) in used: continue
                cyc = []; h = (k, d); guard = 0
                while h not in used and guard < 100000:
                    used.add(h); cyc.append(h); guard += 1
                    kk, dd = h; u, v, _ = self.edges[kk]; end = v if dd == 0 else u
                    L = self.out[end]; tw = (kk, 1 - dd); i = L.index(tw)
                    h = L[(i - 1) % len(L)]          # 反方向的順時針下一條 → 區域在左手邊
                segs = [self.seg2d(h) for h in cyc]
                pts = loop_poly(segs, 6)
                ar = poly_area(pts) if len(pts) >= 3 else 0.0
                xs = [q[0] for q in pts] or [0]; ys = [q[1] for q in pts] or [0]
                faces.append({'he': cyc, 'area': ar, 'poly': pts, 'segs': segs, 'bb': (min(xs), min(ys), max(xs), max(ys))})
        self.cycles = faces
        self.faces = [f for f in faces if f['area'] > 1e-6]
        self.outers = [f for f in faces if f['area'] < -1e-6]       # 每一群線的最外圈（順時針）
        size = max(1.0, max((abs(f['area']) for f in faces), default=1.0) ** 0.5)
        for f in self.faces: f['pt'] = self._inner_pt(f, size)
        # 每個半邊屬於哪個區域（-1＝外面；外圈會被換成包住它的區域）
        self.he_face = {}
        for i, f in enumerate(self.faces):
            for h in f['he']: self.he_face[h] = i
        # 一群一群相連的線（component）
        par = {}
        def fd(x):
            while par.get(x, x) != x: par[x] = par.get(par[x], par[x]); x = par[x]
            return x
        for u, v, _ in self.edges: par[fd(u)] = fd(v)
        comp = lambda cyc: fd(self.edges[cyc['he'][0][0]][0])
        for c in self.cycles: c['comp'] = comp(c)
        self.gF = _Grid(self.faces); self.gO = _Grid(self.outers)
        for o in self.outers:
            host = self.locate(o['poly'][0], skip_cycle=o)
            for h in o['he']: self.he_face[h] = host
        # 圖框、標題欄 → 不算材料
        self.frames = self._find_frames()
        self.frame_note = ''
        if self.frames:
            fr_out = [o for o in self.outers if o['comp'] in self.frames]
            inner = min(fr_out, key=lambda o: abs(o['area']))          # 最裡面那一圈框
            self.ignored = set(self.frames)
            tiny = 0.005 * abs(inner['area']); self.small = 0
            for o in self.outers:                                     # 框外面（標題欄、框邊的東西）也不要
                if o['comp'] in self.frames: continue
                if not _pin(o['poly'][0], inner): self.ignored.add(o['comp'])
                elif abs(o['area']) < tiny and not any(_pin(o['poly'][0], x) for x in self.outers if x is not o and x['comp'] not in self.frames and abs(x['area']) >= tiny):
                    self.ignored.add(o['comp']); self.small += 1       # 有圖框時，很小的圖形（文字、Logo）預設不要（在零件裡面的孔不算）
            self.frame_note = f'ℹ 圖框、標題欄已經忽略（{len(self.frames)} 層框）' + (f'，{self.small} 個很小的圖形（文字、Logo）也先不要，可以在「🎯 選區域」改' if self.small else '')
        else: self.ignored = set()
        # 預設：被「幾群線的外圈」包住奇數次＝材料（圖框不算）
        outs = [o for o in self.outers if o['comp'] not in self.ignored]
        for f in self.faces:
            if f['comp'] in self.ignored: f['material'] = False; continue
            cnt = sum(1 for k in self.gO.near(f['pt']) if self.outers[k]['comp'] not in self.ignored and _pin(f['pt'], self.outers[k]))
            f['material'] = cnt % 2 == 1
        # 孔裡面的同心圖形（沉頭孔、螺牙符號畫兩圈）→ 也是孔，不是掉在孔裡的小零件
        def bbc(poly): xs = [p[0] for p in poly]; ys = [p[1] for p in poly]; return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(max(xs) - min(xs), max(ys) - min(ys)))
        self.concentric = 0
        for o in outs:
            host = self.he_face.get(o['he'][0], -1)
            if host < 0 or self.faces[host]['material']: continue
            hc, oc = bbc(self.faces[host]['poly']), bbc(o['poly'])
            if math.hypot(hc[0] - oc[0], hc[1] - oc[1]) <= 0.05 * hc[2] and oc[2] < hc[2]:
                for f in self.faces:
                    if f['comp'] == o['comp'] and f['material']: f['material'] = False
                self.concentric += 1
        # 工程圖（有圖框）：等角視圖、細長沒孔的側視圖 → 預設不要（主視圖留著）
        self.views = 0
        if self.frames:
            roots = [o for o in outs if not any(x is not o and abs(x['area']) > abs(o['area']) and _pin(o['poly'][0], x) for x in outs)]
            def kind(o):
                L = tot = 0.0
                for h in o['he']:
                    s = self.seg2d(h); a, b = s[1], s[2]; ln = math.hypot(b[0] - a[0], b[1] - a[1]); tot += ln
                    if s[0] == 'L' and ln > 0:
                        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
                        if min(abs(ang - 30), abs(ang - 150)) < 3: L += ln
                if tot and L / tot > 0.35: return 'iso'
                xs = [q[0] for q in o['poly']]; ys = [q[1] for q in o['poly']]; w, hh = max(xs) - min(xs), max(ys) - min(ys)
                holes = any(x is not o and _pin(x['poly'][0], o) for x in outs)
                if min(w, hh) / max(w, hh, 1e-9) < 0.12 and not holes: return 'side'
                return 'main'
            K = {id(o): kind(o) for o in roots}
            if len(roots) > 1 and any(k == 'main' for k in K.values()):
                for o in roots:
                    if K[id(o)] == 'main': continue
                    for f in self.faces:
                        if f['comp'] == o['comp']: f['material'] = False
                    self.views += 1

    def _find_frames(self):
        """圖框：包住全部圖形的外框，而且（紙張大小／連著標題欄的格子／外框裡面的內框）。最多 4 層."""
        def bb(poly): xs = [p[0] for p in poly]; ys = [p[1] for p in poly]; return (min(xs), min(ys), max(xs), max(ys))
        nfaces = {}
        for f in self.faces: nfaces[f['comp']] = nfaces.get(f['comp'], 0) + 1
        frames = []; prev = None
        rest = list(self.outers)
        for _ in range(4):
            if len(rest) < 2: break
            B = [bb(o['poly']) for o in rest]
            ov = (min(b[0] for b in B), min(b[1] for b in B), max(b[2] for b in B), max(b[3] for b in B))
            sz = max(ov[2] - ov[0], ov[3] - ov[1]); tol = 0.03 * sz
            hit = None
            for o, b in sorted(zip(rest, B), key=lambda x: x[0]['area']):      # 大的先
                inside = [x for x in rest if x is not o and _pin(x['poly'][0], o)]
                if not inside: continue
                full = all(abs(b[k] - ov[k]) <= tol for k in range(4))
                if not full and len(inside) < 0.8 * (len(rest) - 1): continue      # 包住全部，或至少 80% 的圖形
                w, h = b[2] - b[0], b[3] - b[1]
                sg = [self.seg2d(hh) for hh in o['he']]
                per = lambda s: math.hypot(s[2][0] - s[1][0], s[2][1] - s[1][1])
                tot = sum(per(s) for s in sg) or 1.0
                axl = sum(per(s) for s in sg if s[0] == 'L' and (abs(s[1][0] - s[2][0]) <= 1e-3 * per(s) + 1e-6 or abs(s[1][1] - s[2][1]) <= 1e-3 * per(s) + 1e-6))   # 容許 0.06° 的誤差
                if axl < 0.9 * tot: break                                 # 圖框：周長 90% 以上是水平／垂直的直線（星形、斜邊、圓弧外框都不是）
                rect = axl >= 0.98 * tot and abs(o['area']) >= 0.98 * w * h   # 長方形（被標題欄切成很多段也算）
                paper = rect and _paper(w, h)
                big_face = max((f['area'] for f in self.faces if f['comp'] == o['comp']), default=0)
                cells = rect and nfaces.get(o['comp'], 0) >= 4 and big_face >= 0.6 * abs(o['area'])   # 連著標題欄的格子（中間的繪圖區要佔大部分）
                inner = prev is not None and w >= 0.8 * (prev[2] - prev[0]) and h >= 0.8 * (prev[3] - prev[1])
                big = [x for x in inside if abs(x['area']) >= 0.03 * abs(o['area'])]
                def cc(c): b_ = c['bb']; return ((b_[0] + b_[2]) / 2, (b_[1] + b_[3]) / 2, max(b_[2] - b_[0], b_[3] - b_[1]))
                def concentric(x, y): a_, b_ = cc(x), cc(y); return math.hypot(a_[0] - b_[0], a_[1] - b_[1]) <= 0.05 * a_[2]
                nested = any(_pin(y['poly'][0], x) and not concentric(x, y) for x in big for y in inside if y is not x)   # 裡面有「自己也帶孔」的大圖形＝零件（同心的是沉頭孔，不算）
                if paper or cells or inner or nested: hit = (o, b); break
                break
            if not hit: break
            o, b = hit; frames.append(o['comp']); prev = b
            rest = [x for x in rest if x['comp'] != o['comp'] and _pin(x['poly'][0], o)]
        return set(frames)

    def locate(self, p, skip_cycle=None):
        """點 p 落在哪個區域（最小的那個；外圈自己那群不算）."""
        best = -1; ba = None; own = skip_cycle['comp'] if skip_cycle else None
        for i in self.gF.near(p):
            f = self.faces[i]
            if f['comp'] == own: continue
            if _pin(p, f) and (ba is None or f['area'] < ba): best, ba = i, f['area']
        return best

    def _inner_pt(self, f, size):
        """區域裡面的一點：從最長的那段邊往左一點點."""
        best = None
        for h in f['he']:                                  # 最長的直線邊優先（圓弧畫成折線會內縮，點容易掉到外面）
            s = self.edges[h[0]][2]; L = s.length() * (1.0 if s.k == 'L' else 0.5)
            if best is None or L > best[0]: best = (L, h)
        _, (k, d) = best; s = self.edges[k][2]; L = s.length()
        m = s.at(0.5); th, _ = self._dir(k, d)
        if s.k == 'A':
            a = s.a0 + s.sw / 2; th = math.atan2(math.cos(a), -math.sin(a)) if d == 0 else math.atan2(-math.cos(a), math.sin(a))
        for e in (min(0.05, L * 0.05, size * 0.01), 0.005, 0.0005, 0.15, 0.4, 1.0, 2.5):
            if e > size * 0.3: continue
            q = (m[0] - math.sin(th) * e, m[1] + math.cos(th) * e)
            if _pin(q, f): return q
        P = f['poly']; n = len(P); ys = [q[1] for q in P]                  # 最後手段：掃水平線找裡面的點
        for kk in range(1, 20):
            y = min(ys) + (max(ys) - min(ys)) * kk / 20; X = []
            for i in range(n):
                (x0, y0), (x1, y1) = P[i], P[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0): X.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            X.sort()
            if len(X) >= 2 and X[1] - X[0] > 1e-6:
                q = ((X[0] + X[1]) / 2, y)
                if _pin(q, f): return q
        return m

    def seg2d(self, h):
        """半邊 → step2d 的段格式."""
        k, d = h; u, v, s = self.edges[k]
        a, b = (self.P[u], self.P[v]) if d == 0 else (self.P[v], self.P[u])
        if s.k == 'L': return ('L', a, b)
        return ('A', a, b, s.c, d == 0)


PAPERS = [(1189, 841), (841, 594), (594, 420), (420, 297), (297, 210), (210, 148), (279.4, 215.9), (431.8, 279.4), (355.6, 215.9)]


def _paper(w, h):
    """紙張大小（A0～A5、Letter、Tabloid、Legal；比例 1:1、1:2、1:5、1:10），±2%."""
    w, h = max(w, h), min(w, h)
    for s in (1, 2, 5, 10):
        for W, H in PAPERS:
            if abs(w - W * s) <= 0.02 * W * s and abs(h - H * s) <= 0.02 * H * s: return True
    return False


class _Grid:
    """格子索引：找「外框蓋到這個點」的圈，不用每次全部比."""
    def __init__(self, items, n=48):
        bbs = [c['bb'] for c in items] or [(0, 0, 1, 1)]
        self.x0 = min(b[0] for b in bbs); self.y0 = min(b[1] for b in bbs)
        self.cs = max(max(b[2] for b in bbs) - self.x0, max(b[3] for b in bbs) - self.y0, 1e-6) / n
        self.cells = {}
        for i, b in enumerate(c['bb'] for c in items):
            for gx in range(int((b[0] - self.x0) / self.cs), int((b[2] - self.x0) / self.cs) + 1):
                for gy in range(int((b[1] - self.y0) / self.cs), int((b[3] - self.y0) / self.cs) + 1):
                    self.cells.setdefault((gx, gy), []).append(i)

    def near(self, p):
        return self.cells.get((int((p[0] - self.x0) / self.cs), int((p[1] - self.y0) / self.cs)), ())


def _pin(p, c):
    """點在不在這一圈裡（先用外框快篩）."""
    b = c['bb']
    return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3] and point_in_poly(p, c['poly'])


def _sub(a, b): return (a[0] - b[0], a[1] - b[1])


def _chain(hes, R):
    """一堆半邊 → 封閉迴圈（每個點只用一次的簡單接法）."""
    by = {}
    for h in hes:
        k, d = h; u, v, _ = R.edges[k]; st = u if d == 0 else v
        by.setdefault(st, []).append(h)
    loops = []; used = set()
    for h0 in hes:
        if h0 in used: continue
        lp = []; h = h0
        while h is not None and h not in used:
            used.add(h); lp.append(R.seg2d(h))
            k, d = h; u, v, _ = R.edges[k]; end = v if d == 0 else u
            nx = [x for x in by.get(end, []) if x not in used]
            h = nx[0] if nx else None
        if lp: loops.append(lp)
    return loops


# ------------------------------------------------------------------ 主流程
def load(raw):
    text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw)
    if '\nSECTION' not in text.replace('\r', ''): raise ValueError('這不是 DXF 文字檔（二進位 DXF 請另存成 ASCII）')
    prims, conv = read_prims(text)
    segs = to_segs(prims)
    if not segs: raise ValueError('DXF 裡面沒有線、弧、圓')
    R = Regions(segs)
    if R.open_lines:      # 有沒接起來的線：放寬到 0.1 再試，比較好就用（別的 CAD 轉出來常常差一點點）
        R2 = Regions(segs, 0.1)
        if len(R2.faces) > len(R.faces) or (len(R2.faces) == len(R.faces) and R2.open_lines < R.open_lines): R2.loose = True; R = R2
    if not R.faces: raise ValueError('找不到圍起來的區域（線有沒有接起來？）')
    R.conv = conv
    return R


def default_status(R):
    return ['keep' if f['material'] else 'hole' for f in R.faces]


def build(R, status, stem):
    """status[i]：'keep'＝保留、'hole'＝挖穿、數字＝挖槽深度 → [Part2D]."""
    nF = len(R.faces)
    def mat(i): return i >= 0 and status[i] != 'hole'
    def dep(i): return float(status[i]) if i >= 0 and status[i] not in ('keep', 'hole') else 0.0
    # 零件＝相連的材料區域
    par = list(range(nF))
    def fd(x):
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    for k in range(len(R.edges)):
        a, b = R.he_face.get((k, 0), -1), R.he_face.get((k, 1), -1)
        if mat(a) and mat(b): par[fd(a)] = fd(b)
    groups = {}
    for i in range(nF):
        if mat(i): groups.setdefault(fd(i), []).append(i)
    depths = sorted(set(dep(i) for i in range(nF) if mat(i) and dep(i) > 0))
    parts = []
    glist = sorted(groups.values(), key=lambda g: (min(min(p[1] for p in R.faces[i]['poly']) for i in g), min(min(p[0] for p in R.faces[i]['poly']) for i in g)))
    for gi, g in enumerate(glist):
        G = set(g)
        pt = Part2D(stem if len(glist) == 1 else f'{stem}-{gi + 1}')
        pt.thickness = 0.0; pt.solid = gi; pt.dxf = True
        # 穿透：材料 | 非材料 的邊（半邊在材料那一側）
        thr = [h for h, f in R.he_face.items() if f in G and not mat(R.he_face.get((h[0], 1 - h[1]), -1))]
        pt.through = _chain(thr, R)
        for d in depths:
            inR = lambda i: i in G and dep(i) >= d - 1e-9
            hes = [h for h, f in R.he_face.items() if inR(f) and not inR(R.he_face.get((h[0], 1 - h[1]), -1))]
            if not hes: continue
            opens = []
            for h in hes:
                o = R.he_face.get((h[0], 1 - h[1]), -1)
                if not mat(o):
                    s = R.seg2d(h); opens.append(_mid(s))
            pt.pockets.append({'depth': round(d, 4), 'loops': _chain(hes, R), 'open': [[round(x, 6), round(y, 6)] for x, y in opens]})
        xs, ys = [], []
        for lp in pt.through:
            for x, y in loop_poly(lp): xs.append(x); ys.append(y)
        if xs: pt.bbox = (min(xs), min(ys), max(xs), max(ys))
        if any(p['open'] for p in pt.pockets): pt.warnings.append('ℹ 挖槽碰到外框的那一邊會切出去（不留牆）')
        parts.append(pt)
    if parts:
        if R.open_lines: parts[0].warnings.append(f'ℹ 有 {R.open_lines} 段沒圍起來的線（中心線、標註…），已經忽略')
        if getattr(R, 'conv', False): parts[0].warnings.append('ℹ DXF 單位不是 mm，已經換算成 mm')
        if getattr(R, 'loose', False): parts[0].warnings.append('ℹ 有些線頭沒接好（差 0.1 以內），已經自動接起來')
        if getattr(R, 'frame_note', ''): parts[0].warnings.append(R.frame_note)
        if getattr(R, 'views', 0): parts[0].warnings.append(f'ℹ {R.views} 個其他視圖（側視圖、等角視圖）先不要，可以在「🎯 選區域」按「保留」加回來')
        if getattr(R, 'concentric', 0): parts[0].warnings.append(f'ℹ {R.concentric} 個孔裡面有同心圓（沉頭孔、螺牙符號），當成孔')
    return parts


def _mid(s):
    if s[0] == 'L': return ((s[1][0] + s[2][0]) / 2, (s[1][1] + s[2][1]) / 2)
    p0, p1, c, ccw = s[1], s[2], s[3], s[4]
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0]); a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
    sw = (a1 - a0) % (2 * math.pi) if ccw else -((a0 - a1) % (2 * math.pi))
    r = math.hypot(p0[0] - c[0], p0[1] - c[1]); a = a0 + sw / 2
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


def view(R, status):
    """給畫面畫：每個區域的形狀、狀態、標籤位置."""
    out = []
    for i, f in enumerate(R.faces):
        out.append({'i': i, 'poly': [[round(x, 4), round(y, 4)] for x, y in loop_poly(f['segs'], 8)], 'area': round(f['area'], 4),
                    'pt': [round(f['pt'][0], 4), round(f['pt'][1], 4)], 'st': status[i]})
    xs = [p[0] for f in out for p in f['poly']]; ys = [p[1] for f in out for p in f['poly']]
    return {'faces': out, 'bbox': [min(xs), min(ys), max(xs), max(ys)] if xs else [0, 0, 1, 1]}
