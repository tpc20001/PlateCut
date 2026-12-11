"""PlateCut 板材一鍵加工 — 主程式.

不用 Mastercam：自己讀 STEP、排版、算刀路、出 NC。
畫面是網頁（電腦上用 Edge 的「App 視窗」打開；手機／平板透過 Tailscale 打開同一個畫面）。
右下角工作列有圖示（有 PySide6 時）：開啟、結束。關掉視窗程式還在背景（才能收別台傳來的檔案）。
"""
import os, sys, json, time, threading, subprocess, shutil, traceback, socket, urllib.request
from pathlib import Path

APP_VERSION = '0.0.08'
APP_TITLE = 'PlateCut 板材加工'
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else HERE.parent
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

import cfg as cfgmod  # noqa: E402
import web  # noqa: E402

LOG_DIR = ROOT / 'LOG'


def log(msg):
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        f = LOG_DIR / 'platecut_log.txt'
        if f.exists() and f.stat().st_size > 2_000_000:
            os.replace(f, LOG_DIR / 'platecut_log_old.txt')
        with f.open('a', encoding='utf-8') as fh: fh.write(f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}\n')
    except Exception:
        pass


def already_running(port):
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(f'http://127.0.0.1:{port}/api/hello', timeout=1.5) as r:
            return json.loads(r.read().decode()).get('app') == 'PlateCut'
    except Exception:
        return False


def open_window(port):
    """用 Edge／Chrome 的 App 視窗打開（沒有網址列，看起來像一般程式）；都沒有就用預設瀏覽器."""
    url = f'http://127.0.0.1:{port}/'
    if os.name == 'nt':
        cands = [os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'), os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
                 os.path.expandvars(r'%ProgramFiles%\Google\Chrome\Application\chrome.exe'), os.path.expandvars(r'%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe'),
                 os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe')]
        for c in cands:
            if c and os.path.isfile(c):
                try:
                    prof = ROOT / 'Data' / 'browser'   # 自己的瀏覽器設定資料夾：工作列分開一組，不會跟 PlateNest 等其他程式疊在一起
                    prof.mkdir(parents=True, exist_ok=True)
                    subprocess.Popen([c, f'--app={url}', '--window-size=1280,900', f'--user-data-dir={prof}', '--no-first-run', '--no-default-browser-check'], creationflags=NO_WINDOW); return
                except Exception: pass
    import webbrowser
    webbrowser.open(url)


def relaunch():
    """套用更新：叫啟動器（PlateCut.exe）重新開，它會先把 UPDATE 裡的 zip 換上去."""
    exe = ROOT / 'PlateCut.exe'
    if exe.exists():
        subprocess.Popen(['cmd', '/c', 'timeout', '/t', '2', '/nobreak', '>nul', '&', 'start', '', str(exe)], creationflags=NO_WINDOW, cwd=str(ROOT))
    os._exit(0)


def main():
    args = sys.argv[1:]
    tray_only = '--tray' in args
    headless = '--headless' in args
    (ROOT / 'Data').mkdir(parents=True, exist_ok=True)
    cfg = cfgmod.Cfg(ROOT / 'Data' / 'settings.json')
    port = int((cfg.get('web') or {}).get('port', 8481))
    if already_running(port):
        if not tray_only: open_window(port)
        return 0
    A = web.App(cfg, ROOT, APP_VERSION, log)
    A.update_cb = relaunch
    A.upd.relaunch = relaunch
    A.quit_cb = lambda: os._exit(0)
    try:
        srv = web.start(A, port)
    except OSError as ex:
        log(f'開不了埠 {port}：{ex}')
        try:
            import ctypes; ctypes.windll.user32.MessageBoxW(None, f'埠 {port} 被別的程式用了，PlateCut 開不起來。', APP_TITLE, 0x10)
        except Exception: print(ex)
        return 1
    log(f'PlateCut V{APP_VERSION} 開始（{ROOT}，埠 {port}）')
    if (cfg.get('web') or {}).get('on'):
        def ts_on():
            rc, out = web.ts_serve(port, True); log(f'Tailscale serve：{rc} {out.strip()[:200]}')
        threading.Thread(target=ts_on, daemon=True).start()
    if (cfg.get('web') or {}).get('lan'):
        try: web.lan_set(A, True)
        except OSError as ex: log(f'區網開不了：{ex}')
    A.upd.auto_check()
    if not tray_only and not headless: open_window(port)
    if headless:
        while True: time.sleep(3600)
    try:
        from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
        from PySide6.QtGui import QIcon, QAction
    except Exception:
        log('沒有 PySide6：不放工作列圖示，程式在背景跑')
        while True: time.sleep(3600)
    qa = QApplication(sys.argv[:1]); qa.setQuitOnLastWindowClosed(False)
    ico = ROOT / 'PlateCut.ico'
    tray = QSystemTrayIcon(QIcon(str(ico)) if ico.exists() else qa.style().standardIcon(qa.style().StandardPixmap.SP_ComputerIcon))
    tray.setToolTip(f'{APP_TITLE} V{APP_VERSION}')
    m = QMenu()
    a1 = QAction('🛠 開啟 PlateCut', m); a1.triggered.connect(lambda: open_window(port)); m.addAction(a1)
    a2 = QAction('📁 打開收件資料夾', m); a2.triggered.connect(lambda: os.startfile(str(A.boxes()['inbox'])) if os.name == 'nt' else None); m.addAction(a2)
    m.addSeparator()
    a3 = QAction('⏻ 結束', m); a3.triggered.connect(lambda: os._exit(0)); m.addAction(a3)
    tray.setContextMenu(m)
    tray.activated.connect(lambda r: open_window(port) if r in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
    tray.show()
    # 收到檔案 → 右下角跳通知
    seen = {'n': len(cfg.get('recv_log') or [])}
    from PySide6.QtCore import QTimer
    def poll():
        L = cfg.get('recv_log') or []
        if len(L) != seen['n']:
            seen['n'] = len(L)
            if L: tray.showMessage('PlateCut 收到檔案', f'{L[-1]["name"]}（從 {L[-1]["from"]}）')
    t = QTimer(); t.timeout.connect(poll); t.start(2000)
    return qa.exec()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        log('程式錯誤：\n' + traceback.format_exc()); raise
