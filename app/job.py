"""一次工作：零件（含數量、套數）＋板材＋刀具＋材料參數 → 每片板的排版、刀路、NC、時間."""
import math, re
import cam, geom, nest2


def run(parts, sheet, tool, mat, st, sets=1, trim=None, sizes=None):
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
        pair = pts = None
        if st.get('interlock', True):          # 兩個一組互扣（C 形、L 形、梯形…）、錯位排列
            try: pts = nest2.outline(p); pair = nest2.best_pair(pts, bx1 - bx0, by1 - by0, st['spacing'])
            except Exception: pair = None
        use.append({'id': i, 'w': bx1 - bx0, 'h': by1 - by0, 'qty': q, 'rot': bool(p.get('rot90', True)), 'pair': pair, 'pts': pts})
    if sizes:                                             # 每一片自己的大小（排版圖拖紅點）：一片一片照順序排，前面的片不會因為改後面的而變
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
            prev.append({'id': pid, 'name': preps[pid]['name'], 'x': round(x, 3), 'y': round(y, 3), 'rot': rot,
                         'paths': [geom.poly(lp, 6) for lp, _ in pl['contour']] + [geom.poly(lp, 6) for pk in pl['pockets'] for lp, _ in pk['loops']]})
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
        area = sum((preps[pid]['bbox'][2] - preps[pid]['bbox'][0]) * (preps[pid]['bbox'][3] - preps[pid]['bbox'][1]) for pid, *_ in sh['placements'])
        xs = [p[0] for pr in prev for pa in pr['paths'] for p in pa]; ys = [p[1] for pr in prev for pa in pr['paths'] for p in pa]
        out['sheets'].append({'index': si + 1, 'gi': si, 'nc': text, 'trim': tr, 'rects': [[round(v, 3) for v in r] for r in rects], 'stats': stt, 'parts': prev, 'count': len(sh['placements']),
                              'util': round(100 * area / (sheet['L'] * sheet['W']), 1), 'L': sheet['L'], 'W': sheet['W'],
                              'range': [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)] if xs else None})
    how = sheets[0].get('how') if sheets else None
    if how and how != '格子':
        out['warnings'].append(f'ℹ 排法：{how}（一片最多 {sheets[0]["cap"]} 個）' + ('，有的零件轉 180° 跟旁邊的扣在一起' if '互扣' in how else ''))
    elif not how:
        paired = {pid for s in sheets for pid, x, y, rot in s['placements'] if geom.rot_deg(rot) in (180, 270)}
        for pid in sorted(paired): out['warnings'].append(f'ℹ {preps[pid]["name"]}：兩個一組互扣（一顆轉 180°）')
    out['cap'] = sheets[0].get('cap') if sheets and len(use) == 1 else None
    out['how'] = how; out['spacing'] = f"{st['spacing']:g}／{st['margin']:g}"
    sheet = base_sheet
    out['total_time_s'] = sum(s['stats']['time_s'] for s in out['sheets'])
    out['suggest'] = cam.suggest_step(round(T + st['overcut'], 4), mat['step'], mat['feed'])
    return out
