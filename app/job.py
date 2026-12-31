"""一次工作：零件（含數量、套數）＋板材＋刀具＋材料參數 → 每片板的排版、刀路、NC、時間."""
import math, re
import cam, geom, nest2


def _parea(pts):
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts))) / 2


def _bdist(P, Q, limit):
    """兩圈邊界的最短距離（比 limit 小就提早回傳；誰包誰不管，另外判斷）."""
    qx0 = min(x for x, _ in Q) - limit; qy0 = min(y for _, y in Q) - limit; qx1 = max(x for x, _ in Q) + limit; qy1 = max(y for _, y in Q) + limit
    best = float('inf'); nP, nQ = len(P), len(Q)
    for i in range(nP):
        a, b = P[i], P[(i + 1) % nP]
        ax0, ax1 = (a[0], b[0]) if a[0] < b[0] else (b[0], a[0]); ay0, ay1 = (a[1], b[1]) if a[1] < b[1] else (b[1], a[1])
        if ax1 < qx0 or ax0 > qx1 or ay1 < qy0 or ay0 > qy1: continue
        for j in range(nQ):
            c, d = Q[j], Q[(j + 1) % nQ]
            if max(c[0], d[0]) < ax0 - limit or min(c[0], d[0]) > ax1 + limit or max(c[1], d[1]) < ay0 - limit or min(c[1], d[1]) > ay1 + limit: continue
            v = nest2._seg_dist(a, b, c, d)
            if v < best:
                best = v
                if best < limit: return best
    return best


def layout_bad(items, L, W, M, need):
    """手動排版驗算。items: [{'name', 'rect', 'outer', 'holes'}]（outer／holes＝刀心路徑的點列）；need＝兩條刀路至少要離多遠。
    回傳問題清單：超出板子、兩個零件太近或疊在一起（放在別的零件「挖穿的洞」裡面可以，只要離洞邊夠遠）."""
    bad = []
    for it in items:
        x0, y0, x1, y1 = it['rect']
        if x0 < M - 0.01 or y0 < M - 0.01 or x1 > L - M + 0.01 or y1 > W - M + 0.01: bad.append(f'手動排版：{it["name"]} 超出板子（離板邊要 ≥ {M:g}）')
    def pair(A, B):
        if not A['outer'] or not B['outer']: return False
        if _bdist(A['outer'], B['outer'], need) < need: return True
        for P, Q in ((A, B), (B, A)):                     # P 在 Q 的外框裡面 → 一定要在 Q 某個挖穿的洞裡，而且離洞邊夠遠
            if geom.inside(P['outer'][0], Q['outer']):
                w = next((h for h in Q['holes'] if geom.inside(P['outer'][0], h)), None)
                if w is None or _bdist(P['outer'], w, need) < need: return True
        return False
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i]['rect'], items[j]['rect']; g = need + 2 * items[i].get('r', 0) + 0.5
            if a[2] + g < b[0] or b[2] + g < a[0] or a[3] + g < b[1] or b[3] + g < a[1]: continue
            if pair(items[i], items[j]): bad.append(f'手動排版：第 {i + 1} 個（{items[i]["name"]}）和第 {j + 1} 個（{items[j]["name"]}）太近或疊在一起')
    return bad


def inner_first(preps, pls):
    """手動排版可以把小零件放進大零件「挖穿的洞」裡：被包住的要先切（先切外面那一圈，洞裡的料就鬆了）。
    每個零件算「外面包了幾層」，層數多的排前面；同一層維持原本的順序."""
    outer = []
    for pid, x, y, rot in pls:
        ct = cam.place_loops(preps[pid], x, y, rot)['contour']
        outer.append(max((geom.poly(lp, 6) for lp, h in ct if not h), key=lambda q: abs(_parea(q)), default=None))
    depth = [sum(1 for j, q in enumerate(outer) if j != i and o and q and geom.inside(o[0], q)) for i, o in enumerate(outer)]
    return [pl for _, _, pl in sorted(zip([-d for d in depth], range(len(pls)), pls))]


def run(parts, sheet, tool, mat, st, sets=1, trim=None, sizes=None, manual=None):
    """parts: [{'name', 'thickness', 'through', 'pockets', 'bbox', 'warnings', 'qty'}]
    sheet: {'L', 'W', 'T'}。回傳 dict（給畫面）."""
    st = dict(cam.DEFAULTS, **(st or {}))
    out = {'sheets': [], 'warnings': [], 'unfit': 0}
    preps = []
    for i, p in enumerate(parts):
        prep = cam.prepare_part(p, tool['dia'])
        prep['id'] = i; prep['name'] = p['name']; prep['thickness'] = p['thickness']
        preps.append(prep)
        sharp = fine = 0
        for w in prep['warnings']:
            m = re.search(r'ℹ (\d+) 個內角是尖角', w)
            if m: sharp += int(m.group(1)); rr = re.search(r'R([\d.]+)', w); continue
            if '補正改用細小直線段' in w: fine += 1; continue
            out['warnings'].append(f'{p["name"]}：{w}')
        if fine: out['warnings'].append(f'ℹ {p["name"]}：{fine} 圈形狀比較複雜，補正改用細小直線段算')
        if sharp: out['warnings'].append(f'ℹ {p["name"]}：{sharp} 個內角是尖角或 R 比刀小 → 自動讓刀，留下刀的圓角{" R" + rr.group(1) if rr else ""}，不會切到外形')
    if st['spacing'] < tool['dia']:
        out['warnings'].append(f'⛔ 零件間距 {st["spacing"]:g} 比刀徑 {tool["dia"]:g} 還小，切外框會削到旁邊的零件 → 已經自動改成 {round(tool["dia"] + 0.3, 2):g}')
        st['spacing'] = round(tool['dia'] + 0.3, 2)
    elif st['spacing'] < tool['dia'] + 0.3:
        out['warnings'].append(f'零件間距 {st["spacing"]:g} 只比刀徑 {tool["dia"]:g} 大一點點，建議至少 {round(tool["dia"] + 0.3, 2):g}')
    need = round(cam.OPEN_OVER + tool['dia'] + 0.1, 2)
    if any(pk.get('open') for p in parts if int(p.get('qty', 1)) > 0 for pk in p.get('pockets') or []) and st['spacing'] < need:
        out['warnings'].append(f'⛔ 有挖槽碰到外框（會往外切 {cam.OPEN_OVER:g}），零件間距 {st["spacing"]:g} 不夠 → 已經自動改成 {need:g}，才不會削到旁邊的零件')
        st['spacing'] = need
    T = float(sheet['T'])
    use = []
    for i, p in enumerate(parts):
        q = int(p.get('qty', 1)) * int(sets)
        if q <= 0: continue
        for pk in p.get('pockets') or []:
            if pk['depth'] >= T - 0.05: out['warnings'].append(f'{p["name"]}：挖槽深度 {pk["depth"]:g} 已經 ≥ 板厚 {T:g}，會切穿')
        if p['thickness'] and abs(p['thickness'] - T) > 0.05:
            out['warnings'].append(f'{p["name"]} 板厚 {p["thickness"]:g}，跟板材 {T:g} 不一樣 → 這片不排它')
            continue
        bx0, by0, bx1, by1 = preps[i]['bbox']
        pair = pts = ptsf = None
        if st.get('interlock', True):          # 兩個一組互扣（C 形、L 形、梯形…）、錯位排列
            try: pts = nest2.outline(p); pair = nest2.best_pair(pts, bx1 - bx0, by1 - by0, st['spacing'])
            except Exception: pair = None
            try: ptsf = nest2.outline_fine(p)
            except Exception: ptsf = None
        use.append({'id': i, 'w': bx1 - bx0, 'h': by1 - by0, 'qty': q, 'rot': bool(p.get('rot90', True)), 'pair': pair, 'pts': pts, 'ptsf': ptsf})
    man = None
    if manual:                                            # 手動排版：這種板厚「每一片、每一個零件」的位置都照給的（{片序: [[零件, x, y, 角度], …]}）
        try:
            uid = {}
            for i, p in enumerate(parts): uid.setdefault(str(p.get('uid', i)), i)
            keys = sorted(int(k) for k in manual)
            man = [[(uid[str(a[0])], float(a[1]), float(a[2]), geom.rot_deg(a[3]) // 90 * 90) for a in (manual.get(k) or manual.get(str(k)))] for k in keys]
            cnt = {}
            for pls in man:
                for pid, *_ in pls: cnt[pid] = cnt.get(pid, 0) + 1
            if keys != list(range(len(keys))) or not all(man) or cnt != {u['id']: u['qty'] for u in use}: man = None
        except Exception: man = None
        if man is None:
            out['manual_rej'] = True
            out['warnings'].append('⛔ 手動排版和現在的零件（或數量）對不上 → 這次改回自動排；要手動排請再排一次')
    if man:
        sheets, unfit = [], 0
        for k, pls in enumerate(man):
            L, W = (sizes or {}).get(k, (sheet['L'], sheet['W']))
            sheets.append({'placements': inner_first(preps, sorted(pls, key=lambda t: (round(t[2], 1), t[1]))), 'L': L, 'W': W, 'manual': True})
    elif sizes:                                           # 每一片自己的大小（排版圖拖紅點）：一片一片照順序排，前面的片不會因為改後面的而變
        sheets, unfit, left, k = [], 0, [dict(u) for u in use], 0
        while any(u['qty'] > 0 for u in left) and k < 200:
            L, W = sizes.get(k, (sheet['L'], sheet['W']))
            shk = dict(sheet, L=L, W=W)
            got, uf = cam.nest([u for u in left if u['qty'] > 0], shk, st)
            if (not got or not got[0]['placements']) and (L, W) != (sheet['L'], sheet['W']):     # 拉得太小、一個都放不下 → 這片先用原本大小
                out.setdefault('size_err', []).append(k); L, W = sheet['L'], sheet['W']; shk = dict(sheet, L=L, W=W)
                got, uf = cam.nest([u for u in left if u['qty'] > 0], shk, st)
            if not got or not got[0]['placements']: unfit = sum(u['qty'] for u in left); break
            g = dict(got[0]); g['L'], g['W'] = L, W; sheets.append(g)
            for pid, *_ in g['placements']:
                for u in left:
                    if u['id'] == pid and u['qty'] > 0: u['qty'] -= 1; break
            k += 1
    else:
        sheets, unfit = cam.nest(use, sheet, st)
    out['unfit'] = unfit
    if unfit: out['warnings'].append(f'有 {unfit} 個零件比板材還大，排不進去')
    base_sheet = sheet
    for si, sh in enumerate(sheets):
        sheet = dict(base_sheet, L=sh.get('L', base_sheet['L']), W=sh.get('W', base_sheet['W']))
        placed = []; prev = []
        for pid, x, y, rot in sh['placements']:
            pl = cam.place_loops(preps[pid], x, y, rot)
            placed.append(pl)
            prev.append({'id': pid, 'uid': parts[pid].get('uid', pid), 'name': preps[pid]['name'], 'x': round(x, 3), 'y': round(y, 3), 'rot': geom.rot_deg(rot), 'kind': ''.join('h' if h else 'o' for _, h in pl['contour']),
                         'paths': [geom.fine(lp) for lp, _ in pl['contour']] + [geom.poly(lp, 6) for pk in pl['pockets'] for lp, _ in pk['loops']]})
        rects = []
        for pid, x, y, rot in sh['placements']:
            rb = geom.rot_bbox(preps[pid]['bbox'], rot)
            rects.append((x, y, x + rb[2] - rb[0], y + rb[3] - rb[1]))
        tr = None; tmode = (trim or {}).get('mode', 'none'); g = float((trim or {}).get('gap') or tool['dia'] / 2 + 0.5)
        if tmode == 'auto': tr = cam.trim_auto(rects, sheet['L'], sheet['W'], g)
        elif tmode == 'manual':
            mp = ((trim or {}).get('paths') or {}).get(str(si + 1)) or (trim or {}).get('path')
            if mp: tr = cam.trim_snap(mp, rects, sheet['L'], sheet['W'], g)
            if tr and tr.get('hits'): out['warnings'].append(f'第 {si + 1} 片：手畫的裁切線有 {tr["hits"]} 段會碰到零件，請重畫')
        text, stt = cam.make_nc(placed, T, tool, mat, st, tr)
        if sh.get('manual') or sh.get('shape'):                              # 手動排的：驗算有沒有超出板子、太近、重疊（有 → 當成問題，檔名加 _CHECK）
            items = []
            for pr, rc in zip(prev, rects):
                cs = [(pa, k) for pa, k in zip(pr['paths'], pr['kind'])]
                outer = max((pa for pa, k in cs if k == 'o'), key=lambda q: abs(_parea(q)), default=None)
                items.append({'name': pr['name'], 'rect': rc, 'outer': outer, 'holes': [pa for pa, k in cs if k == 'h'], 'r': tool['dia'] / 2})
            bad = layout_bad(items, sheet['L'], sheet['W'], st['margin'], round(st['spacing'] - tool['dia'] - 0.02, 4))
            stt['problems'] = (bad if sh.get('manual') else [b.replace('手動排版', '排版') for b in bad]) + stt['problems']
        area = sum((preps[pid]['bbox'][2] - preps[pid]['bbox'][0]) * (preps[pid]['bbox'][3] - preps[pid]['bbox'][1]) for pid, *_ in sh['placements'])
        xs = [p[0] for pr in prev for pa in pr['paths'] for p in pa]; ys = [p[1] for pr in prev for pa in pr['paths'] for p in pa]
        out['sheets'].append({'index': si + 1, 'gi': si, 'nc': text, 'trim': tr, 'rects': [[round(v, 3) for v in r] for r in rects], 'stats': stt, 'parts': prev, 'count': len(sh['placements']),
                              'util': round(100 * area / (sheet['L'] * sheet['W']), 1), 'L': sheet['L'], 'W': sheet['W'], 'manual': bool(sh.get('manual')),
                              'range': [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)] if xs else None})
    how = sheets[0].get('how') if sheets else None
    if how and how != '格子':
        out['warnings'].append(f'ℹ 排法：{how}（一片最多 {sheets[0]["cap"]} 個）' + ('，有的零件轉 180° 跟旁邊的扣在一起' if '互扣' in how else ''))
    elif not how and not man:
        if any(s.get('shape') for s in sheets): out['warnings'].append('ℹ 排法：照真的外形混排（空角會讓旁邊的零件伸進去），比用方框排省料')
        paired = {pid for s in sheets if not s.get('shape') for pid, x, y, rot in s['placements'] if geom.rot_deg(rot) in (180, 270)}
        for pid in sorted(paired): out['warnings'].append(f'ℹ {preps[pid]["name"]}：兩個一組互扣（一顆轉 180°）')
    out['cap'] = sheets[0].get('cap') if sheets and len(use) == 1 else None
    out['how'] = how; out['spacing'] = f"{st['spacing']:g}／{st['margin']:g}"
    sheet = base_sheet
    out['total_time_s'] = sum(s['stats']['time_s'] for s in out['sheets'])
    out['suggest'] = cam.suggest_step(round(T + st['overcut'], 4), mat['step'], mat['feed'])
    return out
