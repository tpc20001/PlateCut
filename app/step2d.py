"""STEP → 2D 板件（不用任何外部套件）.

讀 SolidWorks 等軟體轉出的 STEP（AP203/AP214/AP242 的 B-rep），每個實體當一個零件：
  - 自動找板厚方向（面積最大的那組平行平面）、頂面、底面
  - 穿透輪廓＝底面的所有邊界（外框＋孔）
  - 口袋＝頂面和底面之間、朝上的平面（深度＝頂面 − 那個面）
邊：直線、圓／圓弧保留成真的線和弧（NC 才會出 G2/G3），其他曲線（B-spline、橢圓）切成小直線。

座標：Z0＝零件頂面；XY 平面看下去跟 SolidWorks 的上視圖一樣（板厚方向是 Z 的話）。
"""
import math, re
from pathlib import Path

EPS = 1e-6
TOL = 1e-3          # 點對點的容許誤差（mm）


# ------------------------------------------------------------------ 讀 STEP 文字
def _decode_str(s):
    """STEP 字串：\\X2\\...\\X0\\（UTF-16 十六進位）、\\X\\hh、或直接是 Big5／UTF-8 位元組."""
    def x2(m):
        h = m.group(1)
        return ''.join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h) - 3, 4))
    s = re.sub(r'\\X2\\([0-9A-Fa-f]+)\\X0\\', x2, s)
    s = re.sub(r'\\X\\([0-9A-Fa-f]{2})', lambda m: chr(int(m.group(1), 16)), s)
    s = s.replace("''", "'")
    raw = s.encode('latin-1', 'replace')
    for enc in ('utf-8', 'big5', 'cp950'):
        try: return raw.decode(enc)
        except Exception: pass
    return s


def _parse_args(s, i):
    """從 s[i]=='(' 開始讀一組參數，回傳 (list, 下一個位置)."""
    assert s[i] == '('
    i += 1; out = []; n = len(s)
    while i < n:
        c = s[i]
        if c in ' \t\r\n,': i += 1; continue
        if c == ')': return out, i + 1
        if c == '(':
            v, i = _parse_args(s, i); out.append(v); continue
        if c == "'":
            j = i + 1; buf = []
            while j < n:
                if s[j] == "'":
                    if j + 1 < n and s[j + 1] == "'": buf.append("'"); j += 2; continue
                    break
                buf.append(s[j]); j += 1
            out.append(('S', ''.join(buf))); i = j + 1; continue
        if c == '#':
            m = re.compile(r'#(\d+)').match(s, i); out.append(('R', int(m.group(1)))); i = m.end(); continue
        if c == '.':
            m = re.compile(r'\.([A-Z_0-9]+)\.').match(s, i)
            if m: out.append(('E', m.group(1))); i = m.end(); continue
        if c in '$*': out.append(None); i += 1; continue
        m = re.compile(r'[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?').match(s, i)
        if m: out.append(float(m.group(0))); i = m.end(); continue
        m = re.compile(r'([A-Z_][A-Z_0-9]*)\s*').match(s, i)     # 有型別的值，例如 LENGTH_MEASURE(1.0)
        if m:
            j = m.end()
            if j < n and s[j] == '(':
                v, i = _parse_args(s, j); out.append(('T', m.group(1), v)); continue
            out.append(('E', m.group(1))); i = j; continue
        i += 1
    return out, i


def read_step_entities(text):
    """回傳 {id: (型別, 參數)}；複合實體（( A() B() )）的型別是 'COMPLEX'、參數是 {子型別: 參數}."""
    a = text.find('DATA;'); b = text.rfind('ENDSEC;')
    body = text[a + 5:b if b > a else len(text)]
    body = re.sub(r'/\*.*?\*/', '', body, flags=re.S)
    ents = {}
    # 以分號切，但字串裡可能有分號：逐字掃
    i = 0; n = len(body); start = 0; inq = False; parts = []
    while i < n:
        c = body[i]
        if c == "'": inq = not inq
        elif c == ';' and not inq: parts.append(body[start:i]); start = i + 1
        i += 1
    rx = re.compile(r'\s*#(\d+)\s*=\s*')
    for p in parts:
        m = rx.match(p)
        if not m: continue
        eid = int(m.group(1)); rest = p[m.end():].strip()
        try:
            if rest.startswith('('):
                sub = {}; j = 1; L = len(rest)
                while j < L:
                    mm = re.compile(r'\s*([A-Z_][A-Z_0-9]*)\s*').match(rest, j)
                    if not mm: break
                    k = mm.end()
                    if k < L and rest[k] == '(':
                        v, j = _parse_args(rest, k); sub[mm.group(1)] = v
                    else: j = k
                ents[eid] = ('COMPLEX', sub)
            else:
                mm = re.compile(r'([A-Z_][A-Z_0-9]*)\s*').match(rest)
                if not mm: continue
                v, _ = _parse_args(rest, mm.end())
                ents[eid] = (mm.group(1), v)
        except Exception:
            continue
    return ents


# ------------------------------------------------------------------ 向量小工具
def v_add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def v_sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def v_mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def v_dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def v_cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def v_len(a): return math.sqrt(v_dot(a, a))
def v_norm(a):
    L = v_len(a)
    return (a[0] / L, a[1] / L, a[2] / L) if L > 1e-15 else (0.0, 0.0, 1.0)


class StepModel:
    def __init__(self, text):
        self.E = read_step_entities(text)
        self.scale = 1.0
        self._units()

    def _units(self):
        """長度單位換成 mm（STEP 常見：MILLI METRE；也有 INCH）."""
        for typ, args in self.E.values():
            if typ != 'COMPLEX': continue
            if 'LENGTH_UNIT' not in args: continue
            si = args.get('SI_UNIT')
            if si is not None:
                pre = si[0][1] if si and si[0] else None
                self.scale = {'MILLI': 1.0, 'CENTI': 10.0, 'DECI': 100.0, None: 1000.0, 'MICRO': 0.001}.get(pre, 1.0)
                return
            if 'CONVERSION_BASED_UNIT' in args:
                nm = (args['CONVERSION_BASED_UNIT'][0] or ('S', ''))[1].upper()
                if 'INCH' in nm: self.scale = 25.4; return
                if 'FOOT' in nm: self.scale = 304.8; return

    def get(self, ref):
        if isinstance(ref, tuple) and ref and ref[0] == 'R': ref = ref[1]
        return self.E.get(ref, (None, None))

    def point(self, ref):
        t, a = self.get(ref)
        if t == 'VERTEX_POINT': return self.point(a[1])
        c = a[1]
        return (c[0] * self.scale, c[1] * self.scale, (c[2] if len(c) > 2 else 0.0) * self.scale)

    def direction(self, ref):
        t, a = self.get(ref)
        if t == 'VECTOR': return self.direction(a[1])
        c = a[1]
        return v_norm((c[0], c[1], c[2] if len(c) > 2 else 0.0))

    def placement(self, ref):
        t, a = self.get(ref)
        o = self.point(a[1])
        z = self.direction(a[2]) if a[2] else (0.0, 0.0, 1.0)
        x = self.direction(a[3]) if len(a) > 3 and a[3] else None
        if x is None or abs(v_dot(x, z)) > 0.999:
            x = (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
        x = v_norm(v_sub(x, v_mul(z, v_dot(x, z))))
        y = v_cross(z, x)
        return o, x, y, z


# ------------------------------------------------------------------ B-spline
def _bspline_eval(deg, ctrl, knots, weights, t):
    n = len(ctrl) - 1
    k = deg
    # 找區間
    span = k
    while span < n and t >= knots[span + 1]: span += 1
    d = []
    for j in range(k + 1):
        P = ctrl[span - k + j]; w = weights[span - k + j] if weights else 1.0
        d.append([P[0] * w, P[1] * w, P[2] * w, w])
    for r in range(1, k + 1):
        for j in range(k, r - 1, -1):
            i = span - k + j
            den = knots[i + k + 1 - r] - knots[i]
            a = 0.0 if abs(den) < 1e-15 else (t - knots[i]) / den
            d[j] = [(1 - a) * d[j - 1][q] + a * d[j][q] for q in range(4)]
    w = d[k][3] or 1.0
    return (d[k][0] / w, d[k][1] / w, d[k][2] / w)


# ------------------------------------------------------------------ 主流程
class Part2D:
    """一個零件。loops 的每段：('L', p0, p1) 或 ('A', p0, p1, c, ccw)；全圓用 ('C', c, r, ccw)。座標 (x, y)."""
    def __init__(self, name):
        self.name = name
        self.thickness = 0.0
        self.through = []      # 穿透輪廓（外框＋孔）
        self.pockets = []      # [{'depth': d, 'loops': [...]}]
        self.warnings = []
        self.bbox = (0, 0, 0, 0)
        self.axes = 1; self.ask = []; self.flipped = False

    def to_json(self):
        return {'name': self.name, 'thickness': round(self.thickness, 4), 'through': self.through, 'pockets': self.pockets,
                'warnings': self.warnings, 'bbox': self.bbox,
                'axes': self.axes, 'ask': self.ask, 'flipped': self.flipped}


def _plane_frame(n):
    """板厚方向 n → 平面上的 (u, v)，看下去跟上視圖一樣（n 接近 +Z 時 u=X、v=Y）."""
    ref = (1.0, 0.0, 0.0)
    if abs(n[0]) > 0.9: ref = (0.0, 1.0, 0.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0)
    if abs(n[2]) < 0.9 and abs(n[1]) < 0.9 and abs(n[0]) > 0.9: ref = (0.0, 1.0, 0.0)
    u = v_norm(v_sub(ref, v_mul(n, v_dot(ref, n))))
    v = v_cross(n, u)
    return u, v


class Extractor:
    def __init__(self, model):
        self.m = model

    # ---- 邊 → 3D 曲線描述
    def edge(self, ec_ref):
        t, a = self.m.get(ec_ref)          # EDGE_CURVE(name, v1, v2, geom, same_sense)
        p0 = self.m.point(a[1]); p1 = self.m.point(a[2])
        same = (a[4] == ('E', 'T'))
        g = a[3]
        gt, ga = self.m.get(g)
        if gt in ('SURFACE_CURVE', 'SEAM_CURVE', 'INTERSECTION_CURVE'):
            g = ga[1]; gt, ga = self.m.get(g)
        if gt == 'TRIMMED_CURVE':
            g = ga[1]; gt, ga = self.m.get(g)
        return p0, p1, same, g, gt, ga

    def face_loops(self, face_ref):
        """回傳 [(loop 3D 段列表, is_outer)]。段：('L',p0,p1) / ('A',p0,p1,c,axis,r) / ('C',c,axis,r) / ('P',[pts])."""
        t, a = self.m.get(face_ref)
        out = []
        for b in a[1]:
            bt, ba = self.m.get(b)
            lt, la = self.m.get(ba[1])
            if lt != 'EDGE_LOOP': continue
            bound_ori = ba[2] == ('E', 'T')
            segs = []
            for oe in la[1]:
                ot, oa = self.m.get(oe)
                ori = oa[4] == ('E', 'T')
                p0, p1, same, g, gt, ga = self.edge(oa[3])
                fwd = (ori == same)          # 沿著曲線本身的方向走？
                s, e = (p0, p1) if ori else (p1, p0)
                if gt == 'LINE':
                    segs.append(('L', s, e))
                elif gt == 'CIRCLE':
                    o, x, y, z = self.m.placement(ga[1]); r = ga[2] * self.m.scale
                    axis = z if fwd else v_mul(z, -1)
                    if v_len(v_sub(s, e)) < TOL: segs.append(('C', o, axis, r, s))
                    else: segs.append(('A', s, e, o, axis, r))
                else:
                    pts = self.sample_curve(gt, ga, p0, p1, same)
                    if not ori: pts = pts[::-1]
                    segs.append(('P', pts))
            if len(segs) > 1:            # 起點＝終點的圓弧：只有一整圈自己一個迴圈才是整圓；跟別的邊在一起＝極短的小弧（0.000x mm）→ 拿掉
                segs = [g for g in segs if g[0] != 'C'] or segs
            if not bound_ori: segs = self._reverse(segs)
            out.append((segs, bt == 'FACE_OUTER_BOUND'))
        return out

    @staticmethod
    def _reverse(segs):
        r = []
        for s in reversed(segs):
            if s[0] == 'L': r.append(('L', s[2], s[1]))
            elif s[0] == 'A': r.append(('A', s[2], s[1], s[3], v_mul(s[4], -1), s[5]))
            elif s[0] == 'C': r.append(('C', s[1], v_mul(s[2], -1), s[3], s[4]))
            else: r.append(('P', s[1][::-1]))
        return r

    def sample_curve(self, gt, ga, p0, p1, same, n=64):
        """B-spline／橢圓等：切成小直線（照曲線自己的方向，從 p0 到 p1）."""
        try:
            if gt == 'ELLIPSE':
                o, x, y, z = self.m.placement(ga[1]); A = ga[2] * self.m.scale; B = ga[3] * self.m.scale
                def P(t): return v_add(o, v_add(v_mul(x, A * math.cos(t)), v_mul(y, B * math.sin(t))))
                def par(p):
                    d = v_sub(p, o); return math.atan2(v_dot(d, y) / B, v_dot(d, x) / A)
                t0, t1 = par(p0), par(p1)
                if not same: t0, t1 = t1, t0
                if t1 <= t0 + 1e-9: t1 += 2 * math.pi
                pts = [P(t0 + (t1 - t0) * i / n) for i in range(n + 1)]
                return pts if same else pts[::-1]
            if gt in ('B_SPLINE_CURVE_WITH_KNOTS', 'COMPLEX'):
                if gt == 'COMPLEX':
                    sub = ga; bs = sub.get('B_SPLINE_CURVE') or []; kn = sub.get('B_SPLINE_CURVE_WITH_KNOTS') or []
                    deg = int(bs[0]); ctrl = [self.m.point(r) for r in bs[1]]
                    mult = kn[0]; kv = kn[1]; w = (sub.get('RATIONAL_B_SPLINE_CURVE') or [None])[0]
                else:
                    deg = int(ga[1]); ctrl = [self.m.point(r) for r in ga[2]]; mult = ga[6]; kv = ga[7]; w = None
                knots = []
                for mm, k in zip(mult, kv): knots += [k] * int(mm)
                t0, t1 = knots[deg], knots[len(knots) - deg - 1]
                m2 = max(n, len(ctrl) * 8)
                pts = [_bspline_eval(deg, ctrl, knots, w, t0 + (t1 - t0) * i / m2) for i in range(m2 + 1)]
                # 確定方向：曲線起點靠近 p0 還是 p1
                if v_len(v_sub(pts[0], p0)) > v_len(v_sub(pts[0], p1)): pts = pts[::-1]
                pts[0] = p0; pts[-1] = p1
                return pts
        except Exception:
            pass
        return [p0, p1]

    # ---- 面
    def face_plane(self, face_ref):
        t, a = self.m.get(face_ref)
        st, sa = self.m.get(a[2])
        if st != 'PLANE': return None
        o, x, y, z = self.m.placement(sa[1])
        if a[3] != ('E', 'T'): z = v_mul(z, -1)
        return o, z

    def solids(self):
        out = []
        for eid, (t, a) in self.E_items():
            if t in ('MANIFOLD_SOLID_BREP', 'BREP_WITH_VOIDS'):
                name = _decode_str(a[0][1]) if a and a[0] else ''
                st, sa = self.m.get(a[1])
                faces = sa[1] if st in ('CLOSED_SHELL', 'OPEN_SHELL') else []
                out.append((eid, name, faces))
        if not out:      # 有些檔案只有 SHELL_BASED_SURFACE_MODEL
            for eid, (t, a) in self.E_items():
                if t == 'SHELL_BASED_SURFACE_MODEL':
                    for sh in a[1]:
                        st, sa = self.m.get(sh)
                        out.append((eid, '', sa[1]))
        return out

    def E_items(self):
        return sorted(self.m.E.items())

    def products(self):
        """組合件：每個實體 → (零件名稱, 在組合件裡用了幾次)。找不到就是 {}."""
        E = self.m.E; R = lambda v: v[1] if isinstance(v, tuple) and v and v[0] == 'R' else None
        S = lambda v: _decode_str(v[1]).strip() if isinstance(v, tuple) and v and v[0] == 'S' else ''
        item_rep, links, rep_pd, pd_name, uses, nauo, cdsr = {}, {}, {}, {}, {}, {}, []
        for eid, (t, a) in E.items():
            if t == 'COMPLEX' or not isinstance(a, list): continue
            if t.endswith('REPRESENTATION') and len(a) > 1 and isinstance(a[1], list):
                for it in a[1]:
                    if R(it): item_rep.setdefault(R(it), eid)
            elif t == 'SHAPE_REPRESENTATION_RELATIONSHIP' and len(a) > 3 and R(a[2]) and R(a[3]):
                links.setdefault(R(a[2]), set()).add(R(a[3])); links.setdefault(R(a[3]), set()).add(R(a[2]))
            elif t == 'SHAPE_DEFINITION_REPRESENTATION' and len(a) > 1:
                pt, pa = E.get(R(a[0]), (None, None))
                if pt == 'PRODUCT_DEFINITION_SHAPE' and pa and len(pa) > 2 and E.get(R(pa[2]), ('',))[0] == 'PRODUCT_DEFINITION':
                    rep_pd[R(a[1])] = R(pa[2])
            elif t == 'PRODUCT_DEFINITION' and len(a) > 2:
                ft, fa = E.get(R(a[2]), (None, None))
                if fa and len(fa) > 2:
                    pt, pa = E.get(R(fa[2]), (None, None))
                    if pt == 'PRODUCT' and pa: pd_name[eid] = S(pa[1]) or S(pa[0])
            elif t == 'NEXT_ASSEMBLY_USAGE_OCCURRENCE' and len(a) > 4 and R(a[3]) and R(a[4]):
                uses.setdefault(R(a[4]), []).append(R(a[3])); nauo[eid] = (R(a[3]), R(a[4]))
            elif t == 'CONTEXT_DEPENDENT_SHAPE_REPRESENTATION' and len(a) > 1:
                cdsr.append((R(a[0]), R(a[1])))
        if not rep_pd: return {}
        memo = {}

        def count(pd, depth=0):
            if pd not in uses or depth > 50: return 1
            if pd not in memo: memo[pd] = sum(count(q, depth + 1) for q in uses[pd])
            return memo[pd]

        def find_pd(rep):
            seen, todo = {rep}, [rep]
            while todo:
                r = todo.pop()
                if r in rep_pd: return rep_pd[r]
                for q in links.get(r, ()):
                    if q not in seen: seen.add(q); todo.append(q)
            return None
        occ = {}                                          # 子零件 PD → [(上一層 PD, 4×4 擺放)]
        for rel, pds in cdsr:
            pt, pa = E.get(pds, (None, None))
            if pt != 'PRODUCT_DEFINITION_SHAPE' or not pa or R(pa[2]) not in nauo: continue
            par, ch = nauo[R(pa[2])]
            rt, ra = E.get(rel, (None, None))
            if rt != 'COMPLEX': continue
            rr = ra.get('REPRESENTATION_RELATIONSHIP'); tr = ra.get('REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION')
            if not rr or not tr: continue
            it, ia = E.get(R(tr[0]), (None, None))
            if it != 'ITEM_DEFINED_TRANSFORMATION': continue
            m1, m2 = _mat(self.m.placement(R(ia[2]))), _mat(self.m.placement(R(ia[3])))
            M = _mmul(m2, _minv(m1)) if find_pd(R(rr[2])) != par else _mmul(m1, _minv(m2))
            occ.setdefault(ch, []).append((par, M))
        imemo = {}

        def inst(pd, depth=0):
            if pd in imemo: return imemo[pd]
            if depth > 50 or pd not in uses: return [_I4]
            res = []
            for par in dict.fromkeys(uses[pd]):
                c = uses[pd].count(par); ms = [M for q, M in occ.get(pd, []) if q == par]
                Ms = ms[:c] + [_I4] * max(0, c - len(ms))
                for W in inst(par, depth + 1):
                    for M in Ms: res.append(_mmul(W, M))
                if len(res) > 2000: break
            imemo[pd] = res
            return res
        out = {}
        for eid, _, _ in self.solids():
            pd = find_pd(item_rep.get(eid))
            if pd:
                try: W = inst(pd)
                except Exception: W = [_I4]
                out[eid] = (pd_name.get(pd, ''), count(pd), pd, W)
        return out


_I4 = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def _mat(pl):
    o, x, y, z = pl
    return [[x[0], y[0], z[0], o[0]], [x[1], y[1], z[1], o[1]], [x[2], y[2], z[2], o[2]], [0, 0, 0, 1.0]]


def _mmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _minv(M):
    R = [[M[j][i] for j in range(3)] for i in range(3)]
    t = [-sum(R[i][k] * M[k][3] for k in range(3)) for i in range(3)]
    return [R[0] + [t[0]], R[1] + [t[1]], R[2] + [t[2]], [0, 0, 0, 1.0]]


def _seg_to_2d(seg, O, u, v, n):
    P = lambda p: (round(v_dot(v_sub(p, O), u), 6), round(v_dot(v_sub(p, O), v), 6))
    if seg[0] == 'L': return [('L', P(seg[1]), P(seg[2]))]
    if seg[0] == 'A':
        ccw = v_dot(seg[4], n) > 0
        return [('A', P(seg[1]), P(seg[2]), P(seg[3]), ccw)]
    if seg[0] == 'C':
        ccw = v_dot(seg[2], n) > 0
        return [('C', P(seg[1]), seg[3], ccw, P(seg[4]))]          # 整圓：圓心、半徑、方向、起點
    pts = [P(p) for p in seg[1]]
    return [('L', a, b) for a, b in zip(pts, pts[1:]) if math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-7]


def loop_poly(loop, step_deg=5):
    """2D 迴圈 → 點列（算面積、判斷裡外用）."""
    pts = []
    for s in loop:
        if s[0] == 'L': pts.append(s[1])
        elif s[0] == 'C':
            c, r, ccw = s[1], s[2], s[3]
            for i in range(72):
                t = 2 * math.pi * i / 72 * (1 if ccw else -1)
                pts.append((c[0] + r * math.cos(t), c[1] + r * math.sin(t)))
        else:
            p0, p1, c, ccw = s[1], s[2], s[3], s[4]
            a0 = math.atan2(p0[1] - c[1], p0[0] - c[0]); a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
            sw = arc_sweep(a0, a1, ccw)
            r = math.hypot(p0[0] - c[0], p0[1] - c[1])
            k = max(2, int(abs(math.degrees(sw)) / step_deg))
            for i in range(k):
                t = a0 + sw * i / k
                pts.append((c[0] + r * math.cos(t), c[1] + r * math.sin(t)))
    return pts


def arc_sweep(a0, a1, ccw):
    d = a1 - a0
    if ccw:
        while d <= 1e-12: d += 2 * math.pi
        while d > 2 * math.pi + 1e-12: d -= 2 * math.pi
    else:
        while d >= -1e-12: d -= 2 * math.pi
        while d < -2 * math.pi - 1e-12: d += 2 * math.pi
    return d


def poly_area(pts):
    a = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % len(pts)]
        a += x1 * y2 - x2 * y1
    return a / 2


def point_in_poly(p, pts):
    x, y = p; inside = False; n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if xi > x: inside = not inside
    return inside


def _join_loop(loop):
    """把切出來的小段接好：相鄰段的端點對齊（STEP 的頂點本來就共用，這裡只處理浮點誤差）."""
    return loop


def analyze_solid(ex, name, faces, axis=None, flip=False):
    part = Part2D(name)
    m = ex.m
    planes = []
    for f in faces:
        pl = ex.face_plane(f)
        if pl is None: continue
        loops = ex.face_loops(f)
        planes.append((f, pl[0], pl[1], loops))
    if not planes:
        part.warnings.append('這個實體沒有平面，不是板件'); return part
    # 板厚方向：面積最大的那組平行平面
    groups = []
    for f, o, nrm, loops in planes:
        u, v = _plane_frame(nrm)
        area = 0.0
        for segs, outer in loops:
            pts = []
            for s in segs:
                for s2 in _seg_to_2d(s, o, u, v, nrm): pts.extend(loop_poly([s2]))
            area += abs(poly_area(pts)) * (1 if outer or not area else -1)
        for g in groups:
            if abs(abs(v_dot(g['n'], nrm)) - 1) < 1e-6:
                g['area'] += abs(area); break
        else:
            groups.append({'n': nrm, 'area': abs(area)})
    groups.sort(key=lambda g: -g['area'])
    big = [g for g in groups if g['area'] >= groups[0]['area'] * 0.15]
    part.axes = len(big)
    ai = axis if isinstance(axis, int) and 0 <= axis < len(big) else 0
    n = big[ai]['n']
    if len(big) > 1 and big[1]['area'] > big[0]['area'] * 0.6 and axis is None:
        part.ask.append('板厚方向不確定（有兩組差不多大的平面）')
    # 同方向的平面高度
    par = [(f, o, nrm, loops, v_dot(o, n)) for f, o, nrm, loops in planes if abs(abs(v_dot(nrm, n)) - 1) < 1e-6]
    hs = [h for *_, h in par]
    hi, lo = max(hs), min(hs)
    mids = [p for p in par if lo + 1e-4 < p[4] < hi - 1e-4]
    up = [p for p in mids if v_dot(p[2], n) > 0]; down = [p for p in mids if v_dot(p[2], n) < 0]
    auto_flip = len(down) > len(up) or (not mids and n[2] < -0.5)
    if up and down and axis is None: part.ask.append('兩面都有凹槽，不確定哪一面朝上')
    if not mids and abs(n[2]) < 0.5 and axis is None: part.ask.append('看不出哪一面是底面')
    if auto_flip != bool(flip):
        n = v_mul(n, -1)
        par = [(f, o, nrm, loops, -h) for f, o, nrm, loops, h in par]
        hi, lo = -lo, -hi
        mids = [p for p in par if lo + 1e-4 < p[4] < hi - 1e-4]
        up = [p for p in mids if v_dot(p[2], n) > 0]; down = [p for p in mids if v_dot(p[2], n) < 0]
    part.flipped = bool(flip)
    if down:
        part.warnings.append(f'背面有 {len(down)} 個凹槽／台階（從底下做的），這版不會加工，只切正面')
    part.thickness = hi - lo
    u, v = _plane_frame(n)
    O = v_mul(n, hi)              # Z0＝頂面
    part.frame = [u, v, n, O]      # 零件 2D（x, y, z≤0）→ 實體座標：O + x·u + y·v + z·n
    def to2d(loops):
        res = []
        for segs, outer in loops:
            lp = []
            for s in segs: lp += _seg_to_2d(s, O, u, v, n)
            if lp: res.append(lp)
        return res
    bottoms = [p for p in par if abs(p[4] - lo) < 1e-4]
    thr = []
    for f, o, nrm, loops, h in bottoms: thr += to2d(loops)
    part.through = thr
    for f, o, nrm, loops, h in sorted(up, key=lambda p: -p[4]):
        part.pockets.append({'depth': round(hi - h, 4), 'loops': to2d(loops)})
    # 非平面、也不是垂直的面（斜面、3D 圓角）→ 提醒
    others = 0
    for f in faces:
        t, a = m.get(f)
        st, sa = m.get(a[2])
        if st == 'PLANE':
            pl = ex.face_plane(f)
            if abs(v_dot(pl[1], n)) > 1e-6 and abs(abs(v_dot(pl[1], n)) - 1) > 1e-6: others += 1
        elif st == 'CYLINDRICAL_SURFACE':
            o, x, y, z = m.placement(sa[1])
            if abs(abs(v_dot(z, n)) - 1) > 1e-6: others += 1
        elif st not in ('PLANE',):
            if st in ('CONICAL_SURFACE', 'TOROIDAL_SURFACE', 'SPHERICAL_SURFACE'): others += 1
    if others:
        part.warnings.append(f'有 {others} 個斜面／3D 圓角，2D 刀路做不出來，會用投影的形狀切')
    # 外框 bbox
    xs, ys = [], []
    for lp in part.through:
        for x, y in loop_poly(lp): xs.append(x); ys.append(y)
    if xs: part.bbox = (min(xs), min(ys), max(xs), max(ys))
    return part


def load_step(path_or_text, name=None, orient=None):
    """讀 STEP，回傳 [Part2D]。orient：{實體序號: (axis, flip)}（使用者選的底面）."""
    if isinstance(path_or_text, (str, Path)) and Path(str(path_or_text)).exists() and len(str(path_or_text)) < 1000:
        p = Path(path_or_text); raw = p.read_bytes(); name = name or p.stem
    else:
        raw = path_or_text if isinstance(path_or_text, bytes) else str(path_or_text).encode('latin-1', 'replace')
    text = raw.decode('latin-1')
    m = StepModel(text)
    ex = Extractor(m)
    sols = ex.solids()
    parts = []
    base = name or 'part'
    try: prod = ex.products() if len(sols) > 1 else {}
    except Exception: prod = {}
    per_pd = {}
    for eid, _, _ in sols:
        if eid in prod: per_pd[prod[eid][2]] = per_pd.get(prod[eid][2], 0) + 1
    seen_pd = {}
    for i, (eid, sname, faces) in enumerate(sols):
        nm = base if len(sols) == 1 else f'{base}-{i + 1}'
        qty = 1
        W = [_I4]
        if eid in prod and prod[eid][0]:                 # 組合件：用零件名稱、用了幾次＝數量
            pn, qty, pd, W = prod[eid]
            seen_pd[pd] = seen_pd.get(pd, 0) + 1
            nm = pn if per_pd[pd] == 1 else f'{pn}-{seen_pd[pd]}'
        ax, fl = (orient or {}).get(i, (None, False))
        pt = analyze_solid(ex, nm, faces, ax, fl)
        pt.solid = i; pt.qty = qty
        if getattr(pt, 'frame', None):                   # 在組合件裡的位置：零件 2D → 組合件 3D（每個用到的地方一個）
            u, v, nn, O = pt.frame; F = [[u[0], v[0], nn[0], O[0]], [u[1], v[1], nn[1], O[1]], [u[2], v[2], nn[2], O[2]], [0, 0, 0, 1.0]]
            pt.place = [[round(x, 5) for row in _mmul(Wm, F)[:3] for x in row] for Wm in W]
        if pt.through: parts.append(pt)
    return _merge_same(parts)


def _merge_same(parts):
    """同名、同厚度、同大小、同孔數的實體（組合件裡每個用到的地方都存一份）→ 合成一個，數量相加."""
    out, key = [], {}
    for p in parts:
        bx = p.bbox if getattr(p, 'bbox', None) else (0, 0, 0, 0)
        k = (p.name, round(p.thickness or 0, 2), round(bx[2] - bx[0], 2), round(bx[3] - bx[1], 2), len(p.through), len(p.pockets or []))
        if k in key:
            key[k].qty = getattr(key[k], 'qty', 1) + getattr(p, 'qty', 1)
            key[k].place = (getattr(key[k], 'place', None) or []) + (getattr(p, 'place', None) or []); continue
        key[k] = p; out.append(p)
    return out
