"""電腦版畫面測試（真的開電腦版的伺服器，用瀏覽器點）：python tests/test_desktop.py [--shots 資料夾]

查的是電腦版自己的畫面（app.js）：🧪 測試檔、算刀路、⬇ 下載的檔名、▶ 模擬（2.5D 實體）。
"""
import sys, json, tempfile, pathlib, time
HERE = pathlib.Path(__file__).resolve().parent; ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'app'))
import cfg as cfgmod, web
SHOTS = sys.argv[sys.argv.index('--shots') + 1] if '--shots' in sys.argv else None
root = pathlib.Path(tempfile.mkdtemp(prefix='pc_desk_')); (root / 'Data').mkdir(parents=True)
A = web.App(cfgmod.Cfg(root / 'Data' / 'settings.json'), root, 'test', lambda m: None)
port = 18491; srv = web.start(A, port); time.sleep(0.3); url = f'http://127.0.0.1:{port}/'
ok_all = True
def check(name, cond, info=''):
    global ok_all
    print(('  [PASS] ' if cond else '  [FAIL] ') + name + (f'  ({info})' if info and not cond else '')); ok_all = ok_all and bool(cond)

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
    pg = b.new_page(viewport={'width': 1280, 'height': 900}, accept_downloads=True)
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url); pg.wait_for_selector('#run', timeout=20000)
    pg.click('#demoBtn'); pg.wait_for_selector('[data-demo]')
    check('🧪 測試檔：電腦版也有、2 個可以選', pg.locator('[data-demo]').count() == 2)
    pg.click('[data-demo="1"]'); pg.wait_for_selector('#aOK', timeout=90000); pg.wait_for_timeout(800); pg.click('#aOK'); pg.wait_for_timeout(400)
    check('🧪 測試檔：AN01 載進來 7 個零件', pg.locator('#parts .part').count() == 7, pg.locator('#parts .part').count())
    pg.click('#run'); pg.wait_for_selector('.sheet', timeout=180000); pg.wait_for_timeout(500)
    names = pg.eval_on_selector_all('[data-saved]', 'e => e.map(x => x.textContent)')
    check('算刀路：出結果、檔名是 .NC', len(names) >= 2 and all(n.endswith('.NC') for n in names), names)
    with pg.expect_download() as dl: pg.locator('.sheet [data-a="dl"]').first.click()
    d = dl.value; nc = pathlib.Path(d.path()).read_text()
    check('⬇ 下載：檔名就是那一片的 NC 檔名（有 .NC）', d.suggested_filename == names[0] and 'M30' in nc[-80:], d.suggested_filename)
    pg.locator('.sheet [data-a="sim"]').first.click(); pg.wait_for_selector('#cv', timeout=30000)
    check('▶ 模擬：標題是檔名', names[0] in pg.inner_text('#mbox h2'), pg.inner_text('#mbox h2'))
    pg.click('#vm [data-v="3"]'); pg.wait_for_timeout(400)
    so = pg.evaluate("""() => { const sm = S._sim, s = sm.solid; if (!s) return { gl: false }; const T = +document.querySelector('#tl').max; sm.view({ zoom: 1, pitch: 0, yaw: 0, pan: [0, 0] }); sm.at(T);
      const g = s.grid; let cut = 0, top = 0; for (let y = g.y0 + g.cs; y < g.y1; y += g.cs * 3) for (let x = g.x0 + g.cs; x < g.x1; x += g.cs * 3) { if (s.h(x, y) < 0) cut++; else top++ }
      return { gl: true, cut, top, w: s.plate.x1 - s.plate.x0, h: s.plate.y1 - s.plate.y0, T: s.plate.T } }""")
    check('▶ 模擬 2.5D：實體有切出來、板子是這一片的大小', so.get('gl') and so['cut'] > 50 and so['top'] > so['cut'] and so['w'] == 380 and so['h'] == 300 and so['T'] in (2, 4) and not errs, (so, errs[:2]))
    if SHOTS: pg.evaluate("S._sim.view({ zoom: 4, pitch: 0.85, yaw: -0.45 })"); pg.wait_for_timeout(500); pg.screenshot(path=f'{SHOTS}/desktop_sim.png')
    pg.keyboard.press('Escape')
    # ✋ 手動排版（4 mm 那一組）：整理 → 套用 → 照手動的位置出 NC
    pg.locator('[data-mn]').nth(1).click(); pg.wait_for_selector('#lySvg'); pg.wait_for_timeout(200)
    ly = pg.evaluate("(() => { const L = S._ly; L.mv(L.P[0], 12, 8); L.tidy(); L.draw(); return { n: L.P.length, bad: L.P.filter(p => p.bad).length, sheets: L.SH.length } })()")
    if SHOTS: pg.screenshot(path=f'{SHOTS}/desktop_layout.png')
    pg.click('#lyOK'); pg.wait_for_function("S.res && S.res.result.sheets.some(s => s.manual)", timeout=180000); pg.wait_for_timeout(400)
    man = pg.evaluate("S.res.result.sheets.map(s => [s.T, s.manual, s.stats.problems.length])")
    check('✋ 手動排版：電腦版也能開、🧲 整理、套用（4 mm 那組變手動、2 mm 不動、沒有問題）', ly['n'] == 6 and ly['bad'] == 0 and all(m == (t == 4) and not pb for t, m, pb in man) and not errs, (ly, man, errs[:2]))
    # 存檔之後再下載：還是那個檔名
    pg.locator('.sheet [data-a="save"]').first.click(); pg.wait_for_function("""document.querySelector('[data-savst="0"]').textContent.includes('已存檔')""", timeout=30000)
    saved = pg.inner_text('[data-saved="0"]')
    with pg.expect_download() as dl: pg.locator('.sheet [data-a="dl"]').first.click()
    check('💾 存檔後再下載：檔名一樣', dl.value.suggested_filename == saved and saved.endswith('.NC'), (dl.value.suggested_filename, saved))
    b.close()
srv.shutdown()
print('\nDESKTOP TEST: ' + ('ALL PASS' if ok_all else 'FAIL'))
sys.exit(0 if ok_all else 1)
