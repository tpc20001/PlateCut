'use strict';
/* PlateCut 畫面（電腦、手機、平板同一套；功能全部一樣） */
const S = { asm: [], page: LS.get('page', 'work'), cfg: null, parts: [], res: null, devices: null, trim: 'auto', draw: {}, local: true, last: null };
/* 共用視窗（shared.js）跟伺服器拿資料的轉接 */
const PCX = { dxfView: fid => api('/api/dxf?fid=' + fid), dxfSet: (fid, status) => api('/api/dxf', { json: { fid, status } }),
  sim: (box, name) => api(`/api/sim?box=${box}&name=${encodeURIComponent(name)}`), orient: (id, axis, flip) => api('/api/orient', { json: { id, axis, flip } }) };

async function api(path, opt = {}) {
  const h = Object.assign({}, opt.headers || {}); const tk = LS.get('tok', '');
  if (tk) h['X-PC-Token'] = tk;
  let body = opt.body;
  if (opt.json !== undefined) { body = JSON.stringify(opt.json); h['Content-Type'] = 'application/json' }
  let r;
  try { r = await fetch(path, { method: opt.method || (body ? 'POST' : 'GET'), headers: h, body }) }
  catch (e) { return { ok: false, message: '連不到電腦上的 PlateCut（電腦有開嗎？Tailscale 有連嗎？）' } }
  if (r.status === 401) { const j = await r.json().catch(() => ({})); if (j.login) { showLogin(); return { ok: false, message: '請先輸入 PIN' } } }
  return r.json().catch(() => ({ ok: false, message: 'HTTP ' + r.status }));
}

/* ------------------------------------------------------------ 登入（手機） */
function showLogin() {
  $('#main').innerHTML = `<div class="login card"><h1>🔒 PlateCut</h1><p class="mut">輸入電腦上設定的 PIN</p>
  <input id="pin" type="password" inputmode="numeric" autocomplete="current-password"><button class="b acc big" id="go" style="width:100%">登入</button><p id="lm" class="mut"></p></div>`;
  const go = async () => { const j = await api('/api/login', { json: { pin: $('#pin').value } }); if (j.ok) { LS.set('tok', j.token); boot() } else $('#lm').textContent = j.message };
  $('#go').onclick = go; $('#pin').onkeydown = e => { if (e.key === 'Enter') go() }; $('#pin').focus();
}

/* ------------------------------------------------------------ 開始 */
async function boot() {
  const j = await api('/api/state'); if (!j.ok) { if (!$('.login')) $('#main').innerHTML = `<div class="msg e">${esc(j.message)}</div>`; return }
  S.cfg = j.cfg; S.local = j.local; S.boxes = j.boxes; S.ver = j.version; S.dev = j.device;
  $('#who').innerHTML = `💻 ${esc(j.device)}<br>${esc(S.cfg.device.role || '')}`;
  const L = S.cfg.last || {}; S.trim = LS.get('trim', 'auto');
  S.form = S.form || { tool: L.tool, mat: L.mat, spacing: L.spacing, margin: L.margin, rot: L.allow_rotate !== false, sets: L.sets || 1, L: 380, W: 300, T: '' };
  nav(S.page);
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => { });
  if (!boot.upd) { boot.upd = 1; setTimeout(async () => { const s = await api('/api/upd'); if (s.ok && s.state === 'new') toast(`🆕 有新版 V${s.latest}：⚙ 設定 → 版本與更新`, 8000) }, 25000) }
}
$$('#nav button').forEach(b => b.onclick = () => nav(b.dataset.p));
function nav(p) { S.page = p; LS.set('page', p); $$('#nav button').forEach(b => b.classList.toggle('on', b.dataset.p === p)); ({ work: pWork, files: pFiles, set: pSet, help: pHelp })[p]() }

/* ------------------------------------------------------------ 加工頁 */
function curMat() {
  const f = S.form, key = `${f.tool}|${f.mat}`; const p = (S.cfg.presets || {})[key] || { rpm: 24000, feed: 600, plunge: 200, step: .5 };
  return Object.assign({}, p, f.ov && f.ov.key === key ? f.ov.v : {});
}
function pWork() {
  const f = S.form, tools = S.cfg.tools, mats = S.cfg.materials, m = curMat();
  $('#main').innerHTML = `<h1>🛠 加工</h1>
  <div class="card"><div class="drop" id="drop"><b>📥 把 STEP／DXF 拖進來</b>或點這裡選檔案（可以一次很多個）<input id="fi" type="file" accept=".step,.stp,.STEP,.STP,.dxf,.DXF" multiple hidden></div>
    <div class="row" style="margin-top:8px;justify-content:flex-end"><button class="b sm" id="demoBtn" title="用範例檔試試看">🧪 測試檔</button></div>
    <div class="parts" id="parts"></div>
    <div class="row" style="margin-top:10px" id="setsRow"></div></div>
  <div class="card"><h2>📐 板材（每次都要填）</h2><div class="row">
    <label class="f">長 X（mm）<input id="sL" inputmode="decimal" value="${esc(f.L)}" placeholder="例 300"></label>
    <label class="f">寬 Y（mm）<input id="sW" inputmode="decimal" value="${esc(f.W)}" placeholder="例 80"></label>
    <label class="f">厚（mm）<input id="sT" class="lk" data-lg="t" inputmode="decimal" value="${esc(f.T)}" placeholder="自動" ${f.T ? 'readonly' : ''}></label><button class="b sm lkb" data-lg="t" title="解鎖／鎖住板厚">${f.T ? '🔒' : '🔓'}</button>
    <label class="ck"><input type="checkbox" id="sFree" ${f.free !== false ? 'checked' : ''}>⟳ 自由旋轉（盡量塞）</label></div>
    <div class="sec">挖槽方式</div>${pkPicker(f.pocket)}
    <div class="sec">切削順序</div><div class="seg" id="fOrd"><button data-o="feature" class="${f.order !== 'layer' ? 'on' : ''}">一個一個切到底</button><button data-o="layer" class="${f.order === 'layer' ? 'on' : ''}">一層一層</button></div><div class="row">
    <span class="mut" style="font-size:12.5px">零點：左下角；Z0＝零件頂面</span></div></div>
  <div class="card"><h2>🔧 刀具與材料</h2><div class="row">
    <label class="f">刀具<select id="tool">${tools.map(t => `<option value="${esc(t.id)}" ${t.id === f.tool ? 'selected' : ''}>${esc(t.id)} ${esc(t.name)}（Ø${t.dia}）</option>`).join('')}</select></label>
    <label class="f">材料<select id="mat">${mats.map(x => `<option ${x === f.mat ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label></div>
    <div class="row" style="margin-top:8px">
    <label class="f">轉速<input id="m_rpm" class="lk" data-lg="m" readonly inputmode="numeric" value="${m.rpm}" style="width:96px"></label>
    <label class="f">進給<input id="m_feed" class="lk" data-lg="m" readonly inputmode="decimal" value="${m.feed}" style="width:86px"></label>
    <label class="f">下刀<input id="m_plunge" class="lk" data-lg="m" readonly inputmode="decimal" value="${m.plunge}" style="width:86px"></label>
    <label class="f">每層最多<input id="m_step" class="lk" data-lg="m" readonly inputmode="decimal" value="${m.step}" style="width:86px"></label>
    <button class="b sm lkb" data-lg="m" title="解鎖／鎖住參數（也可以在欄位上按右鍵或點兩下）">🔒</button>
    <button class="b sm" id="savePre" title="存成這支刀＋這個材料的預設">💾 存成預設</button></div>
    <div class="row" style="margin-top:8px">
    <label class="f">零件間距<input id="sp" inputmode="decimal" value="${f.spacing}" style="width:80px"></label>
    <label class="f">離板邊<input id="mg" inputmode="decimal" value="${f.margin}" style="width:80px"></label>
    <label class="f" style="flex-direction:row;align-items:center;gap:6px;margin-top:16px"><input type="checkbox" id="rot" ${f.rot ? 'checked' : ''}>可以轉 90° 排</label></div></div>
  <div class="card"><h2>✂ 裁板外框</h2><div class="seg" id="trimSeg">
    <button data-v="none">不要</button><button data-v="auto">自動（X／Y 直線，最多彎 2 次）</button><button data-v="manual">我自己畫</button></div>
    <p class="mut" style="margin:8px 0 0;font-size:12.5px">零件都切完後，沿 X／Y 直線把用掉的那塊切下來，剩下的板子保持方正。手畫：算完後在排版圖上點幾個點，程式會自動貼近零件拉直。</p></div>
  <div class="row"><button class="b acc big" id="run">⚙ 算刀路、出 NC</button><span id="runMsg" class="mut"></span></div>
  <div id="res" style="margin-top:14px"></div>`;
  const drop = $('#drop'), fi = $('#fi');
  drop.onclick = () => fi.click(); fi.onchange = () => upload([...fi.files]);
  $('#demoBtn').onclick = () => demoPick(async f => { const b = $('#demoBtn'); if (b) b.disabled = true;
    try { const r = await fetch('/api/demo?name=' + encodeURIComponent(f), { headers: { 'X-PC-Token': LS.get('tok', '') } }); if (!r.ok) throw new Error(r.status); await upload([new File([await r.blob()], f)]) } catch (e) { toast('❌ 測試檔讀不到', 4000) }
    const b2 = $('#demoBtn'); if (b2) b2.disabled = false });
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('hot') }; drop.ondragleave = () => drop.classList.remove('hot');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('hot'); upload([...e.dataTransfer.files]) };
  for (const [id, k] of [['sL', 'L'], ['sW', 'W'], ['sT', 'T'], ['sp', 'spacing'], ['mg', 'margin']]) $('#' + id).oninput = e => { f[k] = e.target.value; needMark() };
  $('#sFree').onchange = e => { f.free = e.target.checked };
  $$('#fOrd button').forEach(b => b.onclick = () => { f.order = b.dataset.o; $$('#fOrd button').forEach(x => x.classList.toggle('on', x === b)) });
  $$('#fPk button').forEach(b => b.onclick = () => { f.pocket = b.dataset.pk; $$('#fPk button').forEach(x => x.classList.toggle('on', x === b)) });
  $('#rot').onchange = e => f.rot = e.target.checked;
  $('#tool').onchange = e => { f.tool = e.target.value; f.ov = null; pWork() };
  $('#mat').onchange = e => { f.mat = e.target.value; f.ov = null; pWork() };
  for (const k of ['rpm', 'feed', 'plunge', 'step']) $('#m_' + k).oninput = () => { f.ov = { key: `${f.tool}|${f.mat}`, v: readMat() } };
  $('#savePre').onclick = async () => { const P = Object.assign({}, S.cfg.presets); P[`${f.tool}|${f.mat}`] = readMat(); const j = await api('/api/settings', { json: { presets: P } }); if (j.ok) { S.cfg = j.cfg; f.ov = null; toast(`💾 已存：${f.tool} × ${f.mat}`) } else toast(j.message) };
  $$('#trimSeg button').forEach(b => { b.classList.toggle('on', b.dataset.v === S.trim); b.onclick = () => { S.trim = b.dataset.v; LS.set('trim', S.trim); $$('#trimSeg button').forEach(x => x.classList.toggle('on', x === b)); if (S.res) runJob() } });
  $('#run').onclick = () => runJob();
  // 🔒 轉速／進給／下刀／每層、板厚：預設鎖住，避免誤觸；按 🔒、右鍵或點兩下才解鎖
  const lockSet = (g, lock) => { $$(`input.lk[data-lg="${g}"]`).forEach(i => i.readOnly = lock); $$(`.lkb[data-lg="${g}"]`).forEach(b => b.textContent = lock ? '🔒' : '🔓') };
  $$('.lkb').forEach(b => b.onclick = () => { const g = b.dataset.lg, locked = b.textContent === '🔒'; lockSet(g, !locked); if (locked) { const i = $(`input.lk[data-lg="${g}"]`); if (i) i.focus() } });
  $$('input.lk').forEach(i => { const un = e => { if (!i.readOnly) return; e.preventDefault(); lockSet(i.dataset.lg, false); i.focus(); i.select(); toast('🔓 已解鎖，可以修改') };
    i.oncontextmenu = un; i.ondblclick = un; i.onclick = () => { if (i.readOnly) toast('🔒 鎖住了：按旁邊的 🔒、右鍵或點兩下解鎖', 2500) } });
  drawParts(); needMark(); if (S.res) drawRes();
}
function readMat() { const o = {}; for (const k of ['rpm', 'feed', 'plunge', 'step']) o[k] = num($('#m_' + k).value); return o }
function needMark() {
  for (const id of ['sL', 'sW']) $('#' + id).classList.toggle('need', !(num($('#' + id).value) > 0));
  const tl = (S.cfg.tools || []).find(x => x.id === S.form.tool), sp = $('#sp');
  if (sp && tl) { const bad = num(sp.value) < tl.dia; sp.classList.toggle('need', bad); sp.title = bad ? `間距不能小於刀徑 ${tl.dia}（建議 ≥ ${(tl.dia + 0.3).toFixed(2)}）` : '' }
}

async function upload(files) {
  files = files.filter(f => /\.(step|stp|dxf)$/i.test(f.name)); if (!files.length) return toast('只收 .STEP／.STP／.DXF 檔'); let firstDxf = null;
  for (const file of files) {
    toast(`讀取 ${file.name}…`, 8000);
    const j = await api('/api/step', { method: 'POST', body: await file.arrayBuffer(), headers: { 'X-Filename': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' } });
    if (!j.ok) { toast('❌ ' + j.message, 6000); continue }
    for (const p of j.parts) p.qty = p.qty || 1;
    if (asmIs(j)) { const A = { fid: j.parts[0].fid, name: file.name, parts: j.parts, sel: {} }; S.asm.push(A); setTimeout(() => asmView(A, asmApply), 200) }
    else for (const p of j.parts) S.parts.push(p)
    toast(`✅ ${file.name}：${j.parts.length} 個零件`);
    if (j.dxf && !firstDxf) firstDxf = j.dxf;
    if (!asmIs(j) && j.parts.some(p => p.ask && p.ask.length)) setTimeout(() => view3d(j.parts.find(p => p.ask && p.ask.length)), 300);
  }
  const tp = S.parts.find(p => p.thickness > 0);
  const tq = tp || S.asm.flatMap(A => A.parts).find(p => p.thickness > 0);
  if (!S.form.T && tq) { S.form.T = tq.thickness; const t = $('#sT'); if (t) { t.value = S.form.T; t.readOnly = true; const b = $('.lkb[data-lg="t"]'); if (b) b.textContent = '🔒' } }
  drawParts();
  if (firstDxf) setTimeout(() => dxfEdit(firstDxf), 300);
}

function asmApply(A) {
  for (const p of A.parts) { const s = A.sel[p.id], k = S.parts.indexOf(p);
    if (s && s.on && s.qty > 0) { p.qty = s.qty; if (k < 0) S.parts.push(p) } else if (k >= 0) S.parts.splice(k, 1) }
  if (A.sets) { S.form.sets = A.sets; const e = $('#sSets') || $('[data-sets]'); if (e) e.value = A.sets }
  drawParts()
}
function drawParts() {
  const box = $('#parts'); if (!box) return;
  box.innerHTML = (S.asm.length ? `<div class="asmbar">${S.asm.map((A, i) => `<button class="b sm" data-asm="${i}">🧩 ${esc(A.name.replace(/\.(step|stp)$/i, ''))}：選零件／數量</button>`).join('')}</div>` : '') + S.parts.map((p, i) => { const [x0, y0, x1, y1] = p.bbox;
    return `<div class="part">${outlineSvg(p)}<div class="info"><b>${esc(p.name)}</b>
    <small>${(x1 - x0).toFixed(2)} × ${(y1 - y0).toFixed(2)}，厚 ${p.thickness > 0 ? p.thickness : '＝板材'}　孔 ${p.holes}${p.pockets.length ? '　槽 ' + pkSum(p.pockets) : ''}${p.flipped ? '　（已翻面）' : ''}</small>
    ${(p.ask || []).map(w => `<span class="pill w">❓ ${esc(w)}</span>`).join('')}${(p.warnings || []).map(w => `<span class="pill ${w.startsWith('ℹ') ? '' : 'w'}">${esc(w)}</span>`).join('')}</div>
    ${p.dxf ? `<button class="b sm" data-dx="${i}" title="點區域：保留／挖穿／挖槽">🎯 選區域</button>` : `<button class="b sm" data-v3="${i}" title="3D 看方向、選底面">🧊 方向</button>`}
    <label class="f" style="align-items:center">每套<input class="q" data-q="${i}" inputmode="numeric" value="${p.qty}"></label>
    <button class="b sm" data-rm="${i}" title="拿掉">✕</button></div>` }).join('') || (S.asm.length ? '' : '<p class="mut" style="margin:6px 2px 0">還沒有零件</p>');
  $$('[data-q]', box).forEach(e => e.oninput = () => { S.parts[+e.dataset.q].qty = Math.max(0, parseInt(e.value) || 0); setsRow() });
  $$('[data-rm]', box).forEach(e => e.onclick = () => { const p = S.parts.splice(+e.dataset.rm, 1)[0]; const A = p && S.asm.find(A => A.parts.includes(p)); if (A) A.sel[p.id] = Object.assign(A.sel[p.id] || {}, { on: false }); drawParts() });
  $$('[data-asm]', box).forEach(e => e.onclick = () => asmView(S.asm[+e.dataset.asm], asmApply));
  $$('[data-v3]', box).forEach(e => e.onclick = () => view3d(S.parts[+e.dataset.v3]));
  $$('[data-dx]', box).forEach(e => e.onclick = () => dxfEdit(S.parts[+e.dataset.dx].fid));
  setsRow();
}
function setsRow() {
  const r = $('#setsRow'); if (!r) return; const per = S.parts.reduce((a, p) => a + p.qty, 0);
  r.innerHTML = S.parts.length ? `<label class="f">套數<input id="sets" inputmode="numeric" value="${S.form.sets}" style="width:70px"></label><span class="mut">一套 ${per} 個 × ${S.form.sets} 套 ＝ <b style="color:var(--tx2)">${per * S.form.sets}</b> 個</span>
    <button class="b sm" id="clr">清空零件</button>` : '';
  if ($('#sets')) { $('#sets').oninput = e => { S.form.sets = Math.max(1, parseInt(e.target.value) || 1); const s = $('#setsRow .mut'); if (s) s.innerHTML = `一套 ${per} 個 × ${S.form.sets} 套 ＝ <b style="color:var(--tx2)">${per * S.form.sets}</b> 個` }; $('#clr').onclick = () => { S.parts = []; S.res = null; S.form.manual = {}; drawParts(); $('#res').innerHTML = '' } }
}

async function runJob(extra) {
  const f = S.form;
  if (!S.parts.length) return toast('先把 STEP／DXF 拖進來');
  const sheet = { L: num(f.L), W: num(f.W), T: num(f.T || (S.parts[0] || {}).thickness) };
  if (!(sheet.L > 0 && sheet.W > 0)) { needMark(); return toast('板材的長、寬要填') }
  const trim = { mode: S.trim };
  if (S.trim === 'manual') trim.paths = S.draw;
  const body = { parts: S.parts.map(p => ({ id: p.id, qty: p.qty, rot90: true })), sets: f.sets, free_rot: f.free !== false, tsize: f.tsize || {}, manual: f.manual || {}, cam: { pocket: f.pocket || 'offset', order: f.order === 'layer' ? 'layer' : 'feature' }, sheet, tool: f.tool, mat: f.mat, mat_override: readMatSafe(),
    spacing: num(f.spacing), margin: num(f.margin), allow_rotate: f.rot, trim };
  Object.assign(body, extra || {});
  const m = $('#runMsg'); if (m) m.textContent = '計算中…';
  const j = await api('/api/run', { json: body }); if (m) m.textContent = '';
  if (!j.ok) return toast('❌ ' + j.message, 5000);
  S.res = j; manAfter(j); drawRes(); setTimeout(() => $('#res').scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
}
function readMatSafe() { try { return readMat() } catch (e) { return {} } }

function drawRes() {
  const j = S.res, r = j.result, box = $('#res'); if (!box) return;
  const tot = r.sheets.reduce((a, s) => a + s.count, 0);
  const probs = r.sheets.flatMap(s => s.stats.problems.map(p => `第 ${s.index} 片：${p}`));
  let h = `<div class="card"><div class="kv"><div><small>板材</small><span class="big-num">${r.sheets.length}</span> 片</div>
    <div><small>零件</small><span class="big-num">${tot}</span> 個</div><div><small>總加工時間（估）</small><span class="big-num">${fmtT(r.total_time_s)}</span></div>
    <div><small>刀具／材料</small>${esc(j.tool.id)} Ø${j.tool.dia}　${esc(j.mat_name)}<br><span class="mut">S${j.mat.rpm}　F${j.mat.feed}　下刀 ${j.mat.plunge}　每層 ≤ ${j.mat.step}</span></div></div>
    ${probs.map(p => `<div class="msg e">⛔ ${esc(p)}（檔名有 _CHECK，先不要上機）</div>`).join('')}
    ${r.warnings.map(w => `<div class="msg ${w.includes('ℹ') ? 'i' : 'w'}">${esc(w)}</div>`).join('')}
    ${r.cap && r.sheets.length === 1 && tot < r.cap && S.parts.filter(p => p.qty > 0).length === 1 ? `<div class="msg i">💡 這片還能多放 ${r.cap - tot} 個 <button class="b sm" id="fillCap">改成 ${r.cap} 個</button></div>` : ''}
    ${r.suggest ? `<div class="msg i">💡 目前每層上限 ${j.mat.step} → 分 ${r.suggest.now_layers} 刀（每刀 ${r.suggest.now_each}）。改成 <b>${r.suggest.new_step}</b> → 只要 ${r.suggest.new_layers} 刀，切削時間少約 ${r.suggest.saving_pct}%（每層變深，建議進給降到約 ${r.suggest.feed_hint}）。
      <button class="b sm" id="sugGo">改用 ${r.suggest.new_step} 重算</button></div>` : ''}
    ${!probs.length && r.sheets.length ? '<div class="msg ok">✅ 檢查過：每一圈都有回到起點、圓弧都對、結尾 Z25／M5／M30、沒有中文和 G28</div>' : ''}</div>`;
  h += r.sheets.length ? viewBar() + '<div class="sheets">' : '';
  for (const s of r.sheets) {
    h += `<div class="card sheet"><div class="row" style="justify-content:space-between"><h2 style="margin:0">第 ${s.index} 片${s.tlabel ? `　<span class="tg">${s.tlabel}</span>` : ''}${s.L ? `　<span class="mut" style="font-size:13px" title="拖排版圖右上角的紅點可以改">板 ${+s.L.toFixed(1)}×${+s.W.toFixed(1)}</span>` : ''}　<button class="b sm lk${sheetLocked(s, j.sheet) ? ' on' : ''}" data-lk="${s.index - 1}" title="鎖定這片：大小固定，改後面的片不會動到它">${sheetLocked(s, j.sheet) ? '🔒 已鎖定' : '🔓 鎖定'}</button>　${manBtn(s)}　<span class="mut" style="font-size:13px">${s.count} 個，利用率 ${s.util}%${s.trim ? `，✂ ${esc(s.trim.kind)}${s.trim.left ? `，剩下 ${s.trim.left[0]} × ${s.trim.left[1]} 的方料` : ''}` : ''}</span></h2>
      <span class="mut">⏱ ${fmtT(s.stats.time_s)}</span></div>
      <div style="margin:8px 0">${sheetSvg(s, j.sheet)}</div>
      ${S.trim === 'manual' ? `<div class="row" style="margin-bottom:8px"><button class="b sm" data-draw="${s.index}">✏ 畫裁切線</button><button class="b sm" data-undo="${s.index}">↶ 退一點</button><button class="b sm acc" data-apply="${s.index}">✔ 套用（自動貼近拉直）</button><span class="mut" style="font-size:12.5px">從板邊外面開始點，只能水平／垂直，最後點到板邊外面</span></div>` : ''}
      <table class="t"><tr><th>步驟</th><th>類型</th><th class="r">深度</th><th class="r">每次下刀</th><th class="r">次數</th><th class="r">時間</th></tr>
      ${s.stats.steps.map((t, i) => `<tr><td>${i + 1}</td><td>${{ pocket: '挖槽', contour: '外形', trim: '✂ 裁板' }[t.kind]}${t.count > 1 ? ` ×${t.count}` : ''}</td><td class="n">-${t.depth}</td><td class="n">${t.each}</td><td class="n">${t.layers}</td><td class="n">${fmtT(t.time)}</td></tr>`).join('')}
      <tr><td colspan="5"><b>合計</b>　<span class="mut">刀路範圍 X ${s.range[0]}～${s.range[2]}、Y ${s.range[1]}～${s.range[3]}</span></td><td class="n"><b>${fmtT(s.stats.time_s)}</b></td></tr></table>
      <div class="row" style="margin-top:10px"><span>📄 <b data-saved="${s.index - 1}">${esc(s.saved || s.file)}</b> <span class="mut">${s.nc_lines} 行</span> <span class="pill ${s.saved ? 'ok' : ''}" data-savst="${s.index - 1}">${s.saved ? '✅ 已存檔＋JPG' : '未存檔'}</span></span></div>
      ${fileBtns('mem', `${j.id}/${s.index - 1}`)}</div>`;
  }
  if (r.sheets.length) h += '</div>';
  box.innerHTML = h;
  if ($('#fillCap')) $('#fillCap').onclick = () => { const p = S.parts.find(p => p.qty > 0); p.qty = Math.floor(r.cap / Math.max(1, S.form.sets || 1)); drawParts(); runJob() };
  if ($('#sugGo')) $('#sugGo').onclick = () => { const m = $('#m_step'); m.value = r.suggest.new_step; $('#m_feed').value = r.suggest.feed_hint; S.form.ov = { key: `${S.form.tool}|${S.form.mat}`, v: readMat() }; runJob() };
  bindFileBtns(box);
  $$('[data-draw]').forEach(b => b.onclick = () => { const k = b.dataset.draw; S.draw[k] = []; S.drawing = k; drawRes(); toast('在排版圖上點：從板子外面開始') });
  $$('[data-undo]').forEach(b => b.onclick = () => { const k = b.dataset.undo; (S.draw[k] || []).pop(); drawRes() });
  $$('[data-apply]').forEach(b => b.onclick = () => { S.drawing = null; runJob() });
  bindViewBar(drawRes); $$('svg[data-sheet]').forEach(svgNav);
  $$('svg[data-sheet]').forEach(sv => sheetResize(sv, (T, L, W, el) => { setSheetSize(S.form, T, +(el.querySelector('.rh') || { dataset: {} }).dataset.gi || 0, L, W); countdown(el.closest('.sheet'), runJob) }));
  $$('[data-mn]').forEach(b => b.onclick = () => { const s = r.sheets[+b.dataset.mn]; layoutEdit(j, s.T || j.sheet.T, manApply(runJob)) });
  $$('[data-lk]').forEach(b => b.onclick = () => { const s = r.sheets[+b.dataset.lk], f = S.form, k = sheetKey(s, j.sheet); f.tlock = Object.assign({}, f.tlock);
    if (f.tlock[k]) delete f.tlock[k]; else { f.tlock[k] = true; if (s.L) setSheetSize(f, s.T || j.sheet.T, s.gi || 0, s.L, s.W) }   // 鎖定：把現在的大小記下來，之後不管改別片都不會動到它
    drawRes() });
  const setSize = (T, L, W) => { const f = S.form; f.tsize = Object.assign({}, f.tsize); if (L) f.tsize[T] = [L, W]; else delete f.tsize[T] };
  $$('[data-er]', box || document).forEach(b => b.onclick = () => { const k = +b.dataset.er, s = r.sheets[k]; if (sheetLocked(s, j.sheet)) return toast('🔒 這片已鎖定，先解鎖才能改'); editRange(s, j.sheet, (T, L, W) => { setSheetSize(S.form, T, s.gi || 0, L, W); const c = $$('.sheet')[k]; c.scrollIntoView({ block: 'center' }); countdown(c, runJob) }) });
  $$('svg[data-sheet]').forEach(svg => svg.onpointerdown = e => {
    const k = svg.dataset.sheet; if (S.drawing !== k) return;
    const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; const q = pt.matrixTransform(svg.getScreenCTM().inverse());
    let x = q.x, y = -q.y; const P = S.draw[k] = S.draw[k] || [];
    if (P.length) { const a = P[P.length - 1]; if (Math.abs(x - a[0]) >= Math.abs(y - a[1])) y = a[1]; else x = a[0] }
    P.push([Math.round(x * 10) / 10, Math.round(y * 10) / 10]); drawRes();
  });
}

async function saveRes(ref) {
  const idx = +ref.split('/')[1], s = S.res && S.res.result.sheets[idx];
  if (s && s.saved) return s.saved;
  const jpg = await sheetJpg(idx);
  const r = await api('/api/save', { json: { ref, jpg } }); if (!r.ok) { toast('❌ ' + r.message, 5000); return null }
  if (s) s.saved = r.saved;
  const n = $(`[data-saved="${idx}"]`), st = $(`[data-savst="${idx}"]`); if (n) n.textContent = r.saved; if (st) { st.textContent = r.jpg ? '✅ 已存檔＋JPG' : '✅ 已存檔'; st.classList.add('ok') }
  toast(`💾 已存檔：${r.saved}${r.jpg ? '（＋' + r.jpg + '）' : ''}`, 4000); return r.saved;
}

/* ------------------------------------------------------------ 檔案按鈕（模擬、下載、隨身碟、傳到…） */
/* 還沒存檔的結果（box＝mem）是用「工作編號/第幾片」在找，檔名要另外拿：伺服器回的檔名 → 這一片的 NC 檔名 → 補 .NC */
function memName(ref) { const s = S.res && S.res.result.sheets[+String(ref).split('/')[1]]; return s ? (s.saved || s.file) : '' }
function dlName(r, box, name) {
  const m = /filename\*=UTF-8''([^;]+)/i.exec(r.headers.get('Content-Disposition') || ''); let fn = '';
  try { fn = m ? decodeURIComponent(m[1]) : '' } catch (e) { }
  fn = fn || (box === 'mem' ? memName(name) : name) || 'PlateCut';
  fn = fn.split(/[\\/]/).pop();
  return /\.[A-Za-z0-9]{1,6}$/.test(fn) ? fn : fn + '.NC';
}
function fileBtns(box, name) {
  return `<div class="row" style="margin-top:8px" data-fb="${esc(box)}" data-fn="${esc(name)}">
    ${box === 'mem' ? '<button class="b acc" data-a="save">💾 存檔</button>' : ''}<button class="b" data-a="sim">▶ 模擬</button>${box === 'mem' ? '' : '<button class="b" data-a="chk">🔎 檢查</button>'}<button class="b" data-a="dl">⬇ 下載</button>
    <button class="b" data-a="usb">💾 傳到隨身碟</button><button class="b" data-a="send">📤 傳到裝置…</button></div>`;
}
function bindFileBtns(root) {
  $$('[data-fb] button', root).forEach(b => b.onclick = async () => {
    const w = b.closest('[data-fb]'); let box = w.dataset.fb, name = w.dataset.fn; const a = b.dataset.a;
    if (a === 'sim') return simulate(box, name, (box === 'mem' && memName(name)) || name);
    if (a === 'chk') { const j = await api(`/api/check?box=${box}&name=${encodeURIComponent(name)}`); if (!j.ok) return toast('❌ ' + j.message, 5000);
      return modal(`<h2>🔎 ${esc(name)}</h2><p class="mut">${j.lines} 行　⏱ 約 ${fmtT(j.time_s)}　最深 Z${j.zmin}</p>` + (j.problems.length ? j.problems.map(p => `<div class="msg ${/沒有回到起點/.test(p) ? 'w' : 'e'}">${esc(p)}${/沒有回到起點/.test(p) ? '（挖槽的來回掃可以忽略；外框、孔一定要回到起點）' : ''}</div>`).join('') : '<div class="msg ok">✅ 圓弧都對、每一圈都有回到起點、結尾 M5／M30、沒有中文、括號和 G28</div>')) }
    if (box === 'mem' && a !== 'dl') {          // 存檔／隨身碟／傳到裝置：先存進 NC輸出（＋同名 JPG）
      const sv = await saveRes(name); if (!sv) return; if (a === 'save') return; box = 'out'; name = sv }
    if (a === 'dl') { const u = `/api/file?box=${box}&name=${encodeURIComponent(name)}`; const r = await fetch(u, { headers: { 'X-PC-Token': LS.get('tok', '') } }); if (!r.ok) return toast('❌ 下載失敗（HTTP ' + r.status + '）', 5000);
      const bl = await r.blob(); const l = document.createElement('a'); l.href = URL.createObjectURL(bl); l.download = dlName(r, box, name); document.body.appendChild(l); l.click(); setTimeout(() => { URL.revokeObjectURL(l.href); l.remove() }, 2000); return }
    if (a === 'usb') { const j = await api('/api/usb', { json: { box, name } }); return toast(j.ok ? '💾 已存到 ' + j.saved : '❌ ' + j.message, 4000) }
    if (a === 'send') return sendDlg(box, name);
  });
}
async function sendDlg(box, name) {
  modal(`<h2>📤 傳 ${esc(name)} 到…</h2><div id="devs" class="mut">找裝置中…</div>`);
  const j = await api('/api/devices'); const d = $('#devs'); if (!d) return;
  const L = (j.devices || []).filter(x => x.ok);
  d.innerHTML = L.length ? L.map((x, i) => `<div class="row" style="padding:8px 0;border-bottom:1px solid var(--bd)"><div style="flex:1"><b>${esc(x.name)}</b>　<span class="pill">${esc(x.role || '')}</span><br><small class="mut">${esc(x.url)}</small></div><button class="b acc" data-i="${i}">傳過去</button></div>`).join('')
    : `<p>沒找到其他開著 PlateCut 的裝置。</p><p class="mut">兩台都要：① 開著 PlateCut ② ⚙ 設定 → 手機／遠端 打開 ③ 「裝置配對碼」設一樣。</p>`;
  d.innerHTML += `<div class="row" style="margin-top:10px"><button class="b sm" id="rf">🔄 重新找</button></div>`;
  $('#rf').onclick = async () => { await api('/api/devices?refresh=1'); sendDlg(box, name) };
  $$('[data-i]', d).forEach(b => b.onclick = async () => { const x = L[+b.dataset.i]; b.disabled = true; b.textContent = '傳送中…';
    const r = await api('/api/send', { json: { box, name, url: x.url } }); closeModal(); toast(r.ok ? `✅ 已傳到 ${r.device}（存成 ${r.saved}）` : '❌ ' + r.message, 5000) });
}

/* ------------------------------------------------------------ 懸浮視窗 */
/* ------------------------------------------------------------ 檔案頁 */
async function pFiles() {
  $('#main').innerHTML = `<h1>📁 檔案</h1><p class="mut">讀取中…</p>`;
  const j = await api('/api/files'); if (!j.ok) return;
  const name = { out: '📤 輸出（算好的 NC）', inbox: '📥 收件匣（別台傳來的）' };
  let h = `<h1>📁 檔案</h1>`;
  for (const k of ['inbox', 'out']) { const b = j.boxes[k];
    h += `<div class="card files"><div class="row" style="justify-content:space-between"><h2 style="margin:0">${name[k]}</h2><button class="b sm" data-open="${k}">📂 在電腦上打開資料夾</button></div>
    <p class="mut" style="margin:4px 0 8px;font-size:12.5px">${esc(b.path)}</p><ul>${b.files.map(f => `<li><span class="nm">📄 ${esc(f.name)}<br><small>${fmtB(f.size)}　${new Date(f.t * 1000).toLocaleString()}</small></span>${fileBtns(k, f.name)}</li>`).join('') || '<li class="mut">（空的）</li>'}</ul></div>` }
  h += `<div class="card"><h2>💾 隨身碟</h2>${j.usb.length ? j.usb.map(u => `<span class="pill ok">${esc(u.path)} ${esc(u.label)}　剩 ${fmtB(u.free)}</span>`).join('') : '<span class="mut">電腦上沒插隨身碟</span>'}</div>`;
  $('#main').innerHTML = h; bindFileBtns($('#main'));
  $$('[data-open]').forEach(b => b.onclick = () => api('/api/open', { json: { box: b.dataset.open } }));
}

/* ------------------------------------------------------------ 設定頁 */
async function pSet() {
  const j = await api('/api/state'); if (!j.ok) return; S.cfg = j.cfg; const c = S.cfg, d = c.device, w = c.web, cm = c.cam;
  $('#main').innerHTML = `<h1>⚙ 設定</h1>
  <div class="card"><h2>💻 這台電腦</h2><div class="row">
    <label class="f">名稱<input id="dName" value="${esc(d.name)}" placeholder="${esc(j.device)}"></label>
    <label class="f">角色<select id="dRole">${['出檔電腦', 'NC 機', '辦公室', '家裡', '其他'].map(x => `<option ${x === d.role ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
    <label class="f">裝置配對碼（每台要一樣）<input id="dKey" type="password" placeholder="${d.has_key ? '已設定（不改就留空）' : '例如 cnc2026'}"></label></div>
    <div class="row" style="margin-top:8px"><label class="f" style="flex:1">📥 收件資料夾（別台傳來的 NC 存這裡；NC 機請設成機台讀檔的資料夾）<input id="dIn" value="${esc(d.inbox)}" placeholder="${esc(j.boxes.inbox)}"></label></div>
    <div class="row" style="margin-top:8px"><label class="f" style="flex:1">📤 輸出資料夾（算好的 NC）<input id="dOut" value="${esc(d.outdir)}" placeholder="${esc(j.boxes.out)}"></label></div>
    <div class="row" style="margin-top:8px"><label class="row"><input type="checkbox" id="dAuto" ${d.autostart ? 'checked' : ''}> 開機自動啟動（在背景收檔案；NC 機建議打開）</label></div>
    <div class="row" style="margin-top:10px"><button class="b acc" id="dSave">💾 儲存</button></div></div>
  <div class="card"><h2>📱 手機／平板／其他電腦（Tailscale）</h2><div id="tsBox" class="mut">讀取 Tailscale 狀態…</div>
    <div class="row" style="margin-top:10px"><label class="f">PIN（手機登入用，4～20 字）<input id="wPin" type="password" placeholder="${w.has_pin ? '已設定（不改就留空）' : '設一個'}"></label>
    <button class="b" id="wPinSave">💾 存 PIN</button>
    <button class="b ${w.on ? '' : 'acc'}" id="wOn">${w.on ? '⏹ 關掉遠端' : '▶ 打開遠端'}</button></div>
    <div class="row" style="margin-top:10px"><label class="f" style="flex:1">Tailscale 登入金鑰（可不填：不填就用瀏覽器登入）<input id="tsKey" type="password" placeholder="tskey-auth-…"></label><button class="b" id="tsLogin">🔑 登入 Tailscale</button></div>
    <p class="mut" style="font-size:12.5px">手機：裝 Tailscale App 登入同一個帳號 → Chrome 打開上面的網址 → 輸入 PIN → 右上 ⋮ →「安裝應用程式／加到主畫面」。<br>不會動到其他程式的 Tailscale 設定（TikLive 443、FusionStitch 9361、SortCut 9461）；PlateCut 用 ${w.port + 1000}。</p></div>
  <div class="card"><h2>🏠 區網（沒有 Tailscale 時）</h2><div id="lanBox" class="mut">讀取中…</div>
    <div class="row" style="margin-top:8px"><button class="b" id="lanOn">…</button></div>
    <p class="mut" style="font-size:12.5px;margin:8px 0 0">同一個 Wi-Fi／網路的手機、電腦直接連（http，用 PIN 登入；電腦之間互傳用「裝置配對碼」）。只能在這台電腦上開關。第一次打開，Windows 會問要不要允許：選「私人網路」允許。</p></div>
  <div class="card"><h2>🖥 其他裝置</h2><div id="devBox" class="mut">按「找裝置」</div>
    <div class="row" style="margin-top:8px"><button class="b" id="devFind">🔄 找裝置</button><input id="peerUrl" placeholder="手動加：https://電腦名稱.xxx.ts.net:9481/" style="flex:1"><button class="b" id="peerAdd">＋ 加</button></div>
    ${(d.peers || []).length ? `<p class="mut" style="font-size:12.5px">手動加的：${d.peers.map(u => `<span class="pill">${esc(u)} <a href="#" data-rmpeer="${esc(u)}" style="color:var(--bad)">✕</a></span>`).join('')}</p>` : ''}</div>
  <div class="card"><h2>🔧 刀具</h2><table class="t" id="toolT"><tr><th>代號</th><th>T 號</th><th>名稱</th><th>直徑</th><th>刃長</th><th>總長</th><th>柄徑</th><th></th></tr>
    ${c.tools.map((t, i) => `<tr data-ti="${i}"><td><input data-k="id" value="${esc(t.id)}" style="width:70px"></td><td><input data-k="no" value="${t.no}" style="width:60px"></td><td><input data-k="name" value="${esc(t.name)}" style="width:130px"></td>
    <td><input data-k="dia" value="${t.dia}" style="width:64px"></td><td><input data-k="flute" value="${t.flute}" style="width:56px"></td><td><input data-k="oal" value="${t.oal}" style="width:56px"></td><td><input data-k="shank" value="${t.shank}" style="width:64px"></td><td><button class="b sm" data-trm="${i}">✕</button></td></tr>`).join('')}</table>
    <div class="row" style="margin-top:8px"><button class="b" id="toolAdd">＋ 新刀具</button><button class="b acc" id="toolSave">💾 儲存刀具</button></div></div>
  <div class="card"><h2>🧪 參數組（刀具 × 材料）</h2><table class="t"><tr><th>刀具</th><th>材料</th><th>轉速</th><th>進給</th><th>下刀</th><th>每層最多</th></tr>
    ${c.tools.flatMap(t => c.materials.map(m => { const p = c.presets[`${t.id}|${m}`] || {}; return `<tr data-pk="${esc(t.id + '|' + m)}"><td>${esc(t.id)}</td><td>${esc(m)}</td>${['rpm', 'feed', 'plunge', 'step'].map(k => `<td><input data-k="${k}" value="${p[k] ?? ''}" style="width:76px"></td>`).join('')}</tr>` })).join('')}</table>
    <div class="row" style="margin-top:8px"><input id="matNew" placeholder="新材料名稱（例：壓克力）"><button class="b" id="matAdd">＋ 材料</button><button class="b acc" id="preSave">💾 儲存參數</button></div></div>
  <div class="card"><h2>📏 加工規則</h2><div class="grid">
    ${[['overcut', '多切深度（板厚＋）'], ['clear_z', '加工中提刀 Z'], ['end_z', '最後提刀 Z'], ['feed_plane', '進給平面 Z'], ['air_feed', '空中速率 F'], ['air_gap', '上一層上方（空中降到）'], ['rapid', '機台快移（估時間用）'], ['stepover', '挖槽間距（刀徑倍數）']].map(([k, n]) => `<label class="f">${n}<input data-cm="${k}" value="${cm[k]}"></label>`).join('')}</div>
    <div class="row" style="margin-top:10px"><button class="b acc" id="cmSave">💾 儲存規則</button></div></div>
  <div class="card"><h2>🆕 版本與更新</h2><p>目前 <b>V${esc(j.version)}</b></p>
    <div id="updBox" style="margin-bottom:10px"></div>
    <div class="grid"><label class="f">GitHub 倉庫（帳號/PlateCut）<input id="uRepo" value="${esc((c.update || {}).repo || '')}" placeholder="例：yourname/PlateCut"></label>
      <label class="f">Token（私人倉庫才要）<input id="uTok" type="password" placeholder="${(c.update || {}).has_token ? '已存（留空＝不改）' : '公開倉庫不用填'}"></label></div>
    <div class="row" style="margin-top:6px"><label><input type="checkbox" id="uAuto" ${(c.update || {}).auto !== false ? 'checked' : ''}> 開程式時自動檢查</label>
      <button class="b acc" id="uSave">💾 儲存</button><button class="b" id="uChk">🔄 檢查更新</button></div>
    <p class="mut" style="margin:10px 0 4px">或手動：</p>
    <div class="row"><label class="b">📦 選更新檔（PC_V….zip）<input type="file" id="upd" accept=".zip" hidden></label><button class="b" id="logBtn">📜 LOG</button><button class="b" id="quit">⏻ 結束程式</button></div>
    <div id="chg" style="margin-top:10px"></div></div>`;
  const save = async o => { const r = await api('/api/settings', { json: o }); if (r.ok) { S.cfg = r.cfg; toast('💾 已儲存') } else toast('❌ ' + r.message, 5000); return r };
  $('#dSave').onclick = () => save({ device: { name: $('#dName').value.trim(), role: $('#dRole').value, key: $('#dKey').value, inbox: $('#dIn').value.trim(), outdir: $('#dOut').value.trim(), autostart: $('#dAuto').checked } });
  $('#wPinSave').onclick = async () => { const r = await save({ web: { pin: $('#wPin').value } }); if (r.ok) $('#wPin').value = '' };
  $('#wOn').onclick = async () => { $('#wOn').disabled = true; $('#wOn').textContent = '設定中…'; await save({ web: { on: !S.cfg.web.on } }); pSet() };
  $('#tsLogin').onclick = async () => { const r = await api('/api/ts_login', { json: { authkey: $('#tsKey').value } }); if (r.url) { window.open(r.url, '_blank'); toast('在打開的頁面登入 Tailscale', 6000) } else toast((r.ok ? '' : '❌ ') + r.message, 6000); setTimeout(tsLoad, 3000) };
  $('#devFind').onclick = () => devLoad(true);
  $('#peerAdd').onclick = () => { const u = $('#peerUrl').value.trim(); if (!u) return; save({ device: { peers: [...(S.cfg.device.peers || []), u] } }).then(pSet) };
  $$('[data-rmpeer]').forEach(a => a.onclick = e => { e.preventDefault(); save({ device: { peers: (S.cfg.device.peers || []).filter(x => x !== a.dataset.rmpeer) } }).then(pSet) });
  const readTools = () => $$('#toolT tr[data-ti]').map(tr => { const o = {}; $$('input', tr).forEach(i => o[i.dataset.k] = ['id', 'name'].includes(i.dataset.k) ? i.value.trim() : num(i.value)); return o });
  $('#toolAdd').onclick = () => { S.cfg.tools.push({ id: 'T' + (100 + S.cfg.tools.length), no: 100 + S.cfg.tools.length, name: '新刀具', dia: 1, flute: 6, oal: 38, shank: 3.175 }); save({ tools: S.cfg.tools }).then(pSet) };
  $$('[data-trm]').forEach(b => b.onclick = () => { if (S.cfg.tools.length < 2) return toast('至少要一支刀'); const t = readTools(); t.splice(+b.dataset.trm, 1); save({ tools: t }).then(pSet) });
  $('#toolSave').onclick = () => { const t = readTools(); if (t.some(x => !x.id || !(x.dia > 0))) return toast('代號、直徑要填'); save({ tools: t }).then(pSet) };
  $('#preSave').onclick = () => { const P = Object.assign({}, S.cfg.presets); $$('tr[data-pk]').forEach(tr => { const o = {}; $$('input', tr).forEach(i => o[i.dataset.k] = num(i.value)); if (Object.values(o).every(v => v > 0)) P[tr.dataset.pk] = o }); save({ presets: P }) };
  $('#matAdd').onclick = () => { const m = $('#matNew').value.trim(); if (!m || S.cfg.materials.includes(m)) return; save({ materials: [...S.cfg.materials, m] }).then(pSet) };
  $('#cmSave').onclick = () => { const o = Object.assign({}, S.cfg.cam); $$('[data-cm]').forEach(i => o[i.dataset.cm] = num(i.value)); save({ cam: o }) };
  $('#upd').onchange = async e => { const f = e.target.files[0]; if (!f) return; if (!confirm(`用 ${f.name} 更新？程式會重新啟動`)) return; const r = await api('/api/update', { method: 'POST', body: await f.arrayBuffer(), headers: { 'X-Filename': encodeURIComponent(f.name) } }); toast(r.message, 6000); setTimeout(() => location.reload(), 8000) };
  $('#logBtn').onclick = async () => { const r = await api('/api/log'); modal(`<h2>📜 LOG</h2><pre style="white-space:pre-wrap;font-size:12px;max-height:70vh;overflow:auto">${esc(r.text || '（空的）')}</pre>`, true) };
  $('#quit').onclick = async () => { if (!confirm('結束 PlateCut？（結束後別台就傳不進來）')) return; await api('/api/quit', { method: 'POST' }); document.body.innerHTML = '<p style="padding:30px">PlateCut 已結束，可以關掉這個視窗。</p>' };
  api('/api/changelog').then(r => { const e = $('#chg'); if (e && r.ok) e.innerHTML = r.log.slice(0, 5).map(v => `<div style="margin-bottom:8px"><b>V${esc(v.version)}</b> <span class="mut">${esc(v.date)}</span><ul style="margin:4px 0">${v.items.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`).join('') });
  $('#uSave').onclick = () => { const u = { repo: $('#uRepo').value.trim(), auto: $('#uAuto').checked }; if ($('#uTok').value.trim()) u.token = $('#uTok').value.trim(); save({ update: u }).then(r => { if (r.ok) { $('#uTok').value = ''; updLoad() } }) };
  $('#uChk').onclick = async () => { $('#uChk').disabled = true; $('#updBox').innerHTML = '<span class="mut">檢查中…</span>'; await api('/api/upd/check', { method: 'POST' }); $('#uChk').disabled = false; updLoad() };
  tsLoad(); updLoad(); lanLoad();
}
async function lanLoad() {
  const e = $('#lanBox'); if (!e) return; const r = await api('/api/lan'); if (!r.ok) return;
  e.innerHTML = r.on ? `<div class="msg ok">🏠 區網已打開：${r.urls.length ? r.urls.map(u => `<b style="user-select:all">${esc(u)}</b>`).join('、') : '（找不到區網 IP）'}</div>` : '<span class="mut">關著</span>';
  const b = $('#lanOn'); b.textContent = r.on ? '⏹ 關掉區網' : '▶ 打開區網'; b.className = 'b' + (r.on ? '' : ' acc');
  b.onclick = async () => { const x = await api('/api/settings', { json: { web: { lan: !r.on } } }); if (x.ok) { S.cfg = x.cfg; toast(r.on ? '區網關掉了' : '🏠 區網打開了') } else toast('❌ ' + x.message, 5000); lanLoad() };
}
async function updLoad() {
  const e = $('#updBox'); if (!e) return; const s = await api('/api/upd'); if (!s.ok) return;
  const col = { new: 'var(--acc,#3b82f6)', error: '#e5484d', latest: '#30a46c' }[s.state] || 'inherit';
  let h = s.msg ? `<div style="color:${col};font-weight:600">${s.state === 'new' ? '🆕 ' : s.state === 'error' ? '❌ ' : s.state === 'latest' ? '✅ ' : ''}${esc(s.msg)}</div>` : (s.repo ? '<span class="mut">還沒檢查</span>' : '<span class="mut">填好 GitHub 倉庫就能線上更新</span>');
  if (s.state === 'new') h += `${s.notes.length ? `<ul style="margin:4px 0">${s.notes.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}${s.need_shell ? '<p class="mut">這版連外殼（PlateCut.exe）一起換，會多花一點時間。</p>' : ''}<button class="b acc" id="uGo">⬇ 更新到 V${esc(s.latest)}</button>`;
  if (s.state === 'downloading') h += `<div class="mut">下載 ${s.pct}%</div>`;
  e.innerHTML = h;
  if ($('#uGo')) $('#uGo').onclick = async () => { if (!confirm(`更新到 V${s.latest}？程式會重新啟動（資料不會動）`)) return; const r = await api('/api/upd/install', { method: 'POST' }); if (!r.ok && r.message) toast(r.message); updLoad() };
  if (s.state === 'downloading' || s.state === 'checking') setTimeout(updLoad, 800);
  if (s.state === 'restarting') { e.innerHTML += '<div class="mut">重新啟動中，等一下會自己重新整理…</div>'; setTimeout(() => location.reload(), 9000) }
}
async function tsLoad() {
  const e = $('#tsBox'); if (!e) return; const r = await api('/api/ts'); if (!r.ok) return; const t = r.ts, w = S.cfg.web;
  if (!t.installed) { e.innerHTML = '<div class="msg w">這台電腦還沒裝 Tailscale：到 <a href="https://tailscale.com/download" target="_blank" style="color:var(--cy)">tailscale.com/download</a> 下載安裝，再回來按「🔑 登入 Tailscale」。</div>'; return }
  e.innerHTML = `<div class="kv"><div><small>狀態</small>${t.state === 'Running' ? '🟢 已連線' : '🟡 ' + esc(t.state || '未登入')}</div><div><small>帳號</small>${esc(t.user || '—')}</div><div><small>這台的名稱</small>${esc(t.dns || '—')}</div>
    <div><small>遠端（PlateCut）</small>${t.serving ? '🟢 開著' : (w.on ? '🟡 設定是開，但 Tailscale 沒開到' : '⚪ 關著')}</div></div>
    ${t.url ? `<div class="msg ${t.serving ? 'ok' : 'i'}" style="margin-top:8px">📱 手機網址：<b style="user-select:all">${esc(t.url)}</b> <button class="b sm" id="cpUrl">複製</button></div>` : ''}`;
  if ($('#cpUrl')) $('#cpUrl').onclick = () => { navigator.clipboard.writeText(t.url).then(() => toast('已複製')) };
}
async function devLoad(refresh) {
  const e = $('#devBox'); if (!e) return; e.textContent = '找裝置中…（問 Tailscale 上每一台）';
  const r = await api('/api/devices' + (refresh ? '?refresh=1' : '')); if (!r.ok) return;
  e.innerHTML = r.devices.length ? r.devices.map(x => `<div class="row" style="padding:6px 0;border-bottom:1px solid var(--bd)">${x.ok ? '🟢' : '🔴'} <b>${esc(x.name || x.host)}</b> <span class="pill">${esc(x.role || '')}</span><small class="mut">${esc(x.url)}${x.version ? '　V' + esc(x.version) : ''}${x.err ? '　' + esc(x.err) : ''}</small></div>`).join('')
    : '沒找到。其他電腦要開著 PlateCut、打開「遠端」。';
}

/* ------------------------------------------------------------ 說明 */
function pHelp() {
  $('#main').innerHTML = `<h1>❓ 說明</h1><div class="card">
  <h3>基本流程</h3><ol><li>把 SolidWorks 轉出的 STEP 或 DXF 拖進「🛠 加工」（可以一次很多個，一個檔裡多個實體會自動拆開）。DXF 會跳出「🎯 選區域」：直接點圖上的一塊一塊區域，選 保留／挖穿／挖槽＋深度，不用選線段；挖槽碰到外框的那一邊會切出去。DXF 沒有板厚，板厚＝板材填的厚度</li>
  <li>每個零件填「每套幾個」、填套數</li><li>填板材長 × 寬（每次都要填），厚度會自動帶</li>
  <li>選刀具、材料（參數可以改，按「💾 存成預設」記住）</li><li>按「⚙ 算刀路、出 NC」→ 看排版、步驟表、時間 → ▶ 模擬 → 💾 隨身碟或 📤 傳到 NC 機</li></ol>
  <h3>排版</h3><ul><li>一種零件：比較「格子＋邊條換方向補空」「兩個一組互扣（一顆轉 180°）」「錯位排列」，取一片放最多的；結果會寫用了哪一種、一片最多幾個</li>
  <li>多種零件：試好幾種排法，取用板最少的</li><li>「轉 90°」沒勾＝不轉 90°；轉 180° 不影響紋路方向，一律可以</li><li>零件之間一定 ≥ 間距（用真外形驗算）；有挖槽碰到外框時，間距會自動加大</li></ul>
  <h3>DXF 工程圖</h3><p>圖框、標題欄、文字、側視圖、等角視圖、孔裡的同心圓（沉頭、螺牙）會自動拿掉，只留主零件。不對的話在「🎯 選區域」改：要的按「保留」、不要的按「挖穿」；「選同樣大小」可以一次選一樣的槽。</p>
  <h3>固定的規矩</h3><ul><li>零點：XY 在板材左下角，Z0＝零件頂面；上機校平台後往上扣「板厚＋布膠 0.3」（2 mm 板扣 2.3）</li>
  <li>外形切到「板厚＋0.1」；分層平均分；先挖槽（淺到深）、再外形；每層先切孔、最後才切外框</li>
  <li>加工中提刀 8；最後一刀結束抬到 25 才停主軸</li><li>空中往下用 F1200，碰到料才換下刀速率</li>
  <li>順銑（外框順時針、孔逆時針）、電腦補正、沒有進退刀；尖的內角自動留刀的圓角，不會切到外形</li>
  <li>NC 沒有中文、括號註解、G28；同名不覆蓋（自動 -02、-03…）；輸出前自己檢查每一圈都有回到起點</li></ul>
  <h3>NC 機收檔案</h3><ol><li>NC 機也裝 PlateCut，⚙ 設定 → 角色選「NC 機」、收件資料夾設成機台讀檔的資料夾、打開「開機自動啟動」</li>
  <li>每台都設一樣的「裝置配對碼」、打開「遠端」</li><li>出檔電腦算好後按「📤 傳到裝置…」選 NC 機 → 檔案直接出現在那個資料夾</li></ol>
  <h3>手機／平板</h3><p>功能跟電腦一樣（隨身碟＝插在電腦上的那支）。設定 → 手機／平板 → 設 PIN、打開遠端，手機用 Chrome 開網址、輸入 PIN、加到主畫面。</p>
  <h3>沒有 Tailscale（同一個區網）</h3><p>設定 → 🏠 區網 → 打開，手機、其他電腦用上面顯示的網址連（手機輸入 PIN；電腦之間互傳用「裝置配對碼」）。找裝置會自動找到同一個區網裡開著區網的 PlateCut。</p></div>`;
}

boot();
