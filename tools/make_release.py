"""做 Release 檔案（GitHub Actions 會叫；自己的電腦也可以跑）.

python tools/make_release.py --version            → 印出程式版本
python tools/make_release.py --out out             → 程式更新包 PC_V<版本>.zip（＋ update.json）
python tools/make_release.py --dist <PyInstaller 的 dist\\PlateCut> --out out   → 再加 外殼、完整安裝包

  PC_V<版本>.zip           程式更新包（app\\*＋manifest.json）：設定 → 版本與更新 → 選這個檔，或丟進 UPDATE 資料夾
  PC_Shell_L<啟動器>.zip    外殼（PlateCut.exe＋_internal），啟動器版本變了才需要
  PlateCut_Full_V<版本>.zip 第一次安裝用（外殼＋程式）
  PlateCut_Kit_V<版本>.zip  原始碼安裝包（解壓縮、點 BUILD_AND_INSTALL.bat）
"""
import argparse, hashlib, json, re, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'app'
OK_EXT = ('.py', '.json', '.md', '.txt', '.css', '.js', '.html', '.png', '.ico', '.svg', '.pem')


def app_version(): return re.search(r"APP_VERSION\s*=\s*'([^']+)'", (APP / 'app.py').read_text(encoding='utf-8')).group(1)
def launcher_version(): return int(re.search(r'LAUNCHER_VERSION\s*=\s*(\d+)', (ROOT / 'build' / 'launcher.py').read_text(encoding='utf-8')).group(1))
def app_files():
    """app 底下的程式檔＋ app/demo 的測試檔（🧪 測試檔按鈕用）."""
    return sorted(f for f in APP.iterdir() if f.is_file() and f.suffix.lower() in OK_EXT) + sorted((APP / 'demo').glob('*.STEP'))
def arc(f): return f.relative_to(APP).as_posix()


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def zip_dir(zf, d, prefix=''):
    for f in sorted(Path(d).rglob('*')):
        if f.is_file(): zf.write(f, prefix + f.relative_to(d).as_posix())


def kit_files():
    skip = {'__pycache__', 'out', 'dist', 'work', 'Data', 'LOG', 'UPDATE', 'app_backup', '.git', 'site'}
    for f in sorted(ROOT.rglob('*')):
        if f.is_file() and not (set(f.relative_to(ROOT).parts) & skip) and f.suffix != '.pyc': yield f


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--version', action='store_true'); ap.add_argument('--launcher', action='store_true')
    ap.add_argument('--dist'); ap.add_argument('--out', default='out'); a = ap.parse_args()
    if a.version: print(app_version()); return
    if a.launcher: print(launcher_version()); return
    ver = app_version(); L = launcher_version(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    zp = out / f'PC_V{ver}.zip'
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('manifest.json', json.dumps({'version': ver, 'requires_launcher': 1}))
        for f in app_files(): zf.write(f, 'app/' + arc(f))
    kp = out / f'PlateCut_Kit_V{ver}.zip'
    with zipfile.ZipFile(kp, 'w', zipfile.ZIP_DEFLATED) as zf:
        for f in kit_files(): zf.write(f, 'PlateCut_Kit/' + f.relative_to(ROOT).as_posix())
    files = {'zip': zp, 'kit': kp}
    if a.dist:
        d = Path(a.dist)
        if not (d / 'PlateCut.exe').exists(): sys.exit(f'找不到 {d / "PlateCut.exe"}')
        sp = out / f'PC_Shell_L{L}.zip'
        with zipfile.ZipFile(sp, 'w', zipfile.ZIP_DEFLATED) as zf: zip_dir(zf, d)
        fp = out / f'PlateCut_Full_V{ver}.zip'
        with zipfile.ZipFile(fp, 'w', zipfile.ZIP_DEFLATED) as zf:
            zip_dir(zf, d, 'PlateCut/')
            for f in app_files(): zf.write(f, 'PlateCut/app/' + arc(f))
            zf.write(ROOT / 'PlateCut.ico', 'PlateCut/PlateCut.ico')
            for n in ('UPDATE', 'LOG', 'Data'): zf.writestr(f'PlateCut/{n}/', '')
        files.update(shell=sp, full=fp)
    try: C = json.loads((APP / 'CHANGELOG.json').read_text(encoding='utf-8'))
    except Exception: C = []
    cur = next((e for e in C if str(e.get('version')) == ver), None) or {}
    info = {'version': ver, 'launcher': L, 'date': cur.get('date', ''), 'notes': list(cur.get('items') or []),
            'files': {k: {'name': v.name, 'sha256': sha(v), 'size': v.stat().st_size} for k, v in files.items()}}
    (out / 'update.json').write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v['name'] for k, v in info['files'].items()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
