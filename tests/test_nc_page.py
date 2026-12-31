"""/nc/ 機台下載頁：清單、下載檔名、擋掉 Mach3 會報錯的檔（GitHub API 用假的）."""
import sys, json, pathlib
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent; page = (ROOT / 'web' / 'nc.html').read_text(encoding='utf-8')
good = (ROOT / 'tests' / 'ref' / 'BM0101_x10_bakelite.NC').read_text(); bad = '%\nN1 G0 X0 Y0\nN2 G3 X1 Y1 I1 J0\nN3 X2 Y2\nM30\n%'
ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('  [PASS] ' if c else '  [FAIL] ') + n, '' if c else i)
def api(r):
    H = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'}; u = r.request.url
    if '/contents/nc' in u: return r.fulfill(json=[{'type': 'file', 'name': n, 'sha': h, 'size': 2048} for n, h in (('index.html', 'x'), ('AN01_T4.NC', 'g'), ('舊檔.NC', 'b'))], headers=H)
    return r.fulfill(body=good if u.endswith('/g') else bad, headers=H)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.route('https://api.github.com/**', api); pg.route('https://x.test/**', lambda r: r.fulfill(body=page, content_type='text/html'))
    pg.goto('https://x.test/nc/'); pg.wait_for_selector('.f'); check('只列 NC 檔', pg.locator('.f').count() == 2)
    with pg.expect_download() as d: pg.locator('.f', has_text='AN01_T4').locator('button').click()
    check('下載：檔名和內容都對', d.value.suggested_filename == 'AN01_T4.NC' and pathlib.Path(d.value.path()).read_bytes() == (good.encode()), d.value.suggested_filename)
    pg.locator('.f', has_text='舊檔').locator('button').click(); pg.wait_for_selector('small.err'); check('漏 G1 的檔不給下載', 'N3 X2 Y2' in pg.inner_text('small.err'))
    if '--shot' in sys.argv: pg.screenshot(path=sys.argv[-1])
    b.close()
print('NC PAGE TEST:', 'ALL PASS' if ok else 'FAIL'); sys.exit(0 if ok else 1)
