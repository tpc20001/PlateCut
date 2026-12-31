"""隨機壓力測試：亂數產生 DXF（多邊形、星形、L、圓、帶凸度的板子、孔、長槽、穿過的線）→ 隨機挖槽 → 排版 → NC → 檢查.
用法：python tests/fuzz_dxf.py 亂數種子 案例數 [-v] [--save]"""
import sys, random, math, json, traceback, time
HERE = __import__('pathlib').Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parent / 'app')); sys.path.insert(0, str(HERE))
from make_dxf import dxf, lw, circle, line
import engine
d = json.loads(engine.call('defaults'))
seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1; N = int(sys.argv[2]) if len(sys.argv) > 2 else 100
random.seed(seed); fails = []; t0 = time.time()
def star(cx, cy, r1, r2, n):
    return [(cx + (r1 if k % 2 == 0 else r2) * math.cos(k * math.pi / n), cy + (r1 if k % 2 == 0 else r2) * math.sin(k * math.pi / n), 0) for k in range(2 * n)]
for case in range(N):
    import resource as _r; print("case", case, _r.getrusage(_r.RUSAGE_SELF).ru_maxrss // 1024, flush=True) if "-v" in sys.argv else None
    try:
        ents = []
        kind = random.choice(['rect', 'L', 'star', 'poly', 'slotplate', 'round', 'C', 'U', 'multi'])
        W, H = random.uniform(20, 120), random.uniform(15, 90)
        if kind == 'rect': ents.append(lw([(0, 0, 0), (W, 0, 0), (W, H, 0), (0, H, 0)]))
        elif kind == 'L': t = random.uniform(5, min(W, H) / 2); ents.append(lw([(0, 0, 0), (W, 0, 0), (W, t, 0), (t, t, 0), (t, H, 0), (0, H, 0)]))
        elif kind == 'star': ents.append(lw(star(W / 2, W / 2, W / 2, W / 2 * random.uniform(0.4, 0.8), random.randint(4, 8)))); H = W
        elif kind == 'poly':
            n = random.randint(3, 9); ang = sorted(random.uniform(0, 2 * math.pi) for _ in range(n)); rr = [random.uniform(0.5, 1) * W / 2 for _ in range(n)]
            ents.append(lw([(W / 2 + r * math.cos(a), W / 2 + r * math.sin(a), 0) for a, r in zip(ang, rr)])); H = W
        elif kind == 'slotplate': ents.append(lw([(0, 0, 0), (W, 0, 0), (W, H, random.choice([0, 0.3, -0.3])), (0, H, 0)]))
        elif kind == 'C': t_ = random.uniform(4, min(W, H) / 3); ents.append(lw([(0, 0, 0), (W, 0, 0), (W, t_, 0), (t_, t_, 0), (t_, H - t_, 0), (W, H - t_, 0), (W, H, 0), (0, H, 0)]))
        elif kind == 'U': t_ = random.uniform(4, W / 3); ents.append(lw([(0, 0, 0), (W, 0, 0), (W, H, 0), (W - t_, H, 0), (W - t_, t_, random.choice([0, 0.4])), (t_, t_, 0), (t_, H, 0), (0, H, 0)]))
        elif kind == 'multi':
            for k in range(random.randint(2, 4)):
                x0 = k * 150; w_, h_ = random.uniform(15, 80), random.uniform(10, 60)
                ents.append(lw([(x0, 0, 0), (x0 + w_, 0, 0), (x0 + w_, h_, random.choice([0, 0.5])), (x0, h_, 0)])); ents.append(circle((x0 + w_ / 2, h_ / 2), min(w_, h_) / 6))
        else: ents.append(circle((W / 2, W / 2), W / 2)); H = W
        # 孔、槽（在零件中間附近）
        for _ in range(random.randint(0, 3)):
            r = random.uniform(1.5, min(W, H) / 8); ents.append(circle((W * random.uniform(0.35, 0.65), H * random.uniform(0.35, 0.65)), r))
        if random.random() < 0.4:
            x0, y0 = W * 0.3, H * 0.3; ents.append(lw([(x0, y0, 0), (x0 + W * 0.2, y0, 1), (x0 + W * 0.2, y0 + H * 0.15, 0), (x0, y0 + H * 0.15, 1)]))
        if random.random() < 0.3: ents.append(line((-5, H * 0.5), (W + 5, H * 0.5)))          # 穿過的線
        raw = dxf(ents).encode()
        r = json.loads(engine.call('load', json.dumps({'name': f'F{case}.dxf'}), raw))
        if not r['ok']:
            if '--save' in sys.argv: open(f'fz_{case}.dxf', 'wb').write(raw)
            fails.append((case, kind, 'load', r['message'])); continue
        fid = r['dxf']; v = json.loads(engine.call('dxf_view', json.dumps({'fid': fid})))
        st = [f['st'] for f in v['faces']]
        for i in range(len(st)):
            if st[i] == 'keep' and random.random() < 0.3: st[i] = round(random.uniform(0.3, 1.5), 2)
        s2 = json.loads(engine.call('dxf_set', json.dumps({'fid': fid, 'status': st})))
        if not s2['ok']: continue
        parts = s2['parts']
        job = {'parts': [{'id': p['id'], 'qty': random.randint(1, 60), 'rot90': random.random() < 0.8} for p in parts], 'sheet': {'L': random.choice([200, 300, 600]), 'W': random.choice([150, 200, 400]), 'T': 2},
               'mat': d['presets']['T223|' + random.choice(['電木', '碳纖'])], 'spacing': random.choice([2, 3, 5]), 'trim': {'mode': random.choice(['auto', 'none'])}}
        if '--save' in sys.argv: open(f'fz_{case}.dxf','wb').write(raw); open(f'fz_{case}.json','w').write(json.dumps({'status': st, 'job': job}))
        j = json.loads(engine.call('run', json.dumps(job)))
        if not j['ok']: fails.append((case, kind, 'run', j.get('message'), j.get('trace', '')[-300:])); continue
        import nest2
        spc = float((j['result'].get('spacing') or f"{job['spacing']}/").split('／')[0]) if j['result'].get('spacing') else job['spacing']
        for s in j['result']['sheets']:
            if s['stats']['problems']: fails.append((case, kind, 'nc', s['stats']['problems']))
            if len(s['parts']) > 90: continue
            P = []
            for x in s['parts']:
                pid = job['parts'][x['id']]['id'] if isinstance(x['id'], int) else x['id']
                part_ = engine.S.parts[pid]; base = nest2.outline_fine(part_); eb = __import__('geom').exact_bbox(part_['through'])
                P.append(nest2.place_poly(base, 90 if x['rot'] is True else (x['rot'] or 0), x['x'], x['y'], eb[2] - eb[0], eb[3] - eb[1]))
            B = [(min(a for a, _ in Q), min(b for _, b in Q), max(a for a, _ in Q), max(b for _, b in Q)) for Q in P]
            L_, W_ = job['sheet']['L'], job['sheet']['W']
            if any(b[0] < -1e-6 or b[1] < -1e-6 or b[2] > L_ + 1e-6 or b[3] > W_ + 1e-6 for b in B): fails.append((case, kind, 'out of sheet'))
            for i in range(len(P)):
                for k in range(i + 1, len(P)):
                    if B[i][0] < B[k][2] + spc and B[k][0] < B[i][2] + spc and B[i][1] < B[k][3] + spc and B[k][1] < B[i][3] + spc:
                        dd = nest2.min_dist(P[i], P[k], 0)
                        if dd < spc - 1e-3: fails.append((case, kind, 'spacing', round(dd, 3), spc, j['result'].get('how'))); break
    except Exception as ex:
        fails.append((case, 'EXC', traceback.format_exc()[-500:]))
print(f'seed {seed}: {N} cases, {len(fails)} fails, {time.time() - t0:.0f}s')
for f in fails[:8]: print(f)
import resource; print('maxrss MB', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
sys.exit(1 if fails else 0)
