"""做 PlateCut 網頁版（GitHub Pages）：python build/make_web.py <輸出資料夾>

網站＝web/ 的畫面＋app/ 的共用畫面（shared.js、app.css）＋計算核心的 .py（放 py/，瀏覽器裡的 Pyodide 跑）。
不放電腦版專用的（web.py、upd.py、app.py、icons.py…），也不放帳號、CHANGELOG。
"""
import sys, re, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP, WEB = ROOT / 'app', ROOT / 'web'
PY = ['engine.py', 'core_api.py', 'cfg.py', 'step2d.py', 'dxf2d.py', 'geom.py', 'cam.py', 'job.py', 'sim.py', 'nest2.py', 'pocket.py']


def version():
    m = re.search(r"APP_VERSION\s*=\s*'([^']+)'", (APP / 'app.py').read_text(encoding='utf-8'))
    return m.group(1)


def build(out):
    out = Path(out); ver = version()
    if out.exists(): shutil.rmtree(out)
    (out / 'py').mkdir(parents=True)
    for f in WEB.iterdir():
        if f.is_file():
            b = f.read_bytes()
            if f.suffix in ('.html', '.js', '.css', '.webmanifest'): b = b.replace(b'{{VERSION}}', ver.encode())
            if f.name == 'nc.html': (out / 'nc').mkdir(exist_ok=True); (out / 'nc' / 'index.html').write_bytes(b); continue      # /nc/：機台下載 NC 的頁面（NC 檔直接上傳到網站倉庫的 nc/）
            (out / f.name).write_bytes(b)
    for n in ('shared.js', 'app.css'): shutil.copy(APP / n, out / n)
    (out / 'demo').mkdir(exist_ok=True)
    for f in (ROOT / 'app' / 'demo').glob('*.STEP'): shutil.copy(f, out / 'demo' / f.name)      # 🧪 測試檔
    for n in PY: shutil.copy(APP / n, out / 'py' / n)
    sys.path.insert(0, str(APP)); import icons
    for s, n in ((192, 'icon-192.png'), (512, 'icon-512.png'), (180, 'apple-touch-icon.png')): (out / n).write_bytes(icons.png(s))
    (out / '.nojekyll').write_text('')
    js = (WEB / 'web.js').read_text(encoding='utf-8')
    listed = re.search(r"PY_FILES = \[([^\]]+)\]", js).group(1)
    assert all(f"'{n}'" in listed for n in PY), 'web.js 的 PY_FILES 跟 make_web.py 不一樣'
    for f in out.rglob('*'):
        if f.is_file() and f.suffix in ('.html', '.js', '.css', '.py', '.json', '.webmanifest'):
            assert 'tpc20001' not in f.read_text(encoding='utf-8', errors='ignore'), f'{f.name} 裡有帳號'
    print(f'網頁版 V{ver} → {out}（{sum(1 for _ in out.rglob("*") if _.is_file())} 個檔案）')
    return out


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'site')
