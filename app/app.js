'use strict';
/* PlateCut 畫面（電腦、手機、平板同一套；功能全部一樣） */
const $ = (s, e = document) => e.querySelector(s), $$ = (s, e = document) => [...e.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LS = { get(k, d) { try { const v = localStorage.getItem('pc_' + k); return v == null ? d : JSON.parse(v) } catch (e) { return d } },
  set(k, v) { try { localStorage.setItem('pc_' + k, JSON.stringify(v)) } catch (e) { } } };
const S = { page: LS.get('page', 'work'), cfg: null, parts: [], res: null, devices: null, trim: 'auto', draw: {}, local: true, last: null };
const fmtT = s => { s = Math.round(s); const m = Math.floor(s / 60), x = s % 60; return m ? `${m} 分 ${String(x).padStart(2, '0')} 秒` : `${x} 秒` };
const fmtB = b => b > 1e6 ? (b / 1e6).toFixed(1) + ' MB' : b > 1e3 ? (b / 1e3).toFixed(0) + ' KB' : b + ' B';
const num = v => { const x = parseFloat(String(v).replace(',', '.')); return isFinite(x) ? x : NaN };
function toast(t, ms = 2600) { const e = $('#toast'); e.textContent = t; e.classList.add('on'); clearTimeout(toast.h); toast.h = setTimeout(() => e.classList.remove('on'), ms) }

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
  S.form = S.form || { tool: L.tool, mat: L.mat, spacing: L.spacing, margin: L.margin, rot: L.allow_rotate !== false, sets: L.sets || 1, L: '', W: '', T: '' };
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
    <div class="parts" id="parts"></div>
    <div class="row" style="margin-top:10px" id="setsRow"></div></div>
  <div class="card"><h2>📐 板材（每次都要填）</h2><div class="row">
    <label class="f">長 X（mm）<input id="sL" inputmode="decimal" value="${esc(f.L)}" placeholder="例 300"></label>
    <label class="f">寬 Y（mm）<input id="sW" inputmode="decimal" value="${esc(f.W)}" placeholder="例 80"></label>
    <label class="f">厚（mm）<input id="sT" class="lk" data-lg="t" inputmode="decimal" value="${esc(f.T)}" placeholder="自動" ${f.T ? 'readonly' : ''}></label><button class="b sm lkb" data-lg="t" title="解鎖／鎖住板厚">${f.T ? '🔒' : '🔓'}</button>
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
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('hot') }; drop.ondragleave = () => drop.classList.remove('hot');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('hot'); upload([...e.dataTransfer.files]) };
  for (const [id, k] of [['sL', 'L'], ['sW', 'W'], ['sT', 'T'], ['sp', 'spacing'], ['mg', 'margin']]) $('#' + id).oninput = e => { f[k] = e.target.value; needMark() };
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
    for (const p of j.parts) { p.qty = 1; S.parts.push(p) }
    toast(`✅ ${file.name}：${j.parts.length} 個零件`);
    if (j.dxf && !firstDxf) firstDxf = j.dxf;
    if (j.parts.some(p => p.ask && p.ask.length)) setTimeout(() => view3d(j.parts.find(p => p.ask && p.ask.length)), 300);
  }
  const tp = S.parts.find(p => p.thickness > 0);
  if (!S.form.T && tp) { S.form.T = tp.thickness; const t = $('#sT'); if (t) { t.value = S.form.T; t.readOnly = true; const b = $('.lkb[data-lg="t"]'); if (b) b.textContent = '🔒' } }
  drawParts();
  if (firstDxf) setTimeout(() => dxfEdit(firstDxf), 300);
}

function outlineSvg(p, w = 84, h = 60) {
  const [x0, y0, x1, y1] = p.bbox, k = Math.min((w - 8) / (x1 - x0 || 1), (h - 8) / (y1 - y0 || 1));
  const P = pl => pl.map(([x, y]) => `${((x - x0) * k + 4).toFixed(1)},${(h - 4 - (y - y0) * k).toFixed(1)}`).join(' ');
  return `<svg viewBox="0 0 ${w} ${h}">${p.outline.map(pl => `<polygon points="${P(pl)}" fill="none" stroke="#c4cdd8" stroke-width="1"/>`).join('')}${(p.pocket_outline || []).map(pl => `<polygon points="${P(pl)}" fill="#43d9ff22" stroke="#43d9ff" stroke-width=".8"/>`).join('')}</svg>`;
}
function drawParts() {
  const box = $('#parts'); if (!box) return;
  box.innerHTML = S.parts.map((p, i) => { const [x0, y0, x1, y1] = p.bbox;
    return `<div class="part">${outlineSvg(p)}<div class="info"><b>${esc(p.name)}</b>
    <small>${(x1 - x0).toFixed(2)} × ${(y1 - y0).toFixed(2)}，厚 ${p.thickness > 0 ? p.thickness : '＝板材'}　孔 ${p.holes}${p.pockets.length ? '　口袋 ' + p.pockets.map(d => '-' + d).join('、') : ''}${p.flipped ? '　（已翻面）' : ''}</small>
    ${(p.ask || []).map(w => `<span class="pill w">❓ ${esc(w)}</span>`).join('')}${(p.warnings || []).map(w => `<span class="pill ${w.startsWith('ℹ') ? '' : 'w'}">${esc(w)}</span>`).join('')}</div>
    ${p.dxf ? `<button class="b sm" data-dx="${i}" title="點區域：保留／挖穿／挖槽">🎯 選區域</button>` : `<button class="b sm" data-v3="${i}" title="3D 看方向、選底面">🧊 方向</button>`}
    <label class="f" style="align-items:center">每套<input class="q" data-q="${i}" inputmode="numeric" value="${p.qty}"></label>
    <button class="b sm" data-rm="${i}" title="拿掉">✕</button></div>` }).join('') || '<p class="mut" style="margin:6px 2px 0">還沒有零件</p>';
  $$('[data-q]', box).forEach(e => e.oninput = () => { S.parts[+e.dataset.q].qty = Math.max(0, parseInt(e.value) || 0); setsRow() });
  $$('[data-rm]', box).forEach(e => e.onclick = () => { S.parts.splice(+e.dataset.rm, 1); drawParts() });
  $$('[data-v3]', box).forEach(e => e.onclick = () => view3d(S.parts[+e.dataset.v3]));
  $$('[data-dx]', box).forEach(e => e.onclick = () => dxfEdit(S.parts[+e.dataset.dx].fid));
  setsRow();
}
function setsRow() {
  const r = $('#setsRow'); if (!r) return; const per = S.parts.reduce((a, p) => a + p.qty, 0);
  r.innerHTML = S.parts.length ? `<label class="f">套數<input id="sets" inputmode="numeric" value="${S.form.sets}" style="width:70px"></label><span class="mut">一套 ${per} 個 × ${S.form.sets} 套 ＝ <b style="color:var(--tx2)">${per * S.form.sets}</b> 個</span>
    <button class="b sm" id="clr">清空零件</button>` : '';
  if ($('#sets')) { $('#sets').oninput = e => { S.form.sets = Math.max(1, parseInt(e.target.value) || 1); const s = $('#setsRow .mut'); if (s) s.innerHTML = `一套 ${per} 個 × ${S.form.sets} 套 ＝ <b style="color:var(--tx2)">${per * S.form.sets}</b> 個` }; $('#clr').onclick = () => { S.parts = []; S.res = null; drawParts(); $('#res').innerHTML = '' } }
}

async function runJob(extra) {
  const f = S.form;
  if (!S.parts.length) return toast('先把 STEP／DXF 拖進來');
  const sheet = { L: num(f.L), W: num(f.W), T: num(f.T || (S.parts[0] || {}).thickness) };
  if (!(sheet.L > 0 && sheet.W > 0)) { needMark(); return toast('板材的長、寬要填') }
  const trim = { mode: S.trim };
  if (S.trim === 'manual') trim.paths = S.draw;
  const body = { parts: S.parts.map(p => ({ id: p.id, qty: p.qty })), sets: f.sets, sheet, tool: f.tool, mat: f.mat, mat_override: readMatSafe(),
    spacing: num(f.spacing), margin: num(f.margin), allow_rotate: f.rot, trim };
  Object.assign(body, extra || {});
  const m = $('#runMsg'); if (m) m.textContent = '計算中…';
  const j = await api('/api/run', { json: body }); if (m) m.textContent = '';
  if (!j.ok) return toast('❌ ' + j.message, 5000);
  S.res = j; drawRes(); setTimeout(() => $('#res').scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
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
    ${r.suggest ? `<div class="msg i">💡 目前每層上限 ${j.mat.step} → 分 ${r.suggest.now_layers} 刀（每刀 ${r.suggest.now_each}）。改成 <b>${r.suggest.new_step}</b> → 只要 ${r.suggest.new_layers} 刀，切削時間少約 ${r.suggest.saving_pct}%（每層變深，建議進給降到約 ${r.suggest.feed_hint}）。
      <button class="b sm" id="sugGo">改用 ${r.suggest.new_step} 重算</button></div>` : ''}
    ${!probs.length && r.sheets.length ? '<div class="msg ok">✅ 檢查過：每一圈都有回到起點、圓弧都對、結尾 Z25／M5／M30、沒有中文和 G28</div>' : ''}</div>`;
  for (const s of r.sheets) {
    h += `<div class="card sheet"><div class="row" style="justify-content:space-between"><h2 style="margin:0">第 ${s.index} 片　<span class="mut" style="font-size:13px">${s.count} 個，利用率 ${s.util}%${s.trim ? `，✂ ${esc(s.trim.kind)}${s.trim.left ? `，剩下 ${s.trim.left[0]} × ${s.trim.left[1]} 的方料` : ''}` : ''}</span></h2>
      <span class="mut">⏱ ${fmtT(s.stats.time_s)}</span></div>
      <div style="margin:8px 0">${sheetSvg(s, j.sheet)}</div>
      ${S.trim === 'manual' ? `<div class="row" style="margin-bottom:8px"><button class="b sm" data-draw="${s.index}">✏ 畫裁切線</button><button class="b sm" data-undo="${s.index}">↶ 退一點</button><button class="b sm acc" data-apply="${s.index}">✔ 套用（自動貼近拉直）</button><span class="mut" style="font-size:12.5px">從板邊外面開始點，只能水平／垂直，最後點到板邊外面</span></div>` : ''}
      <table class="t"><tr><th>步驟</th><th>類型</th><th class="r">深度</th><th class="r">每次下刀</th><th class="r">次數</th><th class="r">時間</th></tr>
      ${s.stats.steps.map((t, i) => `<tr><td>${i + 1}</td><td>${{ pocket: '挖槽', contour: '外形', trim: '✂ 裁板' }[t.kind]}${t.count > 1 ? ` ×${t.count}` : ''}</td><td class="n">-${t.depth}</td><td class="n">${t.each}</td><td class="n">${t.layers}</td><td class="n">${fmtT(t.time)}</td></tr>`).join('')}
      <tr><td colspan="5"><b>合計</b>　<span class="mut">刀路範圍 X ${s.range[0]}～${s.range[2]}、Y ${s.range[1]}～${s.range[3]}</span></td><td class="n"><b>${fmtT(s.stats.time_s)}</b></td></tr></table>
      <div class="row" style="margin-top:10px"><span>📄 <b data-saved="${s.index - 1}">${esc(s.saved || s.file)}</b> <span class="mut">${s.nc_lines} 行</span> <span class="pill ${s.saved ? 'ok' : ''}" data-savst="${s.index - 1}">${s.saved ? '✅ 已存檔＋JPG' : '未存檔'}</span></span></div>
      ${fileBtns('mem', `${j.id}/${s.index - 1}`)}</div>`;
  }
  box.innerHTML = h;
  if ($('#sugGo')) $('#sugGo').onclick = () => { const m = $('#m_step'); m.value = r.suggest.new_step; $('#m_feed').value = r.suggest.feed_hint; S.form.ov = { key: `${S.form.tool}|${S.form.mat}`, v: readMat() }; runJob() };
  bindFileBtns(box);
  $$('[data-draw]').forEach(b => b.onclick = () => { const k = b.dataset.draw; S.draw[k] = []; S.drawing = k; drawRes(); toast('在排版圖上點：從板子外面開始') });
  $$('[data-undo]').forEach(b => b.onclick = () => { const k = b.dataset.undo; (S.draw[k] || []).pop(); drawRes() });
  $$('[data-apply]').forEach(b => b.onclick = () => { S.drawing = null; runJob() });
  $$('svg[data-sheet]').forEach(svg => svg.onpointerdown = e => {
    const k = svg.dataset.sheet; if (S.drawing !== k) return;
    const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; const q = pt.matrixTransform(svg.getScreenCTM().inverse());
    let x = q.x, y = -q.y; const P = S.draw[k] = S.draw[k] || [];
    if (P.length) { const a = P[P.length - 1]; if (Math.abs(x - a[0]) >= Math.abs(y - a[1])) y = a[1]; else x = a[0] }
    P.push([Math.round(x * 10) / 10, Math.round(y * 10) / 10]); drawRes();
  });
}

function sheetSvg(s, sh) {
  const pad = 6, L = sh.L, W = sh.W;
  let g = `<rect x="0" y="${-W}" width="${L}" height="${W}" fill="#1b232d" stroke="#5a6676" stroke-width=".6"/>`;
  for (const p of s.parts) for (const pa of p.paths) g += `<polygon points="${pa.map(([x, y]) => `${x.toFixed(2)},${(-y).toFixed(2)}`).join(' ')}" fill="none" stroke="#c4cdd8" stroke-width=".35"/>`;
  s.parts.forEach((p, i) => { const r = s.rects[i]; g += `<text x="${(r[0] + r[2]) / 2}" y="${-(r[1] + r[3]) / 2}" font-size="${Math.max(3, Math.min(8, (r[2] - r[0]) / 8))}" fill="#43d9ff" text-anchor="middle" dominant-baseline="middle" opacity=".85">${i + 1}</text>` });
  if (s.trim && s.trim.path) g += `<polyline points="${s.trim.path.map(([x, y]) => `${x},${-y}`).join(' ')}" fill="none" stroke="#e51e63" stroke-width="1.2" stroke-dasharray="3 2"/>`;
  const D = S.draw[String(s.index)];
  if (D && D.length) g += `<polyline points="${D.map(([x, y]) => `${x},${-y}`).join(' ')}" fill="none" stroke="#f0ad4e" stroke-width="1" opacity="${S.drawing === String(s.index) ? 1 : .45}"/>` + D.map(([x, y]) => `<circle cx="${x}" cy="${-y}" r="1.8" fill="#f0ad4e"/>`).join('');
  g += `<circle cx="0" cy="0" r="2" fill="#45d483"/><text x="3" y="-3" font-size="5" fill="#45d483">0,0</text>`;
  return `<svg data-sheet="${s.index}" viewBox="${-pad} ${-W - pad} ${L + 2 * pad} ${W + 2 * pad}" style="${S.drawing === String(s.index) ? 'outline:2px solid #f0ad4e;cursor:crosshair' : ''}">${g}</svg>`;
}

/* ------------------------------------------------------------ 💾 存檔（NC＋同檔名 JPG 排版圖） */
async function sheetJpg(idx) {
  const s = S.res && S.res.result.sheets[idx], svg = document.querySelector(`svg[data-sheet="${idx + 1}"]`); if (!s || !svg) return '';
  try {
    const r = S.res, m = r.mat || {}, sh = r.sheet;
    // 範圍：L 形（或直切）裁板線切下來的那塊 X × Y；沒有裁板就用刀路範圍；Z＝板厚
    let X = s.range ? s.range[2] : sh.L, Y = s.range ? s.range[3] : sh.W;
    if (s.trim && s.trim.path) { const px = s.trim.path.map(p => p[0]).filter(v => v > 0 && v < sh.L), py = s.trim.path.map(p => p[1]).filter(v => v > 0 && v < sh.W); X = px.length ? Math.max(...px) : sh.L; Y = py.length ? Math.max(...py) : sh.W }
    const vb = svg.viewBox.baseVal, Wd = 1600, Hd = Math.round(Wd * vb.height / vb.width), top = 64, rowH = 44;
    const rows = [['檔名', s.saved || s.file, '', ''], ['X（長）', `${X.toFixed(2)} mm`, '板材', `${sh.L} × ${sh.W} × ${sh.T}`], ['Y（寬）', `${Y.toFixed(2)} mm`, '數量', `${s.count} 個`],
      ['Z（厚 T）', `${(+sh.T).toFixed(2)} mm`, '刀具／材料', `${r.tool.id} Ø${r.tool.dia}　${r.mat_name}`], ['裁板', s.trim ? s.trim.kind : '不裁', '轉速／進給／下刀', `S${m.rpm}　F${m.feed}　F${m.plunge}　每層≤${m.step}`],
      ['時間', fmtT(s.stats.time_s), '日期', new Date().toLocaleString()]];
    const src = new XMLSerializer().serializeToString(svg).replace('<svg', `<svg xmlns="http://www.w3.org/2000/svg" width="${Wd}" height="${Hd}"`);
    const img = new Image(); await new Promise((ok, no) => { img.onload = ok; img.onerror = no; img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(src) });
    const c = document.createElement('canvas'); c.width = Wd; c.height = top + Hd + 20 + rows.length * rowH + 20; const x = c.getContext('2d');
    x.fillStyle = '#0e1116'; x.fillRect(0, 0, c.width, c.height); x.drawImage(img, 0, top, Wd, Hd);
    x.fillStyle = '#e8ecf2'; x.font = 'bold 32px system-ui,sans-serif'; x.fillText(s.saved || s.file, 20, 44);
    // 圖上標 L 形範圍（黃色尺寸線）
    const k = Wd / vb.width, P = (px, py) => [(px - vb.x) * k, top + (-py - vb.y) * k];
    x.strokeStyle = '#f0ad4e'; x.fillStyle = '#f0ad4e'; x.lineWidth = 2; x.font = 'bold 24px system-ui,sans-serif';
    const [ax, ay] = P(0, Y), [bx, by] = P(X, Y), [cx2, cy2] = P(X, 0);
    x.beginPath(); x.moveTo(ax, ay - 14); x.lineTo(bx, by - 14); x.stroke(); x.textAlign = 'center'; x.fillText(`X ${X.toFixed(2)}`, (ax + bx) / 2, ay - 22);
    x.beginPath(); x.moveTo(bx + 14, by); x.lineTo(cx2 + 14, cy2); x.stroke(); x.save(); x.translate(bx + 40, (by + cy2) / 2); x.rotate(-Math.PI / 2); x.fillText(`Y ${Y.toFixed(2)}`, 0, 0); x.restore(); x.textAlign = 'left';
    // 下面的表格
    let y0 = top + Hd + 20; const cw = [190, 360, 230, 820];
    rows.forEach((rw, i) => { let xx = 20; x.fillStyle = i % 2 ? '#141a22' : '#19212b'; x.fillRect(20, y0 + i * rowH, Wd - 40, rowH);
      if (i === 0) { x.fillStyle = '#8994a4'; x.font = '24px system-ui,sans-serif'; x.fillText(rw[0], 34, y0 + 30); x.fillStyle = '#ffd166'; x.font = 'bold 26px system-ui,sans-serif'; x.fillText(rw[1], 224, y0 + 30); return }
      rw.forEach((v, j) => { x.fillStyle = j % 2 ? '#e8ecf2' : '#8994a4'; x.font = (j % 2 ? 'bold ' : '') + '24px system-ui,sans-serif'; x.fillText(v, xx + 14, y0 + i * rowH + 30); xx += cw[j] }) });
    return c.toDataURL('image/jpeg', 0.9);
  } catch (e) { return '' }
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
function fileBtns(box, name) {
  return `<div class="row" style="margin-top:8px" data-fb="${esc(box)}" data-fn="${esc(name)}">
    ${box === 'mem' ? '<button class="b acc" data-a="save">💾 存檔</button>' : ''}<button class="b" data-a="sim">▶ 模擬</button><button class="b" data-a="dl">⬇ 下載</button>
    <button class="b" data-a="usb">💾 傳到隨身碟</button><button class="b" data-a="send">📤 傳到裝置…</button></div>`;
}
function bindFileBtns(root) {
  $$('[data-fb] button', root).forEach(b => b.onclick = async () => {
    const w = b.closest('[data-fb]'); let box = w.dataset.fb, name = w.dataset.fn; const a = b.dataset.a;
    if (a === 'sim') return simulate(box, name);
    if (box === 'mem' && a !== 'dl') {          // 存檔／隨身碟／傳到裝置：先存進 NC輸出（＋同名 JPG）
      const sv = await saveRes(name); if (!sv) return; if (a === 'save') return; box = 'out'; name = sv }
    if (a === 'dl') { const u = `/api/file?box=${box}&name=${encodeURIComponent(name)}`; const r = await fetch(u, { headers: { 'X-PC-Token': LS.get('tok', '') } }); const bl = await r.blob(); const l = document.createElement('a'); l.href = URL.createObjectURL(bl); l.download = name; l.click(); return }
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
function modal(html, wide) { $('#mbox').innerHTML = `<button class="x" onclick="closeModal()">✕</button>` + html; $('#mbox').style.width = wide ? 'min(1200px,100%)' : ''; $('#modal').hidden = false }
function closeModal() { $('#modal').hidden = true; $('#mbox').innerHTML = ''; if (S.simStop) S.simStop() }
$('#modal').onclick = e => { if (e.target.id === 'modal') closeModal() };

/* ------------------------------------------------------------ 🎯 DXF：點區域選 保留／挖穿／挖槽 */
async function dxfEdit(fid) {
  const j = await api('/api/dxf?fid=' + fid); if (!j.ok) return toast('❌ ' + j.message, 5000);
  const st = j.faces.map(f => f.st), sel = new Set(); let lastDepth = LS.get('dxfDepth', 0.5);
  const [x0, y0, x1, y1] = j.bbox, pad = Math.max(x1 - x0, y1 - y0) * 0.03 + 1, W = x1 - x0 + 2 * pad, H = y1 - y0 + 2 * pad;
  const P = pl => pl.map(([x, y]) => `${(x - x0 + pad).toFixed(3)},${(y1 + pad - y).toFixed(3)}`).join(' ');
  const order = j.faces.map((f, i) => i).sort((a, b) => j.faces[b].area - j.faces[a].area);
  const sw = Math.max(W, H) / 500, fs = Math.max(W, H) / 40;
  modal(`<h2>🎯 選區域：${esc(j.name)}</h2>
    <p class="mut" style="margin:0 0 8px">點圖上的區域（可以點很多塊），再按下面的按鈕。灰＝保留（材料），虛線空白＝挖穿，藍＝挖槽（數字是深度）。挖槽碰到外框的邊會切出去。</p>
    <div style="background:var(--bg2,#0b0e13);border-radius:10px;overflow:hidden;touch-action:manipulation"><svg id="dxsvg" viewBox="0 0 ${W.toFixed(3)} ${H.toFixed(3)}" style="width:100%;max-height:62vh;display:block"></svg></div>
    <div class="row" style="margin-top:10px;flex-wrap:wrap;gap:8px"><span id="dxSel" class="mut">還沒選</span>
      <button class="b" id="dxKeep">▢ 保留</button><button class="b" id="dxHole">◌ 挖穿</button>
      <label class="f" style="align-items:center">深度<input id="dxDep" inputmode="decimal" value="${lastDepth}" style="width:70px"></label><button class="b" id="dxPk">▼ 挖槽</button>
      <button class="b sm" id="dxClr">取消選取</button><span style="flex:1"></span><button class="b acc" id="dxOk">✅ 套用</button></div>`, true);
  const draw = () => {
    $('#dxsvg').innerHTML = order.map(i => { const f = j.faces[i], s = st[i], on = sel.has(i);
      const fill = s === 'keep' ? '#c4cdd833' : s === 'hole' ? 'rgba(0,0,0,0.001)' : '#43d9ff55';
      return `<polygon data-f="${i}" points="${P(f.poly)}" fill="${on ? '#ff9f1a88' : fill}" stroke="${on ? '#ff9f1a' : s === 'hole' ? '#8994a4' : '#c4cdd8'}" stroke-width="${on ? sw * 2.5 : sw}" ${s === 'hole' && !on ? `stroke-dasharray="${sw * 4} ${sw * 3}"` : ''} style="cursor:pointer"/>` }).join('')
      + j.faces.map((f, i) => typeof st[i] === 'number' ? `<text x="${(f.pt[0] - x0 + pad).toFixed(3)}" y="${(y1 + pad - f.pt[1]).toFixed(3)}" font-size="${fs}" fill="#43d9ff" style="pointer-events:none" dominant-baseline="hanging">-${st[i]}</text>` : '').join('');
    $$('#dxsvg polygon').forEach(e => e.onclick = () => { const i = +e.dataset.f; sel.has(i) ? sel.delete(i) : sel.add(i); draw() });
    $('#dxSel').textContent = sel.size ? `選了 ${sel.size} 塊` : '還沒選';
  };
  const setSel = v => { if (!sel.size) return toast('先點圖上的區域'); for (const i of sel) st[i] = v; sel.clear(); draw() };
  $('#dxKeep').onclick = () => setSel('keep'); $('#dxHole').onclick = () => setSel('hole');
  $('#dxPk').onclick = () => { const d = num($('#dxDep').value); const T = num(S.form.T); if (!(d > 0)) return toast('深度要大於 0'); if (T > 0 && d >= T) return toast(`深度 ${d} 已經 ≥ 板厚 ${T}，要切穿請按「挖穿」`, 5000); lastDepth = d; LS.set('dxfDepth', d); setSel(d) };
  $('#dxClr').onclick = () => { sel.clear(); draw() };
  $('#dxOk').onclick = async () => {
    const r = await api('/api/dxf', { json: { fid, status: st } }); if (!r.ok) return toast('❌ ' + r.message, 5000);
    const idx = S.parts.findIndex(p => p.fid === fid), old = S.parts.filter(p => p.fid === fid);
    for (const p of r.parts) { const o = old.find(x => x.solid === p.solid) || old[0]; p.qty = o ? o.qty : 1 }
    S.parts = S.parts.filter(p => p.fid !== fid); S.parts.splice(idx < 0 ? S.parts.length : idx, 0, ...r.parts);
    S.res = null; closeModal(); drawParts(); const e = $('#res'); if (e) e.innerHTML = '';
    toast(`✅ ${r.parts.length} 個零件，${r.parts.reduce((a, p) => a + p.pockets.length, 0)} 個挖槽深度`);
  };
  draw();
}

/* ------------------------------------------------------------ ▶ 模擬（一層一層切下去） */
async function simulate(box, name) {
  modal(`<h2>▶ 模擬：${esc(name)}</h2><p class="mut">讀取中…</p>`, true);
  const j = await api(`/api/sim?box=${box}&name=${encodeURIComponent(name)}`); if (!j.ok) return modal(`<div class="msg e">${esc(j.message)}</div>`);
  const sm = j.sim, M = sm.moves, T = sm.time || 1;
  const sh = (S.res && S.res.sheet) || null;
  modal(`<h2>▶ 模擬：${esc(name)}</h2>
   <canvas class="sim" id="cv"></canvas>
   <div class="row" style="margin-top:8px"><div class="seg" id="vm"><button data-v="2" class="on">2D</button><button data-v="3">🧊 2.5D</button></div><button class="b acc" id="play">▶ 播放</button>
   <div class="seg" id="spd"><button data-s="10">10×</button><button data-s="40" class="on">40×</button><button data-s="150">150×</button><button data-s="600">600×</button></div>
   <span id="info" class="mut" style="font-variant-numeric:tabular-nums"></span></div>
   <input type="range" id="tl" min="0" max="${T}" step="${T / 2000}" value="0" style="margin-top:10px">
   <p class="mut" style="font-size:12px;margin:4px 0 0" id="simTip">顏色越深＝切越深；黑色＝切穿。拉桿可以拖、手機可以滑。</p>`, true);
  const cv = $('#cv'), ctx = cv.getContext('2d');
  const xs = M.map(m => m[0]), ys = M.map(m => m[1]);
  let X0 = Math.min(0, ...xs), Y0 = Math.min(0, ...ys), X1 = Math.max(...xs), Y1 = Math.max(...ys);
  if (sh) { X1 = Math.max(X1, sh.L); Y1 = Math.max(Y1, sh.W) }
  const T0 = Math.abs(sm.zmin) || 2, dia = sm.dia || 1.49;
  let W, H, k, ox, oy;
  function size() { const w = cv.clientWidth; W = cv.width = w * devicePixelRatio; k = W / (X1 - X0 + 10); H = cv.height = Math.min((Y1 - Y0 + 10) * k, innerHeight * .62 * devicePixelRatio); k = Math.min(k, H / (Y1 - Y0 + 10)); ox = (W - (X1 - X0) * k) / 2 - X0 * k; oy = (H + (Y1 - Y0) * k) / 2 + Y0 * k; cv.style.height = H / devicePixelRatio + 'px' }
  const P = (x, y) => [ox + x * k, oy - y * k];
  const col = z => { if (z >= 0) return null; const d = Math.min(1, -z / T0); if (-z >= T0 - .05) return '#05070a'; const v = Math.round(200 - 140 * d); return `rgb(${v * .85 | 0},${v * .78 | 0},${v * .55 | 0})` };
  let drawn = 0;
  function stock() { ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, W, H); const [a, b] = P(sh ? 0 : X0, sh ? sh.W : Y1), [c, d] = P(sh ? sh.L : X1, sh ? 0 : Y0); ctx.fillStyle = '#d9c9a3'; ctx.fillRect(a, b, c - a, d - b); drawn = 0 }
  function seg(i) { const a = M[i - 1], b = M[i]; if (b[4] !== 1) return; const c = col(Math.max(a[2], b[2]) < 0 ? Math.min(a[2], b[2]) : 0); if (!c) return;
    ctx.strokeStyle = c; ctx.lineWidth = dia * k; ctx.lineCap = 'round'; ctx.beginPath(); ctx.moveTo(...P(a[0], a[1])); ctx.lineTo(...P(b[0], b[1])); ctx.stroke() }
  let img = null;
  function render(t) {
    let n = M.findIndex(m => m[3] > t); if (n < 0) n = M.length;
    if (n < drawn) { stock() } else if (img) ctx.putImageData(img, 0, 0);
    for (let i = Math.max(1, drawn); i < n; i++) seg(i);
    drawn = Math.max(drawn, n); img = ctx.getImageData(0, 0, W, H);
    const m = M[Math.max(0, n - 1)], nx = M[Math.min(M.length - 1, n)];
    let px = m[0], py = m[1], pz = m[2];
    if (nx && nx[3] > m[3]) { const f = (t - m[3]) / (nx[3] - m[3]); if (f > 0 && f < 1) { px += (nx[0] - m[0]) * f; py += (nx[1] - m[1]) * f; pz += (nx[2] - m[2]) * f } }
    const [cx, cy] = P(px, py); ctx.beginPath(); ctx.arc(cx, cy, Math.max(4, dia * k * .6), 0, 7); ctx.fillStyle = pz > 0 ? '#43d9ffaa' : '#e51e63'; ctx.fill(); ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.5; ctx.stroke();
    $('#info').textContent = `${fmtT(t)} / ${fmtT(T)}　X${px.toFixed(2)} Y${py.toFixed(2)} Z${pz.toFixed(2)}`;
  }
  // ---- 🧊 2.5D：拖曳旋轉、滾輪／兩指縮放；深度放大顯示
  let v3 = false, yaw = -0.45, pitch = 0.8, zoom = 1, tNow = 0;
  const SX = sh ? sh.L : X1, SY = sh ? sh.W : Y1, CX = (X0 + SX) / 2, CY = (Y0 + SY) / 2, SPAN = Math.max(SX - X0, SY - Y0, 1);
  const EZ = Math.max(1, SPAN * 0.04 / T0);
  function prj(x, y, z) { const a = x - CX, b = y - CY, xr = a * Math.cos(yaw) - b * Math.sin(yaw), yr = a * Math.sin(yaw) + b * Math.cos(yaw), kk = k * zoom * 0.9;
    return [W / 2 + xr * kk, H / 2 - (yr * Math.cos(pitch) + z * EZ * Math.sin(pitch)) * kk] }
  function render3(t) {
    tNow = t; let n = M.findIndex(m => m[3] > t); if (n < 0) n = M.length;
    ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, W, H);
    const quad = (z, fill, stroke) => { const c = [[X0, Y0], [SX, Y0], [SX, SY], [X0, SY]].map(([x, y]) => prj(x, y, z)); ctx.beginPath(); c.forEach((p, i) => i ? ctx.lineTo(...p) : ctx.moveTo(...p)); ctx.closePath(); if (fill) { ctx.fillStyle = fill; ctx.fill() } if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1; ctx.stroke() } };
    quad(-T0, '#3a3326', '#6b5f48');
    for (const [x, y] of [[X0, Y0], [SX, Y0], [SX, SY], [X0, SY]]) { ctx.beginPath(); ctx.moveTo(...prj(x, y, 0)); ctx.lineTo(...prj(x, y, -T0)); ctx.strokeStyle = '#6b5f48'; ctx.stroke() }
    quad(0, '#d9c9a355', '#d9c9a3');
    const B = {}; // 依深度分組，一次畫一條路徑
    for (let i = 1; i < n; i++) { const a = M[i - 1], b = M[i]; if (b[4] !== 1 || Math.max(a[2], b[2]) >= 0) continue; const z = Math.min(a[2], b[2]), key = -z >= T0 - .05 ? 'thr' : Math.round(-z / T0 * 6); (B[key] = B[key] || []).push(a, b) }
    for (const key in B) { ctx.beginPath(); const L = B[key]; for (let i = 0; i < L.length; i += 2) { ctx.moveTo(...prj(L[i][0], L[i][1], L[i][2])); ctx.lineTo(...prj(L[i + 1][0], L[i + 1][1], L[i + 1][2])) }
      ctx.strokeStyle = key === 'thr' ? '#e51e63' : `hsl(${190 - key * 12},85%,${68 - key * 5}%)`; ctx.lineWidth = Math.max(1, dia * k * zoom * 0.35); ctx.lineCap = 'round'; ctx.stroke() }
    const m = M[Math.max(0, n - 1)]; const [cx, cy] = prj(m[0], m[1], m[2]), [tx, ty] = prj(m[0], m[1], m[2] + 6 / EZ);
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(tx, ty); ctx.stroke(); ctx.beginPath(); ctx.arc(cx, cy, 4, 0, 7); ctx.fillStyle = m[2] > 0 ? '#43d9ff' : '#e51e63'; ctx.fill();
    $('#info').textContent = `${fmtT(t)} / ${fmtT(T)}　X${m[0].toFixed(2)} Y${m[1].toFixed(2)} Z${m[2].toFixed(2)}`;
  }
  const draw = t => v3 ? render3(t) : render(t);
  let drag = null; const pts = new Map();
  cv.onpointerdown = e => { if (!v3) return; cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = { yaw, pitch, x: e.clientX, y: e.clientY, d: pts.size === 2 ? Math.hypot(...[...pts.values()].reduce((a, b) => [a[0] - b[0], a[1] - b[1]])) : 0, zoom } };
  cv.onpointermove = e => { if (!v3 || !drag || !pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const d = Math.hypot(...[...pts.values()].reduce((a, b) => [a[0] - b[0], a[1] - b[1]])); if (drag.d) zoom = Math.min(8, Math.max(.3, drag.zoom * d / drag.d)) }
    else { yaw = drag.yaw + (e.clientX - drag.x) * 0.008; pitch = Math.min(1.45, Math.max(0, drag.pitch + (e.clientY - drag.y) * 0.006)) }
    render3(tNow) };
  cv.onpointerup = cv.onpointercancel = e => { pts.delete(e.pointerId); if (!pts.size) drag = null };
  cv.onwheel = e => { if (!v3) return; e.preventDefault(); zoom = Math.min(8, Math.max(.3, zoom * (e.deltaY < 0 ? 1.15 : 0.87))); render3(tNow) };
  $$('#vm button').forEach(b => b.onclick = () => { v3 = b.dataset.v === '3'; $$('#vm button').forEach(x => x.classList.toggle('on', x === b));
    $('#simTip').textContent = v3 ? `拖曳旋轉、滾輪／兩指縮放。深度放大 ${EZ.toFixed(0)} 倍顯示；藍→深藍＝越切越深，紅＝切穿。` : '顏色越深＝切越深；黑色＝切穿。拉桿可以拖、手機可以滑。';
    if (!v3) { stock(); img = null; drawn = 0 } draw(+tl.value) });
  size(); stock(); render(0);
  let playing = false, spd = 40, lastTs = 0, raf = 0;
  const tl = $('#tl');
  tl.oninput = () => { playing = false; $('#play').textContent = '▶ 播放'; draw(+tl.value) };
  $$('#spd button').forEach(b => b.onclick = () => { spd = +b.dataset.s; $$('#spd button').forEach(x => x.classList.toggle('on', x === b)) });
  function loop(ts) { if (!playing) return; const dt = lastTs ? (ts - lastTs) / 1000 : 0; lastTs = ts; let t = +tl.value + dt * spd; if (t >= T) { t = T; playing = false; $('#play').textContent = '▶ 播放' } tl.value = t; draw(t); raf = requestAnimationFrame(loop) }
  $('#play').onclick = () => { playing = !playing; $('#play').textContent = playing ? '⏸ 暫停' : '▶ 播放'; if (playing) { if (+tl.value >= T) { tl.value = 0; if (!v3) stock() } lastTs = 0; raf = requestAnimationFrame(loop) } };
  S.simStop = () => { playing = false; cancelAnimationFrame(raf); S.simStop = null };
}

/* ------------------------------------------------------------ 🧊 3D 看方向、選底面 */
function view3d(p) {
  if (!p) return;
  modal(`<h2>🧊 ${esc(p.name)}：哪一面朝下？</h2>
   ${(p.ask || []).map(w => `<div class="msg w">❓ ${esc(w)}</div>`).join('')}
   <canvas class="sim" id="c3" style="height:52vh"></canvas>
   <div class="row" style="margin-top:10px"><button class="b" id="flip">🔄 翻面（換另一面朝下）</button>
   ${p.axes > 1 ? `<button class="b" id="axis">↪ 換板厚方向（${(p.axis || 0) + 1}／${p.axes}）</button>` : ''}
   <button class="b acc" id="ok3">✔ 就是這樣</button><span class="mut" style="font-size:12.5px">拖曳旋轉、滾輪／兩指縮放。灰色地板＝機台，貼著地板的是底面；藍色＝口袋（從上面挖）。</span></div>`, true);
  const cv = $('#c3'), ctx = cv.getContext('2d');
  let yaw = -0.6, pitch = 0.6, zoom = 1;
  const [x0, y0, x1, y1] = p.bbox, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, R = Math.hypot(x1 - x0, y1 - y0) / 2 || 10, T = p.thickness;
  // 面：上（z=0）、底（z=-T）、側面、口袋底
  const faces = [];
  const loops = p.outline.map(pl => pl.map(([x, y]) => [x - cx, y - cy]));
  faces.push({ loops, z: -T, col: [150, 156, 166], bottom: true });
  for (const L of loops) for (let i = 0; i < L.length; i++) { const a = L[i], b = L[(i + 1) % L.length]; faces.push({ quad: [[a[0], a[1], 0], [b[0], b[1], 0], [b[0], b[1], -T], [a[0], a[1], -T]], col: [120, 128, 140] }) }
  const pk = (p.pocket_loops || []).map(q => ({ loops: q.polys.map(pl => pl.map(([x, y]) => [x - cx, y - cy])), z: -q.depth, col: [67, 170, 220] }));
  for (const q of pk) faces.push(q);
  faces.push({ loops, z: 0, col: [205, 212, 222], top: true, holes: pk.flatMap(q => q.loops) });
  function proj(x, y, z) {
    const cyw = Math.cos(yaw), syw = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    let X = x * cyw - y * syw, Y = x * syw + y * cyw, Z = z + T / 2;
    const Y2 = Y * cp - Z * sp, Z2 = Y * sp + Z * cp;
    const s = Math.min(cv.width, cv.height) / (2.6 * R) * zoom;
    return [cv.width / 2 + X * s, cv.height / 2 - Z2 * s, Y2];
  }
  function draw() {
    cv.width = cv.clientWidth * devicePixelRatio; cv.height = cv.clientHeight * devicePixelRatio;
    ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, cv.width, cv.height);
    // 地板（機台）
    const g = [[-R * 1.4, -R * 1.4], [R * 1.4, -R * 1.4], [R * 1.4, R * 1.4], [-R * 1.4, R * 1.4]].map(([x, y]) => proj(x, y, -T - 0.02));
    ctx.beginPath(); g.forEach((q, i) => i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1])); ctx.closePath(); ctx.fillStyle = '#2a323c'; ctx.fill();
    const L = [];
    for (const f of faces) {
      if (f.quad) { const q = f.quad.map(v => proj(...v)); L.push({ d: q.reduce((a, v) => a + v[2], 0) / 4, f, polys: [q] }) }
      else { const polys = f.loops.map(pl => pl.map(([x, y]) => proj(x, y, f.z))); const ex = f.holes ? f.holes.map(pl => pl.map(([x, y]) => proj(x, y, f.z))) : []; const all = polys.flat(); L.push({ d: all.reduce((a, v) => a + v[2], 0) / all.length + (f.top ? -0.001 : 0), f, polys: polys.concat(ex) }) }
    }
    L.sort((a, b) => b.d - a.d);
    const sp = Math.sin(pitch);
    for (const it of L) {
      ctx.beginPath(); for (const pl of it.polys) { pl.forEach((q, i) => i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1])); ctx.closePath() }
      let [r, g2, b] = it.f.col; const sh = it.f.quad ? 0.75 + 0.25 * Math.abs(Math.cos(yaw)) : (it.f.top || it.f.z < 0 && !it.f.bottom ? (sp > 0 ? 1 : 0.55) : (sp > 0 ? 0.55 : 1));
      ctx.fillStyle = `rgb(${r * sh | 0},${g2 * sh | 0},${b * sh | 0})`; ctx.fill('evenodd'); ctx.strokeStyle = '#0b0f1466'; ctx.lineWidth = 1; ctx.stroke();
    }
  }
  draw();
  let drag = null, pts = new Map();
  cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = [e.clientX, e.clientY, yaw, pitch] };
  cv.onpointermove = e => { if (!pts.has(e.pointerId)) return; const prev = pts.get(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const [a, b] = [...pts.values()]; const d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (S.pd) zoom = Math.max(.3, Math.min(6, zoom * d / S.pd)); S.pd = d; draw(); return }
    if (drag) { yaw = drag[2] + (e.clientX - drag[0]) * 0.01; pitch = Math.max(-1.5, Math.min(1.5, drag[3] + (e.clientY - drag[1]) * 0.01)); draw() } };
  cv.onpointerup = cv.onpointercancel = e => { pts.delete(e.pointerId); S.pd = 0; if (!pts.size) drag = null };
  cv.onwheel = e => { e.preventDefault(); zoom = Math.max(.3, Math.min(6, zoom * (e.deltaY < 0 ? 1.12 : 0.89))); draw() };
  const re = async (axis, flip) => { const j = await api('/api/orient', { json: { id: p.id, axis, flip } }); if (!j.ok) return toast('❌ ' + j.message);
    const i = S.parts.findIndex(x => x.id === p.id); j.part.qty = S.parts[i].qty; j.part.ask = []; S.parts[i] = j.part; drawParts(); view3d(j.part) };
  $('#flip').onclick = () => re(p.axis || 0, !p.flipped);
  if ($('#axis')) $('#axis').onclick = () => re(((p.axis || 0) + 1) % p.axes, false);
  $('#ok3').onclick = () => { const i = S.parts.findIndex(x => x.id === p.id); if (i >= 0) S.parts[i].ask = []; closeModal(); drawParts() };
}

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
  tsLoad(); updLoad();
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
  <h3>固定的規矩</h3><ul><li>零點：XY 在板材左下角，Z0＝零件頂面；上機校平台後往上扣「板厚＋布膠 0.3」（2 mm 板扣 2.3）</li>
  <li>外形切到「板厚＋0.1」；分層平均分；先挖槽（淺到深）、再外形；每層先切孔、最後才切外框</li>
  <li>加工中提刀 8；最後一刀結束抬到 25 才停主軸</li><li>空中往下用 F1200，碰到料才換下刀速率</li>
  <li>順銑（外框順時針、孔逆時針）、電腦補正、沒有進退刀；尖的內角自動留刀的圓角，不會切到外形</li>
  <li>NC 沒有中文、括號註解、G28；同名不覆蓋（自動 -02、-03…）；輸出前自己檢查每一圈都有回到起點</li></ul>
  <h3>NC 機收檔案</h3><ol><li>NC 機也裝 PlateCut，⚙ 設定 → 角色選「NC 機」、收件資料夾設成機台讀檔的資料夾、打開「開機自動啟動」</li>
  <li>每台都設一樣的「裝置配對碼」、打開「遠端」</li><li>出檔電腦算好後按「📤 傳到裝置…」選 NC 機 → 檔案直接出現在那個資料夾</li></ol>
  <h3>手機／平板</h3><p>功能跟電腦一樣（隨身碟＝插在電腦上的那支）。設定 → 手機／平板 → 設 PIN、打開遠端，手機用 Chrome 開網址、輸入 PIN、加到主畫面。</p></div>`;
}

boot();
