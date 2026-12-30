"""網頁版入口：瀏覽器裡的 Pyodide 呼叫這裡（電腦版不用）.

全部用 JSON 字串進出，方便 JavaScript 呼叫：
    engine.call('load', json.dumps({'name': 'a.step'}), raw_bytes) → JSON 字串
計算全部交給 core_api（跟電腦版同一份）。
"""
import json, copy, traceback
import core_api, cfg as cfgmod

S = core_api.Session(log=lambda m: None, keep=10)
VERSION = '0.0.00'


def defaults():
    d = copy.deepcopy(cfgmod.DEFAULTS)
    return {'tools': d['tools'], 'materials': d['materials'], 'presets': d['presets'], 'cam': d['cam'], 'last': d['last'], 'version': VERSION}


def _tool(d):
    tools = d.get('tools') or cfgmod.DEFAULT_TOOLS
    tid = d.get('tool')
    t = next((x for x in tools if x.get('id') == tid), tools[0])
    t = dict(t); t['dia'] = float(t['dia']); t['no'] = int(t.get('no') or 0)
    return t


def _run(d):
    tool = _tool(d); mat = {k: float(v) for k, v in (d.get('mat') or {}).items() if k in ('rpm', 'feed', 'plunge', 'step')}
    if len(mat) < 4: return {'ok': False, 'message': '轉速、進給、下刀、每層都要填'}
    st = dict(cfgmod.DEFAULTS['cam']); st.update({k: v for k, v in (d.get('cam') or {}).items() if k in st})
    st['spacing'] = float(d.get('spacing', 3)); st['margin'] = float(d.get('margin', 3)); st['allow_rotate'] = bool(d.get('allow_rotate', True))
    st['interlock'] = bool(d.get('interlock', (d.get('cam') or {}).get('interlock', True)))
    st['free_rot'] = bool(d.get('free_rot', False))           # 自由旋轉：每個零件先轉到外框最小的角度
    r = S.run(d.get('parts'), d.get('sheet') or {}, tool, mat, st, sets=d.get('sets', 1), trim=d.get('trim') or {'mode': 'auto'}, tsize=d.get('tsize'), manual=d.get('manual'))
    if r.get('ok'): r['mat_name'] = d.get('mat_name', '')
    return r


def call(cmd, arg='{}', raw=None):
    try:
        d = json.loads(arg or '{}')
        if cmd == 'defaults': r = dict(defaults(), ok=True)
        elif cmd == 'load':
            if raw is not None and hasattr(raw, 'to_bytes'): raw = raw.to_bytes()      # Pyodide：JS 的 Uint8Array
            r = S.load(d.get('name') or 'part.step', bytes(raw) if raw is not None else b'')
        elif cmd == 'nc_add':
            if raw is not None and hasattr(raw, 'to_bytes'): raw = raw.to_bytes()
            r = S.add_nc(d.get('name') or 'x.NC', bytes(raw) if raw is not None else b'')
        elif cmd == 'orient': r = S.orient(d.get('id'), d.get('axis', 0), d.get('flip', False))
        elif cmd == 'remove': r = S.remove(d.get('ids'))
        elif cmd == 'dxf_view': r = S.dxf_view(d.get('fid'))
        elif cmd == 'dxf_set': r = S.dxf_set(d.get('fid'), d.get('status'))
        elif cmd == 'run': r = _run(d)
        elif cmd == 'nc':
            name, text = S.nc(d.get('ref')); r = {'ok': True, 'name': name, 'nc': text}
        elif cmd == 'sim':
            name, text = S.nc(d.get('ref'))
            r = {'ok': True, 'sim': dict(core_api.simulate(text, d.get('rapid', 5000), d.get('tools') or cfgmod.DEFAULT_TOOLS), name=name)}
        else: r = {'ok': False, 'message': f'不認得的指令：{cmd}'}
    except Exception as ex:
        tb = traceback.extract_tb(ex.__traceback__); at = f'{tb[-1].filename.rsplit("/", 1)[-1]}:{tb[-1].lineno}' if tb else ''
        r = {'ok': False, 'message': f'程式出錯了（{type(ex).__name__}: {ex}，{at}）', 'trace': traceback.format_exc()[-1500:]}
    return json.dumps(r, ensure_ascii=False, separators=(',', ':'))
