"""線上更新（GitHub Releases）.

設定 → 🆕 版本與更新 → 填 GitHub 倉庫（例：yourname/PlateCut）→ 🔄 檢查更新 → ⬇ 更新。
  1) 讀最新 Release 裡的 update.json（make_release.py 做的：版本、說明、每個檔案的 sha256）
  2) 下載 PC_V<版本>.zip，核對 sha256，放進 UPDATE\\ → 重新啟動，啟動器換上去（壞了自動退回）
  3) 啟動器（EXE）版本變了：再下載 PC_Shell_L<n>.zip，程式結束後用 PowerShell 換掉 PlateCut.exe＋_internal 再開
私人倉庫：填 GitHub token（只要 Contents: Read）。
"""
import os, re, json, time, hashlib, threading, zipfile, shutil, subprocess, urllib.request, urllib.error, ssl
from pathlib import Path

HERE = Path(__file__).resolve().parent
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


def vkey(v): return tuple(int(x) for x in re.findall(r'\d+', str(v))) or (0,)


def launcher_ver():
    try: return int(os.environ.get('PC_LAUNCHER') or 1)
    except ValueError: return 1


def _ctx():
    ctx = ssl.create_default_context()
    try:
        ca = HERE / 'cacert.pem'
        if ca.exists(): ctx.load_verify_locations(cafile=str(ca))
    except Exception: pass
    return ctx


def _open(url, token='', accept='application/vnd.github+json', timeout=30):
    H = {'User-Agent': 'PlateCut-Updater', 'Accept': accept}
    if token: H['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(url, headers=H)
    op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ctx()))
    return op.open(req, timeout=timeout)


def clean_repo(s):
    s = str(s or '').strip()
    s = re.sub(r'^https?://github\.com/', '', s, flags=re.I).strip('/')
    s = re.sub(r'\.git$', '', s)
    return s if re.fullmatch(r'[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+', s) else ''


class Updater:
    def __init__(self, cfg, root, version, log, relaunch=None):
        self.cfg, self.root, self.version, self.log = cfg, Path(root), version, log
        self.relaunch = relaunch
        self.lock = threading.Lock()
        self.st = {'state': 'idle', 'msg': '', 'latest': '', 'notes': [], 'pct': 0, 'need_shell': False, 'checked': 0}
        self.rel = None; self.info = None

    def conf(self):
        u = self.cfg.get('update') or {}
        return clean_repo(u.get('repo')), str(u.get('token') or '').strip()

    def status(self):
        with self.lock: s = dict(self.st)
        s['version'] = self.version; s['repo'] = self.conf()[0]; s['launcher'] = launcher_ver()
        return s

    def _set(self, **kw):
        with self.lock: self.st.update(kw)

    # ---- 檢查
    def check(self):
        repo, tok = self.conf()
        if not repo:
            self._set(state='norepo', msg='還沒設定 GitHub 倉庫'); return self.status()
        self._set(state='checking', msg='檢查中…')
        try:
            with _open(f'https://api.github.com/repos/{repo}/releases/latest', tok, timeout=20) as r:
                rel = json.loads(r.read().decode('utf-8'))
            assets = {a['name']: a for a in rel.get('assets') or []}
            if 'update.json' not in assets: raise RuntimeError('最新 Release 裡沒有 update.json')
            info = json.loads(self._get(assets['update.json'], tok).decode('utf-8-sig'))
            latest = str(info.get('version') or rel.get('tag_name', '').lstrip('vV'))
            self.rel, self.info = assets, info
            newer = vkey(latest) > vkey(self.version)
            need_shell = newer and int(info.get('launcher') or 1) > launcher_ver()
            self._set(state='new' if newer else 'latest', latest=latest, notes=list(info.get('notes') or []), need_shell=need_shell,
                      checked=time.time(), msg=(f'有新版 V{latest}' if newer else f'已經是最新版（V{self.version}）'))
            self.log(f'檢查更新：{repo} 最新 V{latest}，目前 V{self.version}')
        except urllib.error.HTTPError as e:
            m = {404: '找不到倉庫或還沒有 Release（私人倉庫要填 token）', 401: 'token 不對', 403: 'GitHub 擋住了（太頻繁或 token 權限不夠），等一下再試'}.get(e.code, f'GitHub 回應 {e.code}')
            self._set(state='error', msg=m, checked=time.time()); self.log(f'檢查更新失敗：{e}')
        except Exception as e:
            self._set(state='error', msg=f'連不上 GitHub：{e}', checked=time.time()); self.log(f'檢查更新失敗：{e}')
        return self.status()

    def _get(self, asset, tok, progress=None):
        # 私人倉庫要走 API 網址（帶 token）；公開的直接下載
        url = asset['url'] if tok else asset['browser_download_url']
        with _open(url, tok, accept='application/octet-stream', timeout=60) as r:
            total = int(r.headers.get('Content-Length') or asset.get('size') or 0); buf = bytearray()
            while True:
                b = r.read(1 << 16)
                if not b: break
                buf += b
                if progress and total: progress(len(buf) / total)
        return bytes(buf)

    def _fetch(self, key, tok, lo, hi):
        f = (self.info.get('files') or {}).get(key)
        if not f or f['name'] not in self.rel: raise RuntimeError(f'Release 裡少了 {key} 檔')
        data = self._get(self.rel[f['name']], tok, lambda p: self._set(pct=int(lo + (hi - lo) * p)))
        if hashlib.sha256(data).hexdigest() != f.get('sha256'): raise RuntimeError(f'{f["name"]} 下載不完整（sha256 不符），請再試一次')
        return f['name'], data

    # ---- 安裝
    def install(self):
        with self.lock:
            if self.st['state'] in ('downloading', 'restarting'): return False
            self.st.update(state='downloading', msg='下載中…', pct=0)
        threading.Thread(target=self._install, daemon=True).start()
        return True

    def _install(self):
        repo, tok = self.conf()
        try:
            if not self.info: self.check()
            if self.st['state'] not in ('new', 'downloading'): return
            self._set(state='downloading', msg='下載中…')
            up = self.root / 'UPDATE'; up.mkdir(exist_ok=True)
            need_shell = int(self.info.get('launcher') or 1) > launcher_ver()
            name, data = self._fetch('zip', tok, 0, 50 if need_shell else 100)
            if need_shell:
                sname, sdata = self._fetch('shell', tok, 50, 100)
                sz = up / sname; sz.write_bytes(sdata)
                new = up / 'shell_new'; shutil.rmtree(new, ignore_errors=True)
                with zipfile.ZipFile(sz) as zf:
                    for m in zf.namelist():
                        if '..' in Path(m).parts or Path(m).is_absolute(): raise RuntimeError('外殼檔路徑不安全')
                    zf.extractall(new)
                sz.unlink()
                if not (new / 'PlateCut.exe').exists(): raise RuntimeError('外殼檔裡沒有 PlateCut.exe')
            tmp = up / (name + '.part'); tmp.write_bytes(data); os.replace(tmp, up / name)
            self.log(f'線上更新：已下載 {name}' + ('＋外殼' if need_shell else '') + '，重新啟動套用')
            self._set(state='restarting', pct=100, msg='下載好了，程式重新啟動中…')
            if need_shell: threading.Timer(1.0, self._swap_shell).start()
            elif self.relaunch: threading.Timer(1.0, self.relaunch).start()
        except Exception as e:
            self._set(state='error', msg=f'更新失敗：{e}'); self.log(f'線上更新失敗：{e}')

    def _swap_shell(self):
        """等程式結束 → 換 PlateCut.exe＋_internal → 再開（啟動器會順便套用 UPDATE 裡的程式更新）."""
        R = str(self.root).replace("'", "''")
        ps = (f"$r='{R}';$p={os.getpid()};"
              "while(Get-Process -Id $p -ErrorAction SilentlyContinue){Start-Sleep -Milliseconds 300};Start-Sleep -Seconds 1;"
              "$n=Join-Path $r 'UPDATE\\shell_new';"
              "try{"
              " if(Test-Path (Join-Path $r '_internal_old')){Remove-Item (Join-Path $r '_internal_old') -Recurse -Force}"
              " Rename-Item (Join-Path $r '_internal') '_internal_old';"
              " Move-Item (Join-Path $r 'PlateCut.exe') (Join-Path $r 'PlateCut.exe.old') -Force;"
              " Copy-Item (Join-Path $n '*') $r -Recurse -Force"
              "}catch{"
              " if(-not (Test-Path (Join-Path $r 'PlateCut.exe'))){Move-Item (Join-Path $r 'PlateCut.exe.old') (Join-Path $r 'PlateCut.exe') -Force};"
              " if(-not (Test-Path (Join-Path $r '_internal'))){Rename-Item (Join-Path $r '_internal_old') '_internal'};"
              " Add-Content (Join-Path $r 'LOG\\update_log.txt') ('SHELL SWAP FAILED '+$_)"
              "};"
              "Start-Process -FilePath (Join-Path $r 'PlateCut.exe') -WorkingDirectory $r")
        try:
            subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-Command', ps],
                             creationflags=NO_WINDOW | 0x00000008, cwd=str(self.root))  # DETACHED_PROCESS
        except Exception as e:
            self.log(f'換外殼失敗：{e}'); self._set(state='error', msg=f'換外殼失敗：{e}'); return
        os._exit(0)

    def auto_check(self, delay=20):
        """開程式 20 秒後自己檢查一次（有填倉庫、有開自動檢查才做）."""
        u = self.cfg.get('update') or {}
        if not (u.get('auto', True) and self.conf()[0]): return
        threading.Timer(delay, self.check).start()
