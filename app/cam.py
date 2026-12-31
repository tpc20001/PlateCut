"""排版 → 刀路 → NC（照工廠的規矩）.

固定的規矩（跟手動用 Mastercam 做出來的一樣）：
  - 零點：XY 在板材左下角；Z0＝零件頂面
  - 順序：每個零件先做口袋（淺到深），最後外形；外形每一層先切孔、最後才切外框（零件最後才掉下來）
  - 分層：總深平均分，刀數＝無條件進位(總深 ÷ 每層上限)
  - 提刀：加工中 8；程式最後抬到 25 再 M5 停主軸、M30
  - 空中往下：從進給平面 2 用空中速率（預設 F1200）降到「上一層深度＋0.2」，碰到料才用下刀速率
  - 補正：電腦補正、順銑（外框順時針、孔逆時針）；沒有進退刀
  - 輸出：沒有括號註解、沒有中文、沒有 G28、沒有 A 軸；行號 N100 起每行 +10，超過 9990 從 100 重來
"""
import math
import geom
import pocket
from geom import (fit_arcs, dist, ang, sweep, seg_start, seg_end, seg_len, poly, area, inside, bbox, transform, normalize_circle,
                  classify, orient_material_right, offset_left, is_closed, rotate_start, _seg_x)

DEFAULTS = {
    'overcut': 0.1, 'clear_z': 8.0, 'end_z': 25.0, 'feed_plane': 2.0, 'air_feed': 1200.0, 'air_gap': 0.2,
    'rapid': 5000.0, 'margin': 3.0, 'spacing': 3.0, 'stepover': 0.5, 'pocket': 'offset', 'finish_allow': 0.0, 'order': 'feature', 'allow_rotate': True,
}


# ------------------------------------------------------------------ 數字格式（跟 Mastercam 一樣：8.  .855  -1.05）
def fnum(v):
    v = round(float(v), 3)
    if abs(v) < 0.0005: return '0.'
    s = ('%.3f' % v).rstrip('0')
    if s.startswith('0.') and len(s) > 2: s = s[1:]
    elif s.startswith('-0.') and len(s) > 3: s = '-' + s[2:]
    return s


# ------------------------------------------------------------------ 分層
def layers(depth, max_step):
    if depth <= 0: return []
    n = max(1, math.ceil(depth / max_step - 1e-9))
    return [round(depth * (i + 1) / n, 4) for i in range(n)]


def suggest_step(depth, max_step, feed):
    """再加一點點就能少一刀 → 給建議（不自動改）."""
    n = max(1, math.ceil(depth / max_step - 1e-9))
    if n <= 1: return None
    s2 = depth / (n - 1)
    if s2 - max_step <= max(0.15, max_step * 0.25) + 1e-9:
        return {'now_layers': n, 'now_each': round(depth / n, 3), 'new_step': round(s2, 3), 'new_layers': n - 1,
                'saving_pct': round(100 * (1 - (n - 1) / n)), 'feed_hint': round(feed * 0.85 / 50) * 50}
    return None


OPEN_OVER = 0.5   # 開放式口袋：碰到外框的那一邊，刀心切出去 0.5 mm（不留牆）


def seg_mid(s):
    if s[0] == 'L': return ((s[1][0] + s[2][0]) / 2, (s[1][1] + s[2][1]) / 2)
    if s[0] == 'C': return s[4]
    p0, p1, c, ccw = s[1], s[2], s[3], s[4]
    a = ang(c, p0) + sweep(ang(c, p0), ang(c, p1), ccw) / 2; r = dist(p0, c)
    return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


# ------------------------------------------------------------------ 零件準備（補正後的刀路）
def prepare_part(part, tool_dia):
    """回傳 {'contour': [(loop, is_hole)], 'pockets': [{'depth', 'loops': [(loop, is_island)]}], 'warnings', 'bbox'}."""
    r = tool_dia / 2.0
    warns = list(part.get('warnings') or [])
    thr = [fit_arcs(normalize_circle(lp)) for lp in part['through']]       # 小段直線 → 圓弧
    contour = []
    for lp, lvl in classify(thr):
        hole = lvl % 2 == 1
        lp = orient_material_right(lp, hole)
        off, w = offset_left(lp, r)
        for x in w: warns.append(('孔：' if hole else '外框：') + x)
        if off: contour.append((rotate_start(off), hole))
    contour.sort(key=lambda t: (not t[1],))                         # 孔先、外框最後
    holes = [c for c in contour if c[1]]; outers = [c for c in contour if not c[1]]
    holes = _nn_order(holes)
    pockets = []
    hole_bb = [geom.bbox([lp]) for lp, lvl in classify(thr) if lvl % 2 == 1]
    def is_thru(lp):                                                # 槽裡的「島」其實是穿孔（之後會切穿）→ 不當島，整塊一起挖（不然繞孔那圈會切到槽壁）
        b = geom.bbox([lp]); return any(all(abs(b[i] - h[i]) < 0.02 for i in range(4)) for h in hole_bb)
    for pk in sorted(part.get('pockets') or [], key=lambda p: p['depth']):
        loops = [normalize_circle(lp) if pk.get('open') else fit_arcs(normalize_circle(lp)) for lp in pk['loops']]   # 有開放邊的不合併（要對得上開放邊）
        cls = classify(loops)
        if any(lvl % 2 == 1 and is_thru(lp) for lp, lvl in cls):
            # 繞孔那圈（刀心）會跑出槽的外圈 → 那個孔不當島；有空間繞的（沉頭孔）照樣當島，省時間
            outs = [poly(o, deg=6) for o, _ in [(offset_left(orient_material_right(lp, True), r)[0], 0) for lp, lvl in cls if lvl % 2 == 0] if o]
            def clash(lp):
                o, _w = offset_left(orient_material_right(lp, False), r)
                if not o: return True
                P = poly(o, deg=6)
                return not all(any(inside(q, O) for O in outs) for q in P[::3])
            loops = [lp for lp, lvl in cls if not (lvl % 2 == 1 and is_thru(lp) and clash(lp))]
        opens = [tuple(m) for m in pk.get('open') or []]           # 開放的邊（碰到零件外面）：刀要切出去
        items = []
        for lp, lvl in classify(loops):
            island = lvl % 2 == 1
            lp = orient_material_right(lp, not island)              # 口袋外圈＝像孔（逆時針），島＝像外框（順時針）
            def is_open(s):
                if s[0] == 'C': return any(abs(dist(m, s[1]) - s[2]) < 2e-3 for m in opens)      # 整圓：開放邊的中點在這個圓上
                return any(dist(seg_mid(s), m) < 2e-3 for m in opens)
            dd = [-OPEN_OVER if opens and is_open(s) else r for s in lp] if opens else r
            off, w = offset_left(lp, dd)
            for x in w: warns.append(f'口袋 {pk["depth"]}：' + x)
            if off: items.append((rotate_start(off), island))
            elif not island: warns.append(f'口袋 {pk["depth"]}：太小，刀下不去（略過）')
        if any(not isl for _, isl in items):
            pockets.append({'depth': pk['depth'], 'loops': items})
    bb = geom.exact_bbox(part['through']) if part.get('through') else part['bbox']       # 精確外框（圓弧不會被算小）
    return {'contour': holes + outers, 'pockets': pockets, 'warnings': warns, 'bbox': bb}


def _nn_order(items):
    if len(items) < 3: return items
    left = list(items); out = [left.pop(0)]
    while left:
        p = seg_start(out[-1][0][0])
        k = min(range(len(left)), key=lambda i: dist(p, seg_start(left[i][0][0])))
        out.append(left.pop(k))
    return out


# ------------------------------------------------------------------ 排版
def _members(p, urot):
    """一個排版單位裡的零件：單顆 → [(dx, dy, rot)]；互扣一對 → A＋B（B 轉 180°）."""
    if not p.get('pair'): return [(0.0, 0.0, 90 if urot else 0)]
    pr = p['pair']; w, h = p['w'], p['h']; ox, oy, dx, dy, ph = pr['ox'], pr['oy'], pr['dx'], pr['dy'], pr['h']
    if not urot: return [(ox, oy, 0), (ox + dx, oy + dy, 180)]
    return [(ph - (oy + h), ox, 90), (ph - (oy + dy + h), ox + dx, 270)]


def _unit_wh(p, urot):
    w, h = (p['pair']['w'], p['pair']['h']) if p.get('pair') else (p['w'], p['h'])
    return (h, w) if urot else (w, h)


def _grid(p, x0, y0, W, H, S, rot_ok):
    """在 (x0, y0, W, H) 裡用格子排 p（單顆或一對），挑轉不轉放最多的 → [(x, y, rot)]."""
    best = []
    for urot in ((False, True) if rot_ok and p.get('rot', True) else (False,)):
        w, h = _unit_wh(p, urot)
        cols = int((W + 1e-6) // (w + S)); rows = int((H + 1e-6) // (h + S))
        pos = [(x0 + i * (w + S) + mx, y0 + j * (h + S) + my, r) for j in range(rows) for i in range(cols) for mx, my, r in _members(p, urot)]
        if len(pos) > len(best): best = pos; best_wh = (cols * (w + S), rows * (h + S))
    return best, (best_wh if best else (0, 0))


def nest(parts, sheet, st):
    """parts: [{'id', 'w', 'h', 'qty', 'rot', 'pair'?}]；sheet: {'L', 'W'}。
    回傳 [ {'placements': [(id, x, y, rot)]} ] 和 沒排進去的數量；rot＝0／90／180／270.
    有 'pair'（兩個一組互扣）的零件：一對一對排比較多就用一對一對的。"""
    M, S = st['margin'], st['spacing']
    UW, UH = sheet['L'] - 2 * M + S, sheet['W'] - 2 * M + S
    rot_ok = st.get('allow_rotate', True)
    total = sum(p['qty'] for p in parts)
    if total == 0: return [], 0
    if len(parts) == 1:
        p = parts[0]; one = dict(p, pair=None)
        def fill(unit):
            """格子排完，右邊、上面剩下的邊條再塞單顆（可以換方向）；兩種切法取多的 → (位置, 補了幾個)."""
            pos, (gw, gh) = _grid(unit, 0, 0, UW, UH, S, rot_ok)
            if not pos: return pos, 0
            a = _grid(one, gw, 0, UW - gw, UH, S, rot_ok)[0] + _grid(one, 0, gh, gw, UH - gh, S, rot_ok)[0]
            b = _grid(one, 0, gh, UW, UH - gh, S, rot_ok)[0] + _grid(one, gw, 0, UW - gw, gh, S, rot_ok)[0]
            ex = a if len(a) >= len(b) else b
            return pos + ex, len(ex)
        best, ex = fill(one); how = '格子' + ('＋邊條補空' if ex else '')
        if p.get('pair'):
            pos, ex = fill(p)
            if len(pos) > len(best): best = pos; how = '兩個一組互扣' + ('＋邊條補空' if ex else '')
        if p.get('pts') and st.get('interlock', True):     # 錯位排列：同一排用真外形靠近、下一排錯開
            import nest2
            for unit in ([one, p] if p.get('pair') else [one]):
                for urot in ((False, True) if rot_ok and p.get('rot', True) else (False,)):
                    uw, uh = _unit_wh(unit, urot); mem = _members(unit, urot)
                    polys = [nest2.place_poly(p['pts'], r, mx, my, p['w'], p['h']) for mx, my, r in mem]
                    try: L = nest2.lattice(polys, uw, uh, S)
                    except Exception: L = None
                    if not L: continue
                    pos = [(ux + mx, uy + my, r) for ux, uy in nest2.lat_positions(L, uw, uh, UW - S, UH - S) for mx, my, r in mem]
                    if len(pos) > len(best): best = pos; how = ('兩個一組互扣＋' if unit.get('pair') else '') + '錯位排列'
        if not best: return [], total
        sheets = []; left = p['qty']
        while left > 0:
            pl = [(p['id'], M + x, M + y, r) for x, y, r in best[:left]]
            sheets.append({'placements': pl, 'how': how, 'cap': len(best)}); left -= len(pl)
        return sheets, 0
    plain = _maxrects_best([dict(p, pair=None) for p in parts], UW, UH, M, S, rot_ok)
    if not any(p.get('pair') for p in parts): return _shape_better(parts, plain, sheet, st)
    units = []
    for p in parts:
        if p.get('pair') and p['qty'] >= 2: units += [dict(p, qty=p['qty'] // 2), dict(p, pair=None, qty=p['qty'] % 2)]
        else: units.append(dict(p, pair=None))
    paired = _maxrects_best([u for u in units if u['qty'] > 0], UW, UH, M, S, rot_ok)
    key = lambda r: (len(r[0]) + (1000 if r[1] else 0), -len(r[0][0]['placements']) if r[0] else 0)
    return _shape_better(parts, paired if key(paired) < key(plain) else plain, sheet, st)


def _shape_better(parts, base, sheet, st):
    """不同零件混排：用真外形再排一次（空角可以伸進去），片數比較少、或用掉的板材比較少才換掉方框排的."""
    if not st.get('interlock', True): return base
    import nest2
    M = st['margin']; wh = {p['id']: (p['w'], p['h']) for p in parts}
    try: got = nest2.pack(parts, sheet['L'], sheet['W'], M, st['spacing'], st.get('allow_rotate', True))
    except Exception: got = None
    if not got: return base
    def box(sh):
        out = []
        for s in sh:
            out.append([])
            for pid, x, y, rot in s['placements']:
                w, h = wh[pid] if rot % 180 == 0 else wh[pid][::-1]; out[-1].append((x - M, y - M, x - M + w, y - M + h))
        return nest2.used_box(out)
    better = base[1] > 0 or (len(got), box(got)) < (len(base[0]), box(base[0]) * 0.995)
    return ([dict(s) for s in got], 0) if better else base


SORTS = {'長邊': lambda p: (-max(*_unit_wh(p, False)), -_unit_wh(p, False)[0] * _unit_wh(p, False)[1]),
         '面積': lambda p: (-_unit_wh(p, False)[0] * _unit_wh(p, False)[1], -max(*_unit_wh(p, False))),
         '高度': lambda p: (-min(*_unit_wh(p, False)), -max(*_unit_wh(p, False)))}


def _maxrects_best(parts, UW, UH, M, S, rot_ok):
    """多種排序 × 放法都試，挑：排不下最少 → 片數最少 → 最後一片最少（前面的放最滿）."""
    best = None
    for sk in SORTS:
        for rule in ('bl', 'bssf'):
            r = _maxrects(parts, UW, UH, M, S, rot_ok, sk, rule)
            key = (r[1], len(r[0]), len(r[0][-1]['placements']) if r[0] else 0)
            if best is None or key < best[0]: best = (key, r)
    return best[1]


def _maxrects(parts, UW, UH, M, S, rot_ok, sort='長邊', rule='bl'):
    items = []
    for p in parts: items += [p] * p['qty']
    items.sort(key=SORTS[sort])
    sheets = []; left = items; unfit = 0
    while left:
        free = [(0.0, 0.0, UW, UH)]; pl = []; rest = []
        for p in left:
            best = None
            for rot in ((False, True) if rot_ok and p.get('rot', True) else (False,)):
                w, h = _unit_wh(p, rot)
                w += S; h += S
                for fx, fy, fw, fh in free:
                    if w <= fw + 1e-6 and h <= fh + 1e-6:
                        sc = (fy + h, fx, min(fw - w, fh - h)) if rule == 'bl' else (min(fw - w, fh - h), max(fw - w, fh - h), fy, fx)   # bl：先低再左；bssf：最貼合
                        if best is None or sc < best[0]: best = (sc, fx, fy, w, h, rot)
            if best is None: rest.append(p); continue
            _, x, y, w, h, rot = best
            for mx, my, r in _members(p, rot): pl.append((p['id'], M + x + mx, M + y + my, r))
            free = _split_free(free, (x, y, w, h))
        if not pl:
            unfit = len(rest); break
        pl.sort(key=lambda t: (round(t[2], 1), t[1]))
        sheets.append({'placements': pl}); left = rest
    return sheets, unfit


def _split_free(free, r):
    x, y, w, h = r; out = []
    for fx, fy, fw, fh in free:
        if x >= fx + fw - 1e-9 or x + w <= fx + 1e-9 or y >= fy + fh - 1e-9 or y + h <= fy + 1e-9:
            out.append((fx, fy, fw, fh)); continue
        if x > fx: out.append((fx, fy, x - fx, fh))
        if x + w < fx + fw: out.append((x + w, fy, fx + fw - x - w, fh))
        if y > fy: out.append((fx, fy, fw, y - fy))
        if y + h < fy + fh: out.append((fx, y + h, fw, fy + fh - y - h))
    out = [f for f in out if f[2] > 1e-6 and f[3] > 1e-6]
    res = []
    for i, a in enumerate(out):
        if any(j != i and a[0] >= b[0] - 1e-9 and a[1] >= b[1] - 1e-9 and a[0] + a[2] <= b[0] + b[2] + 1e-9 and a[1] + a[3] <= b[1] + b[3] + 1e-9
               and (a != b or j < i) for j, b in enumerate(out)):
            continue
        res.append(a)
    return res


def place_loops(prep, x, y, rot):
    """把零件的刀路搬到板子上（轉 rot 之後，bbox 左下角對齊 (x, y)）；rot＝True／False 或 0／90／180／270."""
    rb = geom.rot_bbox(prep['bbox'], rot)
    def T(lp): return transform(lp, x - rb[0], y - rb[1], rot)
    out = {'contour': [(T(lp), h) for lp, h in prep['contour']],
           'pockets': [{'depth': pk['depth'], 'loops': [(T(lp), i) for lp, i in pk['loops']]} for pk in prep['pockets']]}
    return out


# ------------------------------------------------------------------ 口袋：來回掃＋最後沿邊一圈
def pocket_raster(loops, step):
    pls = [poly(lp, deg=3) for lp, _ in loops]
    ys = [p[1] for pl in pls for p in pl]
    if not ys: return []
    y0, y1 = min(ys), max(ys)
    n = max(1, int(math.ceil((y1 - y0) / step)))
    rows = []
    for k in range(n + 1):
        y = y0 + (y1 - y0) * k / n if n else y0
        y = min(max(y, y0 + 0.01), y1 - 0.01)
        xs = []
        for pl in pls:
            m = len(pl)
            for i in range(m):
                (xa, ya), (xb, yb) = pl[i], pl[(i + 1) % m]
                if (ya > y) != (yb > y): xs.append(xa + (y - ya) * (xb - xa) / (yb - ya))
        xs.sort()
        segs = [(xs[i] + 0.01, xs[i + 1] - 0.01) for i in range(0, len(xs) - 1, 2) if xs[i + 1] - xs[i] > 0.03]
        rows.append((y, segs))
    out = []; flip = False
    for y, segs in rows:
        ss = segs[::-1] if flip else segs
        for a, b in ss: out.append(((b, y), (a, y)) if flip else ((a, y), (b, y)))
        flip = not flip
    return out, pls


def _pt_seg_d(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
    t = 0 if L2 < 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _poly_d(A, B):
    """兩個點列之間最近的距離（取樣）."""
    return min(min(_pt_seg_d(a, B[i], B[(i + 1) % len(B)]) for i in range(len(B))) for a in A[::max(1, len(A) // 60)])


def pocket_rings(loops, step):
    """口袋沿輪廓一圈一圈往內縮（每圈間距 step），碰到島（中間的孔、凸台）就停在它外面一圈.
    回傳 (要切的圈：由內到外——島的那圈先、外圈從裡到外, 中間沒清到的地方補的來回掃線 or [])；多個外圈回傳 None（改用來回掃）."""
    outer = [lp for lp, isl in loops if not isl]; isles = [lp for lp, isl in loops if isl]
    if len(outer) != 1: return None
    IP = [poly(lp, deg=6) for lp in isles]
    rings = [outer[0]]
    for _ in range(500):
        cur = rings[-1]; a0 = area(cur)
        if abs(a0) < 1e-4: break
        nxt, _w = offset_left(cur, step if a0 > 0 else -step)
        if not nxt: break
        a1 = area(nxt)
        if abs(a1) < 1e-4 or abs(a1) >= abs(a0) - 1e-6 or (a1 > 0) != (a0 > 0): break
        P = poly(cur, deg=6); N = poly(nxt, deg=8)
        if not all(inside(q, P) for q in N[::7]): break                    # 縮出去了（怪形狀）→ 停
        if any(_poly_d(N, ip) < step * 0.6 or any(inside(q, N) is False for q in ip[:1]) for ip in IP): break   # 碰到島了 → 停
        rings.append(nxt)
    # 還有沒有切不到的地方（離所有圈、島 > step）：有就補來回掃
    P = poly(rings[-1], deg=6); xs = [q[0] for q in P]; ys = [q[1] for q in P]; h = step / 2; core = []
    edges = [(Q[i], Q[(i + 1) % len(Q)]) for Q in [P] + IP for i in range(len(Q))]
    need = False; y = min(ys) + h / 2
    while y < max(ys) and not need:
        x = min(xs) + h / 2
        while x < max(xs):
            if inside((x, y), P) and not any(inside((x, y), ip) for ip in IP) and min(_pt_seg_d((x, y), a, b) for a, b in edges) > step * 1.02: need = True; break
            x += h
        y += h
    if need:
        rr = pocket_raster([(rings[-1], False)] + [(lp, True) for lp in isles], step)
        core = rr[0] if rr else []
    return isles + rings[::-1], core


def _link_ok(p, q, pls):
    for pl in pls:
        m = len(pl)
        for i in range(m):
            if _seg_x(p, q, pl[i], pl[(i + 1) % m]): return False
    return True


# ------------------------------------------------------------------ NC 產生
class NCWriter:
    def __init__(self, tool, mat, st):
        self.tool, self.mat, self.st = tool, mat, st
        self.lines = []; self.n = 100
        self.x = self.y = None; self.z = None; self.g = None; self.f = None
        self.cut_len = 0.0; self.plunge_len = 0.0; self.air_len = 0.0; self.rapid_len = 0.0
        self.loops_done = []; self.raster_plunges = 0; self.ring_runs = 0

    def emit(self, s):
        self.lines.append(f'N{self.n} {s}'); self.n += 10
        if self.n > 9990: self.n = 100

    def _mv(self, g, x=None, y=None, z=None, f=None, extra=''):
        w = []
        if g != self.g: w.append(g)                       # self.g／self.f 要等這一行真的寫出去才記（不然下一行會漏掉 G1，機台停在 G3 就報錯）
        if x is not None and (self.x is None or abs(x - self.x) > 5e-4): w.append('X' + fnum(x))
        if y is not None and (self.y is None or abs(y - self.y) > 5e-4): w.append('Y' + fnum(y))
        if z is not None and (self.z is None or abs(z - self.z) > 5e-4): w.append('Z' + fnum(z))
        if extra: w.append(extra)
        if f is not None and g != 'G0' and f != self.f: w.append('F' + fnum(f))
        if not [t for t in w if t[0] in 'XYZIJ']: return
        self.g = g
        if f is not None and g != 'G0': self.f = f
        # 長度統計
        nx = self.x if x is None else x; ny = self.y if y is None else y; nz = self.z if z is None else z
        if self.x is not None and self.z is not None:
            L = math.sqrt((nx - self.x) ** 2 + (ny - self.y) ** 2 + (nz - self.z) ** 2)
            if g == 'G0': self.rapid_len += L
            elif self._kind == 'air': self.air_len += L
            elif self._kind == 'plunge': self.plunge_len += L
            elif g == 'G1': self.cut_len += L
        self.x, self.y, self.z = nx, ny, nz
        self.emit(' '.join(w))

    _kind = 'cut'

    def header(self, x, y):
        t = self.tool
        self.lines += ['%', 'O0000']
        self.emit('G21'); self.emit('G0 G17 G40 G49 G80 G90'); self.emit(f'T{t["no"]} M6')
        self.emit(f'G0 G90 G54 X{fnum(x)} Y{fnum(y)} S{int(self.mat["rpm"])} M3'); self.g = 'G0'; self.x, self.y = x, y
        self.emit(f'G43 H{t["no"]} Z{fnum(self.st["clear_z"])}'); self.z = self.st['clear_z']

    def footer(self):
        self._kind = 'cut'
        self._mv('G0', z=self.st['end_z'])
        self.emit('M5'); self.emit('M30'); self.lines.append('%')

    def go_to(self, p, prev_depth, depth):
        """移到下一圈的起點並下刀：G0 XY → Z 進給平面 → 空中 F1200 到上一層＋0.2 → 下刀速率到這一層."""
        st = self.st
        if self.z is None or self.z < st['clear_z'] - 1e-6:
            self._kind = 'cut'; self._mv('G0', z=st['clear_z'])
        self._kind = 'cut'
        if self.x is None or dist((self.x, self.y), p) > 5e-4:
            self._mv('G0', x=p[0], y=p[1])
        self._mv('G0', z=st['feed_plane'])
        clr = round(-prev_depth + st['air_gap'], 4)
        if self.z > clr + 1e-3:
            self._kind = 'air'; self._mv('G1', z=clr, f=st['air_feed'])
        self._kind = 'plunge'; self._mv('G1', z=-depth, f=self.mat['plunge'])
        self._kind = 'cut'

    def retract(self):
        self._kind = 'cut'; self._mv('G0', z=self.st['clear_z'])

    def step_down(self, depth):
        """原地往下切一層（同一圈切到底：不抬刀）."""
        self._kind = 'plunge'; self._mv('G1', z=-depth, f=self.mat['plunge']); self._kind = 'cut'

    def cut_loop(self, loop):
        f = self.mat['feed']; start = (self.x, self.y)
        for s in loop:
            if s[0] == 'A' and len(loop) > 1 and dist(s[1], s[2]) < 0.02 and abs(sweep(ang(s[3], s[1]), ang(s[3], s[2]), s[4])) < math.pi:   # 弦很短的小弧：四捨五入後控制器可能切成整圈 → 走直線
                self._mv('G1', x=s[2][0], y=s[2][1], f=f); continue
            if s[0] == 'L':
                self._mv('G1', x=s[2][0], y=s[2][1], f=f)
            else:
                for (p1, c, ccw) in _split_arc(s):
                    g = 'G3' if ccw else 'G2'
                    i, j = c[0] - self.x, c[1] - self.y
                    w = []
                    if g != self.g: w.append(g); self.g = g
                    w.append('X' + fnum(p1[0])); w.append('Y' + fnum(p1[1]))
                    w.append('I' + fnum(i)); w.append('J' + fnum(j))
                    if f != self.f: w.append('F' + fnum(f)); self.f = f
                    r = math.hypot(i, j)
                    a0 = math.atan2(-j, -i); sw = sweep(a0, math.atan2(p1[1] - c[1], p1[0] - c[0]), ccw)
                    self.cut_len += abs(sw) * r
                    self.x, self.y = p1
                    self.emit(' '.join(w))
        closed = dist((self.x, self.y), start) < 2e-3
        self.loops_done.append(closed)
        return closed

    def cut_open(self, pts):
        f = self.mat['feed']
        for p in pts[1:]: self._mv('G1', x=p[0], y=p[1], f=f)

    def cut_rings(self, rings, core, depth, prev_depth, pls, cont=False, last=True, fixed=False):
        """口袋沿輪廓：從中間下刀，一圈一圈往外，圈跟圈之間在底下直接走過去（不抬刀），最後一圈就是精修邊."""
        f = self.mat['feed']; first = True
        if core:
            self.cut_lines(core, depth, prev_depth, pls + [poly(rings[0], deg=6)] if rings else pls); first = False
        n = 0
        rings = list(rings)
        if len(rings) > 2 and not fixed:                  # 粗加工的圈：下一圈挑「直線走得到、最近的」，少繞路；精修邊（最後幾圈）順序不動
            nfin = sum(1 for _ in fin_loops) if (fin_loops := getattr(self, '_fin', None)) else 0
            rough, tail = (rings[:-nfin], rings[-nfin:]) if nfin else (rings, [])
            order = []; cur = seg_start(rough[0][0]) if rough else None
            left = [(lp, [seg_start(s_) for s_ in lp]) for lp in rough]
            while left:
                cand = sorted(range(len(left)), key=lambda k: min(dist(p, cur) for p in left[k][1]))
                pick = cand[0]
                for k in cand[:6]:                         # 最近的幾個裡面，先挑直線走得到的
                    q = min(left[k][1], key=lambda p: dist(p, cur))
                    if _link_ok(cur, q, pls): pick = k; break
                lp, _ = left.pop(pick); order.append(lp); cur = seg_start(lp[0])
            rings = order + tail
        for lp in rings:
            cur = (self.x, self.y)
            if not first or (cont and self.z is not None and self.z < 0):      # 從離刀子最近的地方開始這一圈（接著上一層時，剛好就在刀子底下）
                k = min(range(len(lp)), key=lambda i: dist(seg_start(lp[i]), cur)) if lp[0][0] != 'C' else 0
                lp = lp[k:] + lp[:k]
            a = seg_start(lp[0])
            if first and cont and self.z is not None and self.z < 0:     # 上一層剛切完、刀還在槽底：在槽裡走過去，原地往下一層
                cur = (self.x, self.y)
                if dist(cur, a) > 1e-4:
                    way = [a] if _link_ok(cur, a, pls) else None
                    if way is None:
                        try: way = pocket.route(pls, cur, a, lambda p, q: _link_ok(p, q, pls))
                        except Exception: way = None
                    if way:
                        for q in way: self._mv('G1', x=q[0], y=q[1], f=f)
                    else: self.retract(); self.ring_runs += 1; self.go_to(a, prev_depth, depth); first = False
                if first: self.step_down(depth); first = False
            elif first: self.go_to(a, prev_depth, depth); first = False
            elif dist(cur, a) > 1e-4:
                if _link_ok(cur, a, pls): self._mv('G1', x=a[0], y=a[1], f=f)
                else:
                    way = None
                    try: way = pocket.route(pls, cur, a, lambda p, q: _link_ok(p, q, pls))   # 在槽裡繞過島，不抬刀
                    except Exception: way = None
                    if way:
                        for q in way: self._mv('G1', x=q[0], y=q[1], f=f)
                    else: self.retract(); self.go_to(a, prev_depth, depth); self.ring_runs += 1
            self.cut_loop(lp); n += 1
        if last: self.retract(); self.ring_runs += 1
        return n

    def cut_oneway(self, pts_pairs, depth, prev_depth):
        """單向：每一刀切完抬刀回去，下一刀同方向."""
        f = self.mat['feed']
        for k, (a, b) in enumerate(pts_pairs):
            if k: self.retract()
            self.go_to(a, prev_depth, depth); self.raster_plunges += 1
            self._mv('G1', x=b[0], y=b[1], f=f)

    def cut_lines(self, pts_pairs, depth, prev_depth, pls):
        """口袋來回掃：能直接連就在底下連（不出界），不行就抬刀換位置."""
        f = self.mat['feed']; first = True
        for a, b in pts_pairs:
            if first or not _link_ok((self.x, self.y), a, pls):
                if not first: self.retract()
                self.go_to(a, prev_depth, depth); first = False; self.raster_plunges += 1
            else:
                self._mv('G1', x=a[0], y=a[1], f=f)
            self._mv('G1', x=b[0], y=b[1], f=f)


def _split_arc(s):
    """圓弧／全圓切在象限上（跟 Mastercam 一樣，全圓＝4 段）。回傳 [(終點, 圓心, ccw)]."""
    if s[0] == 'C':
        c, r, ccw, st = s[1], s[2], s[3], s[4]
        a0 = ang(c, st); sw = 2 * math.pi if ccw else -2 * math.pi
    else:
        p0, p1, c, ccw = s[1], s[2], s[3], s[4]
        r = dist(p0, c); a0 = ang(c, p0); sw = sweep(a0, ang(c, p1), ccw)
    cuts = []
    q = math.pi / 2
    if ccw:
        k = math.floor(a0 / q + 1e-9) + 1
        t = k * q
        while t < a0 + sw - 1e-6: cuts.append(t); t += q
    else:
        k = math.ceil(a0 / q - 1e-9) - 1
        t = k * q
        while t > a0 + sw + 1e-6: cuts.append(t); t -= q
    cuts.append(a0 + sw)
    ea = max(1e-6, 0.02 / max(r, 1e-6))                       # 離起點／終點不到 0.02 mm 的象限切點不要（不然會切出 0.00000x 的小弧，控制器可能當整圈）
    end = cuts[-1]; cuts = [t for t in cuts[:-1] if abs(t - a0) > ea and abs(end - t) > ea] + [end]
    out = []
    for t in cuts:
        p = (round(c[0] + r * math.cos(t), 6), round(c[1] + r * math.sin(t), 6))
        out.append((p, c, ccw))
    if s[0] == 'A': out[-1] = (s[2], c, ccw)
    else: out[-1] = (s[4], c, ccw)
    return out


def make_nc(placed, thickness, tool, mat, st, trim=None):
    """placed: [{'contour', 'pockets'}]（已經搬到板子上）。回傳 (NC 文字, 統計)."""
    w = NCWriter(tool, mat, st)
    depth_thr = round(thickness + st['overcut'], 4)
    step = mat['step']; stepover = tool['dia'] * st.get('stepover', 0.5)
    steps = {}           # (類型, 深度) → 統計
    expected = 0
    def stat(kind, depth, lays, t0):
        k = (kind, round(depth, 3))
        d = steps.setdefault(k, {'kind': kind, 'depth': round(depth, 3), 'layers': len(lays), 'each': round(depth / max(1, len(lays)), 3), 'time': 0.0, 'count': 0})
        d['time'] += w_time() - t0; d['count'] += 1
    def w_time():
        return (w.cut_len / mat['feed'] + w.plunge_len / mat['plunge'] + w.air_len / st['air_feed'] + w.rapid_len / st['rapid']) * 60
    started = False
    byf = st.get('order', 'feature') == 'feature'
    # 一個一個切到底：全部零件的挖槽先做完，再做外形（孔→外框）；一層一層：每個零件 挖槽→外形
    passes = [('pk', pi) for pi in range(len(placed))] + [('ct', pi) for pi in range(len(placed))] if byf else [(k, pi) for pi in range(len(placed)) for k in ('pk', 'ct')]
    for kind, pi in passes:
        part = placed[pi]
        # 口袋（淺 → 深）
        for pk in (part['pockets'] if kind == 'pk' else []):
            t0 = w_time(); lays = layers(pk['depth'], step)
            outer = [lp for lp, isl in pk['loops'] if not isl]
            if not outer: continue
            mode = {'contour': 'offset'}.get(st.get('pocket', 'offset'), st.get('pocket', 'offset'))
            rg = None
            if mode in ('offset', 'offset_out'):          # 平行環切：距離場等高線，一圈一圈（島、窄、分岔都處理）
                pls = [poly(lp, deg=6) for lp, _ in pk['loops']]
                try:
                    a0 = area(outer[0]) if outer else 1
                    R = pocket.rings(pls, stepover, ccw=a0 > 0)
                    R = [[('L', lp[i], lp[(i + 1) % len(lp)]) for i in range(len(lp))] for lp in R]
                    fin = [lp for lp, isl in pk['loops'] if isl] + [lp for lp, isl in pk['loops'] if not isl]
                    semi = []                             # 精修前先走一圈離邊 0.1：最後精修只吃 0.1，細刀不會被推開、尺寸才準
                    FA = float(st.get('finish_allow', 0.1))
                    for lp, isl in pk['loops']:
                        if FA <= 0: break
                        a1 = abs(area(lp))
                        for dd in (FA, -FA):
                            o, _w = offset_left(lp, dd)
                            if o and ((abs(area(o)) > a1) if isl else (abs(area(o)) < a1)): semi.append(o); break
                    rg = ((R + semi + fin) if mode == 'offset' else (R[::-1] + semi + fin), [])
                    w._fin = semi + fin
                except Exception:
                    rg = None
            if rg:                                        # 沿輪廓一圈一圈（不抬刀），最後精修邊
                rings, core = rg; prev = 0.0; byf = st.get('order', 'feature') == 'feature'
                for li, d in enumerate(lays):
                    if not started: w.header(*(core[0][0] if core else seg_start(rings[0][0]))); started = True
                    rev = byf and li % 2 == 1                     # 一個一個切到底：單數層 由內往外、雙數層 由外往內 → 每層的終點＝下一層的起點，原地往下，不用走、不抬刀
                    expected += w.cut_rings(rings[::-1] if rev else rings, core, d, prev, pls, cont=byf and li > 0, last=(not byf) or li == len(lays) - 1, fixed=rev); prev = d
                stat('pocket', pk['depth'], lays, t0)
                continue
            rast, pls = pocket_raster(pk['loops'], stepover)
            if mode == 'oneway': rast = [(a, b) if a[0] <= b[0] else (b, a) for a, b in rast]     # 單向：每一刀都同方向
            prev = 0.0
            for d in lays:
                if rast:
                    if not started: w.header(*rast[0][0]); started = True
                    if mode == 'oneway': w.cut_oneway(rast, d, prev)
                    else: w.cut_lines(rast, d, prev, pls)
                    w.retract()
                for lp, isl in pk['loops']:
                    p = seg_start(lp[0])
                    if not started: w.header(*p); started = True
                    w.go_to(p, prev, d); w.cut_loop(lp); w.retract(); expected += 1
                prev = d
            stat('pocket', pk['depth'], lays, t0)
        if kind != 'ct': continue
        # 外形：每一層 → 孔 → 外框
        t0 = w_time(); lays = layers(depth_thr, step); prev = 0.0
        if st.get('order', 'feature') == 'feature':      # 一圈切到底再換下一圈（孔先、外框最後）：切完一層原地往下，不抬刀
            for lp, hole in part['contour']:
                p = seg_start(lp[0])
                if not started: w.header(*p); started = True
                for li, d in enumerate(lays):
                    if li == 0: w.go_to(p, 0.0, d)
                    else: w.step_down(d)
                    w.cut_loop(lp); expected += 1
                w.retract()
        else:                                             # 一層一層（以前上機驗證過的順序）
            for d in lays:
                for lp, hole in part['contour']:
                    p = seg_start(lp[0])
                    if not started: w.header(*p); started = True
                    w.go_to(p, prev, d); w.cut_loop(lp); w.retract(); expected += 1
                prev = d
        stat('contour', depth_thr, lays, t0)
    if trim and trim.get('path') and len(trim['path']) >= 2:
        # 裁板：每層來回走（頭尾都在板子外面下刀）
        t0 = w_time(); lays = layers(depth_thr, step); prev = 0.0; P = list(trim['path'])
        for d in lays:
            if not started: w.header(*P[0]); started = True
            w.go_to(P[0], prev, d); w.cut_open(P); prev = d; P = P[::-1]
        w.retract()
        stat('trim', depth_thr, lays, t0)
    if started: w.footer()
    text = '\r\n'.join(w.lines) + '\r\n'
    ok_loops = sum(1 for c in w.loops_done if c)
    problems = []
    if ok_loops != expected or len(w.loops_done) != expected:
        problems.append(f'有 {expected - ok_loops} 圈沒有回到起點')
    problems += check_nc(text, w.raster_plunges + w.ring_runs + (len(layers(depth_thr, step)) if trim and trim.get('path') else 0))
    tot = w_time()
    return text, {'time_s': round(tot), 'cut_len': round(w.cut_len), 'rapid_len': round(w.rapid_len), 'air_len': round(w.air_len),
                  'plunge_len': round(w.plunge_len), 'loops': expected, 'problems': problems,
                  'steps': sorted(steps.values(), key=lambda s: ({'pocket': 0, 'contour': 1, 'trim': 2}[s['kind']], s['depth'])), 'depth': depth_thr}


def check_nc(text, open_ok=0):
    """輸出後自己再讀一次：每段圓弧的起點、終點到圓心一樣遠；每一圈下刀後回到下刀點；結尾 Z25 M5 M30；沒有中文、括號、G28."""
    import re
    probs = []
    x = y = None; mode = None; seg = None; bad_arc = 0; full_arc = 0; no_ctr = 0; open_loops = 0; mv = []
    for l in text.splitlines():
        if re.search(r'[^\x20-\x7e]', l): probs.append('有非英數字元'); break
        if '(' in l or 'G28' in l: probs.append('有括號註解或 G28'); break
        wds = dict((k, float(v)) for k, v in re.findall(r'([XYZIJR])(-?[\d.]+)', l))
        for g in re.findall(r'\bG(\d+)', l):
            if g in ('0', '1', '2', '3'): mode = g
        nx, ny = wds.get('X', x), wds.get('Y', y)
        if mode in ('2', '3') and any(k in wds for k in 'XYZ') and not any(k in wds for k in 'IJR'): no_ctr += 1     # Mach3：R i j k words all missing for arc
        if mode in (None, '0', '1') and ('I' in wds or 'J' in wds): no_ctr += 1
        if mode in ('2', '3') and ('I' in wds or 'J' in wds):
            cx, cy = x + wds.get('I', 0), y + wds.get('J', 0)
            if abs(math.hypot(x - cx, y - cy) - math.hypot(nx - cx, ny - cy)) > 0.005: bad_arc += 1
            if math.hypot(nx - x, ny - y) < 0.0015: full_arc += 1                 # 頭尾（四捨五入後）幾乎同一點的 G2/G3＝控制器可能切一整圈
        elif mode in ('2', '3') and 'R' in wds and x is not None:
            if math.hypot(nx - x, ny - y) > 2 * abs(wds['R']) + 0.005: bad_arc += 1      # R 寫法：弦不能比直徑長
        if 'Z' in wds and wds['Z'] < 0 and mode == '1' and 'X' not in wds and 'Y' not in wds and seg is None: seg = (nx, ny); mv = []
        elif seg and ('X' in wds or 'Y' in wds) and x is not None: mv.append((mode, nx - x, ny - y))
        if seg and mode == '0' and 'Z' in wds:
            if abs(x - seg[0]) > 0.002 or abs(y - seg[1]) > 0.002:
                # 挖槽的來回掃（全部直線、來回折返 ≥ 2 次）不算
                lines = [m for m in mv if m[0] == '1' and abs(m[1]) + abs(m[2]) > 1e-6]
                ax = 1 if sum(abs(m[1]) for m in lines) >= sum(abs(m[2]) for m in lines) else 2
                sg = [1 if m[ax] > 0 else -1 for m in lines if abs(m[ax]) > 0.05]
                rev = sum(1 for i in range(1, len(sg)) if sg[i] != sg[i - 1])
                raster = lines and len(lines) == len(mv) and rev >= 2
                trim = lines and len(lines) == len(mv) <= 3 and all(abs(m[1]) < 1e-6 or abs(m[2]) < 1e-6 for m in lines) and sum(abs(m[1]) + abs(m[2]) for m in lines) >= 50   # 裁板線（L 形、直切、階梯）
                if not (raster or trim): open_loops += 1
            seg = None
        x, y = nx, ny
    if bad_arc: probs.append(f'{bad_arc} 段圓弧算錯')
    if no_ctr: probs.append(f'{no_ctr} 行圓弧／直線指令不完整（機台會停下來報錯）')
    if full_arc: probs.append(f'{full_arc} 段圓弧頭尾同一點（機台會切一整圈，會吃進零件）')
    if open_loops > open_ok: probs.append(f'{open_loops} 圈沒有回到起點（會切不完整）')
    tail = [l for l in text.splitlines() if l.strip() and l.strip() != '%'][-3:]
    if not (len(tail) == 3 and 'M5' in tail[1] and 'M30' in tail[2]): probs.append('結尾不是 M5／M30')
    return probs


# ------------------------------------------------------------------ ✂ 裁板外框：把用掉的那塊沿 X／Y 直線切下來，剩下的板子保持方正
def _fps(rects, g):
    return [(x0 - g, y0 - g, x1 + g, y1 + g) for x0, y0, x1, y1 in rects]


def trim_auto(rects, L, W, g):
    """rects：零件外框（板子座標）。g：刀路中心離零件多遠。回傳 {'path', 'bends', 'kind', 'left'（剩下最大的方料 [長, 寬]）} 或 None.
    候選：直切一刀（X 或 Y）、切一個角（1 彎）、階梯（2 彎，兩個方向）。
    挑「剩下最大的那塊方料」最大的；一樣大就挑彎比較少的、再挑切比較短的（犧牲一點邊角料沒關係）."""
    if not rects: return None
    E = _fps(rects, g); e = 2.0
    X = max(r[2] for r in E); Y = max(r[3] for r in E)
    C = []           # (名稱, 路徑, 彎數, 剩下的方料 (長, 寬))
    def best(*rs):
        rs = [(max(0.0, a), max(0.0, b)) for a, b in rs]
        return max(rs, key=lambda t: t[0] * t[1])
    if X < L - 0.5: C.append(('直切（X）', [(X, -e), (X, W + e)], 0, best((L - X, W))))
    if Y < W - 0.5: C.append(('直切（Y）', [(L + e, Y), (-e, Y)], 0, best((L, W - Y))))
    if X < L - 0.5 and Y < W - 0.5: C.append(('L 形', [(-e, Y), (X, Y), (X, -e)], 1, best((L - X, W), (L, W - Y))))   # 沿陣列上緣走到邊，再垂直往下
    for Ys in sorted({r[3] for r in E}):
        lo = [r for r in E if r[3] <= Ys + 1e-9]; hi = [r for r in E if r[3] > Ys + 1e-9]
        if not lo or not hi: continue
        X2 = max(r[2] for r in lo); X1 = max(r[2] for r in hi)
        if X1 < X2 - 0.5 and X2 < L - 0.5 and Ys < W - 0.5:
            C.append(('階梯', [(X1, W + e), (X1, Ys), (X2, Ys), (X2, -e)], 2, best((L - X1, W - Ys), (L - X2, W))))
    for Xs in sorted({r[2] for r in E}):
        lo = [r for r in E if r[2] <= Xs + 1e-9]; hi = [r for r in E if r[2] > Xs + 1e-9]
        if not lo or not hi: continue
        Y2 = max(r[3] for r in lo); Y1 = max(r[3] for r in hi)
        if Y1 < Y2 - 0.5 and Y2 < W - 0.5 and Xs < L - 0.5:
            C.append(('階梯', [(L + e, Y1), (Xs, Y1), (Xs, Y2), (-e, Y2)], 2, best((L, W - Y2), (L - Xs, W - Y1))))
    C = [c for c in C if min(c[3]) >= 5]                     # 剩不到 5 mm 寬的不算料，不用切
    if not C: return None
    def plen(P): return sum(math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]) for i in range(1, len(P)))
    Ls = [c for c in C if c[0] == 'L 形']          # 使用者要的：有 L 形就用 L 形（上面、右邊的料都留著）
    if Ls: C = Ls
    top = max(c[3][0] * c[3][1] for c in C)
    ok = [c for c in C if c[3][0] * c[3][1] >= top * 0.97]   # 差不到 3% 當作一樣大
    c = min(ok, key=lambda c: (c[2], plen(c[1])))
    return {'kind': c[0], 'path': [(round(x, 3), round(y, 3)) for x, y in c[1]], 'bends': c[2],
            'left': [round(c[3][0], 1), round(c[3][1], 1)]}


def trim_snap(path, rects, L, W, g):
    """手畫的折線（只有水平、垂直）→ 每一段往最近的零件靠，停在離零件 g 的地方；頭尾延伸到板外."""
    E = _fps(rects, g); e = 2.0
    P = [list(p) for p in path]
    if len(P) < 2: return None
    # 先把每段變成真的水平／垂直
    for i in range(1, len(P)):
        a, b = P[i - 1], P[i]
        if abs(b[0] - a[0]) >= abs(b[1] - a[1]): b[1] = a[1]
        else: b[0] = a[0]
    for _ in range(3):
        for i in range(1, len(P)):
            a, b = P[i - 1], P[i]
            vert = abs(a[0] - b[0]) < 1e-9
            if vert:
                lo, hi = sorted((a[1], b[1])); c = a[0]
                iv = sorted((r[0], r[2]) for r in E if r[1] < hi and r[3] > lo)
            else:
                lo, hi = sorted((a[0], b[0])); c = a[1]
                iv = sorted((r[1], r[3]) for r in E if r[0] < hi and r[2] > lo)
            # 合併區間
            M = []
            for s, t in iv:
                if M and s <= M[-1][1]: M[-1][1] = max(M[-1][1], t)
                else: M.append([s, t])
            if not M: continue
            cand = [v for s, t in M for v in (s, t)]
            inside_iv = next(((s, t) for s, t in M if s < c < t), None)
            if inside_iv: nc = min(inside_iv, key=lambda v: abs(v - c))
            else: nc = min(cand, key=lambda v: abs(v - c))
            if vert: a[0] = b[0] = nc
            else: a[1] = b[1] = nc
    # 頭尾拉到板外
    def ext(p, q):
        if abs(p[0] - q[0]) < 1e-9:        # 垂直段
            p[1] = -e if p[1] < q[1] else W + e
        else:
            p[0] = -e if p[0] < q[0] else L + e
    ext(P[0], P[1]); ext(P[-1], P[-2])
    # 檢查：每段都不碰到零件
    bad = 0
    for i in range(1, len(P)):
        a, b = P[i - 1], P[i]
        x0, x1 = sorted((a[0], b[0])); y0, y1 = sorted((a[1], b[1]))
        for r in E:
            if x0 < r[2] - 1e-6 and x1 > r[0] + 1e-6 and y0 < r[3] - 1e-6 and y1 > r[1] + 1e-6: bad += 1; break
    return {'kind': '手畫', 'path': [(round(x, 3), round(y, 3)) for x, y in P], 'bends': len(P) - 2, 'hits': bad}
