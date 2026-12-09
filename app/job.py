"""一次工作：零件（含數量、套數）＋板材＋刀具＋材料參數 → 每片板的排版、刀路、NC、時間."""
import math
import cam, geom


def run(parts, sheet, tool, mat, st, sets=1, trim=None):
    """parts: [{'name', 'thickness', 'through', 'pockets', 'bbox', 'warnings', 'qty'}]
    sheet: {'L', 'W', 'T'}。回傳 dict（給畫面）."""
    st = dict(cam.DEFAULTS, **(st or {}))
    out = {'sheets': [], 'warnings': [], 'unfit': 0}
    preps = []
    for i, p in enumerate(parts):
        prep = cam.prepare_part(p, tool['dia'])
        prep['id'] = i; prep['name'] = p['name']; prep['thickness'] = p['thickness']
        preps.append(prep)
        for w in prep['warnings']: out['warnings'].append(f'{p["name"]}：{w}')
    if st['spacing'] < tool['dia'] + 0.3:
        out['warnings'].append(f'零件間距 {st["spacing"]} 比刀徑 {tool["dia"]} 加 0.3 還小，相鄰的零件會切到')
    T = float(sheet['T'])
    use = []
    for i, p in enumerate(parts):
        q = int(p.get('qty', 1)) * int(sets)
        if q <= 0: continue
        if abs(p['thickness'] - T) > 0.05:
            out['warnings'].append(f'{p["name"]} 板厚 {p["thickness"]:g}，跟板材 {T:g} 不一樣 → 這片不排它')
            continue
        bx0, by0, bx1, by1 = preps[i]['bbox']
        use.append({'id': i, 'w': bx1 - bx0, 'h': by1 - by0, 'qty': q})
    sheets, unfit = cam.nest(use, sheet, st)
    out['unfit'] = unfit
    if unfit: out['warnings'].append(f'有 {unfit} 個零件比板材還大，排不進去')
    for si, sh in enumerate(sheets):
        placed = []; prev = []
        for pid, x, y, rot in sh['placements']:
            pl = cam.place_loops(preps[pid], x, y, rot)
            placed.append(pl)
            prev.append({'id': pid, 'name': preps[pid]['name'], 'x': round(x, 3), 'y': round(y, 3), 'rot': rot,
                         'paths': [geom.poly(lp, 6) for lp, _ in pl['contour']] + [geom.poly(lp, 6) for pk in pl['pockets'] for lp, _ in pk['loops']]})
        rects = []
        for pid, x, y, rot in sh['placements']:
            bx0, by0, bx1, by1 = preps[pid]['bbox']; w_, h_ = (by1 - by0, bx1 - bx0) if rot else (bx1 - bx0, by1 - by0)
            rects.append((x, y, x + w_, y + h_))
        tr = None; tmode = (trim or {}).get('mode', 'none'); g = float((trim or {}).get('gap') or tool['dia'] / 2 + 0.5)
        if tmode == 'auto': tr = cam.trim_auto(rects, sheet['L'], sheet['W'], g)
        elif tmode == 'manual':
            mp = ((trim or {}).get('paths') or {}).get(str(si + 1)) or (trim or {}).get('path')
            if mp: tr = cam.trim_snap(mp, rects, sheet['L'], sheet['W'], g)
            if tr and tr.get('hits'): out['warnings'].append(f'第 {si + 1} 片：手畫的裁切線有 {tr["hits"]} 段會碰到零件，請重畫')
        text, stt = cam.make_nc(placed, T, tool, mat, st, tr)
        area = sum((preps[pid]['bbox'][2] - preps[pid]['bbox'][0]) * (preps[pid]['bbox'][3] - preps[pid]['bbox'][1]) for pid, *_ in sh['placements'])
        xs = [p[0] for pr in prev for pa in pr['paths'] for p in pa]; ys = [p[1] for pr in prev for pa in pr['paths'] for p in pa]
        out['sheets'].append({'index': si + 1, 'nc': text, 'trim': tr, 'rects': [[round(v, 3) for v in r] for r in rects], 'stats': stt, 'parts': prev, 'count': len(sh['placements']),
                              'util': round(100 * area / (sheet['L'] * sheet['W']), 1),
                              'range': [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3)] if xs else None})
    out['total_time_s'] = sum(s['stats']['time_s'] for s in out['sheets'])
    out['suggest'] = cam.suggest_step(round(T + st['overcut'], 4), mat['step'], mat['feed'])
    return out
