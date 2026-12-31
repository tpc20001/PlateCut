"""網頁版 engine 測試（一般 Python 就能跑；Pyodide 裡也是同一份）."""
import sys, json, tempfile, pathlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'app'))
import engine, cfg as cfgmod, web

ok_all = True
def check(name, cond, info=''):
    global ok_all
    print(('  [PASS] ' if cond else '  [FAIL] ') + name + (f'  ({info})' if info and not cond else ''))
    ok_all = ok_all and bool(cond)

E = lambda cmd, d=None, raw=None: json.loads(engine.call(cmd, json.dumps(d or {}), raw))
dft = E('defaults'); check('defaults', dft['ok'] and dft['tools'][0]['id'] == 'T223')
step = (HERE / 'BM0101-20260717.STEP').read_bytes()
r = E('load', {'name': 'BM0101-20260717.STEP'}, step); check('讀 STEP', r['ok'] and len(r['parts']) == 1, r.get('message'))
pid = r['parts'][0]['id']
mat = dft['presets']['T223|電木']
job = {'parts': [{'id': pid, 'qty': 10}], 'sheet': {'L': 300, 'W': 80, 'T': 2}, 'tool': 'T223', 'mat': mat, 'mat_name': '電木', 'spacing': 3, 'margin': 3, 'trim': {'mode': 'none'}}
r = E('run', job); check('算刀路', r['ok'] and r['result']['sheets'][0]['count'] == 10, r.get('message'))
nc = E('nc', {'ref': r['id'] + '/0'}); check('拿 NC', nc['ok'] and nc['name'] == 'BM0101-20260717_x10.NC' and 'M30' in nc['nc'][-60:], nc.get('name'))
# 跟電腦版伺服器同樣輸入的 NC 比對
root = pathlib.Path(tempfile.mkdtemp()); (root / 'Data').mkdir()
A = web.App(cfgmod.Cfg(root / 'Data' / 's.json'), root, 'x', lambda m: None)
lr = A.core.load('BM0101-20260717.STEP', step)
dr = A.core.run([{'id': lr['parts'][0]['id'], 'qty': 10}], {'L': 300, 'W': 80, 'T': 2}, A.cfg.tool('T223'), A.cfg.preset('T223', '電木'),
                dict(A.cfg.get('cam'), spacing=3.0, margin=3.0, allow_rotate=True), trim={'mode': 'none'})
check('NC 跟電腦版逐字相同', A.core.nc(dr['id'] + '/0')[1] == nc['nc'])
rl = E('run', dict(job, cam={'order': 'layer'})); ncl = E('nc', {'ref': rl['id'] + '/0'})
check('NC 跟標準答案逐字相同（電木 ×10，一層一層＝上機驗證過的做法）', ncl['nc'] == (HERE / 'ref' / 'BM0101_x10_bakelite.NC').read_bytes().decode())
import re as _re
lifts = lambda t: len(_re.findall(r'Z8\.', t))
check('一圈切到底（預設）：沒有問題、提刀比較少', not r['result']['sheets'][0]['stats']['problems'] and lifts(nc['nc']) < lifts(ncl['nc']), (lifts(nc['nc']), lifts(ncl['nc'])))
rc = E('run', dict(job, mat=dft['presets']['T223|碳纖'], cam={'order': 'layer'})); ncc = E('nc', {'ref': rc['id'] + '/0'})
check('NC 跟標準答案逐字相同（碳纖 ×10）', ncc['nc'] == (HERE / 'ref' / 'BM0101_x10_carbon.NC').read_bytes().decode())
sm = E('sim', {'ref': r['id'] + '/0'}); check('模擬', sm['ok'] and len(sm['sim']['moves']) > 100)
# 不可以轉 90°
r2 = E('run', dict(job, parts=[{'id': pid, 'qty': 10, 'rot90': False}], sheet={'L': 80, 'W': 300, 'T': 2}))
r3 = E('run', dict(job, sheet={'L': 80, 'W': 300, 'T': 2}))
check('每個零件可不可以轉 90°', r2['ok'] and r3['ok'] and all(p['rot'] in (0, 180, False) for s in r2['result']['sheets'] for p in s['parts']) and any(p['rot'] in (90, 270, True) for s in r3['result']['sheets'] for p in s['parts']), '')
# DXF
dxr = (HERE / 'TEST_REGIONS.dxf').read_bytes()
d = E('load', {'name': 'TEST_REGIONS.dxf'}, dxr); check('讀 DXF', d['ok'] and d.get('dxf') and len(d['parts']) == 2, d.get('message'))
v = E('dxf_view', {'fid': d['dxf']}); stv = [f['st'] for f in v['faces']]; stv[1] = 1.0; stv[3] = 0.8
d2 = E('dxf_set', {'fid': d['dxf'], 'status': stv}); check('DXF 選區域', d2['ok'] and d2['parts'][0]['pockets'] == [0.8, 1.0], d2.get('parts', [{}])[0].get('pockets'))
# 多檔＋多片
r4 = E('run', dict(job, parts=[{'id': pid, 'qty': 30}] + [{'id': p['id'], 'qty': 3} for p in d2['parts']], trim={'mode': 'auto'}))
check('多檔、多片板、L 形裁板', r4['ok'] and len(r4['result']['sheets']) >= 2 and r4['result']['sheets'][0]['trim'] is not None, len(r4['result']['sheets']) if r4['ok'] else r4)
check('多零件檔名', r4['ok'] and '_x' in r4['result']['sheets'][0]['file'] and r4['result']['sheets'][0]['file'].endswith('_S1.NC'), r4['result']['sheets'][0]['file'] if r4['ok'] else '')
bad = E('load', {'name': 'x.step'}, b'hello'); check('壞檔案說人話', not bad['ok'] and ('讀不懂' in bad['message'] or '找不到' in bad['message']))
check('間距 < 刀徑', any('⛔' in w for w in E('run', dict(job, spacing=1))['result']['warnings']))
check('過期的結果', not E('nc', {'ref': 'nope/0'})['ok'])
check('不認得的指令', not E('zzz')['ok'])
# 組合件 STEP：零件名稱、用了幾次＝數量（含子組合件）、不同板厚分開排
import make_asm
for dup in (False, True):
    ra = E('load', {'name': 'ASM_TEST.STEP'}, make_asm.make(dup).encode('latin-1'))
    got = sorted((p['name'], p['thickness'], p['qty']) for p in ra['parts']) if ra['ok'] else ra
    check('組合件拆零件＋數量' + ('（每個實例都存一份）' if dup else '（含子組合件）'), got == [('BM0101', 2.0, 2 if dup else 5), ('BM0102', 4.0, 3)], got)
ra = E('load', {'name': 'ASM_TEST.STEP'}, make_asm.make().encode('latin-1'))
rg = E('run', dict(job, parts=[{'id': p['id'], 'qty': p['qty']} for p in ra['parts']], trim={'mode': 'auto'}))
sh = rg['result']['sheets'] if rg['ok'] else []
check('不同板厚分開排、檔名加厚度', [(s['T'], s['file'], s['count']) for s in sh] == [(2.0, 'BM0101_x5_T2.NC', 5), (4.0, 'BM0102_x3_T4.NC', 3)], [(s.get('T'), s['file'], s['count']) for s in sh])
z = [min(float(v) for v in __import__('re').findall(r'Z(-?[\d.]+)', E('nc', {'ref': f"{rg['id']}/{i}"})['nc'])) for i in range(len(sh))]
check('每種板厚切到自己的深度', z == [-2.1, -4.1], z)
# STEP 的整圓（一條邊就是一整圈）：圓盤外框＋圓孔要能出 NC
import step2d, job as JOB
n3 = (0, 0, 1.0); fr = ((0, 0, 0), (1.0, 0, 0), (0, 1.0, 0), n3)
disc = {'name': 'DISC', 'thickness': 2.0, 'pockets': [], 'bbox': (-20, -20, 20, 20), 'warnings': [], 'qty': 4,
        'through': [step2d._seg_to_2d(('C', (0, 0, 0), n3, 20.0, (20.0, 0, 0)), *fr), step2d._seg_to_2d(('C', (0, 0, 0), (0, 0, -1.0), 5.0, (5.0, 0, 0)), *fr)]}
try: rd = JOB.run([disc], {'L': 400, 'W': 300, 'T': 2}, dft['tools'][0], mat, {'spacing': 3, 'margin': 3}); okd = rd['sheets'][0]['count'] == 4 and not rd['sheets'][0]['stats']['problems']
except Exception as ex: okd = repr(ex)
check('STEP 整圓（圓盤＋圓孔）', okd is True, okd)
# 不能有「頭尾幾乎同一點」的 G2/G3（控制器會切整圈＝吃進零件）：測試檔所有零件都要沒問題
pbs = []
for dmf in ('AO01A-20250106.STEP', 'AN01-bakelite-plates-20261231.STEP'):
    rdm = E('load', {'name': dmf}, (HERE.parent / 'app' / 'demo' / dmf).read_bytes())
    for T in sorted({p['thickness'] for p in rdm['parts']}):
        for od in ('feature', 'layer'):
            xx = E('run', dict(job, parts=[{'id': p['id'], 'qty': p['qty']} for p in rdm['parts'] if p['thickness'] == T], sheet={'L': 380, 'W': 300, 'T': T}, cam={'order': od}))
            pbs += [f'{dmf} {T} {od}: {q}' for s_ in xx['result']['sheets'] for q in s_['stats']['problems']] if xx['ok'] else [xx['message']]
check('兩個測試檔 NC 都沒有整圈小弧、沒有任何問題', not pbs, pbs[:2])
# ---- ✋ 手動排版：照給的位置出 NC；驗算（超出板子、太近、重疊、放在洞裡）；零件對不上就退回自動
import sim
rdm = E('load', {'name': 'AN01.STEP'}, (HERE.parent / 'app' / 'demo' / 'AN01-bakelite-plates-20261231.STEP').read_bytes())
jm = {'parts': [{'id': p['id'], 'qty': 1} for p in rdm['parts']], 'sheet': {'L': 380, 'W': 300, 'T': 4}, 'tool': 'T223', 'mat': mat, 'mat_name': '電木', 'spacing': 3, 'margin': 3, 'free_rot': True, 'trim': {'mode': 'auto'}}
ra = E('run', jm); A4 = [s_ for s_ in ra['result']['sheets'] if s_['T'] == 4]
check('真外形混排：AN01 的 4 mm 六個零件一片放得下、沒有太近或重疊', len(A4) == 1 and A4[0]['count'] == 6 and not A4[0]['stats']['problems'], [(s_['count'], s_['stats']['problems']) for s_ in A4])
r5 = E('run', dict(jm, parts=[{'id': p['id'], 'qty': 1} for p in rdm['parts'] if p['thickness'] == 4][1:])); s5 = r5['result']['sheets'][0]
box5 = max(r_[2] for r_ in s5['rects']) * max(r_[3] for r_ in s5['rects'])
check('真外形混排：十字旁邊的零件會靠進空角（五個用掉的方形比以前的 367 × 178 小一成以上）', len(r5['result']['sheets']) == 1 and box5 < 367 * 178 * 0.9 and not s5['stats']['problems'], (box5, s5['rects'], s5['stats']['problems']))
print('   五個：', s5['rects'], s5['trim'] and s5['trim']['left'])
man = {'4': {str(s_['gi']): [[p['uid'], p['x'], p['y'], p['rot']] for p in s_['parts']] for s_ in A4}}
rb = E('run', dict(jm, manual=man)); B4 = [s_ for s_ in rb['result']['sheets'] if s_['T'] == 4]
def mv_(ref): return sim.parse(E('nc', {'ref': ref})['nc'])['moves']
ma, mb = mv_(f"{ra['id']}/{A4[-1]['index'] - 1}"), mv_(f"{rb['id']}/{B4[-1]['index'] - 1}")
check('手動排版：照自動排的位置放 → 片數一樣、刀路一樣、沒有問題、別的板厚不受影響',
      len(A4) == len(B4) >= 1 and all(s_['manual'] and not s_['stats']['problems'] for s_ in B4) and len(ma) == len(mb) and max(abs(u[k] - w[k]) for u, w in zip(ma, mb) for k in (0, 1, 2)) <= 0.0011
      and all(not s_['manual'] for s_ in rb['result']['sheets'] if s_['T'] != 4), [s_['stats']['problems'] for s_ in B4])
m2 = json.loads(json.dumps(man)); m2['4']['0'][1][1] = m2['4']['0'][0][1] + 5; m2['4']['0'][1][2] = m2['4']['0'][0][2] + 5
rc = E('run', dict(jm, manual=m2)); c0 = [s_ for s_ in rc['result']['sheets'] if s_['T'] == 4][0]
check('手動排版：疊在一起 → 當成問題、檔名 _CHECK', any('疊在一起' in q for q in c0['stats']['problems']) and c0['file'].endswith('_CHECK.NC'), c0['stats']['problems'][:2])
m3 = json.loads(json.dumps(man)); m3['4']['0'][0][1] = 0.5
rd_ = E('run', dict(jm, manual=m3)); check('手動排版：超出板子 → 當成問題', any('超出板子' in q for q in [s_ for s_ in rd_['result']['sheets'] if s_['T'] == 4][0]['stats']['problems']))
m4 = json.loads(json.dumps(man)); m4['4']['0'].pop()
re_ = E('run', dict(jm, manual=m4)); check('手動排版：零件數量對不上 → 退回自動排、有說明', re_['result'].get('manual_rej') == [4.0] and any('手動排版' in w for w in re_['result']['warnings']) and all(not s_['manual'] for s_ in re_['result']['sheets']))
sq = lambda x, y, w: [(x, y), (x + w, y), (x + w, y + w), (x, y + w)]
ring = {'name': 'ring', 'rect': (0, 0, 100, 100), 'outer': sq(0, 0, 100), 'holes': [sq(20, 20, 60)]}
it = lambda x, y, w: {'name': 'in', 'rect': (x, y, x + w, y + w), 'outer': sq(x, y, w), 'holes': []}
lb = lambda b: JOB.layout_bad([ring, b], 400, 400, 0, 1.5)
check('手動排版：小零件放進大零件挖穿的洞裡可以；壓到料、離洞邊太近、在外面貼太近都不行',
      lb(it(40, 40, 20)) == [] and lb(it(5, 5, 8)) != [] and lb(it(21, 40, 20)) != [] and lb(it(101, 40, 20)) != [] and lb(it(110, 40, 20)) == [], [lb(it(40, 40, 20)), lb(it(110, 40, 20))])
ln = lambda pts: [('L', pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
pr_ring = {'bbox': (0, 0, 100, 100), 'contour': [(ln(sq(20, 20, 60)), True), (ln(sq(0, 0, 100)), False)], 'pockets': []}
pr_in = {'bbox': (0, 0, 20, 20), 'contour': [(ln(sq(0, 0, 20)), False)], 'pockets': []}
check('手動排版：放在洞裡的零件排在外面那個前面切', JOB.inner_first([pr_ring, pr_in], [(0, 5, 5, 0), (1, 45, 45, 0), (1, 200, 5, 0)]) == [(1, 45, 45, 0), (0, 5, 5, 0), (1, 200, 5, 0)])
import re as _re
def strict(text):
    m = None; bad = []
    for l in text.splitlines():
        for g in _re.findall(r'\bG(\d+)', l):
            if g in ('0', '1', '2', '3'): m = g
        c = set(_re.findall(r'([XYZIJR])-?[\d.]', l))
        if c & set('XYZ') and (m in ('2', '3')) != bool(c & set('IJR')): bad.append(l)
    return bad
for od in ('feature', 'layer'):
    rz = E('run', dict(jm, cam={'order': od})); bz = [l for s_ in rz['result']['sheets'] for l in strict(E('nc', {'ref': f"{rz['id']}/{s_['index'] - 1}"})['nc'])]
    check(f'NC 照 Mach3 讀得懂：每個圓弧都有 I/J、直線都有 G1（{od}）', not bz, bz[:3])
import cam as _cam
badnc = E('nc', {'ref': f"{rz['id']}/0"})['nc']; k_ = _re.search(r'\n(N\d+ G3 [^\n]*)\n(N\d+) G1 (X[^\n]*)', badnc)
badnc = badnc.replace(k_.group(0), f'\n{k_.group(1)}\n{k_.group(2)} {k_.group(3)}', 1)
check('漏 G1 的 NC：自我檢查和模擬都會抓到', any('不完整' in q for q in _cam.check_nc(badnc, 99)) and sim.parse(badnc)['nerr'] >= 1)
print('ENGINE TEST:', 'ALL PASS' if ok_all else 'FAIL'); sys.exit(0 if ok_all else 1)
