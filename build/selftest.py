"""PlateCut 自我測試。用法：python selftest.py <app 資料夾> <tests 資料夾>
在暫存資料夾裡跑，不會動到真正的設定和檔案：
  1. 每個程式檔都能編譯
  2. 讀測試用的 STEP（BM0101）：板厚 2、外框 47.3 × 31.5、12 圈輪廓
  3. 排 10 個在 300 × 80：1 片、刀路範圍 X 2.255～252.245、Y 2.255～69.745（跟 Mastercam 手動做的一樣）
  4. NC 自我檢查沒有問題、每一圈回到起點、結尾 Z25／M5／M30
  5. DXF 點區域：交叉線、重複線、斷開、相切、沒圍起來的線；開放式挖槽切出外框
  6. 開伺服器：/api/hello、上傳 STEP／DXF、選區域、算刀路
"""
import math, sys, os, shutil, tempfile, json, py_compile, pathlib, traceback, urllib.request, urllib.parse, time

SRC = pathlib.Path(sys.argv[1]).resolve(); TESTS = pathlib.Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else SRC.parent / 'tests'
RES = []


def check(name, cond, info=''):
    tag = 'PASS' if cond else 'FAIL'
    print(f'  [{tag}] {name}' + (f'  ({info})' if info else ''), flush=True); RES.append((tag, name))
    return cond


for f in sorted(SRC.glob('*.py')):
    try: py_compile.compile(str(f), doraise=True); check(f'compile {f.name}', True)
    except Exception as ex: check(f'compile {f.name}', False, str(ex))

tmp = pathlib.Path(tempfile.mkdtemp(prefix='pc_selftest_'))
try:
    shutil.copytree(SRC, tmp / 'app', ignore=shutil.ignore_patterns('__pycache__'))
    sys.path.insert(0, str(tmp / 'app'))
    import step2d, job, cam, sim
    stp = TESTS / 'BM0101-20260717.STEP'
    parts = step2d.load_step(stp)
    check('讀 STEP', len(parts) == 1)
    p = parts[0]; bx = p.bbox
    check('板厚 2', abs(p.thickness - 2) < 1e-6, p.thickness)
    check('外框 47.3 × 31.5', abs(bx[2] - bx[0] - 47.3) < 1e-3 and abs(bx[3] - bx[1] - 31.5) < 1e-3, bx)
    check('12 圈輪廓', len(p.through) == 12, len(p.through))
    d = p.to_json(); d['qty'] = 10
    tool = {'id': 'T223', 'no': 223, 'dia': 1.49}; mat = {'rpm': 24000, 'feed': 1200, 'plunge': 600, 'step': 1.1}
    r = job.run([d], {'L': 300, 'W': 80, 'T': 2}, tool, mat, {}, trim={'mode': 'auto'})
    s = r['sheets'][0]
    check('1 片 10 個', len(r['sheets']) == 1 and s['count'] == 10)
    check('刀路範圍跟 Mastercam 一樣', s['range'] == [2.255, 2.255, 252.245, 69.745], s['range'])
    check('NC 自我檢查', not s['stats']['problems'], s['stats']['problems'])
    nc = s['nc']; tail = [l for l in nc.splitlines() if l.strip() and l != '%'][-3:]
    check('結尾 Z25／M5／M30', 'Z25.' in tail[0] and 'M5' in tail[1] and 'M30' in tail[2], tail)
    check('沒有中文、括號、G28', all(ord(c) < 128 for c in nc) and '(' not in nc and 'G28' not in nc)
    check('分 2 層 -1.05／-2.1', 'Z-1.05' in nc and 'Z-2.1' in nc)
    check('自動裁板：L 形（沿上緣再垂直往下）', s['trim'] and s['trim']['kind'] == 'L 形' and s['trim']['path'][1] == (252.745, 70.245), s['trim'])
    t = s['stats']['time_s'] / 60
    check('時間 7～10 分鐘', 7 <= t <= 10, round(t, 1))
    sm = sim.parse(nc)
    check('模擬', len(sm['moves']) > 1000 and abs(sm['zmin'] + 2.1) < 1e-6)
    # 尖角：不能切到外形
    import geom
    L = [('L', (0, 0), (40, 0)), ('L', (40, 0), (40, 10)), ('L', (40, 10), (20, 10)), ('L', (20, 10), (20, 30)), ('L', (20, 30), (0, 30)), ('L', (0, 30), (0, 0))]
    o, w = geom.offset_left(geom.orient_material_right(L, False), 0.745)
    check('尖的內角：自動讓刀', geom.is_closed(o) and any('內角' in x for x in w))
    # DXF：點區域（線交叉、重複線、斷開的邊、相切線、沒圍起來的線都要能處理）
    import dxf2d
    dxr = (TESTS / 'TEST_REGIONS.dxf').read_bytes()
    R = dxf2d.load(dxr); st0 = dxf2d.default_status(R)
    check('DXF：6 個區域', len(R.faces) == 6, len(R.faces))
    check('DXF：預設 3 塊保留、3 塊挖穿', st0.count('keep') == 3 and st0.count('hole') == 3, st0)
    check('DXF：沒圍起來的線忽略', R.open_lines == 4, R.open_lines)
    st = list(st0); st[1] = 1.0; st[3] = 0.8
    dp = dxf2d.build(R, st, 'TEST')
    check('DXF：2 個零件', len(dp) == 2 and len(dp[0].through) == 3, [len(x.through) for x in dp])
    d0 = dp[0].to_json(); pp = cam.prepare_part(d0, 1.49)
    stepk = [geom.bbox([lp]) for pk in pp['pockets'] if pk['depth'] == 1.0 for lp, isl in pk['loops'] if not isl]
    check('DXF：台階挖槽切出外框 0.5', stepk and abs(stepk[0][2] - 50.5) < 1e-6 and abs(stepk[0][1] + 0.5) < 1e-6 and abs(stepk[0][0] - 40.745) < 1e-6, stepk)
    dd = [x.to_json() for x in dp]
    for x in dd: x['qty'] = 2
    r2 = job.run(dd, {'L': 200, 'W': 100, 'T': 2}, tool, mat, {'spacing': 1.0})
    check('DXF：NC 自我檢查', r2['sheets'] and not r2['sheets'][0]['stats']['problems'] and r2['sheets'][0]['count'] == 4, r2['sheets'][0]['stats']['problems'] if r2['sheets'] else '')
    check('間距 < 刀徑：自動改', any('⛔' in w for w in r2['warnings']))
    # DXF 工程圖（PlateNest 的範例＋客戶檔）：圖框、標題欄、文字、其他視圖、孔裡的同心圓 → 只剩主零件
    exp = {'A4_notched_frame.dxf': (100, 60, 4), 'A4_three_views.dxf': (100, 60, 4), 'L_bracket.dxf': (60, 60, 1), 'ProE_A3_h_bar.dxf': (109, 67, 9),
           'odd_frame.dxf': (120, 60, 3), 'sample_drawing.dxf': (80, 50, 8)}
    for fn, (ew, eh, eholes) in exp.items():
        R = dxf2d.load((TESTS / 'dxf' / fn).read_bytes()); ps = dxf2d.build(R, dxf2d.default_status(R), 'X')
        got = [(round(q.bbox[2] - q.bbox[0]), round(q.bbox[3] - q.bbox[1]), len(q.through) - 1) for q in ps]
        check(f'DXF 工程圖 {fn}', got == [(ew, eh, eholes)], got)
    # 兩個一組互扣：L 形 60×60（臂寬 15）在 600×400：方框 54 → 互扣 84，NC 檢查通過
    sh_, _ = cam.nest([{'id': 0, 'w': 100, 'h': 30, 'qty': 999, 'rot': True}], {'L': 400, 'W': 300}, {'margin': 3, 'spacing': 3})
    Rr = []
    for _, x, y, r in sh_[0]['placements']:
        bb = geom.rot_bbox((0, 0, 100, 30), r); Rr.append((x, y, x + bb[2] - bb[0], y + bb[3] - bb[1]))
    ov = sum(1 for i, a in enumerate(Rr) for b in Rr[i + 1:] if a[0] < b[2] + 3 - 1e-6 and b[0] < a[2] + 3 - 1e-6 and a[1] < b[3] + 3 - 1e-6 and b[1] < a[3] + 3 - 1e-6)
    check('邊條補空：100×30 在 400×300 → 31 個、間距都夠', len(Rr) == 31 and ov == 0 and all(a[2] <= 397 + 1e-6 and a[3] <= 297 + 1e-6 for a in Rr), (len(Rr), ov))
    sys.path.insert(0, str(TESTS)); import nest2
    from make_dxf import dxf as mkdxf, lw as mklw
    RL = dxf2d.load(mkdxf([mklw([(0, 0, 0), (60, 0, 0), (60, 15, 0), (15, 15, 0), (15, 60, 0), (0, 60, 0)])]).encode())
    pL = dxf2d.build(RL, dxf2d.default_status(RL), 'L')[0].to_json(); pL['qty'] = 500
    rb = job.run([pL], {'L': 600, 'W': 400, 'T': 2}, tool, mat, {'spacing': 3, 'margin': 3, 'interlock': False})
    ri = job.run([pL], {'L': 600, 'W': 400, 'T': 2}, tool, mat, {'spacing': 3, 'margin': 3})
    check('互扣：L 形一片 54 → 84', rb['sheets'][0]['count'] == 54 and ri['sheets'][0]['count'] == 84 and not ri['sheets'][0]['stats']['problems'], (rb['sheets'][0]['count'], ri['sheets'][0]['count']))
    A = nest2.outline(pL); pr = nest2.best_pair(A, 60, 60, 3)
    check('互扣：兩顆最短距離 ≥ 間距', pr and nest2.min_dist(A, [(60 - x + pr['dx'], 60 - y + pr['dy']) for x, y in A], 99) >= 3 - 1e-6, pr)
    for nm_, ent, want in (('平行四邊形', mklw([(0, 0, 0), (60, 0, 0), (80, 30, 0), (20, 30, 0)]), 96), ('三角形', mklw([(0, 0, 0), (60, 0, 0), (0, 40, 0)]), 144)):
        Rq = dxf2d.load(mkdxf([ent]).encode()); pq = dxf2d.build(Rq, dxf2d.default_status(Rq), 'Q')[0].to_json(); pq['qty'] = 999
        rq = job.run([pq], {'L': 600, 'W': 400, 'T': 2}, tool, mat, {'spacing': 3, 'margin': 3})['sheets'][0]
        base = nest2.outline(pq); ebq = geom.exact_bbox(pq['through']); polys = [nest2.place_poly(base, x['rot'] or 0, x['x'], x['y'], ebq[2] - ebq[0], ebq[3] - ebq[1]) for x in rq['parts']]
        bbq = [(min(x for x, _ in A), min(y for _, y in A), max(x for x, _ in A), max(y for _, y in A)) for A in polys]
        near = [(i, k) for i in range(len(polys)) for k in range(i + 1, len(polys)) if bbq[i][0] < bbq[k][2] + 5 and bbq[k][0] < bbq[i][2] + 5 and bbq[i][1] < bbq[k][3] + 5 and bbq[k][1] < bbq[i][3] + 5]
        worst = min(nest2.min_dist(polys[i], polys[k], 0) for i, k in near)
        check(f'錯位排列：{nm_} 一片 {want} 個、真正距離 ≥ 間距', rq['count'] == want and worst >= 3 - 1e-6 and not rq['stats']['problems'], (rq['count'], round(worst, 3)))
    check('互扣：長方形不扣', nest2.best_pair([(0, 0), (47.3, 0), (47.3, 31.5), (0, 31.5)], 47.3, 31.5, 3) is None)
    import dxf_entities
    for nm, raw, want in dxf_entities.cases():
        R = dxf2d.load(raw); ps = dxf2d.build(R, dxf2d.default_status(R), 'X')
        got = [(round(q.bbox[0], 2), round(q.bbox[1], 2), round(q.bbox[2] - q.bbox[0], 2), round(q.bbox[3] - q.bbox[1], 2), len(q.through) - 1) for q in ps]
        check(f'DXF 圖元：{nm}', got == want, got)
    # 圓弧擬合：小段直線在同一個圓上 → G2／G3；共線的小段 → 一條
    sq = [('L', (0, 0), (5, 0)), ('L', (5, 0), (10, 0)), ('L', (10, 0), (10, 10)), ('L', (10, 10), (0, 10)), ('L', (0, 10), (0, 0))]
    circ = [('L', (10 * math.cos(k * math.pi / 18), 10 * math.sin(k * math.pi / 18)), (10 * math.cos((k + 1) * math.pi / 18), 10 * math.sin((k + 1) * math.pi / 18))) for k in range(36)]
    fa, fb = geom.fit_arcs(sq), geom.fit_arcs(circ)
    check('圓弧擬合：共線合併、36 段圓 → 弧', len(fa) == 4 and all(s[0] == 'A' for s in fb) and len(fb) <= 4 and all(abs(geom.dist(s[1], (0, 0)) - 10) < 1e-6 for s in fb), (len(fa), [s[0] for s in fb]))
    # 伺服器
    import cfg as cfgmod, web
    root = tmp / 'root'; (root / 'Data').mkdir(parents=True)
    A = web.App(cfgmod.Cfg(root / 'Data' / 'settings.json'), root, 'selftest', lambda m: None)
    port = 18481
    srv = web.start(A, port); time.sleep(0.3)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def call(path, data=None, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data, headers=headers or {})
        with op.open(req, timeout=20) as rr: return json.loads(rr.read().decode('utf-8'))
    check('伺服器 hello', call('/api/hello').get('app') == 'PlateCut')
    j = call('/api/step', stp.read_bytes(), {'X-Filename': 'BM0101-20260717.STEP'})
    check('上傳 STEP', j.get('ok') and len(j['parts']) == 1)
    body = json.dumps({'parts': [{'id': j['parts'][0]['id'], 'qty': 10}], 'sheet': {'L': 300, 'W': 80, 'T': 2}, 'tool': 'T223', 'mat': '電木', 'spacing': 3, 'margin': 3, 'trim': {'mode': 'auto'}}).encode()
    rr = call('/api/run', body, {'Content-Type': 'application/json'})
    nm = rr['result']['sheets'][0]['file'] if rr.get('ok') else 'x'
    check('算刀路：先不存檔', rr.get('ok') and not (root / 'NC輸出' / nm).exists())
    import base64
    sv = call('/api/save', json.dumps({'ref': rr['id'] + '/0', 'jpg': 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff\xd9').decode()}).encode(), {'Content-Type': 'application/json'})
    check('💾 存檔：NC＋同檔名 JPG', sv.get('ok') and (root / 'NC輸出' / sv['saved']).exists() and (root / 'NC輸出' / sv['saved']).with_suffix('.jpg').exists(), sv)
    sv2 = call('/api/save', json.dumps({'ref': rr['id'] + '/0'}).encode(), {'Content-Type': 'application/json'})
    check('再按存檔不會多一個', sv2.get('saved') == sv.get('saved') and len(list((root / 'NC輸出').glob('*.NC'))) == 1)
    j = call('/api/step', dxr, {'X-Filename': 'TEST_REGIONS.dxf'})
    ok = j.get('ok') and j.get('dxf') and len(j['parts']) == 2
    if ok:
        v = call('/api/dxf?fid=' + j['dxf']); stv = [f['st'] for f in v['faces']]; stv[3] = 0.8
        j2 = call('/api/dxf', json.dumps({'fid': j['dxf'], 'status': stv}).encode(), {'Content-Type': 'application/json'})
        ok = j2.get('ok') and j2['parts'][0]['pockets'] == [0.8]
    # 區網：沒 PIN 不能開；開了以後別台要 PIN
    j0 = call('/api/settings', json.dumps({'web': {'lan': True}}).encode(), {'Content-Type': 'application/json'})
    call('/api/settings', json.dumps({'web': {'pin': '1234'}}).encode(), {'Content-Type': 'application/json'})
    j1 = call('/api/settings', json.dumps({'web': {'lan': True}}).encode(), {'Content-Type': 'application/json'})
    lan = call('/api/lan')
    j2 = call('/api/settings', json.dumps({'web': {'lan': False}}).encode(), {'Content-Type': 'application/json'})
    check('區網：要先設 PIN、能開能關', not j0.get('ok') and j1.get('ok') and lan.get('on') and j2.get('ok') and not call('/api/lan').get('on'), (j0.get('message'), j1.get('message')))
    check('上傳 DXF＋選區域', ok)
    ck = call('/api/check?box=out&name=' + urllib.parse.quote(sv['saved'])) if sv.get('ok') else {}
    check('🔎 檢查資料夾裡的 NC', ck.get('ok') and ck.get('problems') == [] and ck.get('lines', 0) > 100, ck)
    def raw(path):
        with op.open(urllib.request.Request(f'http://127.0.0.1:{port}{path}'), timeout=20) as r2: return r2.read(), dict(r2.headers)
    rr2 = call('/api/run', body, {'Content-Type': 'application/json'})
    fb, fh = raw('/api/file?box=mem&name=' + urllib.parse.quote(rr2['id'] + '/0'))
    check('⬇ 下載還沒存檔的 NC：伺服器有給真正的檔名（.NC）', urllib.parse.unquote(fh.get('Content-Disposition', '')).endswith(rr2['result']['sheets'][0]['file']) and rr2['result']['sheets'][0]['file'].endswith('.NC') and b'M30' in fb[-80:], fh.get('Content-Disposition'))
    demos = sorted(f.name for f in (tmp / 'app' / 'demo').glob('*.STEP'))
    db, _ = raw('/api/demo?name=' + urllib.parse.quote(demos[-1])) if demos else (b'', {})
    try: raw('/api/demo?name=' + urllib.parse.quote('../web.py')); bad_demo = True
    except urllib.error.HTTPError as ex: bad_demo = ex.code != 404
    check('🧪 測試檔：兩個都在、讀得到、不能拿別的檔', len(demos) == 2 and db[:12] == b'ISO-10303-21' and not bad_demo, (demos, db[:12]))
    import upd
    check('線上更新：倉庫格式', upd.clean_repo('https://github.com/tpc20001/PlateCut.git') == 'tpc20001/PlateCut' and upd.clean_repo('x y') == '')
    try:
        call('/api/state', headers={'X-Forwarded-For': '100.1.2.3'}); check('手機沒登入要擋', False)
    except urllib.error.HTTPError as ex:
        check('手機沒登入要擋', ex.code == 401)
    srv.shutdown()
except Exception:
    traceback.print_exc(); check('執行', False)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

bad = [n for t, n in RES if t == 'FAIL']
print(f'\nSELFTEST: {len(RES) - len(bad)} PASS, {len(bad)} FAIL')
sys.exit(1 if bad else 0)
