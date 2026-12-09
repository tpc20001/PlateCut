"""PlateCut 的網頁伺服器：電腦上的畫面、手機（Tailscale + PIN）、裝置之間互傳 NC 都走這裡.

埠：本機只聽 127.0.0.1:8481；要給手機／其他電腦用時，Tailscale 開「自己的」HTTPS 埠 9481：
    tailscale serve --bg --https=9481 http://127.0.0.1:8481
  只設定／關掉自己這個埠：不碰 443（TikLive）、9361（FusionStitch）、9461（SortCut），也不跑 serve reset。
誰可以做什麼：
  - 電腦本機（127.0.0.1、沒有經過 Tailscale）：全部
  - 手機／平板：輸入 PIN 之後也是全部（跟電腦一樣，不閹割；隨身碟＝插在這台電腦上的）
  - 其他裝裝了 PlateCut 的電腦：用「裝置配對碼」簽名（每台設一樣的碼），只能送檔案進收件匣、問名字
"""
import os, re, sys, json, time, hmac, hashlib, threading, shutil, subprocess, traceback, urllib.parse, urllib.request, ssl, socket
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

import step2d, dxf2d, job, cam, icons, sim, upd

HERE = Path(__file__).resolve().parent
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
MAX_BODY = 64 * 1024 * 1024
CT = {'.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
      '.png': 'image/png', '.svg': 'image/svg+xml', '.json': 'application/json; charset=utf-8', '.ico': 'image/x-icon'}


def https_port(p): return int(p) + 1000


def pin_hash(pin, salt): return hashlib.sha256((salt + '|' + str(pin)).encode('utf-8')).hexdigest()


def same(a, b): return hmac.compare_digest(str(a).encode(), str(b).encode())


def safe_name(name):
    name = os.path.basename(str(name or '')).strip().replace('\x00', '')
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name)
    return name[:120] or 'file.NC'


def unique_path(folder, name):
    """同名不覆蓋：加 -02、-03…"""
    folder = Path(folder); p = folder / name
    if not p.exists(): return p
    stem, ext = os.path.splitext(name)
    m = re.match(r'^(.*)-(\d{2,3})$', stem)
    base = m.group(1) if m else stem
    for i in range(2, 1000):
        q = folder / f'{base}-{i:02d}{ext}'
        if not q.exists(): return q
    return folder / f'{base}-{int(time.time())}{ext}'


def ascii_stem(s, default='PART'):
    s = re.sub(r'[^A-Za-z0-9_\-]+', '', os.path.splitext(os.path.basename(s or ''))[0])
    return s[:40] or default


# ------------------------------------------------------------------ Tailscale
def tailscale_exe():
    exe = shutil.which('tailscale') or ''
    for c in (os.path.expandvars(r'%ProgramFiles%\Tailscale\tailscale.exe'), r'C:\Program Files\Tailscale\tailscale.exe', r'C:\Program Files (x86)\Tailscale\tailscale.exe'):
        if not exe and c and os.path.isfile(c): exe = c
    return exe


def ts_run(args, timeout=10):
    exe = tailscale_exe()
    if not exe: return -1, '找不到 Tailscale（這台電腦還沒裝？到 https://tailscale.com/download 下載）'
    try:
        p = subprocess.run([exe] + list(args), capture_output=True, timeout=timeout, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout + p.stderr).decode('utf-8', 'replace')
    except subprocess.TimeoutExpired as ex:
        out = ((ex.stdout or b'') + (ex.stderr or b'')).decode('utf-8', 'replace')
        return -9, out or '逾時（Tailscale 沒回應）'
    except Exception as ex:
        return -1, f'{type(ex).__name__}: {ex}'


def ts_status_json():
    rc, s = ts_run(['status', '--json'], 8)
    if rc != 0 or '{' not in s: return None
    try: return json.loads(s[s.index('{'):])
    except Exception: return None


def ts_info(port):
    out = {'installed': bool(tailscale_exe()), 'state': '', 'dns': '', 'ip': '', 'serving': False, 'url': '', 'others': [], 'user': ''}
    if not out['installed']: return out
    j = ts_status_json()
    if j:
        me = j.get('Self') or {}
        out['state'] = j.get('BackendState') or ''
        out['dns'] = str(me.get('DNSName') or '').rstrip('.')
        ips = me.get('TailscaleIPs') or []; out['ip'] = next((i for i in ips if '.' in i), ips[0] if ips else '')
        try:
            uid = str(me.get('UserID')); out['user'] = ((j.get('User') or {}).get(uid) or {}).get('LoginName', '')
        except Exception: pass
    hp = https_port(port)
    rc, s = ts_run(['serve', 'status', '--json'], 8)
    if rc == 0 and '{' in s:
        try:
            tcp = json.loads(s[s.index('{'):]).get('TCP') or {}
            out['serving'] = str(hp) in {str(k) for k in tcp}
            out['others'] = sorted(str(k) for k in tcp if str(k) != str(hp))
        except Exception: pass
    if out['dns']: out['url'] = f'https://{out["dns"]}:{hp}/'
    return out


def ts_serve(port, on):
    hp = https_port(port)
    if on: return ts_run(['serve', '--bg', f'--https={hp}', f'http://127.0.0.1:{int(port)}'], 40)
    return ts_run(['serve', f'--https={hp}', 'off'], 20)


# ------------------------------------------------------------------ 裝置之間：簽名
def sign(key, method, path, body, ts=None):
    ts = str(int(ts or time.time()))
    msg = f'{ts}|{method.upper()}|{path}|{hashlib.sha256(body or b"").hexdigest()}'.encode()
    return ts, hmac.new(key.encode('utf-8'), msg, hashlib.sha256).hexdigest()


def ssl_ctx():
    ctx = ssl.create_default_context()
    try:
        ca = HERE / 'cacert.pem'
        if ca.exists(): ctx.load_verify_locations(cafile=str(ca))
    except Exception: pass
    return ctx


def peer_request(url, method='GET', body=None, key='', headers=None, timeout=20):
    u = urllib.parse.urlsplit(url)
    path = u.path + (('?' + u.query) if u.query else '')
    H = {'User-Agent': 'PlateCut', 'Content-Type': 'application/octet-stream'}
    H.update(headers or {})
    if key:
        ts, sg = sign(key, method, path, body or b''); H['X-PC-Ts'] = ts; H['X-PC-Sig'] = sg
    req = urllib.request.Request(url, data=body, method=method, headers=H)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ssl_ctx()))
    with op.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


# ------------------------------------------------------------------ 隨身碟
def removable_drives():
    out = []
    if os.name != 'nt': return out
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if mask & (1 << i):
                d = f'{chr(65 + i)}:\\'
                if ctypes.windll.kernel32.GetDriveTypeW(d) == 2:
                    lab = ctypes.create_unicode_buffer(261)
                    ctypes.windll.kernel32.GetVolumeInformationW(d, lab, 261, None, None, None, None, 0)
                    free = ctypes.c_ulonglong(0)
                    ctypes.windll.kernel32.GetDiskFreeSpaceExW(d, None, None, ctypes.byref(free))
                    out.append({'path': d, 'label': lab.value, 'free': free.value})
    except Exception:
        pass
    return out


# ------------------------------------------------------------------ 伺服器本體
class App:
    """伺服器需要的東西：設定、資料夾、版本、記錄."""
    def __init__(self, cfg, root, version, log):
        self.cfg, self.root, self.version, self.log = cfg, Path(root), version, log
        self.parts = {}            # 上傳的零件：id → dict
        self.files = {}            # 上傳的 STEP：id → (原始內容, 檔名主體, 檔名)
        self.results = {}          # 算好的：id → 結果
        self.dxf = {}              # DXF：fid → {'R': 區域, 'status': [...], 'stem', 'name'}
        self.peers_cache = (0, [])
        self.lock = threading.Lock()
        self.quit_cb = None; self.update_cb = None
        self.upd = upd.Updater(cfg, root, version, log)

    def boxes(self):
        d = self.cfg.get('device')
        out = Path(d.get('outdir') or (self.root / 'NC輸出')); inbox = Path(d.get('inbox') or (self.root / 'NC收件'))
        for p in (out, inbox):
            try: p.mkdir(parents=True, exist_ok=True)
            except Exception: pass
        return {'out': out, 'inbox': inbox}

    def device_name(self):
        n = (self.cfg.get('device') or {}).get('name') or ''
        return n or socket.gethostname()


class Handler(BaseHTTPRequestHandler):
    server_version = 'PlateCut'
    protocol_version = 'HTTP/1.1'
    A = None          # App

    def log_message(self, *a): pass

    # ---- 小工具
    def client(self):
        if self.client_address[0] in ('127.0.0.1', '::1'):
            return (self.headers.get('x-forwarded-for') or self.client_address[0]).split(',')[0].strip()
        return self.client_address[0]

    def is_local(self):
        return self.client_address[0] in ('127.0.0.1', '::1') and not self.headers.get('x-forwarded-for') \
            and not self.headers.get('tailscale-user-login') and not self.headers.get('tailscale-headers-info')

    def token(self):
        t = self.headers.get('x-pc-token') or ''
        if not t:
            for part in (self.headers.get('cookie') or '').split(';'):
                k, _, v = part.strip().partition('=')
                if k == 'pc_t': t = urllib.parse.unquote(v)
        return t

    def authed(self):
        if self.is_local(): return True
        t = self.token()
        return bool(t) and any(same(t, x) for x in (self.A.cfg.get('web') or {}).get('tokens', []))

    def peer_ok(self, body):
        key = (self.A.cfg.get('device') or {}).get('key') or ''
        ts = self.headers.get('x-pc-ts') or ''; sg = self.headers.get('x-pc-sig') or ''
        if not (key and ts and sg): return False
        try:
            if abs(time.time() - int(ts)) > 600: return False
        except ValueError: return False
        _, want = sign(key, self.command, self.path, body, ts)
        return same(want, sg)

    def send(self, code, body, ctype='application/json; charset=utf-8', headers=None):
        if isinstance(body, (dict, list)): body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        elif isinstance(body, str): body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)

    def j(self, obj, code=200, headers=None): self.send(code, obj, headers=headers)

    def body(self):
        n = int(self.headers.get('content-length') or 0)
        if n < 0 or n > MAX_BODY: raise ValueError('too big')
        return self.rfile.read(n) if n else b''

    def jbody(self, raw=None):
        raw = self.body() if raw is None else raw
        try: return json.loads(raw.decode('utf-8') or '{}')
        except Exception: return {}

    def do_HEAD(self): self.do_GET()

    def do_GET(self): self._route('GET')

    def do_POST(self): self._route('POST')

    def _route(self, method):
        try:
            u = urllib.parse.urlsplit(self.path); p = urllib.parse.unquote(u.path); q = urllib.parse.parse_qs(u.query)
            self.q = {k: v[0] for k, v in q.items()}
            # 公開的
            if p in ('/', '/index.html'): return self.static('ui.html')
            if p in ('/app.js', '/app.css', '/sw.js'): return self.static(p[1:])
            if p == '/manifest.webmanifest': return self.manifest()
            if p in ('/icon-192.png', '/icon-512.png', '/apple-touch-icon.png', '/favicon.ico'):
                size = 512 if '512' in p else 180 if 'apple' in p else 192
                return self.send(200, icons.png(size), 'image/png', {'Cache-Control': 'max-age=86400'})
            if p == '/api/hello':
                d = self.A.cfg.get('device')
                return self.j({'app': 'PlateCut', 'version': self.A.version, 'name': self.A.device_name(), 'role': d.get('role', '')})
            if p == '/api/login' and method == 'POST': return self.login()
            if p == '/api/inbox' and method == 'POST': return self.inbox()
            if not self.authed(): return self.j({'ok': False, 'login': True, 'message': '請先輸入 PIN'}, 401)
            fn = ROUTES.get((method, p))
            if not fn: return self.j({'ok': False, 'message': 'not found'}, 404)
            return fn(self)
        except Exception as ex:
            self.A.log('網頁錯誤：' + self.path + '\n' + traceback.format_exc())
            try: self.j({'ok': False, 'message': f'{type(ex).__name__}: {ex}'}, 500)
            except Exception: pass

    def static(self, name):
        f = HERE / name
        if not f.exists(): return self.send(404, b'missing')
        b = f.read_bytes()
        if name == 'ui.html': b = b.replace(b'{{VERSION}}', self.A.version.encode())
        return self.send(200, b, CT.get(f.suffix, 'application/octet-stream'))

    def manifest(self):
        m = {'name': 'PlateCut 板材加工', 'short_name': 'PlateCut', 'start_url': '/', 'scope': '/', 'display': 'standalone',
             'background_color': '#0e1116', 'theme_color': '#0e1116',
             'icons': [{'src': 'icon-192.png', 'sizes': '192x192', 'type': 'image/png'},
                       {'src': 'icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'}]}
        return self.send(200, json.dumps(m, ensure_ascii=False), 'application/manifest+json; charset=utf-8')

    # ---- 登入（手機）
    FAILS = {}

    def login(self):
        d = self.jbody(); cl = self.client(); n, t0 = self.FAILS.get(cl, (0, 0))
        if n >= 5 and time.time() - t0 < 300: return self.j({'ok': False, 'message': '錯太多次，請 5 分鐘後再試'}, 429)
        w = self.A.cfg.get('web')
        if not w.get('pin_hash'): return self.j({'ok': False, 'message': '電腦上還沒設定 PIN：到 ⚙ 設定 → 手機／遠端 設一個'}, 403)
        if not same(pin_hash(str(d.get('pin', '')), w.get('pin_salt', '')), w['pin_hash']):
            self.FAILS[cl] = (n + 1, time.time()); self.A.log(f'手機登入：PIN 錯誤（{cl}）')
            return self.j({'ok': False, 'message': 'PIN 不對'}, 401)
        self.FAILS.pop(cl, None)
        tok = os.urandom(24).hex(); w['tokens'] = (w.get('tokens') or [])[-19:] + [tok]; self.A.cfg.set('web', w)
        self.A.log(f'手機登入成功（{cl}）')
        return self.j({'ok': True, 'token': tok}, headers={'Set-Cookie': f'pc_t={tok}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict'})

    # ---- 其他電腦送檔案進來
    def inbox(self):
        b = self.body()
        if not self.peer_ok(b): return self.j({'ok': False, 'message': '配對碼不對（兩台的「裝置配對碼」要一樣）'}, 403)
        name = safe_name(self.q.get('name'))
        if not re.search(r'\.(nc|tap|txt|ngc|step|stp|cnc|gcode)$', name, re.I): name += '.NC'
        dst = unique_path(self.A.boxes()['inbox'], name)
        tmp = dst.with_name(dst.name + '.part'); tmp.write_bytes(b); os.replace(tmp, dst)
        frm = self.q.get('from', '?')
        self.A.log(f'收到檔案：{dst.name}（{len(b)} bytes，從 {frm}）')
        notes = self.A.cfg.get('recv_log') or []
        notes = (notes + [{'t': time.time(), 'name': dst.name, 'from': frm}])[-50:]
        self.A.cfg.set('recv_log', notes)
        return self.j({'ok': True, 'saved': dst.name, 'device': self.A.device_name()})


# ------------------------------------------------------------------ API
def api_state(h):
    A = h.A
    return h.j({'ok': True, 'version': A.version, 'local': h.is_local(), 'cfg': A.cfg.public(), 'device': A.device_name(),
                'boxes': {k: str(v) for k, v in A.boxes().items()}, 'recv': (A.cfg.get('recv_log') or [])[-5:]})


def api_step(h):
    raw = h.body(); name = urllib.parse.unquote(h.headers.get('x-filename') or 'part.step')
    if not raw: return h.j({'ok': False, 'message': '空的檔案'})
    stem = os.path.splitext(os.path.basename(name))[0]
    if name.lower().endswith('.dxf'): return _dxf_load(h, raw, stem, name)
    try:
        parts = step2d.load_step(raw, stem)
    except Exception as ex:
        h.A.log('STEP 讀取失敗：' + traceback.format_exc())
        return h.j({'ok': False, 'message': f'讀不懂這個 STEP（{type(ex).__name__}: {ex}）'})
    if not parts: return h.j({'ok': False, 'message': '這個檔案裡找不到板件（實體）'})
    fid = os.urandom(6).hex(); h.A.files[fid] = (raw, stem, name)
    out = [_part_view(h.A, p, fid, name) for p in parts]
    h.A.log(f'讀入 {name}：{len(out)} 個零件')
    return h.j({'ok': True, 'parts': out})


def _dxf_load(h, raw, stem, name):
    try:
        R = dxf2d.load(raw)
    except Exception as ex:
        h.A.log('DXF 讀取失敗：' + traceback.format_exc())
        return h.j({'ok': False, 'message': f'讀不懂這個 DXF（{ex}）'})
    st = dxf2d.default_status(R)
    fid = os.urandom(6).hex(); h.A.dxf[fid] = {'R': R, 'status': st, 'stem': stem, 'name': name}
    parts = dxf2d.build(R, st, stem)
    if not parts: return h.j({'ok': False, 'message': '這個 DXF 找不到零件（區域都是空的）'})
    h.A.log(f'讀入 DXF {name}：{len(R.faces)} 個區域、{len(parts)} 個零件')
    return h.j({'ok': True, 'parts': [_part_view(h.A, p, fid, name) for p in parts], 'dxf': fid})


def api_dxf_get(h):
    D = h.A.dxf.get(h.q.get('fid', ''))
    if not D: return h.j({'ok': False, 'message': 'DXF 資料過期了，請重新拖一次'})
    return h.j(dict(dxf2d.view(D['R'], D['status']), ok=True, name=D['name']))


def api_dxf_set(h):
    d = h.jbody(); D = h.A.dxf.get(d.get('fid', ''))
    if not D: return h.j({'ok': False, 'message': 'DXF 資料過期了，請重新拖一次'})
    st = list(d.get('status') or [])
    if len(st) != len(D['R'].faces): return h.j({'ok': False, 'message': '區域數量不對'})
    clean = []
    for v in st:
        if v in ('keep', 'hole'): clean.append(v); continue
        try: x = float(v)
        except (TypeError, ValueError): return h.j({'ok': False, 'message': f'挖槽深度看不懂：{v}'})
        if not 0 < x < 100: return h.j({'ok': False, 'message': '挖槽深度要大於 0'})
        clean.append(round(x, 4))
    parts = dxf2d.build(D['R'], clean, D['stem'])
    if not parts: return h.j({'ok': False, 'message': '全部都挖穿了，沒有零件'})
    D['status'] = clean
    return h.j({'ok': True, 'parts': [_part_view(h.A, p, d['fid'], D['name']) for p in parts]})


def _part_view(A, p, fid, name, pid=None):
    pid = pid or os.urandom(6).hex(); d = p.to_json(); d['file'] = name; d['ascii'] = ascii_stem(name); d['fid'] = fid; d['solid'] = p.solid
    A.parts[pid] = d
    return {'id': pid, 'name': d['name'], 'file': name, 'thickness': d['thickness'], 'fid': fid, 'dxf': bool(getattr(p, 'dxf', False)), 'solid': p.solid, 'bbox': d['bbox'], 'warnings': d['warnings'],
            'ask': d['ask'], 'axes': d['axes'], 'flipped': d['flipped'], 'axis': d.get('axis', 0),
            'pockets': [pk['depth'] for pk in d['pockets']], 'holes': max(0, len(d['through']) - 1),
            'outline': [step2d.loop_poly(lp, 8) for lp in d['through']],
            'pocket_outline': [step2d.loop_poly(lp, 8) for pk in d['pockets'] for lp in pk['loops']],
            'pocket_loops': [{'depth': pk['depth'], 'polys': [step2d.loop_poly(lp, 8) for lp in pk['loops']]} for pk in d['pockets']]}


def api_orient(h):
    """使用者自己選底面：翻面、換板厚方向."""
    d = h.jbody(); p = h.A.parts.get(d.get('id'))
    if not p or p['fid'] not in h.A.files: return h.j({'ok': False, 'message': '零件資料過期了，請重新拖一次 STEP'})
    raw, stem, name = h.A.files[p['fid']]
    ax = int(d.get('axis', 0)); fl = bool(d.get('flip', False))
    parts = step2d.load_step(raw, stem, {p['solid']: (ax, fl)})
    np_ = next((x for x in parts if x.solid == p['solid']), None)
    if not np_: return h.j({'ok': False, 'message': '這個方向找不到板件'})
    v = _part_view(h.A, np_, p['fid'], name, d.get('id')); h.A.parts[d['id']]['axis'] = ax; v['axis'] = ax
    return h.j({'ok': True, 'part': v})


def api_run(h):
    A = h.A; d = h.jbody(); cfg = A.cfg
    items = d.get('parts') or []
    parts = []
    for it in items:
        p = A.parts.get(it.get('id'))
        if not p: return h.j({'ok': False, 'message': '零件資料過期了，請重新拖一次 STEP'})
        p = dict(p); p['qty'] = max(0, int(it.get('qty', 1))); parts.append(p)
    try:
        sh = {'L': float(d['sheet']['L']), 'W': float(d['sheet']['W']), 'T': float(d['sheet']['T'])}
    except Exception:
        return h.j({'ok': False, 'message': '板材的長、寬、厚都要填'})
    if min(sh.values()) <= 0: return h.j({'ok': False, 'message': '板材的長、寬、厚都要大於 0'})
    tool = cfg.tool(d.get('tool')); mat_name = d.get('mat') or '電木'
    mat = cfg.preset(tool['id'], mat_name); mat.update({k: float(v) for k, v in (d.get('mat_override') or {}).items() if k in ('rpm', 'feed', 'plunge', 'step')})
    st = dict(cfg.get('cam')); st['spacing'] = float(d.get('spacing', 3)); st['margin'] = float(d.get('margin', 3)); st['allow_rotate'] = bool(d.get('allow_rotate', True))
    sets = max(1, int(d.get('sets', 1)))
    cfg.upd('last', tool=tool['id'], mat=mat_name, spacing=st['spacing'], margin=st['margin'], allow_rotate=st['allow_rotate'], sets=sets)
    trim = d.get('trim') or {'mode': 'none'}
    r = job.run(parts, sh, tool, mat, st, sets=sets, trim=trim)
    # 先不存檔：NC 放在記憶體，按「💾 存檔」／傳到隨身碟／傳到裝置才寫進 NC輸出（試排版、模擬不會產生一堆檔案）
    stems = sorted({p['ascii'] for p in parts if p['qty'] > 0})
    base = stems[0] if len(stems) == 1 else 'MIX'
    ncs = []
    for s in r['sheets']:
        if len(stems) == 1: core = f'{base}_x{s["count"]}'
        else:       # 多種零件：零件名_x數量 接起來（例：BM0101_x10_BM0102_x5）
            cnt = {}
            for pr in s['parts']:
                k = ascii_stem(parts[pr['id']]['name']); cnt[k] = cnt.get(k, 0) + 1
            items = [f'{k}_x{n}' for k, n in sorted(cnt.items())]
            core = '_'.join(items)
            if len(core) > 90: core = '_'.join(items[:3]) + f'_MORE{len(items) - 3}'
        nm = core + (f'_S{s["index"]}' if len(r['sheets']) > 1 else '') + '.NC'
        if s['stats']['problems']:
            nm = nm.replace('.NC', '_CHECK.NC')
        s['file'] = nm; s['saved'] = None; ncs.append(s['nc'])
        s['nc_head'] = '\n'.join(s['nc'].splitlines()[:14]); s['nc_lines'] = s['nc'].count('\n')
        del s['nc']
    rid = os.urandom(6).hex(); A.results[rid] = {'r': r, 'nc': ncs, 't': time.time()}
    for k in sorted(A.results, key=lambda k: A.results[k].get('t', 0))[:-30]: A.results.pop(k, None)   # 只留最近 30 次
    A.log(f'算刀路：{len(r["sheets"])} 片板，{sum(s["count"] for s in r["sheets"])} 個零件，{round(r["total_time_s"] / 60, 1)} 分鐘（還沒存檔）')
    return h.j({'ok': True, 'id': rid, 'result': r, 'tool': tool, 'mat': mat, 'mat_name': mat_name, 'sheet': sh})


def api_settings(h):
    d = h.jbody(); A = h.A; cfg = A.cfg
    for k in ('tools', 'materials', 'presets', 'cam', 'ui'):
        if k in d: cfg.set(k, d[k])
    if 'device' in d:
        dev = cfg.get('device'); nd = dict(d['device'])
        if 'key' in nd and not nd['key']: nd.pop('key')
        dev.update(nd); cfg.set('device', dev)
        if 'autostart' in nd: set_autostart(A, bool(nd['autostart']))
    if 'update' in d:
        u = cfg.get('update') or {}; nu = dict(d['update'])
        if 'repo' in nu:
            r = str(nu['repo'] or '').strip(); c = upd.clean_repo(r)
            if r and not c: return h.j({'ok': False, 'message': 'GitHub 倉庫要像 帳號/PlateCut（或貼整個 github.com 網址）'})
            nu['repo'] = c
        if 'token' in nu and not nu['token']: nu.pop('token')
        if nu.pop('clear_token', False): nu['token'] = ''
        u.update({k: v for k, v in nu.items() if k in ('repo', 'token', 'auto')}); cfg.set('update', u)
    if 'web' in d:
        w = cfg.get('web'); nw = d['web']
        if nw.get('pin'):
            pin = str(nw['pin'])
            if not re.fullmatch(r'[^\s]{4,20}', pin): return h.j({'ok': False, 'message': 'PIN 要 4～20 個字（不能有空白）'})
            w['pin_salt'] = os.urandom(8).hex(); w['pin_hash'] = pin_hash(pin, w['pin_salt']); w['tokens'] = []
        if 'on' in nw:
            w['on'] = bool(nw['on'])
            if w['on'] and not w.get('pin_hash'): return h.j({'ok': False, 'message': '先設一個 PIN 再開'})
        cfg.set('web', w)
        if 'on' in nw:
            rc, out = ts_serve(w.get('port', 8481), w['on'])
            A.log(f'Tailscale serve {"開" if w["on"] else "關"}：{rc} {out.strip()[:200]}')
            if rc != 0: return h.j({'ok': False, 'message': 'Tailscale 設定失敗：' + out.strip()[:300], 'cfg': cfg.public()})
    return h.j({'ok': True, 'cfg': cfg.public()})


def set_autostart(A, on):
    if os.name != 'nt': return
    try:
        startup = Path(os.environ['APPDATA']) / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup' / 'PlateCut.lnk'
        if not on:
            if startup.exists(): startup.unlink()
            return
        exe = A.root / 'PlateCut.exe'
        ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{startup}');$s.TargetPath='{exe}';"
              f"$s.Arguments='--tray';$s.WorkingDirectory='{A.root}';$s.Save()")
        subprocess.run(['powershell', '-NoProfile', '-Command', ps], creationflags=NO_WINDOW, timeout=20)
    except Exception:
        A.log('開機啟動設定失敗：' + traceback.format_exc())


def api_files(h):
    out = {}
    for k, p in h.A.boxes().items():
        L = []
        try:
            for f in sorted(p.iterdir(), key=lambda f: -f.stat().st_mtime):
                if f.is_file() and not f.name.endswith('.part'):
                    st = f.stat(); L.append({'name': f.name, 'size': st.st_size, 't': st.st_mtime})
                if len(L) >= 200: break
        except Exception: pass
        out[k] = {'path': str(p), 'files': L}
    return h.j({'ok': True, 'boxes': out, 'usb': removable_drives()})


class MemFile:
    """還沒存檔的 NC（算好放在記憶體）."""
    def __init__(self, name, text): self.name = name; self._b = text.encode('ascii', 'replace')
    def read_bytes(self): return self._b
    def read_text(self, enc='latin-1'): return self._b.decode(enc)
    def is_file(self): return True


def _mem(h, ref):
    rid, _, i = str(ref or '').partition('/')
    R = h.A.results.get(rid)
    if not R: raise FileNotFoundError('這次的計算結果過期了，請再按一次「⚙ 算刀路」')
    i = int(i or 0); return R, i


def _box_file(h, d):
    box = d.get('box', 'out'); boxes = h.A.boxes()
    if box == 'mem':
        R, i = _mem(h, d.get('name'))
        s = R['r']['sheets'][i]
        if s.get('saved'):
            f = boxes['out'] / s['saved']
            if f.is_file(): return f
        return MemFile(s['file'], R['nc'][i])
    if box not in boxes: raise ValueError('box')
    f = boxes[box] / safe_name(d.get('name'))
    if not f.is_file(): raise FileNotFoundError(f.name)
    return f


def api_save(h):
    """💾 存檔：NC 寫進 NC輸出（同名不覆蓋，加 -02…），旁邊放一張同檔名的 JPG（排版圖）."""
    d = h.jbody()
    try: R, i = _mem(h, d.get('ref'))
    except Exception as ex: return h.j({'ok': False, 'message': str(ex)})
    s = R['r']['sheets'][i]; out = h.A.boxes()['out']
    if s.get('saved') and (out / s['saved']).is_file(): return h.j({'ok': True, 'saved': s['saved'], 'again': True})
    dst = unique_path(out, s['file']); dst.write_bytes(R['nc'][i].encode('ascii', 'replace'))
    s['saved'] = dst.name; jpg = ''
    b64 = str(d.get('jpg') or '')
    if b64.startswith('data:image/jpeg;base64,'):
        import base64
        try:
            jp = dst.with_suffix('.jpg'); jp.write_bytes(base64.b64decode(b64.split(',', 1)[1])); jpg = jp.name
        except Exception as ex: h.A.log(f'JPG 存檔失敗：{ex}')
    h.A.log(f'存檔：{dst.name}' + (f'＋{jpg}' if jpg else ''))
    return h.j({'ok': True, 'saved': dst.name, 'jpg': jpg})


def api_file(h):
    f = _box_file(h, h.q)
    b = f.read_bytes()
    if h.q.get('view'): return h.send(200, b, 'text/plain; charset=utf-8')
    fn = urllib.parse.quote(f.name)
    return h.send(200, b, 'application/octet-stream', {'Content-Disposition': f"attachment; filename*=UTF-8''{fn}"})


def api_sim(h):
    f = _box_file(h, h.q)
    cfg = h.A.cfg; dia = 1.49
    m = re.search(r'\bT(\d+)\s*M6', f.read_text('latin-1')[:2000])
    if m:
        for t in cfg.get('tools'):
            if str(t.get('no')) == m.group(1): dia = float(t['dia'])
    r = sim.parse(f.read_text('latin-1'), float(cfg.get('cam').get('rapid', 5000)), dia)
    r['name'] = f.name
    return h.j({'ok': True, 'sim': r})


def api_usb(h):
    d = h.jbody(); f = _box_file(h, d)
    drives = removable_drives()
    if not drives: return h.j({'ok': False, 'message': '沒有找到隨身碟（插好再按一次）'})
    tgt = d.get('drive') or drives[0]['path']
    if tgt not in [x['path'] for x in drives]: return h.j({'ok': False, 'message': '那個隨身碟不見了'})
    dst = unique_path(tgt, f.name); dst.write_bytes(f.read_bytes())
    try:
        jp = Path(str(f)).with_suffix('.jpg') if isinstance(f, Path) else None
        if jp and jp.is_file(): unique_path(tgt, jp.name).write_bytes(jp.read_bytes())
    except Exception: pass
    h.A.log(f'傳到隨身碟：{dst}')
    return h.j({'ok': True, 'saved': str(dst)})


def discover(A, refresh=False):
    t, L = A.peers_cache
    if not refresh and time.time() - t < 45: return L
    port = (A.cfg.get('web') or {}).get('port', 8481); hp = https_port(port)
    cands = []
    j = ts_status_json() or {}
    myself = str((j.get('Self') or {}).get('DNSName') or '').rstrip('.')
    for pv in (j.get('Peer') or {}).values():
        dns = str(pv.get('DNSName') or '').rstrip('.')
        if dns and pv.get('Online') and dns != myself:
            cands.append({'url': f'https://{dns}:{hp}/', 'host': pv.get('HostName') or dns.split('.')[0], 'os': pv.get('OS', '')})
    for u in (A.cfg.get('device') or {}).get('peers') or []:
        u = str(u).strip()
        if u and not any(c['url'] == u for c in cands): cands.append({'url': u if u.endswith('/') else u + '/', 'host': u, 'os': '', 'manual': True})
    res = []
    def probe(c):
        try:
            r = peer_request(c['url'] + 'api/hello', timeout=4)
            if r.get('app') == 'PlateCut': res.append(dict(c, name=r.get('name'), role=r.get('role'), version=r.get('version'), ok=True))
        except Exception as ex:
            if c.get('manual'): res.append(dict(c, ok=False, err=str(ex)[:120]))
    th = [threading.Thread(target=probe, args=(c,), daemon=True) for c in cands]
    for x in th: x.start()
    for x in th: x.join(6)
    res.sort(key=lambda r: (not r.get('ok'), str(r.get('name') or '')))
    A.peers_cache = (time.time(), res)
    return res


def api_devices(h):
    return h.j({'ok': True, 'devices': discover(h.A, bool(h.q.get('refresh'))), 'me': h.A.device_name()})


def api_send(h):
    d = h.jbody(); f = _box_file(h, d); url = str(d.get('url') or '')
    key = (h.A.cfg.get('device') or {}).get('key') or ''
    if not key: return h.j({'ok': False, 'message': '先到 ⚙ 設定 → 這台電腦 設「裝置配對碼」（每台要一樣）'})
    if not url.startswith('https://') and not url.startswith('http://'): return h.j({'ok': False, 'message': '裝置網址不對'})
    q = urllib.parse.urlencode({'name': f.name, 'from': h.A.device_name()})
    try:
        r = peer_request(url.rstrip('/') + '/api/inbox?' + q, 'POST', f.read_bytes(), key, timeout=60)
    except urllib.error.HTTPError as ex:
        try: msg = json.loads(ex.read().decode('utf-8')).get('message')
        except Exception: msg = str(ex)
        return h.j({'ok': False, 'message': f'對方拒收：{msg}'})
    except Exception as ex:
        return h.j({'ok': False, 'message': f'連不到對方（對方的 PlateCut 有開、遠端有開嗎？）：{ex}'})
    h.A.log(f'傳檔：{f.name} → {r.get("device")}（存成 {r.get("saved")}）')
    return h.j({'ok': True, 'saved': r.get('saved'), 'device': r.get('device')})


def api_ts(h):
    return h.j({'ok': True, 'ts': ts_info((h.A.cfg.get('web') or {}).get('port', 8481))})


def api_ts_login(h):
    d = h.jbody(); key = str(d.get('authkey') or '').strip()
    if key:
        rc, out = ts_run(['up', f'--authkey={key}', '--timeout=60s'], 75)
        h.A.log(f'Tailscale 用金鑰登入：{rc}')
        return h.j({'ok': rc == 0, 'message': out.strip()[:400] or ('完成' if rc == 0 else '失敗')})
    rc, out = ts_run(['login', '--timeout=8s'], 12)
    m = re.search(r'https://login\.tailscale\.com/\S+', out)
    if m: return h.j({'ok': True, 'url': m.group(0), 'message': '用瀏覽器打開這個網址登入 Tailscale'})
    return h.j({'ok': rc == 0, 'message': out.strip()[:400] or '已經登入了'})


def api_quit(h):
    h.j({'ok': True})
    if h.A.quit_cb: threading.Timer(0.3, h.A.quit_cb).start()


def api_update(h):
    raw = h.body(); name = safe_name(urllib.parse.unquote(h.headers.get('x-filename') or 'update.zip'))
    if not name.lower().endswith('.zip'): return h.j({'ok': False, 'message': '更新檔要是 .zip'})
    up = h.A.root / 'UPDATE'; up.mkdir(exist_ok=True)
    (up / name).write_bytes(raw)
    h.A.log(f'收到更新檔 {name}，重新啟動套用')
    h.j({'ok': True, 'message': '已收到，程式會重新啟動套用'})
    if h.A.update_cb: threading.Timer(0.5, h.A.update_cb).start()


def api_upd_status(h):
    return h.j(dict(h.A.upd.status(), ok=True))


def api_upd_check(h):
    return h.j(dict(h.A.upd.check(), ok=True))


def api_upd_install(h):
    started = h.A.upd.install()
    return h.j(dict(h.A.upd.status(), ok=started, message='' if started else '已經在更新了'))


def api_log(h):
    f = h.A.root / 'LOG' / 'platecut_log.txt'
    try: t = f.read_text(encoding='utf-8')[-20000:]
    except Exception: t = ''
    return h.j({'ok': True, 'text': t})


def api_logout(h):
    t = h.token(); w = h.A.cfg.get('web'); w['tokens'] = [x for x in w.get('tokens') or [] if not same(x, t)]; h.A.cfg.set('web', w)
    return h.j({'ok': True}, headers={'Set-Cookie': 'pc_t=; Path=/; Max-Age=0'})


def api_changelog(h):
    try: c = json.loads((HERE / 'CHANGELOG.json').read_text(encoding='utf-8'))
    except Exception: c = []
    return h.j({'ok': True, 'log': c})


def api_open(h):
    d = h.jbody(); p = h.A.boxes().get(d.get('box', 'out'))
    if p and os.name == 'nt': os.startfile(str(p))
    return h.j({'ok': True})


ROUTES = {('GET', '/api/state'): api_state, ('POST', '/api/step'): api_step, ('POST', '/api/run'): api_run,
          ('POST', '/api/settings'): api_settings, ('GET', '/api/files'): api_files, ('GET', '/api/file'): api_file,
          ('POST', '/api/usb'): api_usb, ('GET', '/api/sim'): api_sim, ('POST', '/api/orient'): api_orient, ('GET', '/api/devices'): api_devices, ('POST', '/api/send'): api_send,
          ('GET', '/api/ts'): api_ts, ('POST', '/api/ts_login'): api_ts_login, ('POST', '/api/quit'): api_quit,
          ('POST', '/api/update'): api_update, ('GET', '/api/log'): api_log, ('POST', '/api/logout'): api_logout,
          ('GET', '/api/changelog'): api_changelog, ('GET', '/api/upd'): api_upd_status, ('POST', '/api/upd/check'): api_upd_check, ('POST', '/api/upd/install'): api_upd_install, ('POST', '/api/open'): api_open,
          ('GET', '/api/dxf'): api_dxf_get, ('POST', '/api/save'): api_save, ('POST', '/api/dxf'): api_dxf_set}


def start(app, port):
    H = type('PlateCutHandler', (Handler,), {'A': app})
    srv = ThreadingHTTPServer(('127.0.0.1', int(port)), H)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, name='PlateCutWeb', daemon=True); th.start()
    return srv
