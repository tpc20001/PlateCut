"""設定（Data\\settings.json）：刀具、材料參數組（刀具 × 材料）、上次用的、裝置、手機網頁.

板材尺寸不記（每次都要填）；其他都記住上一次的。
"""
import json, os, threading, time, copy
from pathlib import Path

DEFAULT_TOOLS = [
    {'id': 'T223', 'no': 223, 'name': 'M1.49 鳳梨刀', 'dia': 1.49, 'flute': 12.0, 'oal': 38.0, 'shank': 3.175},
]
DEFAULT_MATS = ['電木', '碳纖', '自訂']
DEFAULT_PRESETS = {
    'T223|電木': {'rpm': 24000, 'feed': 1200, 'plunge': 600, 'step': 1.1},
    'T223|碳纖': {'rpm': 24000, 'feed': 500, 'plunge': 200, 'step': 0.7},
    'T223|自訂': {'rpm': 24000, 'feed': 800, 'plunge': 300, 'step': 0.6},
}
DEFAULTS = {
    'tools': DEFAULT_TOOLS, 'materials': DEFAULT_MATS, 'presets': DEFAULT_PRESETS,
    'last': {'tool': 'T223', 'mat': '電木', 'spacing': 3.0, 'margin': 3.0, 'allow_rotate': True, 'sets': 1},
    'cam': {'overcut': 0.1, 'clear_z': 8.0, 'end_z': 25.0, 'feed_plane': 2.0, 'air_feed': 1200.0, 'air_gap': 0.2,
            'rapid': 5000.0, 'stepover': 0.5, 'pocket': 'offset', 'finish_allow': 0.0, 'order': 'feature', 'small_hole_drill': False},
    'device': {'name': '', 'role': '出檔電腦', 'key': '', 'inbox': '', 'outdir': '', 'peers': [], 'autostart': False},
    'web': {'on': False, 'lan': False, 'port': 8481, 'pin_hash': '', 'pin_salt': '', 'tokens': []},
    'ui': {'theme': 'dark'},
    'update': {'repo': '', 'token': '', 'auto': True},
}


class Cfg:
    def __init__(self, path):
        self.path = Path(path); self.lock = threading.RLock()
        self.d = copy.deepcopy(DEFAULTS)
        try:
            j = json.loads(self.path.read_text(encoding='utf-8'))
            for k, v in j.items():
                if isinstance(v, dict) and isinstance(self.d.get(k), dict): self.d[k].update(v)
                else: self.d[k] = v
        except Exception:
            pass
        for k, v in DEFAULT_PRESETS.items(): self.d['presets'].setdefault(k, v)

    def save(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), encoding='utf-8')
            os.replace(tmp, self.path)

    def get(self, k, default=None):
        with self.lock: return copy.deepcopy(self.d.get(k, default))

    def set(self, k, v):
        with self.lock: self.d[k] = v; self.save()

    def upd(self, k, **kw):
        with self.lock: self.d.setdefault(k, {}).update(kw); self.save()

    def tool(self, tid):
        for t in self.d['tools']:
            if t['id'] == tid: return dict(t)
        return dict(self.d['tools'][0])

    def preset(self, tid, mat):
        p = self.d['presets'].get(f'{tid}|{mat}')
        if p: return dict(p)
        return {'rpm': 24000, 'feed': 600, 'plunge': 200, 'step': 0.5}

    def public(self):
        """給畫面看的（不含 PIN、金鑰、token）."""
        with self.lock:
            d = copy.deepcopy(self.d)
        dev = d['device']; dev['has_key'] = bool(dev.get('key')); dev.pop('key', None)
        w = d['web']; w['has_pin'] = bool(w.get('pin_hash'))
        for k in ('pin_hash', 'pin_salt', 'tokens'): w.pop(k, None)
        u = d.setdefault('update', {}); u['has_token'] = bool(u.get('token')); u.pop('token', None)
        return d
