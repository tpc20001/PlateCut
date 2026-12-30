"""PlateCut 的計算核心（電腦版伺服器和網頁版共用同一份）.

全部 JSON 進、JSON 出；不碰檔案、不開網路。
  電腦版：web.py 的 API 呼叫這裡
  網頁版：瀏覽器裡的 Pyodide 呼叫這裡（engine.py）
"""
import geom, os, re, time, traceback
import step2d, dxf2d, job, sim


def ascii_stem(s, default='PART'):
    s = re.sub(r'[^A-Za-z0-9_\-]+', '', os.path.splitext(os.path.basename(s or ''))[0])
    return s[:40] or default


def nc_name(parts, r, s, tag=''):
    """NC 檔名：一種零件＝零件_x數量；多種＝零件名_x數量 接起來；問題＝_CHECK."""
    def nm_of(p):                                         # 零件名稱的英數字；全是中文就用檔名
        return re.sub(r'[^A-Za-z0-9_\-]+', '', p['name'] or '')[:40] or p['ascii']
    kinds = {nm_of(p) for p in parts if p['qty'] > 0}
    if len(kinds) == 1: core = f'{next(iter(kinds))}_x{s["count"]}'
    else:
        cnt = {}
        for pr in s['parts']:
            k = nm_of(parts[pr['id']]); cnt[k] = cnt.get(k, 0) + 1
        items = [f'{k}_x{n}' for k, n in sorted(cnt.items())]
        core = '_'.join(items)
        if len(core) > 90: core = '_'.join(items[:3]) + f'_MORE{len(items) - 3}'
    nm = core + tag + (f'_S{s["index"]}' if len(r['sheets']) > 1 else '') + '.NC'
    if s['stats']['problems']: nm = nm.replace('.NC', '_CHECK.NC')
    return nm


class Session:
    """一個使用者的工作：讀進來的檔案、零件、DXF 區域、算好的結果."""

    def __init__(self, log=print, keep=30):
        self.log = log; self.keep = keep
        self.files = {}      # fid → (raw, stem, name)
        self.parts = {}      # pid → 零件資料
        self.dxf = {}        # fid → {'R', 'status', 'stem', 'name'}
        self.results = {}    # rid → {'r', 'nc', 't'}
        self.ext = {}        # 使用者丟進來的 NC：id → (檔名, 文字)

    def _new_id(self): return os.urandom(6).hex()

    # ---------------------------------------------------------------- 零件
    def part_view(self, p, fid, name, pid=None):
        pid = pid or self._new_id(); d = p.to_json(); d['file'] = name; d['ascii'] = ascii_stem(name); d['fid'] = fid; d['solid'] = p.solid
        self.parts[pid] = d
        return {'id': pid, 'name': d['name'], 'file': name, 'thickness': d['thickness'], 'fid': fid, 'dxf': bool(getattr(p, 'dxf', False)), 'solid': p.solid, 'qty': max(1, int(getattr(p, 'qty', 1) or 1)), 'place': getattr(p, 'place', None), 'bbox': d['bbox'], 'warnings': d['warnings'],
                'ask': d['ask'], 'axes': d['axes'], 'flipped': d['flipped'], 'axis': d.get('axis', 0),
                'pockets': [pk['depth'] for pk in d['pockets']], 'holes': max(0, len(d['through']) - 1),
                'outline': [step2d.loop_poly(lp, 8) for lp in d['through']],
                'pocket_outline': [step2d.loop_poly(lp, 8) for pk in d['pockets'] for lp in pk['loops']],
                'pocket_loops': [{'depth': pk['depth'], 'polys': [step2d.loop_poly(lp, 8) for lp in pk['loops']]} for pk in d['pockets']]}

    def load(self, name, raw):
        """讀一個檔案（STEP 或 DXF）→ {'ok', 'parts', 'dxf'?} 或 {'ok': False, 'message'}."""
        if not raw: return {'ok': False, 'message': '空的檔案'}
        stem = os.path.splitext(os.path.basename(name))[0]
        if name.lower().endswith('.dxf'):
            try:
                R = dxf2d.load(raw)
            except Exception as ex:
                self.log('DXF 讀取失敗：' + traceback.format_exc())
                return {'ok': False, 'message': f'讀不懂這個 DXF（{ex}）'}
            st = dxf2d.default_status(R)
            fid = self._new_id(); self.dxf[fid] = {'R': R, 'status': st, 'stem': stem, 'name': name}
            parts = dxf2d.build(R, st, stem)
            if not parts: return {'ok': False, 'message': '這個 DXF 找不到零件（區域都是空的）'}
            self.log(f'讀入 DXF {name}：{len(R.faces)} 個區域、{len(parts)} 個零件')
            return {'ok': True, 'parts': [self.part_view(p, fid, name) for p in parts], 'dxf': fid}
        try:
            parts = step2d.load_step(raw, stem)
        except Exception as ex:
            self.log('STEP 讀取失敗：' + traceback.format_exc())
            return {'ok': False, 'message': f'讀不懂這個 STEP（{type(ex).__name__}: {ex}）'}
        if not parts: return {'ok': False, 'message': '這個檔案裡找不到板件（實體）'}
        fid = self._new_id(); self.files[fid] = (raw, stem, name)
        out = [self.part_view(p, fid, name) for p in parts]
        self.log(f'讀入 {name}：{len(out)} 個零件')
        return {'ok': True, 'parts': out}

    def orient(self, pid, axis, flip):
        """使用者自己選底面：翻面、換板厚方向."""
        p = self.parts.get(pid)
        if not p or p['fid'] not in self.files: return {'ok': False, 'message': '零件資料過期了，請重新拖一次 STEP'}
        raw, stem, name = self.files[p['fid']]
        ax = int(axis or 0); fl = bool(flip)
        parts = step2d.load_step(raw, stem, {p['solid']: (ax, fl)})
        np_ = next((x for x in parts if x.solid == p['solid']), None)
        if not np_: return {'ok': False, 'message': '這個方向找不到板件'}
        v = self.part_view(np_, p['fid'], name, pid); self.parts[pid]['axis'] = ax; v['axis'] = ax
        return {'ok': True, 'part': v}

    def remove(self, pids):
        for pid in pids or []: self.parts.pop(pid, None)
        used = {p['fid'] for p in self.parts.values()}
        for k in [k for k in self.files if k not in used]: self.files.pop(k)
        for k in [k for k in self.dxf if k not in used]: self.dxf.pop(k)
        return {'ok': True}

    # ---------------------------------------------------------------- DXF 區域
    def dxf_view(self, fid):
        D = self.dxf.get(fid or '')
        if not D: return {'ok': False, 'message': 'DXF 資料過期了，請重新拖一次'}
        return dict(dxf2d.view(D['R'], D['status']), ok=True, name=D['name'])

    def dxf_set(self, fid, status):
        D = self.dxf.get(fid or '')
        if not D: return {'ok': False, 'message': 'DXF 資料過期了，請重新拖一次'}
        st = list(status or [])
        if len(st) != len(D['R'].faces): return {'ok': False, 'message': '區域數量不對'}
        clean = []
        for v in st:
            if v in ('keep', 'hole'): clean.append(v); continue
            try: x = float(v)
            except (TypeError, ValueError): return {'ok': False, 'message': f'挖槽深度看不懂：{v}'}
            if not 0 < x < 100: return {'ok': False, 'message': '挖槽深度要大於 0'}
            clean.append(round(x, 4))
        parts = dxf2d.build(D['R'], clean, D['stem'])
        if not parts: return {'ok': False, 'message': '全部都挖穿了，沒有零件'}
        D['status'] = clean
        return {'ok': True, 'parts': [self.part_view(p, fid, D['name']) for p in parts]}

    # ---------------------------------------------------------------- 算刀路（結果先放記憶體）
    def run(self, items, sheet, tool, mat, st, sets=1, trim=None, tsize=None, manual=None):
        """items: [{'id', 'qty'}]；sheet: {'L','W','T'}；tool、mat、st（cam 設定＋spacing／margin／allow_rotate）."""
        parts = []
        for it in items or []:
            p = self.parts.get(it.get('id'))
            if not p: return {'ok': False, 'message': '零件資料過期了，請重新拖一次 STEP'}
            p = dict(p); p['qty'] = max(0, int(it.get('qty', 1))); p['uid'] = it.get('id')
            if 'rot90' in it: p['rot90'] = bool(it['rot90'])          # 這個零件可不可以轉 90°（方框排版：0°＝180°）
            if (st or {}).get('free_rot'): p = self._free_rot(it.get('id'), p)
            parts.append(p)
        try:
            sh = {'L': float(sheet['L']), 'W': float(sheet['W']), 'T': float(sheet['T'])}
        except Exception:
            return {'ok': False, 'message': '板材的長、寬、厚都要填'}
        if min(sh.values()) <= 0: return {'ok': False, 'message': '板材的長、寬、厚都要大於 0'}
        sets = max(1, int(sets or 1)); trim = trim or {'mode': 'none'}
        groups = {}                                       # 板厚分組：STEP 零件用自己的厚度，DXF（0）用板材厚度
        for p in parts:
            t = p['thickness'] if p['thickness'] and p['qty'] > 0 else sh['T']
            k = next((g for g in groups if abs(g - t) <= 0.05), None)
            groups.setdefault(t if k is None else k, []).append(p)
        self._tsize = {}                                  # 每種板厚、每一片自己的板材大小（排版圖上拖紅點改的）：{T: {片序: (L, W)}}
        for k, v in (tsize or {}).items():
            try:
                if isinstance(v, dict): self._tsize[float(k)] = {int(a): (float(b[0]), float(b[1])) for a, b in v.items() if b}
                elif v: self._tsize[float(k)] = {0: (float(v[0]), float(v[1]))}     # 舊格式：整種板厚一個大小 → 當第 1 片
            except Exception: pass
        self._manual = {}                                 # 手動排版：{板厚: {片序: [[零件, x, y, 角度], …]}}
        for k, v in (manual or {}).items():
            try:
                if isinstance(v, dict) and v: self._manual[float(k)] = {int(a): b for a, b in v.items()}
            except Exception: pass
        if len(groups) <= 1 and all(abs(g - sh['T']) <= 0.05 for g in groups):
            sz = self._sizes_for(sh['T'])
            r = job.run(parts, sh, tool, mat, st, sets=sets, trim=trim, sizes=sz, manual=self._manual_for(sh['T']))
            if r.get('manual_rej'): r['manual_rej'] = [sh['T']]
            for k in r.get('size_err') or []: r['warnings'].insert(0, f"⛔ 第 {k + 1} 片：拉的大小放不下任何零件 → 先用原本的 {sh['L']:g}×{sh['W']:g}，請再拉一次紅點")
            for s in r['sheets']: s['file'] = nc_name(parts, r, s); s['T'] = sh['T']
        else:
            r = self._run_groups(groups, sh, tool, mat, st, sets, trim)
        ncs = []
        for s in r['sheets']:
            s['saved'] = None; ncs.append(s['nc'])
            s['nc_head'] = '\n'.join(s['nc'].splitlines()[:14]); s['nc_lines'] = s['nc'].count('\n')
            del s['nc']
        rid = self._new_id(); self.results[rid] = {'r': r, 'nc': ncs, 't': time.time()}
        for k in sorted(self.results, key=lambda k: self.results[k].get('t', 0))[:-self.keep]: self.results.pop(k, None)
        self.log(f'算刀路：{len(r["sheets"])} 片板，{sum(s["count"] for s in r["sheets"])} 個零件，{round(r["total_time_s"] / 60, 1)} 分鐘（還沒存檔）')
        return {'ok': True, 'id': rid, 'result': r, 'tool': tool, 'mat': mat, 'sheet': sh}

    def _sizes_for(self, T):
        v = next((v for k, v in (getattr(self, '_tsize', None) or {}).items() if abs(k - T) <= 0.05), None)
        return {k: x for k, x in (v or {}).items() if x[0] > 0 and x[1] > 0} or None

    def _manual_for(self, T):
        return next((v for k, v in (getattr(self, '_manual', None) or {}).items() if abs(k - T) <= 0.05), None)

    def _free_rot(self, pid, p):
        """自由旋轉：轉到外框面積最小的角度（斜的零件轉正，比較好塞），再讓排版轉 90°."""
        cache = self.__dict__.setdefault('_rotc', {})
        pid = (pid, tuple(round(v, 3) for v in p['bbox']), len(p['through']))
        if pid not in cache:
            ang = 0.0
            try:
                outer = max((step2d.loop_poly(lp, 6) for lp in p['through']), key=lambda q: abs(step2d.poly_area(q)), default=[])
                ang = geom.best_angle(outer)
            except Exception: ang = 0.0
            cache[pid] = round(ang, 3)
        a = cache[pid]; p['rot90'] = True
        if not a: return p
        p['through'] = [geom.rotate_any(lp, a) for lp in p['through']]
        p['pockets'] = [dict(pk, loops=[geom.rotate_any(lp, a) for lp in pk['loops']]) for pk in p.get('pockets') or []]
        p['bbox'] = geom.exact_bbox(p['through'])
        return p

    def _run_groups(self, groups, sh, tool, mat, st, sets, trim):
        """不同板厚＝不同板材：每種厚度各自排版、各自出 NC（檔名加 _T厚度），結果接在一起."""
        out = {'sheets': [], 'warnings': [], 'unfit': 0, 'total_time_s': 0, 'cap': None, 'how': None, 'suggest': None, 'groups': []}
        for T in sorted(groups):
            gp = [p for p in groups[T]]
            if not any(p['qty'] > 0 for p in gp): continue
            shg = dict(sh, T=T)
            r = job.run(gp, shg, tool, mat, st, sets=sets, trim=trim, sizes=self._sizes_for(T), manual=self._manual_for(T))
            if r.get('manual_rej'): out.setdefault('manual_rej', []).append(T)
            for k in r.get('size_err') or []:
                out['warnings'].append(f"⛔ {T:g} mm 第 {k + 1} 片：拉的大小放不下任何零件 → 先用原本的 {sh['L']:g}×{sh['W']:g}，請再拉一次紅點")
            lab = f'{T:g} mm'
            for w in r['warnings']:
                if w not in out['warnings'] and not w.startswith('ℹ 排法'): out['warnings'].append(w if '間距' in w else (w[:2] + f'【{lab}】' + w[2:] if w[:1] in '⛔ℹ⚠' else f'【{lab}】{w}'))
            for s in r['sheets']:
                s['file'] = nc_name(gp, r, s, f'_T{T:g}'.replace('.', 'p'))
                s['T'] = T; s['tlabel'] = lab; s['index'] = len(out['sheets']) + 1
                out['sheets'].append(s)
            out['unfit'] += r['unfit']; out['total_time_s'] += r['total_time_s']; out['spacing'] = r.get('spacing')
            out['groups'].append({'T': T, 'sheets': len(r['sheets']), 'count': sum(s['count'] for s in r['sheets']), 'time_s': r['total_time_s'],
                                  'parts': sorted({p['name'] for p in gp if p['qty'] > 0})})
        if len(out['groups']) > 1:
            out['warnings'].insert(0, 'ℹ 不同板厚分開排：' + '、'.join(f'{g["T"]:g} mm {g["count"]} 個（{g["sheets"]} 片）' for g in out['groups']))
        return out

    def add_nc(self, name, raw):
        """使用者丟進來的 NC（例如 Mastercam 出的）→ 檢查＋可以模擬."""
        text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw)
        if not re.search(r'\b[GM]\d', text[:20000]): return {'ok': False, 'message': '這不像 NC 檔（找不到 G／M 碼）'}
        import cam
        probs = cam.check_nc(text)
        eid = 'ext:' + self._new_id(); self.ext[eid] = (name, text)
        if len(self.ext) > 20: self.ext.pop(next(iter(self.ext)))
        s = sim.parse(text)
        return {'ok': True, 'ref': eid, 'name': name, 'problems': probs, 'lines': text.count('\n'), 'time_s': round(s.get('time', 0)), 'bbox': s.get('bbox'), 'zmin': s.get('zmin')}

    def nc(self, ref):
        """'rid/第幾片' 或 'ext:…'（丟進來的）→ (檔名, NC 文字)."""
        if str(ref or '').startswith('ext:'):
            if ref not in self.ext: raise FileNotFoundError('這個 NC 過期了，請再丟一次')
            return self.ext[ref]
        rid, _, i = str(ref or '').partition('/')
        R = self.results.get(rid)
        if not R: raise FileNotFoundError('這次的計算結果過期了，請再按一次「⚙ 算刀路」')
        i = int(i or 0); s = R['r']['sheets'][i]
        return s['file'], R['nc'][i]


def simulate(text, rapid, tools):
    """NC → 模擬資料（刀徑照 T 號找）."""
    dia = 1.49
    m = re.search(r'\bT(\d+)\s*M6', text[:2000])
    if m:
        for t in tools or []:
            if str(t.get('no')) == m.group(1): dia = float(t['dia'])
    return sim.parse(text, float(rapid or 5000), dia)
