'use strict';
/* PlateCut 網頁版：檔案不離開這台裝置（全部在瀏覽器裡算）
   計算核心＝PlateCut 電腦版同一份 Python（Pyodide，worker.js）；共用視窗在 shared.js */
const VER = window.PC_VERSION || 'dev';
const PY_FILES = ['engine.py', 'core_api.py', 'cfg.py', 'step2d.py', 'dxf2d.py', 'geom.py', 'cam.py', 'job.py', 'sim.py', 'nest2.py', 'pocket.py'];
const S = { parts: [], files: [], asm: [], res: null, draw: {}, cfg: null, form: null, seq: 0, busy: false };

/* ------------------------------------------------------------ 計算核心 */
const ENG = (() => {
  const http = /[?&]pyhttp=1/.test(location.search);       // 測試用：用本機 Python 代替 Pyodide
  let w = null, n = 0; const wait = {};
  let readyP = null, t0 = Date.now();
  function start() {
    if (http) return readyP = Promise.resolve();
    w = new Worker('worker.js?v=' + VER);
    w.onmessage = e => { const d = e.data; if (d.prog) return engPill('⏳ ' + d.prog); const f = wait[d.id]; if (f) { delete wait[d.id]; f(d.res) } };
    w.onerror = e => engPill('❌ 計算核心載入失敗', true);
    readyP = send('__init', null, null, { ver: VER, files: PY_FILES }).then(r => { const j = JSON.parse(r); if (!j.ok) throw new Error(j.message) });
    return readyP;
  }
  function send(cmd, arg, raw, extra) {
    return new Promise(ok => { const id = ++n; wait[id] = ok; const m = Object.assign({ id, cmd, arg: arg == null ? '{}' : JSON.stringify(arg) }, extra || {}); if (raw) { m.raw = raw; w.postMessage(m, [raw]) } else w.postMessage(m) });
  }
  async function call(cmd, arg, raw) {
    await readyP;
    if (http) {
      const r = await fetch('/engine/' + cmd, { method: 'POST', headers: { 'X-Arg': encodeURIComponent(JSON.stringify(arg || {})) }, body: raw || null });
      return r.json();
    }
    return JSON.parse(await send(cmd, arg, raw));
  }
  return { start, call, get ready() { return readyP }, t0 };
})();
function engPill(t, bad) { const e = $('#eng'); if (!e) return; e.textContent = t; e.className = 'pill' + (bad ? ' e' : ''); if (bad) e.onclick = () => location.reload() }
const PCX = {      // shared.js 的視窗要資料時走這裡
  dxfView: fid => ENG.call('dxf_view', { fid }),
  dxfSet: async (fid, status) => { const r = await ENG.call('dxf_set', { fid, status }); const F = S.files.find(x => x.fid === fid); if (r.ok && F) F.status = status; return r },
  sim: (box, ref) => ENG.call('sim', { ref, rapid: S.cfg.cam.rapid, tools: S.cfg.tools }),
  orient: async (id, axis, flip) => { const r = await ENG.call('orient', { id, axis, flip }); const p = S.parts.find(x => x.id === id), F = p && S.files.find(x => x.fid === p.fid);
    if (r.ok && F) (F.orient = F.orient || {})[p.solid] = [axis, flip]; return r },
};

/* ------------------------------------------------------------ 手機：網頁被瀏覽器丟掉再載回 → 接回（自己按重新整理＝全新） */
const SESS = 'pc_sess', SESS_MAX = 3.5e6;
function b64(buf) { const u = new Uint8Array(buf); let s = ''; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(s) }
function unb64(s) { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer }
function sessSave(how) {
  try {
    if (!S.form) return;
    let size = 0; const files = S.files.filter(F => S.parts.some(p => p.fid === F.fid) || S.asm.some(A => A.fid === F.fid)).map(F => { size += F.b64 ? F.b64.length : 0; return F });
    if (size > SESS_MAX) return sessionStorage.removeItem(SESS);
    const parts = S.parts.filter(p => !p.err && !p.busy).map(p => ({ fi: files.findIndex(F => F.fid === p.fid), solid: p.solid, qty: p.qty, rot90: p.rot90 !== false }));
    sessionStorage.setItem(SESS, JSON.stringify({ t: Date.now(), how, form: S.form, files: files.map(F => { const A = S.asm.find(A => A.fid === F.fid); return { name: F.name, b64: F.b64, status: F.status, orient: F.orient, asm: A ? A.parts.map(p => [p.solid, A.sel[p.id] || null]) : null } }), parts }));
  } catch (e) { try { sessionStorage.removeItem(SESS) } catch (_) { } }
}
async function sessRestore() {
  let d; try { d = JSON.parse(sessionStorage.getItem(SESS) || 'null') } catch (e) { d = null }
  if (!d || !d.files || !d.files.length) return;
  const nav = (performance.getEntriesByType('navigation')[0] || {}).type;
  if (nav === 'reload' && d.how === 'unload' && Date.now() - d.t < 8000) { sessionStorage.removeItem(SESS); return }   // 自己按重新整理＝全新
  status('⏳ 接回剛剛的檔案…');
  Object.assign(S.form, d.form, { matOv: d.form.matOv || null }); drawSet();
  const byFile = [];
  for (const F of d.files) {
    const j = await ENG.call('load', { name: F.name }, unb64(F.b64)); if (!j.ok) { byFile.push([]); continue }
    const rec = { name: F.name, b64: F.b64, fid: j.dxf || j.parts[0].fid, status: null, orient: {} }; S.files.push(rec);
    let parts = j.parts;
    if (j.dxf && F.status) { const r = await PCX.dxfSet(j.dxf, F.status); if (r.ok) parts = r.parts }
    for (const [solid, [axis, flip]] of Object.entries(F.orient || {})) { const p = parts.find(x => String(x.solid) === solid); if (!p) continue; const r = await PCX.orient(p.id, axis, flip); if (r.ok) parts[parts.indexOf(p)] = r.part }
    byFile.push(parts);
    if (F.asm) { const A = { fid: rec.fid, name: F.name, parts, sel: {} }; for (const [solid, s] of F.asm) { const p = parts.find(x => x.solid === solid); if (p && s) A.sel[p.id] = s } S.asm.push(A) }
  }
  for (const q of d.parts) { const p = (byFile[q.fi] || []).find(x => x.solid === q.solid); if (p && !S.parts.includes(p)) { p.qty = q.qty; p.rot90 = q.rot90; p.ask = []; S.parts.push(p) } }
  drawParts(); toast('↩ 接回剛剛的檔案');
}

/* ------------------------------------------------------------ 設定（這台瀏覽器只記：板材、刀具、材料參數、間距） */
function loadForm(d) {
  const f = Object.assign({ L: 400, W: 300, T: '', margin: 3, spacing: 3, tool: d.last.tool, mat: d.last.mat, sets: 1, trim: 'auto' }, LS.get('form', {}));
  f.T = ''; f.sets = 1; f.L = 380; f.W = 300; f.tsize = {};      // 每次打開：板材＝機台 380 × 300
  S.cfg = { tools: LS.get('tools', d.tools), materials: d.materials, presets: Object.assign({}, d.presets, LS.get('presets', {})), cam: d.cam };
  return f;
}
function saveForm() { const f = S.form; LS.set('form', { L: f.L, W: f.W, margin: f.margin, spacing: f.spacing, tool: f.tool, mat: f.mat, trim: f.trim, rot: f.rot, pocket: f.pocket, order: f.order }) }
function curTool() { return S.cfg.tools.find(t => t.id === S.form.tool) || S.cfg.tools[0] }
function curMat() { return Object.assign({}, S.cfg.presets[`${curTool().id}|${S.form.mat}`] || { rpm: 24000, feed: 600, plunge: 200, step: 0.5 }, S.form.matOv || {}) }

function drawSet() {
  const f = S.form, m = curMat(), tl = curTool();
  $('#set').innerHTML = `
    <div class="sec">板材</div>
    <div class="sgrid">
      <label class="f">長 X（mm）<input id="fL" inputmode="decimal" value="${esc(f.L)}" placeholder="必填"></label>
      <label class="f">寬 Y（mm）<input id="fW" inputmode="decimal" value="${esc(f.W)}" placeholder="必填"></label>
      <div class="lkrow"><label class="f">厚 Z（mm）<input id="fT" class="lk" data-lg="t" inputmode="decimal" value="${esc(f.T)}" placeholder="自動" ${f.T ? 'readonly' : ''}></label><button class="b sm lkb" data-lg="t" title="解鎖／鎖住">${f.T ? '🔒' : '🔓'}</button></div>
      <label class="f">離板邊<input id="fM" inputmode="decimal" value="${esc(f.margin)}"></label>
      <label class="f">零件間距<input id="fS" inputmode="decimal" value="${esc(f.spacing)}"></label>
      <label class="f">套數<input id="fN" inputmode="numeric" value="${esc(f.sets)}"></label>
    </div>
    <div class="sec">刀具與材料 <button class="b sm lkb" data-lg="m" title="解鎖／鎖住參數">🔒</button>${f.matOv ? '<button class="b sm" id="savePre" title="存成這支刀＋這個材料的預設（這個瀏覽器）">💾 存成預設</button>' : ''}</div>
    <div class="sgrid">
      <label class="f">刀具<select id="fTool">${S.cfg.tools.map(t => `<option value="${esc(t.id)}" ${t.id === f.tool ? 'selected' : ''}>${esc(t.id)} Ø${t.dia}</option>`).join('')}<option value="__add">＋ 加刀具…</option></select></label>
      <label class="f">材料<select id="fMat">${S.cfg.materials.map(x => `<option ${x === f.mat ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label>
      ${[['rpm', '轉速 S'], ['feed', '進給 F'], ['plunge', '下刀 F'], ['step', '每層 ≤']].map(([k, n]) => `<label class="f">${n}<input id="m_${k}" class="lk" data-lg="m" readonly inputmode="decimal" value="${m[k]}"></label>`).join('')}
    </div>
    ${S.cfg.presets[`${tl.id}|${f.mat}`] ? '' : `<div class="msg w" style="margin-top:8px">這支刀＋${esc(f.mat)}還沒有參數：按 🔒 解鎖、填好，再按 💾 存成預設</div>`}
    <div class="sec">挖槽方式</div>${pkPicker(f.pocket)}
    <div class="sec">切削順序</div><div class="seg" id="fOrd"><button data-o="feature" class="${f.order !== 'layer' ? 'on' : ''}" title="每個孔、槽、外框原地一層一層切到底，再換下一個（空跑最少）">一個一個切到底</button><button data-o="layer" class="${f.order === 'layer' ? 'on' : ''}" title="全部切完一層再切下一層（以前上機驗證過的順序）">一層一層</button></div>
    <div class="sec">裁板／旋轉</div>
    <div class="row"><button class="b acc${S.dirty || !S.res ? ' go' : ''}" id="goNC">⚙ 生成 NC</button><div class="seg" id="fTrim"><button data-t="none" class="${f.trim === 'none' ? 'on' : ''}">不裁</button><button data-t="auto" class="${f.trim !== 'none' ? 'on' : ''}">✂ L 形</button></div>
      <div class="seg" id="fRot"><button data-r="free" class="${f.rot !== '90' ? 'on' : ''}">⟳ 自由旋轉（盡量塞）</button><button data-r="90" class="${f.rot === '90' ? 'on' : ''}">只轉 90°</button></div></div>`;
  const bind = (id, k, isNum = true) => { const e = $('#' + id); e.oninput = () => { f[k] = e.value; mark(); saveForm(); schedule() } };
  bind('fL', 'L'); bind('fW', 'W'); bind('fT', 'T'); bind('fM', 'margin'); bind('fS', 'spacing');
  $('#fN').oninput = e => { f.sets = Math.max(1, parseInt(e.target.value) || 1); schedule() };
  $('#fTool').onchange = e => { if (e.target.value === '__add') { e.target.value = f.tool; return addTool() } f.tool = e.target.value; f.matOv = null; saveForm(); drawSet(); schedule() };
  $('#fMat').onchange = e => { f.mat = e.target.value; f.matOv = null; saveForm(); drawSet(); schedule() };
  for (const k of ['rpm', 'feed', 'plunge', 'step']) $('#m_' + k).oninput = e => { const first = !f.matOv; f.matOv = Object.assign(f.matOv || {}, { [k]: num(e.target.value) }); schedule(); if (first) { drawSet(); lockSet('m', false); const i = $('#m_' + k); i.focus(); i.setSelectionRange(99, 99) } };
  if ($('#savePre')) $('#savePre').onclick = () => { const m = curMat(); if (Object.values(m).some(v => !(v > 0))) return toast('參數要大於 0');
    const key = `${curTool().id}|${f.mat}`, mine = LS.get('presets', {}); mine[key] = m; LS.set('presets', mine); S.cfg.presets[key] = m; f.matOv = null; drawSet(); toast(`💾 ${key} 存成預設（這個瀏覽器）`) };
  $('#goNC').onclick = () => run();
  $$('#fOrd button').forEach(b => b.onclick = () => { f.order = b.dataset.o; saveForm(); drawSet(); schedule() });
  $$('#fPk button').forEach(b => b.onclick = () => { f.pocket = b.dataset.pk; saveForm(); drawSet(); schedule() });
  $$('#fRot button').forEach(b => b.onclick = () => { f.rot = b.dataset.r; saveForm(); drawSet(); schedule() });
  $$('#fTrim button').forEach(b => b.onclick = () => { f.trim = b.dataset.t; saveForm(); drawSet(); schedule() });
  // 🔒 參數、板厚預設鎖住：按 🔒、右鍵、點兩下才解鎖
  const lockSet = (g, lock) => { $$(`input.lk[data-lg="${g}"]`).forEach(i => i.readOnly = lock); $$(`.lkb[data-lg="${g}"]`).forEach(b => b.textContent = lock ? '🔒' : '🔓') };
  $$('.lkb').forEach(b => b.onclick = () => { const g = b.dataset.lg, locked = b.textContent === '🔒'; lockSet(g, !locked); if (locked) { const i = $(`input.lk[data-lg="${g}"]`); if (i) i.focus() } });
  $$('input.lk').forEach(i => { const un = e => { if (!i.readOnly) return; e.preventDefault(); lockSet(i.dataset.lg, false); i.focus(); i.select(); toast('🔓 已解鎖') };
    i.oncontextmenu = un; i.ondblclick = un; i.onclick = () => { if (i.readOnly) toast('🔒 鎖住了：按 🔒、右鍵或點兩下解鎖', 2500) } });
  mark();
  function mark() {
    for (const id of ['fL', 'fW', 'fT']) $('#' + id).classList.toggle('need', !(num($('#' + id).value) > 0));
    const sp = $('#fS'), bad = num(sp.value) < tl.dia; sp.classList.toggle('need', bad); sp.title = bad ? `間距不能小於刀徑 ${tl.dia}` : '';
  }
}

function addTool() {
  modal(`<h2>＋ 加刀具</h2><div class="sgrid"><label class="f">T 號<input id="tNo" inputmode="numeric" placeholder="例：224"></label><label class="f">直徑 Ø（mm）<input id="tDia" inputmode="decimal" placeholder="例：1.0"></label><label class="f">名稱<input id="tNm" placeholder="例：M1.0 鳳梨刀"></label></div>
    <div class="row" style="margin-top:12px"><button class="b acc" id="tOk">加入</button><span class="mut" style="font-size:12.5px">刀具存在這個瀏覽器；加好之後選材料、解鎖填參數、存成預設。</span></div>`);
  $('#tOk').onclick = () => { const no = parseInt($('#tNo').value), dia = num($('#tDia').value);
    if (!(no > 0 && no < 10000)) return toast('T 號要是 1～9999 的數字'); if (!(dia > 0.1 && dia < 30)) return toast('直徑看起來不對');
    const id = 'T' + no; if (S.cfg.tools.some(t => t.id === id)) return toast(id + ' 已經有了');
    S.cfg.tools.push({ id, no, name: $('#tNm').value.trim() || `Ø${dia}`, dia }); LS.set('tools', S.cfg.tools);
    S.form.tool = id; S.form.matOv = null; saveForm(); closeModal(); drawSet(); schedule(); toast('＋ ' + id) };
}

/* ------------------------------------------------------------ 匯入（左邊） */
async function addFiles(list) {
  const ncs = [...list].filter(f => /\.(nc|tap|cnc|ngc|txt)$/i.test(f.name));
  for (const f of ncs) await addNc(f);
  const files = [...list].filter(f => /\.(step|stp|dxf)$/i.test(f.name));
  if (!files.length) { if (!ncs.length) toast('只收 .STEP／.STP／.DXF（NC 檔可以丟進來檢查）'); return }
  let firstDxf = null;
  for (const file of files) {
    if (file.size > 60e6) { toast(`❌ ${file.name} 太大（${(file.size / 1e6).toFixed(0)} MB）`, 5000); continue }
    const ph = { id: 'tmp' + (++S.seq), name: file.name, busy: true, qty: 1 }; S.parts.push(ph); drawParts();
    let j, buf;
    try { buf = await file.arrayBuffer(); const keep = buf.byteLength < SESS_MAX * 0.7 ? b64(buf) : null; j = await ENG.call('load', { name: file.name }, buf); if (j.ok) S.files.push({ name: file.name, b64: keep, fid: j.dxf || j.parts[0].fid, status: null, orient: {} }) }
    catch (e) { j = { ok: false, message: String(e.message || e) } }
    const i = S.parts.indexOf(ph);
    if (!j.ok) { S.parts[i] = { id: ph.id, name: file.name, err: j.message }; drawParts(); continue }
    for (const p of j.parts) { p.qty = p.qty || 1; p.rot90 = true }
    if (asmIs(j)) {                                   // 組合件：先跳 3D／清單，按確定才匯入左邊
      S.parts.splice(i, 1); const A = { fid: j.parts[0].fid, name: file.name, parts: j.parts, sel: {} }; S.asm.push(A);
      const tp = j.parts.find(p => p.thickness > 0); if (tp && !num(S.form.T)) { S.form.T = tp.thickness; drawSet() }
      drawParts(); asmView(A, asmApply); continue
    }
    S.parts.splice(i, 1, ...j.parts);
    if (j.dxf && !firstDxf) firstDxf = j.dxf;
    const tp = j.parts.find(p => p.thickness > 0);
    if (tp && !num(S.form.T)) { S.form.T = tp.thickness; drawSet() }
    drawParts();
    const ask = j.parts.find(p => p.ask && p.ask.length);
    if (ask && !firstDxf) setTimeout(() => view3d(ask), 200);
  }
  if (firstDxf) setTimeout(() => dxfEdit(firstDxf), 250);
}
function asmApply(A) {
  for (const p of A.parts) { const s = A.sel[p.id], k = S.parts.indexOf(p);
    if (s && s.on && s.qty > 0) { p.qty = s.qty; if (k < 0) S.parts.push(p) } else if (k >= 0) S.parts.splice(k, 1) }
  if (A.sets) { S.form.sets = A.sets; drawSet() }
  drawParts(); schedule(); sessSave('apply')
}
/* ------------------------------------------------------------ 丟 NC 進來：檢查＋模擬（例如 Mastercam 出的） */
async function addNc(file) {
  if (file.size > 30e6) return toast('❌ NC 太大');
  const j = await ENG.call('nc_add', { name: file.name }, await file.arrayBuffer());
  if (!j.ok) return toast('❌ ' + file.name + '：' + j.message, 5000);
  S.ncChecks = (S.ncChecks || []).filter(x => x.name !== j.name).concat([j]); drawNcChecks();
  simulate('mem', j.ref, j.name);
}
function drawNcChecks() {
  let box = $('#ncBox'); if (!box) { box = document.createElement('div'); box.id = 'ncBox'; $('#res').before(box) }
  box.innerHTML = (S.ncChecks || []).map((j, i) => `<div class="card" style="padding:12px 14px"><div class="row" style="justify-content:space-between"><b>🔎 ${esc(j.name)}</b><span class="mut">${j.lines} 行　⏱ ${fmtT(j.time_s)}${j.zmin != null ? `　最深 Z${j.zmin}` : ''}</span></div>
    ${j.problems.length ? j.problems.map(p => `<div class="msg ${/沒有回到起點/.test(p) ? 'w' : 'e'}">${/沒有回到起點/.test(p) ? '⚠' : '❌'} ${esc(p)}${/沒有回到起點/.test(p) ? '（挖槽的來回掃可以忽略；外框、孔一定要回到起點）' : ''}</div>`).join('') : '<div class="msg ok">✅ 檢查過：圓弧都對、每一圈都有回到起點、結尾 M5／M30、沒有中文、括號和 G28</div>'}
    <div class="dlrow"><button class="b" data-ncsim="${i}">▶ 模擬</button><button class="b sm" data-ncx="${i}">✕</button></div></div>`).join('');
  $$('[data-ncsim]', box).forEach(b => b.onclick = () => { const j = S.ncChecks[+b.dataset.ncsim]; simulate('mem', j.ref, j.name) });
  $$('[data-ncx]', box).forEach(b => b.onclick = () => { S.ncChecks.splice(+b.dataset.ncx, 1); drawNcChecks() });
}

function drawParts() {
  const box = $('#parts'), ok = S.parts.filter(p => !p.err && !p.busy);
  $('#drop').classList.toggle('small', S.parts.length > 0); $('#drop').hidden = S.parts.length > 0; $('#lhead').hidden = !S.parts.length;
  $('#pcount').textContent = S.parts.length ? `${ok.length} 個，每套 ${ok.reduce((a, p) => a + p.qty, 0)} 顆` : '';
  const Ts = [...new Set(ok.filter(p => p.thickness > 0).map(p => p.thickness))];
  box.innerHTML = (S.asm.length ? `<div class="asmbar">${S.asm.map((A, i) => `<button class="b sm" data-asm="${i}">🧩 ${esc(A.name.replace(/\.(step|stp)$/i, ''))}：選零件／數量</button>`).join('')}</div>` : '') + (Ts.length > 1 ? `<div class="msg i">ℹ 有 ${Ts.length} 種板厚（${Ts.sort((a, b) => a - b).join('、')} mm），會分開排、各自出 NC</div>` : '') + S.parts.map((p, i) => {
    if (p.busy) return `<div class="pcard busy"><div class="nm"><b>⏳ ${esc(p.name)}</b></div><small>讀取中…</small></div>`;
    if (p.err) return `<div class="pcard err"><div class="nm"><b>${esc(p.name)}</b><button class="b sm" data-rm="${i}">✕</button></div><small style="color:var(--bad)">❌ ${esc(p.err)}</small></div>`;
    const [x0, y0, x1, y1] = p.bbox;
    return `<div class="pcard"><div class="pv" data-ed="${i}" title="${p.dxf ? '🎯 選區域' : '🧊 換底面'}">${outlineSvg(p, 240, 120)}</div>
      <div class="body"><div class="nm"><b title="${esc(p.name)}">${esc(p.name)}</b><button class="b sm" data-ed="${i}">${p.dxf ? '🎯 區域' : '🧊 底面'}</button><button class="b sm" data-rm="${i}" title="拿掉">✕</button></div>
      <small>${(x1 - x0).toFixed(2)} × ${(y1 - y0).toFixed(2)}　厚 ${p.thickness > 0 ? p.thickness : '＝板材'}　孔 ${p.holes}${p.pockets.length ? '　槽 ' + pkSum(p.pockets) : ''}</small>
      ${(p.ask || []).map(w => `<span class="pill w">❓ ${esc(w)}</span>`).join('')}${(p.warnings || []).filter(w => !w.startsWith('ℹ')).map(w => `<span class="pill w">${esc(w)}</span>`).join('')}
      <div class="ctl"><span class="qty"><button data-dq="${i}" data-d="-1">−</button><input data-q="${i}" inputmode="numeric" value="${p.qty}"><button data-dq="${i}" data-d="1">＋</button></span><span class="mut" style="font-size:12px">每套</span>
</div></div></div>` }).join('');
  $$('[data-q]', box).forEach(e => e.oninput = () => { S.parts[+e.dataset.q].qty = Math.max(0, parseInt(e.value) || 0); drawCount(); schedule() });
  $$('[data-q]', box).forEach(e => e.onwheel = ev => { ev.preventDefault(); const p = S.parts[+e.dataset.q]; p.qty = Math.max(0, p.qty + (ev.deltaY < 0 ? 1 : -1)); e.value = p.qty; drawCount(); schedule() });
  $$('[data-dq]', box).forEach(e => e.onclick = () => { const p = S.parts[+e.dataset.dq]; p.qty = Math.max(0, p.qty + +e.dataset.d); $(`[data-q="${e.dataset.dq}"]`).value = p.qty; drawCount(); schedule() });
  $$('[data-rm]', box).forEach(e => e.onclick = () => { const p = S.parts.splice(+e.dataset.rm, 1)[0]; const A = p && S.asm.find(A => A.parts.includes(p));
    if (A) A.sel[p.id] = Object.assign(A.sel[p.id] || {}, { on: false }); else if (p && !p.err) ENG.call('remove', { ids: [p.id] }); drawParts() });
  $$('[data-asm]', box).forEach(e => e.onclick = () => asmView(S.asm[+e.dataset.asm], asmApply));
  $$('[data-ed]', box).forEach(e => e.onclick = () => { const p = S.parts[+e.dataset.ed]; p.dxf ? dxfEdit(p.fid) : view3d(p) });
  schedule();
}
function drawCount() { const ok = S.parts.filter(p => !p.err && !p.busy); $('#pcount').textContent = `${ok.length} 個，每套 ${ok.reduce((a, p) => a + p.qty, 0)} 顆` }

/* ------------------------------------------------------------ 自動排版＋出 NC（結果先放記憶體，按下載才給檔） */
let schedT = 0, runN = 0;
/* 不自動算：有改東西就標「要重算」，按 ⚙ 生成 NC 才跑 */
function schedule() { S.dirty = true; const b = $('#goNC'); if (b) b.classList.add('go'); const r = $('#res'); if (S.res && r) { r.classList.add('stale'); status('設定或零件有改 → 按「⚙ 生成 NC」重算') } }
async function run() {
  if (!S.form) return;                 // 計算核心還在載入
  const f = S.form, ok = S.parts.filter(p => !p.err && !p.busy && p.qty > 0);
  if (!ok.length) { S.res = null; $('#res').innerHTML = S.parts.length ? '' : intro(); status(''); return }
  const L = num(f.L), W = num(f.W), T = num(f.T);
  if (!(L > 0 && W > 0 && T > 0)) { status('填好板材的長、寬、厚'); $('#res').innerHTML = ''; return }
  const tl = curTool(); let sp = num(f.spacing);
  const my = ++runN, t0 = Date.now(); status('⏳ 排版、算刀路中…');
  const j = await ENG.call('run', { parts: ok.map(p => ({ id: p.id, qty: p.qty, rot90: true })), sheet: { L, W, T }, tool: tl.id, tools: S.cfg.tools, mat: curMat(), mat_name: f.mat,
    cam: S.cfg.cam, spacing: isFinite(sp) ? sp : 3, margin: num(f.margin) || 0, sets: f.sets, free_rot: f.rot !== '90', tsize: f.tsize || {}, cam: { pocket: f.pocket || 'offset', order: f.order === 'layer' ? 'layer' : 'feature' }, trim: { mode: f.trim === 'none' ? 'none' : 'auto' } });
  if (my !== runN) return;
  if (!j.ok) { status(''); $('#res').innerHTML = `<div class="msg e">❌ ${esc(j.message)}</div>`; return }
  const first = !S.res; S.res = j; S.dirty = false; $('#res').classList.remove('stale'); const gb = $('#goNC'); if (gb) gb.classList.remove('go'); drawRes(); status(`✅ ${((Date.now() - t0) / 1000).toFixed(1)} 秒算好`);
  if (first && innerWidth < 860) setTimeout(() => $('#status').scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);   // 手機：第一次算好捲到結果
}
function status(t) { $('#status').textContent = t }
function intro() { return `<div class="card mut" style="font-size:13.5px;line-height:1.8"><b style="color:var(--tx2)">怎麼用</b><br>1. 把 SolidWorks 轉出的 STEP（或 DXF）拖到左邊，可以一次很多個<br>2. 填板材長、寬（厚度會自動帶）<br>3. 按「⚙ 生成 NC」排版、算刀路 → 看模擬 → 下載 NC＋JPG<br><span style="font-size:12px">檔案不會上傳，全部在這台裝置上算。</span></div>` }

function drawRes() {
  const j = S.res, r = j.result, box = $('#res');
  const total = r.sheets.reduce((a, s) => a + s.count, 0), probs = r.sheets.flatMap(s => s.stats.problems.map(p => `第 ${s.index} 片：${p}`));
  let h = `<div class="card"><div class="sum"><div><small>板材</small><b>${r.sheets.length}</b> 片</div><div><small>零件</small><b>${total}</b> 個</div><div><small>總時間</small><b>${fmtT(r.total_time_s)}</b></div>
      ${r.sheets.length > 1 ? '<span style="flex:1"></span><button class="b acc" id="dlAll">⬇ 全部下載（NC＋JPG）</button>' : ''}</div>
    ${r.unfit ? `<div class="msg w">⚠ 有 ${r.unfit} 個零件比板子還大，放不下</div>` : ''}
    ${r.cap && r.sheets.length === 1 && total < r.cap ? `<div class="msg i">💡 這片還能多放 ${r.cap - total} 個 <button class="b sm" id="fillCap">改成 ${r.cap} 個</button></div>` : ''}
    ${(() => { const info = r.warnings.filter(w => /^ℹ|^【[^】]*】ℹ/.test(w) && !/不同板厚分開排|排法/.test(w)), main = r.warnings.filter(w => !info.includes(w));
      return main.map(w => `<div class="msg ${w.startsWith('⛔') ? 'e' : /：?ℹ/.test(w) ? 'i' : 'w'}">${esc(w)}</div>`).join('') + (info.length ? `<details class="info"><summary class="mut">ℹ 其他提示（${info.length}）</summary>${info.map(w => `<div class="msg i">${esc(w)}</div>`).join('')}</details>` : '') })()}${r.suggest ? `<div class="msg i">💡 每層上限 ${j.mat.step} → 分 ${r.suggest.now_layers} 刀（每刀 ${r.suggest.now_each}）。改成 <b>${r.suggest.new_step}</b> → 只要 ${r.suggest.new_layers} 刀，切削時間少約 ${r.suggest.saving_pct}%（每層變深，建議進給降到約 ${r.suggest.feed_hint}）。 <button class="b sm" id="sugGo">改用 ${r.suggest.new_step} 重算</button></div>` : ''}
    ${probs.map(p => `<div class="msg e">❌ ${esc(p)}（檔名加了 _CHECK，先不要上機）</div>`).join('')}
    ${!probs.length && r.sheets.length ? '<div class="msg ok">✅ 檢查過：每一圈都有回到起點、圓弧都對、結尾 Z25／M5／M30、沒有中文和 G28</div>' : ''}
    ${r.sheets.length > 1 ? `<div class="mut" style="font-size:12.5px;margin:8px 0 2px">全部加起來</div>${stepRows(r.sheets.flatMap(x => x.stats.steps))}` : ''}
    <div class="tips">上機：校平台面後，零點往上扣「板厚＋布膠 0.3」（2 mm 板扣 2.3）。空跑：刀夾著，零點再多扣 20。</div></div>`;
  h += r.sheets.length ? viewBar() + '<div class="sheets">' : '';
  for (const s of r.sheets) {
    h += `<div class="card sheet"><div class="row" style="justify-content:space-between"><h2 style="margin:0">第 ${s.index} 片${s.tlabel ? `　<span class="tg">${s.tlabel}</span>` : ''}${s.L ? `　<span class="mut" style="font-size:13px" title="拖排版圖右上角的紅點可以改">板 ${+s.L.toFixed(1)}×${+s.W.toFixed(1)}</span>` : ''}　<button class="b sm lk${sheetLocked(s, j.sheet) ? ' on' : ''}" data-lk="${s.index - 1}" title="鎖定這片：大小固定，改後面的片不會動到它">${sheetLocked(s, j.sheet) ? '🔒 已鎖定' : '🔓 鎖定'}</button>　<span class="mut" style="font-size:13px">${s.count} 個${s.trim ? `，✂ ${esc(s.trim.kind)}${s.trim.left ? `，剩 ${s.trim.left[0]} × ${s.trim.left[1]}` : ''}` : ''}</span></h2><span class="mut">⏱ ${fmtT(s.stats.time_s)}</span></div>
      <div style="margin:8px 0">${sheetSvg(s, j.sheet)}</div>
      <div class="mut" style="font-size:12.5px">📄 ${esc(s.file)}　刀路範圍 X ${s.range[0]}～${s.range[2]}、Y ${s.range[1]}～${s.range[3]}</div>
      ${stepRows(s.stats.steps)}
      <div class="dlrow"><button class="b" data-sim="${s.index - 1}">▶ 模擬</button><button class="b" data-er="${s.index - 1}">✏ 編輯範圍</button><button class="b acc" data-dl="${s.index - 1}">⬇ NC＋JPG</button><button class="b sm" data-nc="${s.index - 1}">只要 NC</button></div></div>`;
  }
  if (r.sheets.length) h += '</div>';
  box.innerHTML = h;
  bindViewBar(drawRes); $$('.sheet svg', box).forEach(svgNav);
  $$('.sheet svg', box).forEach(sv => sheetResize(sv, (T, L, W, el) => { setSheetSize(S.form, T, +(el.querySelector('.rh') || { dataset: {} }).dataset.gi || 0, L, W); countdown(el.closest('.sheet'), run) }));
  $$('[data-lk]').forEach(b => b.onclick = () => { const s = r.sheets[+b.dataset.lk], f = S.form, k = sheetKey(s, j.sheet); f.tlock = Object.assign({}, f.tlock);
    if (f.tlock[k]) delete f.tlock[k]; else { f.tlock[k] = true; if (s.L) setSheetSize(f, s.T || j.sheet.T, s.gi || 0, s.L, s.W) }   // 鎖定：把現在的大小記下來，之後不管改別片都不會動到它
    drawRes() });
  const setSize = (T, L, W) => { const f = S.form; f.tsize = Object.assign({}, f.tsize); if (L) f.tsize[T] = [L, W]; else delete f.tsize[T] };
  $$('[data-er]', box || document).forEach(b => b.onclick = () => { const k = +b.dataset.er, s = r.sheets[k]; if (sheetLocked(s, j.sheet)) return toast('🔒 這片已鎖定，先解鎖才能改'); editRange(s, j.sheet, (T, L, W) => { setSheetSize(S.form, T, s.gi || 0, L, W); const c = $$('.sheet')[k]; c.scrollIntoView({ block: 'center' }); countdown(c, run) }) });
  $$('.sheet svg', box).forEach(sv => { sv.style.cursor = 'grab'; sv.onclick = () => { if (sv._moved > 4 || sv.dataset.zoomed) return; modal(`<h2>第 ${sv.dataset.sheet} 片${(r.sheets[sv.dataset.sheet - 1] || {}).tlabel ? '　' + r.sheets[sv.dataset.sheet - 1].tlabel : ''}</h2><div class="sheet">${sv.outerHTML}</div>`, true); const big = $('#mbox svg'); big.style.cursor = ''; big.onclick = null } });
  $$('[data-sim]', box).forEach(b => b.onclick = () => simulate('mem', `${j.id}/${b.dataset.sim}`, r.sheets[+b.dataset.sim].file));
  $$('[data-dl]', box).forEach(b => b.onclick = () => download(+b.dataset.dl, true));
  $$('[data-nc]', box).forEach(b => b.onclick = () => download(+b.dataset.nc, false));
  if ($('#dlAll')) $('#dlAll').onclick = downloadAll;
  if ($('#sugGo')) $('#sugGo').onclick = () => { S.form.matOv = Object.assign(S.form.matOv || {}, { step: r.suggest.new_step, feed: r.suggest.feed_hint }); drawSet(); run() };
  if ($('#fillCap')) $('#fillCap').onclick = () => { const ok = S.parts.filter(p => !p.err && !p.busy && p.qty > 0); if (ok.length !== 1) return;
    ok[0].qty = Math.floor(r.cap / Math.max(1, S.form.sets)); drawParts(); run() };
}

/* ------------------------------------------------------------ 下載 */
async function ncOf(i) { const r = await ENG.call('nc', { ref: `${S.res.id}/${i}` }); if (!r.ok) throw new Error(r.message); return r }
function saveBlob(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove() }, 2000) }
const dataUrlBytes = u => { const b = atob(u.split(',')[1]); const a = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) a[i] = b.charCodeAt(i); return a };
async function download(i, withJpg) {
  try {
    const r = await ncOf(i); saveBlob(new Blob([r.nc], { type: 'text/plain' }), r.name);
    if (withJpg) { const u = await sheetJpg(i); if (u) setTimeout(() => saveBlob(new Blob([dataUrlBytes(u)], { type: 'image/jpeg' }), r.name.replace(/\.NC$/i, '.jpg')), 400) }
    toast('⬇ ' + r.name + (withJpg ? '＋JPG' : ''));
  } catch (e) { toast('❌ ' + e.message, 5000) }
}
async function downloadAll() {
  try {
    const files = [];
    for (let i = 0; i < S.res.result.sheets.length; i++) {
      const r = await ncOf(i); files.push([r.name, new TextEncoder().encode(r.nc)]);
      const u = await sheetJpg(i); if (u) files.push([r.name.replace(/\.NC$/i, '.jpg'), dataUrlBytes(u)]);
    }
    const base = files[0][0].replace(/_S1(_CHECK)?\.NC$/i, '');
    saveBlob(makeZip(files), base + '.zip'); toast(`⬇ ${files.length} 個檔案（zip）`);
  } catch (e) { toast('❌ ' + e.message, 5000) }
}
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0 } return t })();
function crc32(b) { let c = 0xFFFFFFFF; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0 }
function makeZip(files) {   // 不壓縮的 zip（檔名英數字）
  const parts = [], cen = []; let off = 0;
  for (const [name, data] of files) {
    const nm = new TextEncoder().encode(name), crc = crc32(data);
    const h = new DataView(new ArrayBuffer(30)); h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x800, true); h.setUint32(14, crc, true); h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, nm.length, true);
    parts.push(h, nm, data);
    const c = new DataView(new ArrayBuffer(46)); c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x800, true); c.setUint32(16, crc, true); c.setUint32(20, data.length, true); c.setUint32(24, data.length, true); c.setUint16(28, nm.length, true); c.setUint32(42, off, true);
    cen.push(c, nm); off += 30 + nm.length + data.length;
  }
  const size = cen.reduce((a, x) => a + (x.byteLength || x.length), 0);
  const e = new DataView(new ArrayBuffer(22)); e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, size, true); e.setUint32(16, off, true);
  return new Blob([...parts, ...cen, e], { type: 'application/zip' });
}

/* ------------------------------------------------------------ 啟動 */
async function boot() {
  const drop = $('#drop'), fi = $('#fi');
  { const sp = $('#split'), wr = $('#wrap'), setW = w => { w = Math.max(240, Math.min(innerWidth * 0.7, w)); wr.style.setProperty('--lw', w + 'px'); return w };   // 左右欄寬度：拖曳中間那條
    const saved = LS.get('leftW', 0); if (saved) setW(saved);
    sp.onpointerdown = e => { e.preventDefault(); sp.setPointerCapture(e.pointerId); sp.classList.add('on'); const x0 = e.clientX, w0 = $('#left').getBoundingClientRect().width;
      sp.onpointermove = ev => setW(w0 + ev.clientX - x0);
      sp.onpointerup = ev => { sp.onpointermove = null; sp.classList.remove('on'); LS.set('leftW', setW(w0 + ev.clientX - x0)) } };
    sp.ondblclick = () => { wr.style.removeProperty('--lw'); LS.set('leftW', 0) } }
  drop.onclick = () => fi.click(); $('#impBtn').onclick = () => fi.click();
  const DEMOS = [['AO01A-20250106.STEP', 'AO01A 無人機機架（組合件，4／8 mm）'], ['AN01-bakelite-plates-20261231.STEP', 'AN01 電木板（7 片，2／4 mm，有沉頭、馬達座狹長槽）']];
  const loadDemo = async f => { const b = $('#demoBtn'); b.disabled = true; try { const r = await fetch('demo/' + f); if (!r.ok) throw new Error(r.status); await addFiles([new File([await r.blob()], f)]) } catch (e) { toast('❌ 測試檔讀不到') } b.disabled = false };
  $('#demoBtn').onclick = () => modal(`<h2>🧪 測試檔</h2><div class="demos">${DEMOS.map(([f, t], i) => `<button class="b" data-demo="${i}">${esc(t)}</button>`).join('')}</div>`);
  document.addEventListener('click', e => { const b = e.target.closest('[data-demo]'); if (!b) return; closeModal(); loadDemo(DEMOS[+b.dataset.demo][0]) });
  fi.onchange = () => { addFiles(fi.files); fi.value = '' };
  $('#clrAll').onclick = () => { if (!confirm('全部零件清掉？')) return; ENG.call('remove', { ids: S.parts.filter(p => !p.err).map(p => p.id).concat(S.asm.flatMap(A => A.parts.map(p => p.id))) }); S.parts = []; S.asm = []; drawParts() };
  addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('hot') });
  addEventListener('dragleave', e => { if (!e.relatedTarget) drop.classList.remove('hot') });
  addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('hot'); if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files) });
  addEventListener('keydown', e => { if (e.key === 'Escape' && !$('#modal').hidden) closeModal() });
  $('#res').innerHTML = intro();
  ENG.start().catch(e => engPill('❌ ' + (e.message || e), true));
  const t = setInterval(() => { const e = $('#eng'); if (e.textContent.startsWith('⏳')) e.title = Math.round((Date.now() - ENG.t0) / 1000) + ' 秒' }, 1000);
  try {
    const d = await ENG.call('defaults');
    S.form = loadForm(d); drawSet(); engPill('✅ 就緒');
    await sessRestore(); clearInterval(t); setTimeout(() => { $('#eng').textContent = ''; $('#eng').hidden = true }, 2500);
  } catch (e) { engPill('❌ 計算核心載入失敗，點這裡重試', true) }
  let gone = false;     // pagehide 之後的 hidden 不要蓋掉「unload」
  addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden' && !gone) sessSave('hide') });
  addEventListener('pagehide', () => { gone = true; sessSave('unload') });
  addEventListener('pageshow', e => { if (e.persisted) gone = false });
  if ('serviceWorker' in navigator && location.protocol === 'https:') navigator.serviceWorker.register('sw.js').catch(() => { });
}
boot();
