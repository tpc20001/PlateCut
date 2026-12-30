"""網頁版畫面測試：python tests/test_web.py [--pyodide] [--shots 資料夾]

預設：用本機 Python 跑 engine（網址加 ?pyhttp=1），不用連網路。
--pyodide：用真的 Pyodide（要能連 cdn.jsdelivr.net；GitHub Actions 用這個）。
"""
import sys, json, threading, tempfile, urllib.parse, pathlib, functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
HERE = pathlib.Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'app')); sys.path.insert(0, str(ROOT / 'build'))
import make_web
PYO = '--pyodide' in sys.argv
SHOTS = sys.argv[sys.argv.index('--shots') + 1] if '--shots' in sys.argv else None
site = make_web.build(pathlib.Path(tempfile.mkdtemp()) / 'site')
if not PYO: import engine


class H(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        if not self.path.startswith('/engine/') or PYO: return self.send_error(404)
        n = int(self.headers.get('Content-Length') or 0); raw = self.rfile.read(n) if n else None
        res = engine.call(self.path.split('/')[2], urllib.parse.unquote(self.headers.get('X-Arg') or '{}'), raw).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(res))); self.end_headers(); self.wfile.write(res)


srv = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=str(site)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f'http://127.0.0.1:{srv.server_address[1]}/' + ('' if PYO else '?pyhttp=1')
ok_all = True
def check(name, cond, info=''):
    global ok_all
    print(('  [PASS] ' if cond else '  [FAIL] ') + name + (f'  ({info})' if info and not cond else '')); ok_all = ok_all and bool(cond)

# ✋ 手動排版的檢查（在瀏覽器裡跑）
LAYOUT_JS = """() => { const L = S._ly, n = L.P.length, bad0 = L.P.filter(p => p.bad).length, p = L.P[n - 1], ok = () => !document.querySelector('#lyOK').disabled, R = document.querySelector('#lyRot');
  L.mv(p, 0, 600); L.draw(); const out = !!p.bad && !ok();                       // 拖到板子外面 → 不能套用
  L.mv(p, 0, -600); L.mv(p, 7, 9); L.mv(L.P[0], 40, 30); L.tidy(); L.draw(); const bad1 = L.P.filter(p => p.bad).length;   // 亂放一點 → 🧲 整理
  const q = L.P[0], r0 = q.rot; L.sel(q); R.click(); const rot = q.rot === (r0 + 90) % 360; L.tidy(); L.draw();
  if (L.P.some(p => p.bad)) { R.click(); R.click(); R.click(); L.tidy(); L.draw() }
  return { n, bad0, out, bad1, rot, bad2: L.P.filter(p => p.bad).length, ok: ok() } }"""

# 2.5D 實體模擬的檢查（在瀏覽器裡跑）：高度圖照 NC 切、往回拉會復原、畫面顏色對
SOLID_JS = """() => {
  const sm = S._sim, s = sm.solid; if (!s) return { gl: false };
  const T = +document.querySelector('#tl').max, M = sm.moves, r = sm.dia / 2, end = M[M.length - 1], out = { gl: true, ncz: sm.zmin };
  const scan = f => { const g = s.grid; for (let y = g.y0 + g.cs; y < g.y1; y += g.cs * 3) for (let x = g.x0 + g.cs; x < g.x1; x += g.cs * 3) f(x, y, s.h(x, y)) };
  sm.view({ zoom: 1, pitch: 0, yaw: 0, pan: [0, 0] }); out.csFar = s.grid.cs;
  sm.at(0); out.c0 = 0; scan((x, y, h) => { if (h < 0) out.c0++ });
  sm.at(T); out.full = 0; scan((x, y, h) => { if (h < 0) out.full++ });
  sm.at(T * 0.3); out.part = 0; scan((x, y, h) => { if (h < 0) out.part++ });
  sm.at(0); out.back = 0; scan((x, y, h) => { if (h < 0) out.back++ });
  sm.view({ zoom: 6 }); sm.at(T); const g = s.grid; out.csNear = g.cs; out.zmin = 0; out.thr = 0; out.top = 0;
  let pt = null, ph = null; const [W, H] = sm.size(), far = (x, y) => { const q = sm.prj(x, y, 0); return Math.hypot(x - end[0], y - end[1]) > 4 && q[0] > 8 && q[0] < W - 8 && q[1] > 8 && q[1] < H - 8 };   // 在畫面裡、離刀遠一點
  const flat = (x, y, v) => [-4, 0, 4].every(i => [-4, 0, 4].every(j => { const h = s.h(x + i * g.cs, y + j * g.cs); return h !== null && (v === 0 ? h === 0 : h <= v) }));
  scan((x, y, h) => { if (h < out.zmin) out.zmin = h; if (h === 0) { out.top++; if (!pt && far(x, y) && flat(x, y, 0)) pt = [x, y] } else if (h <= sm.zmin + 0.01) { out.thr++; if (!ph && far(x, y) && flat(x, y, sm.zmin + 0.01)) ph = [x, y] } });
  out.n = 0; out.miss = 0;
  for (let i = 1; i < M.length; i++) { const a = M[i - 1], b = M[i]; if (!b[4] || a[2] >= 0 || b[2] >= 0) continue; const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy); if (L < 1e-6) continue;
    const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2, z = Math.max(a[2], b[2]), e = r - 1.6 * g.cs;
    for (const k of [-1, 0, 1]) { const h = s.h(mx - dy / L * e * k, my + dx / L * e * k); if (h === null) continue; out.n++; if (h > z + 0.011) out.miss++ } }
  const col = p => { if (!p) return null; const q = sm.prj(p[0], p[1], 0); return s.px(q[0], q[1]) };
  out.ctop = col(pt); out.cthr = col(ph);
  return out }"""

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])      # 沒有顯示卡的測試機也要有 WebGL2（2.5D 實體）
    for W, H_, tag in ((1280, 900, 'pc'), (390, 844, 'phone')):
        pg = b.new_page(viewport={'width': W, 'height': H_}, accept_downloads=True)
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto(url); pg.wait_for_selector('#fL', timeout=180000 if PYO else 20000)
        check(f'[{tag}] 計算核心載入', pg.locator('#fL').count() == 1)
        pg.set_input_files('#fi', [str(HERE / 'BM0101-20260717.STEP'), str(HERE / 'TEST_REGIONS.dxf')])
        pg.wait_for_selector('#dxOk', timeout=60000)
        check(f'[{tag}] DXF 自動跳選區域', pg.locator('#dxsvg polygon').count() == 6)
        box = pg.locator('#dxsvg').bounding_box(); pg.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2); pg.mouse.wheel(0, -200); pg.wait_for_timeout(200)
        check(f'[{tag}] DXF 區域縮放', pg.eval_on_selector('#dxsvg', 'e => e.viewBox.baseVal.width') < pg.eval_on_selector('#dxsvg', 'e => e.getBoundingClientRect().width') * 10 and pg.eval_on_selector('#dxsvg', "e => e.getAttribute('viewBox')").split()[0] != '0.000')
        pg.dblclick('#dxsvg', position={'x': 3, 'y': 3})
        pg.click('#dxsvg polygon[data-f="5"]', force=True); pg.click('#dxSame'); pg.wait_for_timeout(100)
        check(f'[{tag}] 選同樣大小', '選了 1 塊' in pg.inner_text('#dxSel') or '選了' in pg.inner_text('#dxSel')); pg.click('#dxClr')
        pg.click('#dxsvg polygon[data-f="3"]', force=True); pg.fill('#dxDep', '0.8'); pg.click('#dxPk')
        check(f'[{tag}] 縮放後還能選區域', '-0.8' in pg.inner_html('#dxsvg'))
        pg.click('#dxOk')
        pg.wait_for_function("document.querySelectorAll('.pcard:not(.busy)').length === 3", timeout=30000)
        check(f'[{tag}] 3 個零件', pg.locator('.pcard').count() == 3)
        check(f'[{tag}] 板厚自動帶 2、鎖住', pg.eval_on_selector('#fT', 'e => e.value') == '2' and pg.eval_on_selector('#fT', 'e => e.readOnly'))
        check(f'[{tag}] 參數鎖住', pg.eval_on_selector('#m_feed', 'e => e.readOnly'))
        pg.dblclick('#m_feed'); pg.fill('#m_feed', '1100'); pg.wait_for_selector('#savePre'); pg.click('#savePre'); pg.wait_for_timeout(200)
        check(f'[{tag}] 參數存成預設', '1100' in (pg.evaluate("localStorage.getItem('pc_presets')") or '') and pg.eval_on_selector('#m_feed', 'e => e.readOnly'))
        pg.select_option('#fTool', '__add'); pg.fill('#tNo', '224'); pg.fill('#tDia', '1.0'); pg.click('#tOk'); pg.wait_for_timeout(200)
        check(f'[{tag}] 加刀具＋沒參數提醒', pg.eval_on_selector('#fTool', 'e => e.value') == 'T224' and '還沒有參數' in pg.inner_text('#set'))
        pg.select_option('#fTool', 'T223')
        pg.fill('.pcard [data-q="0"]', '10'); pg.fill('#fL', '300'); pg.fill('#fW', '120'); pg.wait_for_timeout(900)
        check(f'[{tag}] 不會自己算（要按 ⚙ 生成 NC）', pg.locator('.sheet').count() == 0 and pg.locator('#goNC.go').count() == 1)
        pg.click('#goNC'); pg.wait_for_selector('.sheet', timeout=60000); pg.wait_for_timeout(800)
        check(f'[{tag}] 按生成 NC → 排版、出結果', pg.locator('.sheet').count() >= 1 and 'msg ok' in pg.inner_html('#res'), pg.inner_text('#status'))
        if SHOTS: pg.screenshot(path=f'{SHOTS}/web_{tag}.png', full_page=True)
        # ✋ 手動排版：打開 → 拖出板子不能套用 → 亂放一點按整理 → 轉 90° → 套用 → 回到自動排
        pg.click('[data-mn="0"]'); pg.wait_for_selector('#lySvg'); pg.wait_for_timeout(200)
        if SHOTS: pg.screenshot(path=f'{SHOTS}/web_{tag}_layout.png')
        ly = pg.evaluate(LAYOUT_JS)
        check(f'[{tag}] ✋ 手動排版：打開沒問題、拖出板子不能套用、🧲 整理後可以、能轉 90°', ly['n'] >= 10 and ly['bad0'] == 0 and ly['out'] and ly['bad1'] == 0 and ly['rot'] and ly['bad2'] == 0 and ly['ok'], ly)
        pg.click('#lyOK'); pg.wait_for_function("S.res && S.res.result.sheets.length && S.res.result.sheets.every(s => s.manual)", timeout=60000); pg.wait_for_timeout(300)
        check(f'[{tag}] ✋ 手動排版：套用 → 照手動的位置出 NC、沒有問題', pg.evaluate("S.res.result.sheets.every(s => s.manual && !s.stats.problems.length)") and pg.locator('[data-mn].on').count() >= 1 and 'msg ok' in pg.inner_html('#res') and not errs, errs[:2])
        pg.click('[data-mn="0"]'); pg.wait_for_selector('#lySvg'); pg.click('#lyAuto'); pg.wait_for_function("S.res && S.res.result.sheets.every(s => !s.manual)", timeout=60000); pg.wait_for_timeout(300)
        check(f'[{tag}] ✋ 手動排版：↩ 回到自動排', pg.evaluate("Object.keys(S.form.manual || {}).length + Object.keys(S.form.tsize || {}).length") == 0)
        pg.click('.sheet svg'); pg.wait_for_selector('#mbox svg'); check(f'[{tag}] 排版圖放大', pg.locator('#mbox svg').count() == 1); pg.keyboard.press('Escape')
        with pg.expect_download() as dl: pg.click('[data-nc="0"]')
        d = dl.value; nc = pathlib.Path(d.path()).read_text()
        check(f'[{tag}] 下載 NC', d.suggested_filename.endswith('.NC') and 'M30' in nc and '(' not in nc and 'G28' not in nc, d.suggested_filename)
        pg.click('[data-sim="0"]'); pg.wait_for_selector('#cv', timeout=30000); pg.click('#vm button[data-v="3"]'); pg.wait_for_timeout(300)
        if SHOTS: pg.screenshot(path=f'{SHOTS}/web_{tag}_sim.png')
        check(f'[{tag}] 模擬（2.5D）', pg.locator('#cv').count() == 1)
        so = pg.evaluate(SOLID_JS)
        check(f'[{tag}] 2.5D 實體：這個瀏覽器有 WebGL2', so.get('gl'), so)
        if so.get('gl'):
            check(f'[{tag}] 2.5D 實體：一開始整片沒切、放完有切穿、沒有切得比 NC 更深', so['c0'] == 0 and so['thr'] > 20 and so['top'] > so['thr'] and so['zmin'] >= so['ncz'] - 1e-6, so)
            check(f'[{tag}] 2.5D 實體：刀走過的地方都有切到（照刀徑，{so["n"]} 個點）', so['n'] > 200 and so['miss'] == 0, so)
            check(f'[{tag}] 2.5D 實體：畫出來的顏色對（沒切＝板材色、切穿＝深色）', so['ctop'] and so['cthr'] and max(abs(a - b) for a, b in zip(so['ctop'][:3], (217, 201, 163))) <= 6 and max(so['cthr'][:3]) <= 30, (so['ctop'], so['cthr']))
            check(f'[{tag}] 2.5D 實體：往回拉會把材料補回來、拉近會自動變細', so['back'] == 0 and 0 < so['part'] < so['full'] and so['csNear'] < so['csFar'] * 0.6, so)
            pg.click('#tpl'); pg.wait_for_timeout(150); check(f'[{tag}] 2.5D 實體：〰 刀路線 可以開', pg.locator('#tpl.on').count() == 1 and not errs, errs[:2])
        pg.keyboard.press('Escape')
        # 沒有 WebGL2 的機器：2.5D 退回刀路線，不能壞掉
        pg.evaluate("(() => { const P = HTMLCanvasElement.prototype; P._gc = P.getContext; P.getContext = function (t, ...a) { return t === 'webgl2' ? null : P._gc.call(this, t, ...a) } })()")
        pg.click('[data-sim="0"]'); pg.wait_for_selector('#cv', timeout=30000); pg.click('#vm button[data-v="3"]'); pg.wait_for_timeout(300)
        nogl = pg.evaluate("({ solid: S._sim.solid, tpl: document.querySelector('#tpl').hidden, tip: document.querySelector('#simTip').textContent })")
        pg.evaluate("S._sim.at(+document.querySelector('#tl').max)"); pg.wait_for_timeout(150)
        check(f'[{tag}] 2.5D：沒有 WebGL2 時退回刀路線', nogl['solid'] is None and nogl['tpl'] and '刀路線' in nogl['tip'] and not errs, (nogl, errs[:2]))
        pg.evaluate("(() => { const P = HTMLCanvasElement.prototype; P.getContext = P._gc })()"); pg.keyboard.press('Escape')
        pg.click('.pcard [data-rm="2"]'); pg.click('.pcard [data-rm="1"]'); pg.click('#goNC'); pg.wait_for_selector('#fillCap', timeout=30000); pg.click('#fillCap')
        pg.wait_for_function("!document.querySelector('#fillCap')", timeout=30000)
        check(f'[{tag}] 💡 還能多放 → 改成放滿', int(pg.eval_on_selector('[data-q="0"]', 'e => e.value')) > 10)
        pg.dblclick('#m_step'); pg.fill('#m_step', '1.0'); pg.wait_for_timeout(200)
        check(f'[{tag}] 改了設定 → 結果變灰、提醒重算', pg.locator('#res.stale').count() == 1)
        pg.click('#goNC'); pg.wait_for_selector('#sugGo', timeout=30000)
        sug = pg.inner_text('#res'); pg.click('#sugGo'); pg.wait_for_function("!document.querySelector('#sugGo')", timeout=30000)
        check(f'[{tag}] 💡 少一刀的建議（沒有 object）→ 改用重算', 'object' not in sug and '1.05' in sug and pg.eval_on_selector('#m_step', 'e => e.value') == '1.05', sug[:120])
        pg.fill('#fS', '1'); pg.click('#goNC')
        pg.wait_for_function("document.querySelector('#res').innerText.includes('⛔')", timeout=30000)
        check(f'[{tag}] 間距 < 刀徑 擋下', '⛔' in pg.inner_text('#res'))
        good = (HERE / 'ref' / 'BM0101_x10_bakelite.NC').read_bytes().decode()
        L_ = good.split('\r\n'); k = next(i for i, l in enumerate(L_) if ' G3 ' in l); e_ = next(i for i in range(k, len(L_)) if 'G0 Z8.' in L_[i])
        bad = '\r\n'.join(L_[:k + (e_ - k) // 2] + L_[e_:])         # 第一圈只切一半就抬刀（像 Mastercam 陣列那個 bug）
        td = pathlib.Path(tempfile.mkdtemp()); (td / 'GOOD.NC').write_bytes(good.encode()); (td / 'HALF.NC').write_bytes(bad.encode())
        pg.set_input_files('#fi', [str(td / 'GOOD.NC'), str(td / 'HALF.NC')]); pg.wait_for_timeout(2500); pg.keyboard.press('Escape'); pg.wait_for_timeout(300)
        ncb = pg.inner_text('#ncBox')
        check(f'[{tag}] 丟 NC 進來檢查：好的通過、半圈的抓到', ncb.count('✅ 檢查過') == 1 and '沒有回到起點' in ncb, ncb[:200])
        pg.fill('#fS', '3'); pg.wait_for_timeout(700)
        q0 = pg.eval_on_selector('[data-q="0"]', 'e => e.value')
        pg.evaluate("sessSave('hide')"); pg.goto(url); pg.wait_for_function("document.querySelectorAll('.pcard').length === 1", timeout=60000); pg.click('#goNC'); pg.wait_for_selector('.sheet', timeout=60000)
        check(f'[{tag}] 網頁被丟掉再開 → 接回', pg.eval_on_selector('[data-q="0"]', 'e => e.value') == q0 and pg.eval_on_selector('#fL', 'e => e.value') == '300')
        pg.reload(); pg.wait_for_selector('#fL', timeout=60000); pg.wait_for_timeout(1500)
        check(f'[{tag}] 自己按重新整理 → 全新', pg.locator('.pcard').count() == 0)
        pg.click('#demoBtn'); pg.wait_for_selector('[data-demo]'); demos = pg.locator('[data-demo]').count(); pg.click('[data-demo="0"]'); pg.wait_for_selector('#c3', timeout=90000); pg.wait_for_timeout(1500)
        if SHOTS: pg.screenshot(path=f'{SHOTS}/{tag}_demo_modal.png')
        if SHOTS: pg.evaluate("(() => { const e = document.querySelector('#ex'); e.value = 0; e.dispatchEvent(new Event('input')) })()"); pg.wait_for_timeout(200); pg.mouse.move(300, 450); [pg.mouse.wheel(0, -300) for _ in range(6)]; pg.wait_for_timeout(200); pg.locator('#c3').screenshot(path=f'{SHOTS}/{tag}_demo_zoom.png')
        demo_n = pg.locator('[data-av]').count(); pg.click('#aOK'); pg.wait_for_timeout(300); pg.click('#goNC'); pg.wait_for_selector('.sheet .tg', timeout=120000); pg.wait_for_timeout(500)
        dres = pg.inner_text('#res')
        pkn = pg.locator('#fPk button').count(); pg.click('#fPk [data-pk="zigzag"]'); pg.wait_for_timeout(200); st_ok = pg.locator('#res.stale').count() == 1
        pg.click('#goNC'); pg.wait_for_timeout(4000); t_zz = pg.inner_text('#res'); pg.click('#fPk [data-pk="offset"]'); pg.click('#goNC'); pg.wait_for_timeout(4000)
        check(f'[{tag}] 挖槽方式 4 種、換了要重算', pkn == 4 and st_ok and 'pocket' in t_zz, pkn)
        check(f'[{tag}] 🧪 測試檔有 2 個可以選', demos == 2, demos)
        check(f'[{tag}] 🧪 測試檔：7 種零件、4／8 mm 分開排、沒有算不出來的', demo_n == 7 and '4 mm' in dres and '8 mm' in dres and '⚠' not in dres and '❌' not in dres, (demo_n, dres[:200]))
        if SHOTS: pg.screenshot(path=f'{SHOTS}/{tag}_demo.png', full_page=True)
        pg.click('[data-sim="0"]'); pg.wait_for_selector('#cv', timeout=30000); pg.click('#vm [data-v="3"]'); pg.wait_for_timeout(300)
        bb = pg.locator('#cv').bounding_box(); cxp, cyp = bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2
        img0 = pg.locator('#cv').screenshot(); pg.mouse.move(cxp, cyp); pg.mouse.down(button='right'); pg.mouse.move(cxp + 120, cyp + 40, steps=5); pg.mouse.up(button='right'); pg.wait_for_timeout(150)
        img1 = pg.locator('#cv').screenshot(); pg.mouse.move(cxp, cyp); pg.mouse.down(); pg.mouse.move(cxp + 80, cyp, steps=5); pg.mouse.up(); pg.wait_for_timeout(150); img2 = pg.locator('#cv').screenshot()
        if SHOTS: open(f'{SHOTS}/{tag}_sim25.png', 'wb').write(img2)
        check(f'[{tag}] 2.5D 模擬：右鍵平移、左鍵旋轉', img0 != img1 and img1 != img2 and not errs, errs[:2])
        pg.keyboard.press('Escape')
        pg.click('#clrAll') if False else pg.evaluate("S.parts = []; S.asm = []; drawParts()")
        import make_asm; (td / 'ASM_TEST.STEP').write_text(make_asm.make(), 'latin-1')
        pg.set_input_files('#fi', [str(td / 'ASM_TEST.STEP')]); pg.wait_for_selector('#c3', timeout=90000); pg.wait_for_timeout(2200)
        av = sorted(pg.eval_on_selector_all('[data-av]', 'es => es.map(e => e.value)')); gs = pg.inner_text('#alist')
        pg.click('[data-solo="1"]'); pg.wait_for_timeout(300); solo_ok = pg.is_visible('#aBack'); SHOTS and pg.locator('#c3').screenshot(path=f'{SHOTS}/{tag}_solo.png'); pg.click('#aBack')
        pg.click('#aFold'); fold_ok = pg.eval_on_selector_all('details.ag', 'ds => ds.every(d => !d.open)'); pg.click('#aOpen')
        if SHOTS: pg.screenshot(path=f'{SHOTS}/{tag}_asm_3d.png')
        pg.eval_on_selector('#ex', "e => { e.value = 100; e.dispatchEvent(new Event('input')) }")
        if SHOTS: pg.wait_for_timeout(200); pg.screenshot(path=f'{SHOTS}/{tag}_asm_flat.png')
        fb = pg.eval_on_selector('.afoot', 'e => e.getBoundingClientRect().bottom'); cb = pg.eval_on_selector('.a3', 'e => e.getBoundingClientRect().bottom')
        if W > 900: check(f'[{tag}] 組合件視窗：套數／確定固定在下面、跟左邊齊平', abs(fb - cb) < 30, (fb, cb))
        check(f'[{tag}] 組合件視窗：3D、依板厚分組、數量、單獨看、收合', av == ['3', '5'] and '2 mm' in gs and '4 mm' in gs and '一套 5 片' in gs and solo_ok and fold_ok and pg.locator('.pcard').count() == 0, (av, gs[:80], solo_ok, fold_ok))
        pg.click('#aOK'); pg.wait_for_timeout(300); pg.click('#goNC')
        try: pg.wait_for_selector('.sheet .tg', timeout=30000)
        except Exception: print('DEBUG', errs[:3], pg.inner_text('#status'), pg.inner_text('#parts')[:300], pg.inner_text('#res')[:400]); raise
        pg.wait_for_timeout(800)
        qs = sorted(pg.eval_on_selector_all('[data-q]', 'es => es.map(e => e.value)')); tgs = pg.eval_on_selector_all('.sheet .tg', 'es => es.map(e => e.textContent)')
        check(f'[{tag}] 組合件：拆零件、數量、不同板厚分開排', qs == ['3', '5'] and tgs == ['2 mm', '4 mm'] and '不同板厚分開排' in pg.inner_text('#res'), (qs, tgs))
        if SHOTS: pg.screenshot(path=f'{SHOTS}/{tag}_asm_result.png', full_page=True)
        check(f'[{tag}] 左邊有 🧩 按鈕可以再叫出視窗', pg.locator('[data-asm]').count() == 1)
        pg.click('[data-asm="0"]'); pg.wait_for_selector('#c3'); pg.click('[data-on="1"]'); pg.click('#aOK'); pg.wait_for_timeout(1500)
        check(f'[{tag}] 再選一次：拿掉一種 → 左邊剩一種', pg.locator('.pcard').count() == 1)
        vb0 = pg.eval_on_selector('.sheet svg', "e => e.getAttribute('viewBox')"); pg.click('[data-sv="range"]'); pg.wait_for_timeout(300)
        check(f'[{tag}] 排版圖：機台框／加工範圍切換', pg.eval_on_selector('.sheet svg', "e => e.dataset.mode") == 'range' and pg.eval_on_selector('.sheet svg', "e => e.getAttribute('viewBox')") != vb0)
        pg.click('[data-sv="frame"]'); pg.wait_for_timeout(300)
        if W > 900:
            vw = lambda: float(pg.eval_on_selector('#res .sheet svg', "e => e.getAttribute('viewBox')").split()[2])
            pg.locator('#res .sheet svg').first.scroll_into_view_if_needed(); bb = pg.locator('#res .sheet svg').first.bounding_box(); pg.mouse.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2)
            w0 = vw(); pg.mouse.wheel(0, -100); pg.wait_for_timeout(150); w1 = vw()
            check(f'[{tag}] 滾輪滾一格只放大一點點', 0.85 < w1 / w0 < 0.97, (w0, w1))
            pg.dblclick('#res .sheet svg'); pg.keyboard.press('Escape')
        tg0 = pg.eval_on_selector_all('.sheet', 'es => es.map(e => e.innerText.match(/板 ([\\d.]+×[\\d.]+)/) && e.innerText.match(/板 ([\\d.]+×[\\d.]+)/)[1])')
        h = pg.locator('.sheet .rh').first; bb = h.bounding_box(); pg.mouse.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2); pg.mouse.down()
        pg.mouse.move(bb['x'] - 60, bb['y'] + 40, steps=6); lab = pg.text_content('.sheet .rlab') if pg.locator('.sheet .rlab').count() else ''
        pg.mouse.up(); pg.wait_for_selector('.cdov', timeout=3000); cd = pg.inner_text('.cdov'); pg.wait_for_timeout(3500)
        tg1 = pg.eval_on_selector_all('.sheet', 'es => es.map(e => e.innerText.match(/板 ([\\d.]+×[\\d.]+)/) && e.innerText.match(/板 ([\\d.]+×[\\d.]+)/)[1])')
        check(f'[{tag}] 拖右上角改板材：顯示 mm、倒數 2 秒、重排', 'mm' in lab and '秒' in cd and tg1 and tg0 and tg1[0] != tg0[0] and pg.locator('#mbox svg').count() == 0, (lab, cd, tg0, tg1))
        pg.keyboard.press('Escape')
        pg.click('[data-er="0"]'); pg.wait_for_selector('#mbox .rh'); h = pg.locator('#mbox .rh'); bb = h.bounding_box()
        pg.mouse.move(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2); pg.mouse.down(); pg.mouse.move(bb['x'] - 30, bb['y'] + 30, steps=5); pg.mouse.up()
        pg.wait_for_selector('.cdov', timeout=3000); pg.wait_for_timeout(3500)
        check(f'[{tag}] ✏ 編輯範圍（固定大圖拉紅點）→ 倒數、重排', pg.locator('#modal').is_hidden() and pg.locator('.sheet').count() >= 1)
        pg.evaluate("S.form.tsize = { [S.res.result.sheets[0].T]: [30, 30] }; run()"); pg.wait_for_timeout(2500)
        check(f'[{tag}] 範圍太小 → 顯示錯誤、用原本大小排', '放不下' in pg.inner_text('#res') and '再拉一次' in pg.inner_text('#res') and pg.locator('.sheet .rh').count() >= 1)
        pg.evaluate("S.form.tsize = {}; S.form.tlock = {}"); pg.click('#goNC'); pg.wait_for_timeout(2500)
        if pg.locator('#res .sheet').count() >= 1:
            pg.click('[data-lk="0"]'); pg.wait_for_timeout(300); lk_ok = pg.locator('#res .sheet').first.locator('.rh').count() == 0 and '已鎖定' in pg.inner_text('#res .sheet >> nth=0')
            pg.click('[data-lk="0"]'); pg.wait_for_timeout(300)
            check(f'[{tag}] 每片可以鎖定（鎖了不能拖紅點）', lk_ok and pg.locator('#res .sheet').first.locator('.rh').count() == 1)
        if W > 900:
            b0 = pg.eval_on_selector('#left', 'e => e.getBoundingClientRect().width'); bx = pg.eval_on_selector('#split', 'e => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + 200] }')
            pg.mouse.move(*bx); pg.mouse.down(); pg.mouse.move(bx[0] + 150, bx[1], steps=5); pg.mouse.up(); pg.wait_for_timeout(200)
            b1 = pg.eval_on_selector('#left', 'e => e.getBoundingClientRect().width')
            check(f'[{tag}] 左右欄拖曳調寬度', b1 > b0 + 100, (b0, b1))
        check(f'[{tag}] 畫面沒有錯誤', not errs, errs[:2])
        pg.close()
    b.close()
srv.shutdown()
print('WEB TEST:', 'ALL PASS' if ok_all else 'FAIL'); sys.exit(0 if ok_all else 1)
