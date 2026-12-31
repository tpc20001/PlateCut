'use strict';
/* PlateCut 共用畫面（電腦版 app.js 和網頁版 web.js 都載入這一份）
   需要外面先定義：S（狀態）、drawParts()、PCX（資料轉接：dxfView／dxfSet／sim／orient）。 */
const $ = (s, e = document) => e.querySelector(s), $$ = (s, e = document) => [...e.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LS = { get(k, d) { try { const v = localStorage.getItem('pc_' + k); return v == null ? d : JSON.parse(v) } catch (e) { return d } },
  set(k, v) { try { localStorage.setItem('pc_' + k, JSON.stringify(v)) } catch (e) { } } };
const fmtT = s => { s = Math.round(s); const m = Math.floor(s / 60), x = s % 60; return m ? `${m} 分 ${String(x).padStart(2, '0')} 秒` : `${x} 秒` };
const fmtB = b => b > 1e6 ? (b / 1e6).toFixed(1) + ' MB' : b > 1e3 ? (b / 1e3).toFixed(0) + ' KB' : b + ' B';
const num = v => { const x = parseFloat(String(v).replace(',', '.')); return isFinite(x) ? x : NaN };
/* 🧪 測試檔（電腦版、網頁版同一份清單；檔案在 app/demo） */
const DEMOS = [['AO01A-20250106.STEP', 'AO01A 無人機機架（組合件，4／8 mm）'], ['AN01-bakelite-plates-20261231.STEP', 'AN01 電木板（7 片，2／4 mm，有沉頭、馬達座狹長槽）']];
function demoPick(load) {
  modal(`<h2>🧪 測試檔</h2><div class="demos">${DEMOS.map(([f, t], i) => `<button class="b" data-demo="${i}">${esc(t)}</button>`).join('')}</div>`);
  $$('#mbox [data-demo]').forEach(b => b.onclick = () => { closeModal(); load(DEMOS[+b.dataset.demo][0]) });
}
function toast(t, ms = 2600) { const e = $('#toast'); e.textContent = t; e.classList.add('on'); clearTimeout(toast.h); toast.h = setTimeout(() => e.classList.remove('on'), ms) }

function outlineSvg(p, w = 84, h = 60) {
  const [x0, y0, x1, y1] = p.bbox, k = Math.min((w - 8) / (x1 - x0 || 1), (h - 8) / (y1 - y0 || 1));
  const P = pl => pl.map(([x, y]) => `${((x - x0) * k + 4).toFixed(1)},${(h - 4 - (y - y0) * k).toFixed(1)}`).join(' ');
  return `<svg viewBox="0 0 ${w} ${h}">${p.outline.map(pl => `<polygon points="${P(pl)}" fill="none" stroke="#c4cdd8" stroke-width="1"/>`).join('')}${(p.pocket_outline || []).map(pl => `<polygon points="${P(pl)}" fill="#43d9ff22" stroke="#43d9ff" stroke-width=".8"/>`).join('')}</svg>`;
}
/* 排版圖的看法：'frame'＝機台框（固定大小，預設 400×300，每片同比例）、'range'＝放大到加工範圍、'sheet'＝整片板（存 JPG 用） */
function machine() { const m = LS.get('machine', [400, 300]); return [+m[0] || 400, +m[1] || 300] }
function sheetView() { return LS.get('sheetView', 'frame') }
function viewBar() { const v = sheetView(), [mx, my] = machine();
  return `<div class="vbar"><button class="b sm${v === 'frame' ? ' on' : ''}" data-sv="frame" title="每片都畫在同樣大小的機台框裡">🔲 機台框 ${mx}×${my}</button><button class="b sm${v === 'range' ? ' on' : ''}" data-sv="range" title="放大到加工範圍">🔍 加工範圍</button><button class="b sm" id="svM" title="改機台大小">✎</button></div>` }
function bindViewBar(redraw) {
  $$('[data-sv]').forEach(b => b.onclick = () => { LS.set('sheetView', b.dataset.sv); redraw() });
  if ($('#svM')) $('#svM').onclick = () => { const [mx, my] = machine(); const t = prompt('機台大小 X × Y（mm）', `${mx} x ${my}`); if (!t) return; const n = t.split(/[^\d.]+/).map(Number).filter(v => v > 0); if (n.length >= 2) { LS.set('machine', [n[0], n[1]]); redraw() } };
}
/* 每一種深度一行：pocket -1.0 mm　8 刀　42 秒（kind+深度相同的合在一起，照加工順序） */
function stepRows(steps) {
  const m = new Map();
  for (const t of steps || []) { const k = t.kind + '|' + t.depth; const o = m.get(k) || Object.assign({}, t, { time: 0, count: 0 }); o.time += t.time; o.count += t.count; m.set(k, o) }
  const nm = { pocket: 'pocket', contour: 'contour', trim: '✂ trim' };
  return `<div class="lv">${[...m.values()].map(t => `<div class="lvr ${t.kind}"><b>${nm[t.kind] || t.kind}</b><span class="n">-${(+t.depth).toFixed(2).replace(/0$/, '')} mm</span><span class="mut">${t.layers} 刀 × ${t.each}${t.count > 1 ? `　${t.count} 處` : ''}</span><span class="n tm">${fmtT(t.time)}</span></div>`).join('')}</div>`;
}
/* 挖槽方式（像 Mastercam 的選單，有小圖示） */
const PK_MODES = [['offset', '平行環切', '由內往外'], ['offset_out', '平行環切', '由外往內'], ['zigzag', '雙向', ''], ['oneway', '單向', '']];
function pkIcon(m) {
  const g = { offset: '<rect x="3" y="3" width="22" height="22"/><rect x="7.5" y="7.5" width="13" height="13"/><rect x="12" y="12" width="4" height="4"/><path d="M14 14 L14 14" stroke-width="3"/>',
    offset_out: '<rect x="3" y="3" width="22" height="22"/><rect x="7.5" y="7.5" width="13" height="13"/><rect x="12" y="12" width="4" height="4"/><path d="M3 3 l4 4" />',
    zigzag: '<path d="M4 5 H24 V10 H4 V15 H24 V20 H4 V24 H24"/>', oneway: '<path d="M4 5 H24 M4 10 H24 M4 15 H24 M4 20 H24 M4 24 H24"/>' }[m];
  return `<svg viewBox="0 0 28 28" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.6">${g}</svg>`;
}
function pkPicker(cur) { return `<div class="pkm" id="fPk">${PK_MODES.map(([k, a, b]) => `<button data-pk="${k}" class="${(cur || 'offset') === k ? 'on' : ''}" title="${a}${b ? '（' + b + '）' : ''}">${pkIcon(k)}<span>${a}${b ? `<small>${b}</small>` : ''}</span></button>`).join('')}</div>` }
/* 槽：同深度合在一起 → 「-1 ×6、-2 ×3」 */
function pkSum(ds) { const m = new Map(); for (const d of ds || []) m.set(d, (m.get(d) || 0) + 1); return [...m].sort((a, b) => a[0] - b[0]).map(([d, n]) => `-${d}${n > 1 ? ' ×' + n : ''}`).join('、') }
function sheetSvg(s, sh, mode) {
  const pad = 6, L = s.L || sh.L, W = s.W || sh.W; mode = mode || sheetView();
  let g = '';
  const [mx, my] = machine();
  if (mode === 'frame') g += `<rect x="0" y="${-my}" width="${mx}" height="${my}" fill="none" stroke="#43d9ff55" stroke-width=".8" stroke-dasharray="4 3"/>`;
  g += `<rect x="0" y="${-W}" width="${L}" height="${W}" fill="#1b232d" stroke="#5a6676" stroke-width=".6"/>`;
  for (const p of s.parts) for (const pa of p.paths) g += `<polygon points="${pa.map(([x, y]) => `${x.toFixed(2)},${(-y).toFixed(2)}`).join(' ')}" fill="none" stroke="#c4cdd8" stroke-width=".35"/>`;
  s.parts.forEach((p, i) => { const r = s.rects[i]; g += `<text x="${(r[0] + r[2]) / 2}" y="${-(r[1] + r[3]) / 2}" font-size="${Math.max(3, Math.min(8, (r[2] - r[0]) / 8))}" fill="#43d9ff" text-anchor="middle" dominant-baseline="middle" opacity=".85">${i + 1}</text>` });
  if (s.trim && s.trim.path) g += `<polyline points="${s.trim.path.map(([x, y]) => `${x},${-y}`).join(' ')}" fill="none" stroke="#e51e63" stroke-width="1.2" stroke-dasharray="3 2"/>`;
  const D = S.draw[String(s.index)];
  if (D && D.length) g += `<polyline points="${D.map(([x, y]) => `${x},${-y}`).join(' ')}" fill="none" stroke="#f0ad4e" stroke-width="1" opacity="${S.drawing === String(s.index) ? 1 : .45}"/>` + D.map(([x, y]) => `<circle cx="${x}" cy="${-y}" r="1.8" fill="#f0ad4e"/>`).join('');
  g += `<circle cx="0" cy="0" r="2" fill="#45d483"/><text x="3" y="-3" font-size="5" fill="#45d483">0,0</text>`;
  const lkd = sheetLocked(s, sh);
  if (mode !== 'sheet' && !lkd) { const hr = Math.max(L, W) * 0.022; g += `<g class="rsz"><rect class="rbox" x="0" y="${-W}" width="${L}" height="${W}" fill="none" stroke="#e51e63" stroke-width="1" stroke-dasharray="5 3" opacity=".0"/><text class="rlab" x="${L}" y="${-W - hr * 1.6}" font-size="${hr * 1.5}" fill="#ff8fb3" text-anchor="end"></text><circle class="rh" data-t="${s.T || sh.T}" data-gi="${s.gi || 0}" cx="${L}" cy="${-W}" r="${hr}" fill="#e51e63" stroke="#fff" stroke-width="${hr * 0.2}" style="cursor:nwse-resize"><title>拖曳改這種板厚的板材大小（點兩下回預設）</title></circle></g>` }
  let vb = [-pad, -W - pad, L + 2 * pad, W + 2 * pad];
  if (mode === 'frame') { const X = Math.max(L, mx), Y = Math.max(W, my); vb = [-pad, -Y - pad, X + 2 * pad, Y + 2 * pad] }
  else if (mode === 'range') { const rs = s.rects || []; if (rs.length) { const x0 = Math.min(...rs.map(r => r[0])), y0 = Math.min(...rs.map(r => r[1])), x1 = Math.max(...rs.map(r => r[2]), ...(s.trim && s.trim.path ? s.trim.path.map(p => Math.min(p[0], L)) : [])), y1 = Math.max(...rs.map(r => r[3]), ...(s.trim && s.trim.path ? s.trim.path.map(p => Math.min(p[1], W)) : [])), q = Math.max(4, (x1 - x0) * 0.03); vb = [Math.min(x0, 0) - q, -y1 - q, x1 - Math.min(x0, 0) + 2 * q, y1 - Math.min(y0, 0) + 2 * q] } }
  return `<svg data-sheet="${s.index}" data-mode="${mode}" viewBox="${vb.join(' ')}" style="${S.drawing === String(s.index) ? 'outline:2px solid #f0ad4e;cursor:crosshair' : ''}">${g}</svg>`;
}

/* ------------------------------------------------------------ 💾 存檔（NC＋同檔名 JPG 排版圖） */
async function sheetJpg(idx) {
  const s = S.res && S.res.result.sheets[idx]; if (!s) return ''; const svg = new DOMParser().parseFromString(sheetSvg(s, S.res.sheet, 'sheet').replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"'), 'image/svg+xml').documentElement;
  try {
    const r = S.res, m = r.mat || {}, sh = Object.assign({}, r.sheet, s.T ? { T: s.T } : {}, s.L ? { L: s.L, W: s.W } : {});
    // 範圍：L 形（或直切）裁板線切下來的那塊 X × Y；沒有裁板就用刀路範圍；Z＝板厚
    let X = s.range ? s.range[2] : sh.L, Y = s.range ? s.range[3] : sh.W;
    if (s.trim && s.trim.path) { const px = s.trim.path.map(p => p[0]).filter(v => v > 0 && v < sh.L), py = s.trim.path.map(p => p[1]).filter(v => v > 0 && v < sh.W); X = px.length ? Math.max(...px) : sh.L; Y = py.length ? Math.max(...py) : sh.W }
    const vbn = svg.getAttribute('viewBox').split(/[ ,]+/).map(Number), vb = { width: vbn[2], height: vbn[3] }, Wd = 1600, Hd = Math.round(Wd * vb.height / vb.width), top = 64, rowH = 44;
    const rows = [['檔名', s.saved || s.file, '', ''], ['X（長）', `${X.toFixed(2)} mm`, '板材', `${sh.L} × ${sh.W} × ${sh.T}`], ['Y（寬）', `${Y.toFixed(2)} mm`, '數量', `${s.count} 個`],
      ['Z（厚 T）', `${(+sh.T).toFixed(2)} mm`, '刀具／材料', `${r.tool.id} Ø${r.tool.dia}　${r.mat_name}`], ['裁板', s.trim ? s.trim.kind : '不裁', '轉速／進給／下刀', `S${m.rpm}　F${m.feed}　F${m.plunge}　每層≤${m.step}`],
      ['時間', fmtT(s.stats.time_s), '日期', new Date().toLocaleString()]];
    if (r.result && r.result.how) rows.splice(5, 0, ['排法', r.result.how, '間距／離板邊', `${r.result.spacing != null ? r.result.spacing : ''}`]);
    let src = new XMLSerializer().serializeToString(svg); if (!/xmlns=/.test(src.slice(0, 200))) src = src.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"'); src = src.replace('<svg', `<svg width="${Wd}" height="${Hd}"`);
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
function modal(html, wide) { $('#mbox').innerHTML = `<button class="x" onclick="closeModal()">✕</button>` + html; $('#mbox').style.width = wide ? 'min(1200px,100%)' : ''; $('#modal').hidden = false }
function closeModal() { $('#modal').hidden = true; $('#mbox').innerHTML = ''; if (S.simStop) S.simStop() }
addEventListener('keydown', e => { const m = $('#modal'); if (e.key === 'Escape' && m && !m.hidden) closeModal() });   // Esc 關視窗（電腦版、網頁版都一樣）
$('#modal').onclick = e => { if (e.target.id === 'modal') closeModal() };

/* ------------------------------------------------------------ 🎯 DXF：點區域選 保留／挖穿／挖槽 */
async function dxfEdit(fid) {
  const j = await PCX.dxfView(fid); if (!j.ok) return toast('❌ ' + j.message, 5000);
  const st = j.faces.map(f => f.st), sel = new Set(); let lastDepth = LS.get('dxfDepth', 0.5);
  const [x0, y0, x1, y1] = j.bbox, pad = Math.max(x1 - x0, y1 - y0) * 0.03 + 1, W = x1 - x0 + 2 * pad, H = y1 - y0 + 2 * pad;
  const P = pl => pl.map(([x, y]) => `${(x - x0 + pad).toFixed(3)},${(y1 + pad - y).toFixed(3)}`).join(' ');
  const order = j.faces.map((f, i) => i).sort((a, b) => j.faces[b].area - j.faces[a].area);
  const sw = Math.max(W, H) / 500, fs = Math.max(W, H) / 40;
  modal(`<h2>🎯 選區域：${esc(j.name)}</h2>
    <p class="mut" style="margin:0 0 8px">點圖上的區域（可以點很多塊），再按下面的按鈕。滾輪／兩指縮放，點兩下還原。灰＝保留（材料），虛線空白＝挖穿，藍＝挖槽（數字是深度）。挖槽碰到外框的邊會切出去。不要的圖形（側視圖、文字）按「挖穿」就會拿掉。</p>
    <div style="background:var(--bg2,#0b0e13);border-radius:10px;overflow:hidden;touch-action:manipulation"><svg id="dxsvg" viewBox="0 0 ${W.toFixed(3)} ${H.toFixed(3)}" style="width:100%;max-height:62vh;display:block"></svg></div>
    <div class="row" style="margin-top:10px;flex-wrap:wrap;gap:8px"><span id="dxSel" class="mut">還沒選</span>
      <button class="b" id="dxKeep">▢ 保留</button><button class="b" id="dxHole">◌ 挖穿</button>
      <label class="f" style="align-items:center">深度<input id="dxDep" inputmode="decimal" value="${lastDepth}" style="width:70px"></label><button class="b" id="dxPk">▼ 挖槽</button>
      <button class="b sm" id="dxSame" title="把形狀、大小跟已選的一樣的區域全部選起來">選同樣大小</button><button class="b sm" id="dxClr">取消選取</button><span style="flex:1"></span><button class="b acc" id="dxOk">✅ 套用</button></div>`, true);
  const draw = () => {
    $('#dxsvg').innerHTML = order.map(i => { const f = j.faces[i], s = st[i], on = sel.has(i);
      const fill = s === 'keep' ? '#c4cdd833' : s === 'hole' ? 'rgba(0,0,0,0.001)' : '#43d9ff55';
      return `<polygon data-f="${i}" points="${P(f.poly)}" fill="${on ? '#ff9f1a88' : fill}" stroke="${on ? '#ff9f1a' : s === 'hole' ? '#8994a4' : '#c4cdd8'}" stroke-width="${on ? sw * 2.5 : sw}" ${s === 'hole' && !on ? `stroke-dasharray="${sw * 4} ${sw * 3}"` : ''} style="cursor:pointer"/>` }).join('')
      + j.faces.map((f, i) => typeof st[i] === 'number' ? `<text x="${(f.pt[0] - x0 + pad).toFixed(3)}" y="${(y1 + pad - f.pt[1]).toFixed(3)}" font-size="${fs}" fill="#43d9ff" style="pointer-events:none" dominant-baseline="hanging">-${st[i]}</text>` : '').join('');
    $$('#dxsvg polygon').forEach(e => e.onclick = () => { const i = +e.dataset.f; sel.has(i) ? sel.delete(i) : sel.add(i); draw() });
    $('#dxSel').textContent = sel.size ? `選了 ${sel.size} 塊` : '還沒選';
  };
  // 縮放：滾輪、兩指；放大後拖曳移動；點兩下還原（點一下還是選區域）
  const svg = $('#dxsvg'); let vb = [0, 0, W, H], moved = false; const pts = new Map(); let g0 = null;
  const setVB = () => svg.setAttribute('viewBox', vb.map(v => v.toFixed(3)).join(' '));
  const zoomAt = (cx, cy, f) => { const r = svg.getBoundingClientRect(), k = vb[2] / r.width, px = vb[0] + (cx - r.left) * k, py = vb[1] + (cy - r.top) * (vb[3] / r.height);
    const nw = Math.min(W, Math.max(W / 40, vb[2] * f)), nh = nw * H / W; vb = [px - (px - vb[0]) * nw / vb[2], py - (py - vb[1]) * nh / vb[3], nw, nh]; setVB() };
  svg.onwheel = e => { e.preventDefault(); zoomAt(e.clientX, e.clientY, 1 / wheelK(e)) };
  svg.ondblclick = () => { vb = [0, 0, W, H]; setVB() };
  svg.onpointerdown = e => { pts.set(e.pointerId, [e.clientX, e.clientY]); moved = false; g0 = { vb: vb.slice(), pts: new Map(pts) } };
  svg.onpointermove = e => { if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]); const r = svg.getBoundingClientRect(), k = vb[2] / r.width;
    if (pts.size === 2 && g0 && g0.pts.size === 2) { const [a, b] = [...pts.values()], [a0, b0] = [...g0.pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]), d0 = Math.hypot(a0[0] - b0[0], a0[1] - b0[1]);
      if (d0 > 10) { vb = g0.vb.slice(); zoomAt((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, d0 / d) } moved = true; return }
    const s = g0 && g0.pts.get(e.pointerId); if (!s || vb[2] >= W - 1e-9) return; const dx = e.clientX - s[0], dy = e.clientY - s[1];
    if (Math.hypot(dx, dy) > 5) { moved = true; vb[0] = g0.vb[0] - dx * k; vb[1] = g0.vb[1] - dy * k; setVB() } };
  svg.onpointerup = svg.onpointercancel = e => { pts.delete(e.pointerId); if (!pts.size) g0 = null };
  svg.addEventListener('click', e => { if (moved) { e.stopPropagation(); moved = false } }, true);
  svg.style.touchAction = 'none';
  const setSel = v => { if (!sel.size) return toast('先點圖上的區域'); for (const i of sel) st[i] = v; sel.clear(); draw() };
  $('#dxKeep').onclick = () => setSel('keep'); $('#dxHole').onclick = () => setSel('hole');
  $('#dxPk').onclick = () => { const d = num($('#dxDep').value); const T = num(S.form.T); if (!(d > 0)) return toast('深度要大於 0'); if (T > 0 && d >= T) return toast(`深度 ${d} 已經 ≥ 板厚 ${T}，要切穿請按「挖穿」`, 5000); lastDepth = d; LS.set('dxfDepth', d); setSel(d) };
  $('#dxClr').onclick = () => { sel.clear(); draw() };
  const fsig = f => { const xs = f.poly.map(p => p[0]), ys = f.poly.map(p => p[1]); return [f.area, Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)] };
  $('#dxSame').onclick = () => { if (!sel.size) return toast('先點一塊區域');
    const ref = [...sel].map(i => fsig(j.faces[i])); let n = 0;
    j.faces.forEach((f, i) => { if (sel.has(i)) return; const s = fsig(f); if (ref.some(r => Math.abs(s[0] - r[0]) <= Math.max(0.01, r[0] * 0.01) && ((Math.abs(s[1] - r[1]) < 0.05 && Math.abs(s[2] - r[2]) < 0.05) || (Math.abs(s[1] - r[2]) < 0.05 && Math.abs(s[2] - r[1]) < 0.05)))) { sel.add(i); n++ } });
    draw(); toast(n ? `多選了 ${n} 塊一樣的` : '沒有一樣的') };
  $('#dxOk').onclick = async () => {
    const r = await PCX.dxfSet(fid, st); if (!r.ok) return toast('❌ ' + r.message, 5000);
    const idx = S.parts.findIndex(p => p.fid === fid), old = S.parts.filter(p => p.fid === fid);
    for (const p of r.parts) { const o = old.find(x => x.solid === p.solid) || old[0]; p.qty = o ? o.qty : 1; p.rot90 = o ? o.rot90 : true }
    S.parts = S.parts.filter(p => p.fid !== fid); S.parts.splice(idx < 0 ? S.parts.length : idx, 0, ...r.parts);
    S.res = null; closeModal(); drawParts(); const e = $('#res'); if (e) e.innerHTML = '';
    toast(`✅ ${r.parts.length} 個零件，${r.parts.reduce((a, p) => a + p.pockets.length, 0)} 個挖槽深度`);
  };
  draw();
}

/* ------------------------------------------------------------ ▶ 模擬（一層一層切下去） */
/* ------------------------------------------------------------ 🧊 2.5D 實體切削
   照 NC 的每一段移動，把刀底圓盤掃過的地方從「高度圖」壓下去（每格記這一點被切到多深），
   再用 WebGL2 一個像素一條視線去找最先碰到的面（頂面、槽底、牆、刀具）。沒有 WebGL2 就回傳 null，畫面改用刀路線。 */
const SOLID_FS = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
#define MAXS 400
uniform sampler2D uH;
uniform vec2 uRes, uCtr, uYaw, uPit, uC, uG0;
uniform float uKK, uEZ, uCs, uT, uThr, uTLen;
uniform ivec2 uN;
uniform vec4 uTool;
uniform int uAA;
out vec4 oCol;
const vec3 LDIR = vec3(-0.4505, -0.6007, 0.6607);
const vec3 STOCK = vec3(0.851, 0.788, 0.639);
const vec3 BED = vec3(0.020, 0.027, 0.039);
float Hc(ivec2 c) { return max(texelFetch(uH, clamp(c, ivec2(0), uN - 1), 0).r, -uT); }
float lit(vec3 n) { return 0.52 + 0.48 * max(dot(n, LDIR), 0.0) / 0.6607; }
vec3 floorCol(float dep) { float v = (200.0 - 140.0 * clamp(dep / uT, 0.0, 1.0)) / 255.0; return vec3(0.85, 0.78, 0.55) * v; }
vec4 trace(vec2 fc) {
  vec2 px = vec2(fc.x, uRes.y - fc.y);
  float u = (px.x - uCtr.x) / uKK, v = -(px.y - uCtr.y) / uKK;
  float c = uYaw.x, s = uYaw.y, cp = uPit.x, sp = uPit.y;
  vec3 O = vec3(uC.x + u * c + v * cp * s, uC.y - u * s + v * cp * c, v * sp / uEZ);
  vec3 D = vec3(sp * s, sp * c, -cp / uEZ);
  vec3 bmin = vec3(uG0, -uT), bmax = vec3(uG0 + vec2(uN) * uCs, 0.0);
  float t0 = -1e30, t1 = 1e30; int ax = 2; bool inBox = true;
  for (int k = 0; k < 3; k++) {
    float d = D[k], o = O[k];
    if (abs(d) < 1e-7) { if (o < bmin[k] || o > bmax[k]) inBox = false; }
    else { float ta = (bmin[k] - o) / d, tb = (bmax[k] - o) / d, tn = min(ta, tb), tf = max(ta, tb); if (tn > t0) { t0 = tn; ax = k; } t1 = min(t1, tf); }
  }
  float tHit = 1e30; vec3 col = vec3(0.0);
  if (inBox && t0 <= t1) {
    float t = t0; vec3 p = O + t * D;
    vec2 g = (p.xy - uG0) / uCs;
    ivec2 cI = clamp(ivec2(floor(g)), ivec2(0), uN - 1);
    vec2 dg = D.xy / uCs;
    ivec2 st = ivec2(dg.x > 0.0 ? 1 : -1, dg.y > 0.0 ? 1 : -1);
    bvec2 mv = bvec2(abs(dg.x) > 1e-9, abs(dg.y) > 1e-9);
    vec2 tD = vec2(mv.x ? 1.0 / abs(dg.x) : 1e30, mv.y ? 1.0 / abs(dg.y) : 1e30);
    vec2 tM = vec2(mv.x ? t + (dg.x > 0.0 ? float(cI.x) + 1.0 - g.x : g.x - float(cI.x)) * tD.x : 1e30,
                   mv.y ? t + (dg.y > 0.0 ? float(cI.y) + 1.0 - g.y : g.y - float(cI.y)) * tD.y : 1e30);
    int axis = ax, kind = 0; float hz = 0.0; vec3 n = vec3(0.0, 0.0, 1.0);
    for (int i = 0; i < MAXS; i++) {
      float h = Hc(cI), z = O.z + t * D.z;
      if (z <= h + 1e-4) {
        if (axis == 2 || z >= h - 2e-4) { kind = 1; hz = h; } else { kind = 2; hz = z; n = axis == 0 ? vec3(-float(st.x), 0.0, 0.0) : vec3(0.0, -float(st.y), 0.0); }
        tHit = t; break;
      }
      float tn = min(tM.x, tM.y), tz = (h - O.z) / D.z;
      if (tz <= tn) { kind = 1; hz = h; tHit = tz; break; }
      if (tn >= t1) break;
      t = tn;
      if (tM.x < tM.y) { cI.x += st.x; tM.x += tD.x; axis = 0; } else { cI.y += st.y; tM.y += tD.y; axis = 1; }
      if (cI.x < 0 || cI.y < 0 || cI.x >= uN.x || cI.y >= uN.y) break;
      if (i == MAXS - 1) { kind = 3; tHit = t; }
    }
    if (kind == 1) {                                   // 頂面／槽底／切穿看到的檯面
      float dep = -hz;
      if (dep >= uThr) col = BED;
      else {
        float occ = 0.0, low = 0.0;
        for (int k = 0; k < 8; k++) { float a = float(k) * 0.7853982; float hh = Hc(cI + ivec2(floor(vec2(cos(a), sin(a)) * 2.5 + 0.5)));
          occ += clamp((hh - hz) / 0.8, 0.0, 1.0); low = max(low, hz - hh); }
        col = (dep < 1e-3 ? STOCK : floorCol(dep)) * (1.0 - 0.32 * occ / 8.0);
        if (dep < 1e-3 && low > 0.02) col *= 0.9;         // 頂面的邊：稍微深一點，輪廓比較清楚
      }
    } else if (kind == 2) {                            // 牆：用附近的高度差算出平滑的法線
      vec2 gr = vec2(0.0);
      for (int k = 0; k < 48; k++) { float a = float(k) * 0.1308997, rr = k - (k / 3) * 3 == 0 ? 2.5 : (k - (k / 3) * 3 == 1 ? 4.0 : 5.5); vec2 d = vec2(cos(a), sin(a)); gr += d * Hc(cI + ivec2(floor(d * rr + 0.5))); }
      float gL = length(gr); vec3 ns = gL > 1e-4 ? vec3(-gr / gL, 0.0) : n;
      if (dot(ns, -D) < 0.05) ns = n;
      float dep = clamp(-hz / uT, 0.0, 1.0);
      col = STOCK * 0.74 * lit(ns) * (1.0 - 0.38 * dep);
    } else if (kind == 3) col = BED;
  }
  if (uTLen > 0.0) {                                    // 刀具：直立圓柱（刀尖在 uTool.z）
    vec2 q = O.xy - uTool.xy; float r = uTool.w, zb = uTool.z, zt = uTool.z + uTLen;
    float A = dot(D.xy, D.xy), tt = 1e30; vec3 tn_ = vec3(0.0, 0.0, 1.0);
    if (A < 1e-12) { if (dot(q, q) <= r * r) tt = (zt - O.z) / D.z; }
    else {
      float B = dot(q, D.xy), Cq = dot(q, q) - r * r, disc = B * B - A * Cq;
      if (disc > 0.0) {
        float sq = sqrt(disc), ta = (-B - sq) / A, tb = (-B + sq) / A, za = O.z + ta * D.z;
        if (za <= zt && za >= zb) { tt = ta; tn_ = vec3((q + ta * D.xy) / r, 0.0); }
        else if (za > zt) { float tc = (zt - O.z) / D.z; if (tc >= ta && tc <= tb) tt = tc; }
      }
    }
    if (tt < tHit) {
      tHit = tt; float zh = O.z + tt * D.z;
      vec3 steel = vec3(0.80, 0.83, 0.87) * (0.45 + 0.55 * max(dot(tn_, LDIR), 0.0) / 0.6607);
      vec3 tip = uTool.z < 0.0 ? vec3(0.898, 0.118, 0.388) : vec3(0.263, 0.851, 1.0);
      col = zh - zb < min(1.2, uTLen * 0.12) && tn_.z < 0.5 ? mix(steel, tip, 0.85) : steel;
    }
  }
  return tHit > 9e29 ? vec4(0.0) : vec4(col, 1.0);
}
void main() {
  vec4 a = vec4(0.0); int n = uAA > 1 ? 4 : 1; float o = uAA > 1 ? 0.25 : 0.0;   // 靜止時一個像素看 4 條視線（去鋸齒），拖曳和播放時 1 條
  for (int k = 0; k < 4; k++) { if (k >= n) break; vec4 c = trace(gl_FragCoord.xy + vec2(k == 0 || k == 3 ? -o : o, k < 2 ? -o : o)); a += vec4(c.rgb * c.a, c.a); }
  a /= float(n);
  if (a.a < 0.01) discard;
  oCol = vec4(a.rgb / a.a, a.a);
}`;
function simSolid(glc, M, AR, o) {
  let gl = null;
  try { gl = glc.getContext('webgl2', { antialias: false, alpha: true, premultipliedAlpha: false, preserveDrawingBuffer: true }) } catch (e) { }
  if (!gl) return null;
  const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s };
  let prog, tex, MAXT = 4096;
  try {
    prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, '#version 300 es\nvoid main(){ vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0); gl_Position = vec4(p, 0.0, 1.0); }'));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, SOLID_FS)); gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    MAXT = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE), 8192);
    tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, 1, 1, 0, gl.RED, gl.FLOAT, new Float32Array(1));
    if (gl.getError() !== gl.NO_ERROR) throw new Error('R32F texture');
  } catch (e) { console.warn('2.5D 實體：這台不支援，改用刀路線', e); return null }
  const U = {}; for (const k of ['uH', 'uRes', 'uCtr', 'uYaw', 'uPit', 'uC', 'uG0', 'uKK', 'uEZ', 'uCs', 'uT', 'uThr', 'uTLen', 'uN', 'uTool', 'uAA']) U[k] = gl.getUniformLocation(prog, k);
  const r = o.dia / 2, NMAX = 2.4e6, Hm = new Float32Array(NMAX);
  // 高度圖只蓋「畫面看得到的那一塊板子」，一格大約 1 個像素：拉多近都清楚，板子多大記憶體都一樣
  let G = null, dj0 = 0, dj1 = -1, fresh = false, done = 0, lastT = -1, cost = 0, lost = false, dead = false, tm = 0, lastV = null, builds = 0;
  glc.addEventListener('webglcontextlost', e => { e.preventDefault(); lost = true });
  function capsule(ax, ay, az, bx, by, bz) {            // 刀底圓盤從 A 掃到 B：格子中心在掃過的範圍內就壓到那一點的深度
    if (az >= 0 && bz >= 0) return;
    const x0 = G.x0, y0 = G.y0, cs = G.cs, nx = G.nx, ny = G.ny;
    if (Math.max(ax, bx) + r < x0 || Math.min(ax, bx) - r > x0 + nx * cs) return;
    let j0 = Math.ceil((Math.min(ay, by) - r - y0) / cs - 0.5), j1 = Math.floor((Math.max(ay, by) + r - y0) / cs - 0.5); if (j0 < 0) j0 = 0; if (j1 >= ny) j1 = ny - 1; if (j0 > j1) return;
    const dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy, L = Math.sqrt(L2), pt = L < 1e-9, ux = pt ? 0 : dx / L, uy = pt ? 0 : dy / L, flat = az === bz, r2 = r * r;
    for (let j = j0; j <= j1; j++) {
      const yc = y0 + (j + 0.5) * cs, wy = yc - ay; let xl = Infinity, xr = -Infinity;
      if (wy * wy <= r2) { const h = Math.sqrt(r2 - wy * wy); xl = ax - h; xr = ax + h }
      if (!pt) {
        const e = yc - by; if (e * e <= r2) { const h = Math.sqrt(r2 - e * e); if (bx - h < xl) xl = bx - h; if (bx + h > xr) xr = bx + h }
        let lo = -Infinity, hi = Infinity;                // 中間的長方形：沿線 0～L、兩側 ±r
        if (Math.abs(ux) > 1e-12) { const p = ax - wy * uy / ux, q = ax + (L - wy * uy) / ux; lo = Math.min(p, q); hi = Math.max(p, q) } else if (wy * uy < 0 || wy * uy > L) lo = Infinity;
        if (Math.abs(uy) > 1e-12) { const p = ax + (wy * ux - r) / uy, q = ax + (wy * ux + r) / uy; lo = Math.max(lo, Math.min(p, q)); hi = Math.min(hi, Math.max(p, q)) } else if (Math.abs(wy * ux) > r) lo = Infinity;
        if (lo <= hi) { if (lo < xl) xl = lo; if (hi > xr) xr = hi }
      }
      if (xl > xr) continue;
      let i0 = Math.ceil((xl - x0) / cs - 0.5), i1 = Math.floor((xr - x0) / cs - 0.5); if (i0 < 0) i0 = 0; if (i1 >= nx) i1 = nx - 1; if (i0 > i1) continue;
      const row = j * nx;
      if (flat) { for (let q = row + i0, e = row + i1; q <= e; q++) if (Hm[q] > az) Hm[q] = az }
      else for (let i = i0; i <= i1; i++) { let t = pt ? 1 : ((x0 + (i + 0.5) * cs - ax) * dx + wy * dy) / L2; t = t < 0 ? 0 : t > 1 ? 1 : t; const z = az + (bz - az) * t; if (z < 0 && Hm[row + i] > z) Hm[row + i] = z }
      if (j < dj0) dj0 = j; if (j > dj1) dj1 = j;
    }
  }
  function seg(i, f) {                                  // 第 i 段移動切到 f（0～1）；圓弧照 NC 的圓心半徑走，不是用弦
    const a = M[i - 1], b = M[i]; if (!b[4]) return;    // G0 不切
    const az = a[2], bz = az + (b[2] - az) * f; if (az >= 0 && bz >= 0) return;
    if (Math.max(a[0], b[0]) + r + 0.1 < G.x0 || Math.min(a[0], b[0]) - r - 0.1 > G.x1 || Math.max(a[1], b[1]) + r + 0.1 < G.y0 || Math.min(a[1], b[1]) - r - 0.1 > G.y1) return;
    const q = b[4] === 2 && b[5] >= 0 ? AR[b[5]] : null;
    if (!q) return capsule(a[0], a[1], az, a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, bz);
    const cx = q[4], cy = q[5], R = q[6], t0 = Math.atan2(a[1] - cy, a[0] - cx); let d = Math.atan2(b[1] - cy, b[0] - cx) - t0;
    if (q[7]) { while (d <= 1e-12) d += 2 * Math.PI } else { while (d >= -1e-12) d -= 2 * Math.PI }
    d *= f; const tol = Math.max(G.cs * 0.25, 0.002), dm = tol >= R ? 7 : 2 * Math.acos(1 - tol / R), m = Math.max(1, Math.ceil(Math.abs(d) / dm));
    let px = a[0], py = a[1], pz = az;
    for (let k = 1; k <= m; k++) { const g = k / m, x = cx + R * Math.cos(t0 + d * g), y = cy + R * Math.sin(t0 + d * g), z = az + (bz - az) * g; capsule(px, py, pz, x, y, z); px = x; py = y; pz = z }
  }
  const idx = t => { let lo = 0, hi = M.length; while (lo < hi) { const m = (lo + hi) >> 1; if (M[m][3] > t) hi = m; else lo = m + 1 } return lo };   // 第一個時間 > t 的移動
  function cutTo(t) {                                   // 把材料切到時間 t（往回拉就整塊重來）
    if (!G) { lastT = t; return }
    if (t < lastT) { Hm.fill(0, 0, G.nx * G.ny); done = 0; fresh = true }
    lastT = t; const n = idx(t);
    for (let i = done + 1; i < n; i++) seg(i, 1);
    done = Math.max(done, n - 1);
    if (n >= 1 && n < M.length) { const a = M[n - 1], b = M[n], f = b[3] > a[3] ? (t - a[3]) / (b[3] - a[3]) : 1; if (f > 0) seg(n, Math.min(1, f)) }
  }
  function want(v) {                                    // 這個視角：看得到板子的哪一塊（頂面和底面都算）、一格要多小
    const c = Math.cos(v.yaw), s = Math.sin(v.yaw), cp = Math.cos(v.pitch), sp = Math.sin(v.pitch), EZ = v.EZ || 1;
    let ax = 1e30, ay = 1e30, bx = -1e30, by = -1e30;
    for (const [sx, sy] of [[0, 0], [glc.width, 0], [glc.width, glc.height], [0, glc.height]]) for (const z of [0, -o.T]) {
      const u = (sx - v.cx) / v.kk, w = -(sy - v.cy) / v.kk, yr = (w - z * EZ * sp) / cp, x = v.CX + u * c + yr * s, y = v.CY - u * s + yr * c;
      if (x < ax) ax = x; if (x > bx) bx = x; if (y < ay) ay = y; if (y > by) by = y }
    ax = Math.max(ax, o.x0); ay = Math.max(ay, o.y0); bx = Math.min(bx, o.x1); by = Math.min(by, o.y1);
    if (!(ax < bx && ay < by)) return null;
    const px = (bx - ax) * 0.22 + r, py = (by - ay) * 0.22 + r;                      // 往外多留一圈：小小拖一下不用重算
    const x0 = Math.max(o.x0, ax - px), y0 = Math.max(o.y0, ay - py), x1 = Math.min(o.x1, bx + px), y1 = Math.min(o.y1, by + py);
    const cs = Math.max(Math.min(Math.max(1.0 / v.kk, 0.006), o.dia * 0.5), Math.sqrt((x1 - x0) * (y1 - y0) / NMAX) * 1.0005, (x1 - x0) / MAXT, (y1 - y0) / MAXT);
    return { ax, ay, bx, by, x0, y0, x1, y1, cs };
  }
  function fit(v) {                                     // 現在的高度圖還夠用就留著；不夠（看到外面了、或拉近後太粗）才重建
    const w = want(v); if (!w) { G = null; return false }
    if (G && G.x0 <= w.ax + 1e-9 && G.y0 <= w.ay + 1e-9 && G.x1 >= w.bx - 1e-9 && G.y1 >= w.by - 1e-9 && G.cs <= w.cs * (v.moving ? 2.2 : 1.25)) return G.cs > w.cs * 1.25;
    let cs = w.cs; if (v.moving && cost > 35) cs *= 1.8;                              // 拖曳中而且上次算很久：先粗一點，放手再補細
    const nx = Math.max(1, Math.min(MAXT, Math.ceil((w.x1 - w.x0) / cs))), ny = Math.max(1, Math.min(MAXT, Math.ceil((w.y1 - w.y0) / cs)));
    G = { x0: w.x0, y0: w.y0, x1: w.x0 + nx * cs, y1: w.y0 + ny * cs, cs, nx, ny };
    Hm.fill(0, 0, nx * ny); done = 0; lastT = -1; fresh = true; builds++;
    return cs > w.cs * 1.25;
  }
  function show(t, v) {                                 // 切到時間 t、照視角 v 畫出來
    if (lost || dead) return;
    lastV = v; clearTimeout(tm);
    const again = fit(v), re = fresh, t0 = performance.now();
    cutTo(t); if (re) cost = performance.now() - t0;
    gl.viewport(0, 0, glc.width, glc.height); gl.useProgram(prog); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex);
    if (G) {
      if (fresh) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.R32F, G.nx, G.ny, 0, gl.RED, gl.FLOAT, Hm, 0); fresh = false }
      else if (dj1 >= dj0) gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, dj0, G.nx, dj1 - dj0 + 1, gl.RED, gl.FLOAT, Hm, dj0 * G.nx);
      dj0 = G.ny; dj1 = -1;
    }
    gl.uniform1i(U.uH, 0); gl.uniform2f(U.uRes, glc.width, glc.height); gl.uniform2f(U.uCtr, v.cx, v.cy);
    gl.uniform2f(U.uYaw, Math.cos(v.yaw), Math.sin(v.yaw)); gl.uniform2f(U.uPit, Math.cos(v.pitch), Math.sin(v.pitch));
    gl.uniform2f(U.uC, v.CX, v.CY); gl.uniform1f(U.uKK, v.kk); gl.uniform1f(U.uEZ, v.EZ || 1);
    if (G) { gl.uniform2f(U.uG0, G.x0, G.y0); gl.uniform1f(U.uCs, G.cs); gl.uniform2i(U.uN, G.nx, G.ny) } else { gl.uniform2f(U.uG0, 1e7, 1e7); gl.uniform1f(U.uCs, 1); gl.uniform2i(U.uN, 1, 1) }
    gl.uniform1f(U.uT, o.T); gl.uniform1f(U.uThr, o.thr); gl.uniform1i(U.uAA, v.moving || v.fast ? 1 : 2);
    const tl = v.tool; gl.uniform4f(U.uTool, tl ? tl[0] : 0, tl ? tl[1] : 0, tl ? tl[2] : 0, r); gl.uniform1f(U.uTLen, tl ? o.tlen : 0);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (again || v.moving) tm = setTimeout(() => show(lastT < 0 ? t : lastT, Object.assign({}, lastV, { moving: false })), 170);   // 放手後補細、去鋸齒
  }
  return { ok: true, show, plate: o, get grid() { return G }, get builds() { return builds },
    h: (x, y) => { if (!G) return null; const i = Math.floor((x - G.x0) / G.cs), j = Math.floor((y - G.y0) / G.cs); return i < 0 || j < 0 || i >= G.nx || j >= G.ny ? null : Hm[j * G.nx + i] },
    px: (x, y) => { const b = new Uint8Array(4); gl.readPixels(Math.round(x), glc.height - 1 - Math.round(y), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, b); return [...b] },   // 畫布座標（左上角原點）的顏色
    free: () => { dead = true; clearTimeout(tm); try { gl.deleteTexture(tex); gl.deleteProgram(prog); const x = gl.getExtension('WEBGL_lose_context'); if (x) x.loseContext() } catch (e) { } } };
}

async function simulate(box, name, title = name) {
  modal(`<h2>▶ 模擬：${esc(title)}</h2><p class="mut">讀取中…</p>`, true);
  const j = await PCX.sim(box, name); if (!j.ok) return modal(`<div class="msg e">${esc(j.message)}</div>`);
  const sm = j.sim, M = sm.moves, T = sm.time || 1;
  // 這個檔是哪一片板子：還沒存檔的用「工作編號/第幾片」找，存過的用檔名找；找不到就用刀路範圍當板子
  const R0 = S.res, mref = /^(.*)\/(\d+)$/.exec(String(name));
  const ss = R0 && R0.result ? (box === 'mem' ? (mref && String(R0.id) === mref[1] ? R0.result.sheets[+mref[2]] : null) : R0.result.sheets.find(x => x.saved === name || x.file === name)) : null;
  const sh = ss ? { L: ss.L || R0.sheet.L, W: ss.W || R0.sheet.W, T: +(ss.T || R0.sheet.T) || 0 } : null;
  modal(`<h2>▶ 模擬：${esc(title)}</h2>
   ${sm.nerr ? `<div class="msg e" id="simErr">⛔ 這個 NC 機台會停下來報錯，不要拿去切（${sm.nerr} 行圓弧／直線指令不完整）：${esc(sm.errs[0])}</div>` : ''}
   <div class="simw"><canvas class="simg" id="cvg" hidden></canvas><canvas class="sim" id="cv"></canvas></div>
   <div class="row" style="margin-top:8px"><div class="seg" id="vm"><button data-v="2" class="on">2D</button><button data-v="3">🧊 2.5D</button></div><button class="b acc" id="play">▶ 播放</button>
   <div class="seg" id="spd"><button data-s="10">10×</button><button data-s="40" class="on">40×</button><button data-s="150">150×</button><button data-s="600">600×</button></div>
   <button class="b" id="meas" title="點兩下牆面量距離；點圓弧顯示直徑（照 NC 刀路＋刀半徑算）">📏 量尺寸</button><button class="b" id="tpl" hidden title="在實體上面疊出刀心走過的路線">〰 刀路線</button>
   <span id="info" class="mut" style="font-variant-numeric:tabular-nums"></span></div>
   <div id="mres" class="mres" hidden></div>
   <input type="range" id="tl" min="0" max="${T}" step="${T / 2000}" value="0" style="margin-top:10px">
   <p class="mut" style="font-size:12px;margin:4px 0 0" id="simTip">滾輪縮放、拖曳平移（量尺寸時用右鍵），點兩下回原狀。顏色越深＝切越深；黑色＝切穿；<span style="color:#ff3355">●</span> 下刀、<span style="color:#43d9ff">○</span> 提刀。拉桿可以拖、手機可以滑。</p>`, true);
  const cv = $('#cv'), ctx = cv.getContext('2d'), glc = $('#cvg');
  const xs = M.map(m => m[0]), ys = M.map(m => m[1]);
  let X0 = Math.min(0, ...xs), Y0 = Math.min(0, ...ys), X1 = Math.max(...xs), Y1 = Math.max(...ys);
  if (sh) { X1 = Math.max(X1, sh.L); Y1 = Math.max(Y1, sh.W) }
  const T0 = Math.abs(sm.zmin) || 2, dia = sm.dia || 1.49;
  let W, H, k, ox, oy;
  function size() { const w = cv.clientWidth; W = cv.width = w * devicePixelRatio; k = W / (X1 - X0 + 10); H = cv.height = Math.min((Y1 - Y0 + 10) * k, innerHeight * .62 * devicePixelRatio); k = Math.min(k, H / (Y1 - Y0 + 10)); ox = (W - (X1 - X0) * k) / 2 - X0 * k; oy = (H + (Y1 - Y0) * k) / 2 + Y0 * k; cv.style.height = H / devicePixelRatio + 'px'; glc.width = cv.width; glc.height = cv.height }
  const P = (x, y) => [ox + x * k, oy - y * k];
  const col = z => { if (z >= 0) return null; const d = Math.min(1, -z / T0); if (-z >= T0 - .05) return '#05070a'; const v = Math.round(200 - 140 * d); return `rgb(${v * .85 | 0},${v * .78 | 0},${v * .55 | 0})` };
  let drawn = 0;
  function stock() { ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, W, H); const [a, b] = P(sh ? 0 : X0, sh ? sh.W : Y1), [c, d] = P(sh ? sh.L : X1, sh ? 0 : Y0); ctx.fillStyle = '#d9c9a3'; ctx.fillRect(a, b, c - a, d - b); drawn = 0 }
  function seg(i) { const a = M[i - 1], b = M[i]; if (!b[4]) return; const c = col(Math.max(a[2], b[2]) < 0 ? Math.min(a[2], b[2]) : 0); if (!c) return;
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
    marks2(t); drawMeas();
    const [cx, cy] = P(px, py); ctx.beginPath(); ctx.arc(cx, cy, Math.max(4, dia * k * .6), 0, 7); ctx.fillStyle = pz > 0 ? '#43d9ffaa' : '#e51e63'; ctx.fill(); ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.5; ctx.stroke();
    $('#info').textContent = `${fmtT(t)} / ${fmtT(T)}　X${px.toFixed(2)} Y${py.toFixed(2)} Z${pz.toFixed(2)}　下刀 ${EV.filter(e => e[4] === 'p' && e[3] <= t).length}/${nP}　提刀 ${EV.filter(e => e[4] === 'r' && e[3] <= t).length}/${nR}`;
  }
  // ---- 🧊 2.5D：拖曳旋轉、滾輪／兩指縮放。有 WebGL2 → 實體切削（真實比例）；沒有 → 刀路線（深度放大顯示）
  let v3 = false, yaw = -0.45, pitch = 0.8, zoom = 1, tNow = 0, panX = 0, panY = 0, SOL, lines = false, mv = false;
  const SX = sh ? sh.L : X1, SY = sh ? sh.W : Y1, SPAN = Math.max(SX - X0, SY - Y0, 1);
  // 一開始對準有切的地方（不是整片板子），零件小也看得清楚
  const cm = M.filter(m => m[2] < 0), cxs = cm.length ? cm.map(m => m[0]) : [X0, SX], cys = cm.length ? cm.map(m => m[1]) : [Y0, SY];
  const CX = (Math.min(...cxs) + Math.max(...cxs)) / 2, CY = (Math.min(...cys) + Math.max(...cys)) / 2;
  const Z0 = Math.min(30, Math.max(1, SPAN / Math.max(1, Math.max(...cxs) - Math.min(...cxs), Math.max(...cys) - Math.min(...cys)) * 0.8)); zoom = Z0;
  const EZL = Math.max(1, SPAN * 0.04 / T0); let EZ = EZL;
  function prj(x, y, z) { const a = x - CX, b = y - CY, xr = a * Math.cos(yaw) - b * Math.sin(yaw), yr = a * Math.sin(yaw) + b * Math.cos(yaw), kk = k * zoom * 0.9;
    return [W / 2 + panX + xr * kk, H / 2 + panY - (yr * Math.cos(pitch) + z * EZ * Math.sin(pitch)) * kk] }
  function solidOn() {                                   // 第一次切到 2.5D 才建（板子：有排版就用那一片的長寬厚；沒有就用刀路範圍往外一點）
    const g = Math.max(3, dia * 2), T = sh && sh.T > 0 ? sh.T : T0;
    SOL = simSolid(glc, M, AR, sh ? { x0: 0, y0: 0, x1: sh.L, y1: sh.W, T, thr: sh.T > 0 ? sh.T - 0.01 : T0 - 0.05, dia, tlen: Math.max(10, dia * 6) }
      : { x0: Math.min(...cxs) - g, y0: Math.min(...cys) - g, x1: Math.max(...cxs) + g, y1: Math.max(...cys) + g, T, thr: T0 - 0.05, dia, tlen: Math.max(10, dia * 6) }) || null;
    EZ = SOL ? 1 : EZL;
  }
  function pathLines(n) {                                // 刀心路徑：依深度分組，一次畫一條
    const B = {};
    for (let i = 1; i < n; i++) { const a = M[i - 1], b = M[i]; if (!b[4] || Math.max(a[2], b[2]) >= 0) continue; const z = Math.min(a[2], b[2]), key = -z >= T0 - .05 ? 'thr' : Math.round(-z / T0 * 6); (B[key] = B[key] || []).push(a, b) }
    for (const key in B) { ctx.beginPath(); const L = B[key]; for (let i = 0; i < L.length; i += 2) { ctx.moveTo(...prj(L[i][0], L[i][1], L[i][2])); ctx.lineTo(...prj(L[i + 1][0], L[i + 1][1], L[i + 1][2])) }
      ctx.strokeStyle = key === 'thr' ? '#e51e63' : `hsl(${190 - key * 12},85%,${68 - key * 5}%)`; ctx.lineWidth = SOL ? Math.max(1, devicePixelRatio || 1) : Math.max(1, dia * k * zoom * 0.35); ctx.lineCap = 'round'; ctx.stroke() }
  }
  function render3(t) {
    tNow = t; let n = M.findIndex(m => m[3] > t); if (n < 0) n = M.length;
    const m = M[Math.max(0, n - 1)], nx = M[Math.min(M.length - 1, n)];
    let px = m[0], py = m[1], pz = m[2];
    if (nx && nx[3] > m[3]) { const f = (t - m[3]) / (nx[3] - m[3]); if (f > 0 && f < 1) { px += (nx[0] - m[0]) * f; py += (nx[1] - m[1]) * f; pz += (nx[2] - m[2]) * f } }
    if (SOL) {                                           // 實體：材料切到 t，刀具畫在現在的位置；上面只疊記號（和刀路線）
      SOL.show(t, { cx: W / 2 + panX, cy: H / 2 + panY, kk: k * zoom * 0.9, yaw, pitch, CX, CY, EZ, tool: [px, py, pz], moving: mv, fast: playing }); mv = false;
      ctx.clearRect(0, 0, W, H); if (lines) pathLines(n); marks3(t);
      if (dia * k * zoom * 0.9 < 9 * (devicePixelRatio || 1)) { const [cx, cy] = prj(px, py, pz); ctx.beginPath(); ctx.arc(cx, cy, 7 * (devicePixelRatio || 1), 0, 7); ctx.strokeStyle = pz > 0 ? '#43d9ff' : '#ff3355'; ctx.lineWidth = 1.5 * (devicePixelRatio || 1); ctx.stroke() }   // 刀太小看不到：圈起來
    } else {
      ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, W, H);
      const quad = (z, fill, stroke) => { const c = [[X0, Y0], [SX, Y0], [SX, SY], [X0, SY]].map(([x, y]) => prj(x, y, z)); ctx.beginPath(); c.forEach((p, i) => i ? ctx.lineTo(...p) : ctx.moveTo(...p)); ctx.closePath(); if (fill) { ctx.fillStyle = fill; ctx.fill() } if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1; ctx.stroke() } };
      quad(-T0, '#3a3326', '#6b5f48');
      for (const [x, y] of [[X0, Y0], [SX, Y0], [SX, SY], [X0, SY]]) { ctx.beginPath(); ctx.moveTo(...prj(x, y, 0)); ctx.lineTo(...prj(x, y, -T0)); ctx.strokeStyle = '#6b5f48'; ctx.stroke() }
      quad(0, '#d9c9a355', '#d9c9a3');
      pathLines(n); marks3(t);
      const [cx, cy] = prj(px, py, pz), [tx, ty] = prj(px, py, pz + 6 / EZ);
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(tx, ty); ctx.stroke(); ctx.beginPath(); ctx.arc(cx, cy, 4, 0, 7); ctx.fillStyle = pz > 0 ? '#43d9ff' : '#e51e63'; ctx.fill();
    }
    $('#info').textContent = `${fmtT(t)} / ${fmtT(T)}　X${px.toFixed(2)} Y${py.toFixed(2)} Z${pz.toFixed(2)}　下刀 ${EV.filter(e => e[4] === 'p' && e[3] <= t).length}/${nP}　提刀 ${EV.filter(e => e[4] === 'r' && e[3] <= t).length}/${nR}`;
  }
  // ---- 下刀／提刀位置（照 NC 一行一行算出來）
  const EV = [];
  for (let i = 1; i < M.length; i++) { const a = M[i - 1], b = M[i];
    if (a[2] >= 0 && b[2] < 0) EV.push([b[0], b[1], b[2], b[3], 'p']);          // 下刀
    else if (a[2] < 0 && b[2] >= 0) EV.push([a[0], a[1], a[2], a[3], 'r']) }    // 提刀
  const nP = EV.filter(e => e[4] === 'p').length, nR = EV.filter(e => e[4] === 'r').length;
  function marks2(t) { for (const e of EV) { if (e[3] > t) break; const [x, y] = P(e[0], e[1]); ctx.beginPath(); ctx.arc(x, y, e[4] === 'p' ? 3.2 : 4.5, 0, 7);
    if (e[4] === 'p') { ctx.fillStyle = '#ff3355'; ctx.fill() } else { ctx.strokeStyle = '#43d9ff'; ctx.lineWidth = 1.4; ctx.stroke() } } }
  function marks3(t) {
    if (SOL) { const d = devicePixelRatio || 1, q = Math.min(1, Math.max(0.45, k * zoom * 0.9 / (6 * d)));   // 實體上：下刀點、提刀點畫在板面，拉遠就縮小
      for (const e of EV) { if (e[3] > t) break; const [x, y] = prj(e[0], e[1], 0); ctx.beginPath(); ctx.arc(x, y, (e[4] === 'p' ? 3 : 4.4) * d * q, 0, 7);
        if (e[4] === 'p') { ctx.fillStyle = '#ff3355'; ctx.fill() } else { ctx.strokeStyle = '#43d9ff'; ctx.lineWidth = 1.4 * d * q; ctx.stroke() } }
      return }
    for (const e of EV) { if (e[3] > t) break; const [x, y] = prj(e[0], e[1], e[2]), [x2, y2] = prj(e[0], e[1], 0);
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x2, y2); ctx.strokeStyle = e[4] === 'p' ? '#ff3355' : '#43d9ff'; ctx.lineWidth = 1.5; ctx.stroke();
    ctx.beginPath(); ctx.arc(x, y, 3, 0, 7); ctx.fillStyle = e[4] === 'p' ? '#ff3355' : '#43d9ff'; ctx.fill() } }
  // ---- 📏 量尺寸：牆面＝刀心路徑往外推刀半徑（直線用 NC 的直線、圓弧用 NC 的圓弧，不是畫面像素）
  const RT = dia / 2, LN = [], AR = sm.arcs || [];
  for (let i = 1; i < M.length; i++) { const a = M[i - 1], b = M[i]; if (b[4] === 1 && Math.min(a[2], b[2]) < 0) LN.push([a[0], a[1], b[0], b[1], Math.min(a[2], b[2])]) }
  const angIn = (a, a0, a1, ccw) => { const T2 = 2 * Math.PI, n = v => ((v % T2) + T2) % T2; return ccw ? n(a - a0) <= n(a1 - a0) + 1e-9 : n(a0 - a) <= n(a0 - a1) + 1e-9 };
  function nearOnPrim(p, q) {                        // 刀心路徑上離 p 最近的點
    if (q.length === 5) { const [ax, ay, bx, by] = q, dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy, t = L2 ? Math.max(0, Math.min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2)) : 0; return [ax + t * dx, ay + t * dy] }
    const [x0, y0, x1, y1, cx, cy, r, ccw] = q, a = Math.atan2(p[1] - cy, p[0] - cx);
    if (angIn(a, Math.atan2(y0 - cy, x0 - cx), Math.atan2(y1 - cy, x1 - cx), ccw) || (Math.abs(x0 - x1) < 1e-6 && Math.abs(y0 - y1) < 1e-6)) return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
    return Math.hypot(p[0] - x0, p[1] - y0) < Math.hypot(p[0] - x1, p[1] - y1) ? [x0, y0] : [x1, y1];
  }
  const ALLP = LN.concat(AR);
  function snap(p) {                                 // 最近的牆面點（而且不在別的刀路裡面＝真的有牆）
    let best = null;
    for (const q of ALLP) { const c = nearOnPrim(p, q), d = Math.hypot(p[0] - c[0], p[1] - c[1]); if (d < 1e-9) continue;
      const w = [c[0] + (p[0] - c[0]) / d * RT, c[1] + (p[1] - c[1]) / d * RT], e = Math.abs(d - RT); if (best && e >= best.e) continue;
      best = { e, w, q } }
    if (!best) return null;
    return best;
  }
  let meas = false, MP = [];
  const mres = $('#mres');
  function drawMeas() { if (v3 || !MP.length) return; ctx.save(); ctx.strokeStyle = '#ffd400'; ctx.fillStyle = '#ffd400'; ctx.lineWidth = 2;
    for (const m of MP) { const [x, y] = P(m.w[0], m.w[1]); ctx.beginPath(); ctx.arc(x, y, 5, 0, 7); ctx.stroke(); ctx.beginPath(); ctx.moveTo(x - 9, y); ctx.lineTo(x + 9, y); ctx.moveTo(x, y - 9); ctx.lineTo(x, y + 9); ctx.stroke() }
    if (MP.length === 2) { const [a, b] = MP.map(m => P(m.w[0], m.w[1])); ctx.setLineDash([6, 4]); ctx.beginPath(); ctx.moveTo(...a); ctx.lineTo(...b); ctx.stroke(); ctx.setLineDash([]) }
    ctx.restore() }
  function measText() {
    const f = v => v.toFixed(3), out = [];
    MP.forEach((m, i) => { const q = m.q; let t = `${'AB'[i]}：X${f(m.w[0])} Y${f(m.w[1])}`;
      if (q.length === 9) { const inside = Math.hypot(m.w[0] - q[4], m.w[1] - q[5]) > q[6]; t += `　圓弧 刀心 R${f(q[6])} → ${inside ? '孔' : '外圓'} <b>Ø${f(2 * (q[6] + (inside ? RT : -RT)))}</b>` }
      if (m.inner) t += '　<span class="mut">（這點在別的刀路裡，不是牆）</span>'; out.push(t) });
    if (MP.length === 2) { const [a, b] = MP.map(m => m.w), dx = Math.abs(a[0] - b[0]), dy = Math.abs(a[1] - b[1]); out.push(`距離 <b>${f(Math.hypot(dx, dy))}</b> mm　ΔX ${f(dx)}　ΔY ${f(dy)}`) }
    mres.innerHTML = out.join('<br>') + `<br><span class="mut">照 NC 算：刀心路徑＋刀半徑 ${RT}（Ø${dia}）。再點一次重新量。</span>`; mres.hidden = false }
  $('#meas').onclick = () => { meas = !meas; $('#meas').classList.toggle('on', meas); MP = []; mres.hidden = !meas; if (meas) { mres.innerHTML = '在 2D 畫面上點牆面（孔邊、外框邊）；點一個圓弧會直接顯示直徑，點兩個點顯示距離。'; if (v3) $('#vm [data-v="2"]').click() } draw(+tl.value) };
  cv.addEventListener('click', e => { if (!meas || v3) return; const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1, px = (e.clientX - r.left) * d, py = (e.clientY - r.top) * d;
    const p = [(px - ox) / k, (oy - py) / k], m = snap(p); if (!m) return; if (MP.length >= 2) MP = []; MP.push(m); render(+tl.value); measText() });
  const draw = t => v3 ? render3(t) : render(t);
  S._sim = { P, snap, arcs: AR, ev: EV, prj, moves: M, dia, zmin: sm.zmin, get solid() { return SOL }, view: o => { if (o.yaw != null) yaw = o.yaw; if (o.pitch != null) pitch = o.pitch; if (o.zoom != null) zoom = o.zoom; if (o.pan) [panX, panY] = o.pan; draw(+tl.value) }, at: t => { tl.value = t; draw(+tl.value) }, size: () => [W, H] };   // 給測試用
  // ---- 2D 也可以縮放平移：滾輪（以游標為中心）、右鍵／中鍵拖曳（沒開量尺寸時左鍵也可以），點兩下回原狀
  const re2 = () => { stock(); img = null; drawn = 0; render(+tl.value) };
  cv.addEventListener('wheel', e => { if (v3) return; e.preventDefault(); const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1, mx = (e.clientX - r.left) * d, my = (e.clientY - r.top) * d;
    const f = Math.min(80 * (W / (X1 - X0 + 10)) / k, Math.max(0.5 * (W / (X1 - X0 + 10)) / k, wheelK(e))); ox = mx - (mx - ox) * f; oy = my - (my - oy) * f; k *= f; re2() }, { passive: false });
  let d2 = null;
  cv.addEventListener('pointerdown', e => { if (v3) return; if (meas && e.button === 0) return; d2 = [e.clientX, e.clientY, ox, oy]; try { cv.setPointerCapture(e.pointerId) } catch (_) { } });
  cv.addEventListener('pointermove', e => { if (v3 || !d2) return; const d = devicePixelRatio || 1; ox = d2[2] + (e.clientX - d2[0]) * d; oy = d2[3] + (e.clientY - d2[1]) * d; re2() });
  cv.addEventListener('pointerup', () => { d2 = null });
  cv.addEventListener('contextmenu', e => e.preventDefault());
  cv.addEventListener('dblclick', () => { if (v3) return; size(); re2() });
  let drag = null; const pts = new Map();
  cv.oncontextmenu = e => { if (v3) e.preventDefault() };
  cv.ondblclick = () => { if (!v3) return; yaw = -0.45; pitch = 0.8; zoom = Z0; panX = panY = 0; render3(tNow) };
  cv.onpointerdown = e => { if (!v3) return; e.preventDefault(); cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = { pan: e.button === 2 || e.button === 1 || e.shiftKey, px: panX, py: panY, yaw, pitch, x: e.clientX, y: e.clientY, d: pts.size === 2 ? Math.hypot(...[...pts.values()].reduce((a, b) => [a[0] - b[0], a[1] - b[1]])) : 0, zoom } };
  cv.onpointermove = e => { if (!v3 || !drag || !pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const d = Math.hypot(...[...pts.values()].reduce((a, b) => [a[0] - b[0], a[1] - b[1]])); if (drag.d) zoom = Math.min(60, Math.max(.3, drag.zoom * d / drag.d)) }
    else if (drag.pan) { const r = devicePixelRatio || 1; panX = drag.px + (e.clientX - drag.x) * r; panY = drag.py + (e.clientY - drag.y) * r }      // 右鍵（或中鍵、Shift）：平移
    else { yaw = drag.yaw + (e.clientX - drag.x) * 0.008; pitch = Math.min(SOL ? 1.3 : 1.45, Math.max(0, drag.pitch + (e.clientY - drag.y) * 0.006)) }   // 左鍵：旋轉
    mv = true; render3(tNow) };
  cv.onpointerup = cv.onpointercancel = e => { pts.delete(e.pointerId); if (!pts.size) drag = null };
  cv.onwheel = e => { if (!v3) return; e.preventDefault(); const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1, mx = (e.clientX - r.left) * d - W / 2, my = (e.clientY - r.top) * d - H / 2;   // 以游標為中心縮放
    const z1 = Math.min(60, Math.max(.3, zoom * wheelK(e))), f = z1 / zoom; panX = mx - (mx - panX) * f; panY = my - (my - panY) * f; zoom = z1; mv = true; render3(tNow) };
  $$('#vm button').forEach(b => b.onclick = () => { v3 = b.dataset.v === '3'; $$('#vm button').forEach(x => x.classList.toggle('on', x === b));
    if (v3 && SOL === undefined) solidOn();
    const so = v3 && !!SOL; glc.hidden = !so; cv.classList.toggle('over', so); $('#tpl').hidden = !so; if (so) pitch = Math.min(pitch, 1.3);
    $('#simTip').textContent = !v3 ? '顏色越深＝切越深；黑色＝切穿。拉桿可以拖、手機可以滑。'
      : SOL ? '左鍵拖曳旋轉、右鍵拖曳平移、滾輪縮放（手機：兩指縮放），點兩下回原狀。照 NC 一刀一刀把材料切掉（真實比例）：越深顏色越深，黑色＝切穿；圓柱＝刀具，紅點＝下刀、藍點＝提刀。'
        : `左鍵拖曳旋轉、右鍵拖曳平移、滾輪縮放（手機：兩指縮放），點兩下回原狀。深度放大 ${EZ.toFixed(0)} 倍顯示；藍→深藍＝越切越深，紅＝切穿。（這台不支援 WebGL2，只能顯示刀路線）`;
    if (!v3) { stock(); img = null; drawn = 0 } draw(+tl.value) });
  $('#tpl').onclick = () => { lines = !lines; $('#tpl').classList.toggle('on', lines); draw(+tl.value) };
  size(); stock(); render(0);
  let playing = false, spd = 40, lastTs = 0, raf = 0;
  const tl = $('#tl');
  tl.oninput = () => { playing = false; $('#play').textContent = '▶ 播放'; draw(+tl.value) };
  $$('#spd button').forEach(b => b.onclick = () => { spd = +b.dataset.s; $$('#spd button').forEach(x => x.classList.toggle('on', x === b)) });
  function loop(ts) { if (!playing) return; const dt = lastTs ? (ts - lastTs) / 1000 : 0; lastTs = ts; let t = +tl.value + dt * spd; if (t >= T) { t = T; playing = false; $('#play').textContent = '▶ 播放' } tl.value = t; draw(t); raf = requestAnimationFrame(loop) }
  $('#play').onclick = () => { playing = !playing; $('#play').textContent = playing ? '⏸ 暫停' : '▶ 播放'; if (playing) { if (+tl.value >= T) { tl.value = 0; if (!v3) stock() } lastTs = 0; raf = requestAnimationFrame(loop) } else if (v3) draw(+tl.value) };
  S.simStop = () => { playing = false; cancelAnimationFrame(raf); S.simStop = null; if (SOL) SOL.free() };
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
  let cv = $('#c3'); const ctx = cv.getContext('2d');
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
  cv.oncontextmenu = e => e.preventDefault();
  cv.ondblclick = () => { apx = apy = 0; zoom = 1; yaw = -0.7; pitch = 0.55; draw() };
  cv.onpointerdown = e => { e.preventDefault(); cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = [e.clientX, e.clientY, yaw, pitch, e.button === 2 || e.button === 1 || e.shiftKey, apx, apy] };
  cv.onpointermove = e => { if (!pts.has(e.pointerId)) return; const prev = pts.get(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const [a, b] = [...pts.values()]; const d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (S.pd) zoom = Math.max(.3, Math.min(6, zoom * d / S.pd)); S.pd = d; draw(); return }
    if (drag) { yaw = drag[2] + (e.clientX - drag[0]) * 0.01; pitch = Math.max(-1.5, Math.min(1.5, drag[3] + (e.clientY - drag[1]) * 0.01)); draw() } };
  cv.onpointerup = cv.onpointercancel = e => { pts.delete(e.pointerId); S.pd = 0; if (!pts.size) drag = null };
  cv.onwheel = e => { e.preventDefault(); zoom = Math.max(.3, Math.min(6, zoom * wheelK(e))); draw() };
  const re = async (axis, flip) => { const j = await PCX.orient(p.id, axis, flip); if (!j.ok) return toast('❌ ' + j.message);
    const i = S.parts.findIndex(x => x.id === p.id); j.part.qty = S.parts[i].qty; j.part.rot90 = S.parts[i].rot90; j.part.ask = []; S.parts[i] = j.part;
    for (const A of S.asm || []) { const k = A.parts.findIndex(x => x.id === p.id); if (k >= 0) { j.part.place = j.part.place || A.parts[k].place; A.parts[k] = j.part; if (A.sel[p.id]) A.sel[j.part.id] = A.sel[p.id] } }
    drawParts(); view3d(j.part) };
  $('#flip').onclick = () => re(p.axis || 0, !p.flipped);
  if ($('#axis')) $('#axis').onclick = () => re(((p.axis || 0) + 1) % p.axes, false);
  $('#ok3').onclick = () => { const i = S.parts.findIndex(x => x.id === p.id); if (i >= 0) S.parts[i].ask = []; closeModal(); drawParts() };
}


/* 平面多邊形（外圈＋孔）切三角形：孔先接到外圈（橋），再剪耳朵。回傳 [i,j,k,...]，索引對應 loops 依序攤平的點 */
function triCap(loops) {
  const V = [], L = [];
  const ar = pl => { let a = 0; for (let i = 0; i < pl.length; i++) { const p = pl[i], q = pl[(i + 1) % pl.length]; a += p[0] * q[1] - q[0] * p[1] } return a / 2 };
  for (const pl of loops) { const idx = []; for (const p of pl) { idx.push(V.length); V.push(p) } L.push(idx) }
  if (!L.length) return [];
  let oi = 0; L.forEach((l, i) => { if (Math.abs(ar(l.map(k => V[k]))) > Math.abs(ar(L[oi].map(k => V[k])))) oi = i });
  let poly = L[oi].slice(); if (ar(poly.map(k => V[k])) < 0) poly.reverse();
  const holes = L.filter((_, i) => i !== oi).map(h => ar(h.map(k => V[k])) > 0 ? h.slice().reverse() : h.slice()).filter(h => h.length >= 3);
  holes.sort((a, b) => Math.max(...b.map(k => V[k][0])) - Math.max(...a.map(k => V[k][0])));
  const cr = (a, b, c) => (V[b][0] - V[a][0]) * (V[c][1] - V[a][1]) - (V[b][1] - V[a][1]) * (V[c][0] - V[a][0]);
  const inTri = (p, a, b, c) => { const d1 = (V[b][0] - V[a][0]) * (p[1] - V[a][1]) - (V[b][1] - V[a][1]) * (p[0] - V[a][0]), d2 = (V[c][0] - V[b][0]) * (p[1] - V[b][1]) - (V[c][1] - V[b][1]) * (p[0] - V[b][0]), d3 = (V[a][0] - V[c][0]) * (p[1] - V[c][1]) - (V[a][1] - V[c][1]) * (p[0] - V[c][0]); return d1 > 1e-9 && d2 > 1e-9 && d3 > 1e-9 };
  for (const h of holes) {                          // 橋：孔最右邊的點往 +X 打一條線，接到外圈看得到的點
    let mi = 0; h.forEach((k, i) => { if (V[k][0] > V[h[mi]][0]) mi = i }); const M = V[h[mi]];
    let best = null, bx = Infinity;
    for (let i = 0; i < poly.length; i++) { const a = V[poly[i]], b = V[poly[(i + 1) % poly.length]];
      if ((a[1] > M[1]) !== (b[1] > M[1]) || a[1] === M[1] || b[1] === M[1]) { if (a[1] === b[1]) continue; const t = (M[1] - a[1]) / (b[1] - a[1]); if (t < 0 || t > 1) continue; const x = a[0] + t * (b[0] - a[0]); if (x >= M[0] - 1e-9 && x < bx) { bx = x; best = a[0] > b[0] ? i : (i + 1) % poly.length } } }
    if (best === null) continue;
    let pi = best; const I = [bx, M[1]], P = V[poly[pi]];
    let ba = Infinity;                               // 三角形 M-I-P 裡有外圈的點擋住 → 換成角度最小的那個
    for (let i = 0; i < poly.length; i++) { const q = V[poly[i]]; if (i === pi) continue;
      const d1 = (I[0] - M[0]) * (q[1] - M[1]) - (I[1] - M[1]) * (q[0] - M[0]), d2 = (P[0] - I[0]) * (q[1] - I[1]) - (P[1] - I[1]) * (q[0] - I[0]), d3 = (M[0] - P[0]) * (q[1] - P[1]) - (M[1] - P[1]) * (q[0] - P[0]);
      const inside = (d1 >= 0 && d2 >= 0 && d3 >= 0) || (d1 <= 0 && d2 <= 0 && d3 <= 0);
      if (inside) { const a = Math.abs(Math.atan2(q[1] - M[1], q[0] - M[0])); if (a < ba) { ba = a; pi = i } } }
    const hr = h.slice(mi).concat(h.slice(0, mi + 1));
    poly = poly.slice(0, pi + 1).concat(hr, [poly[pi]], poly.slice(pi + 1));
  }
  const out = []; let n = poly.length, guard = 0, i = 0;
  while (n > 3 && guard++ < 20000) {
    const a = poly[(i + n - 1) % n], b = poly[i % n], c = poly[(i + 1) % n];
    let ear = cr(a, b, c) > 1e-12;
    if (ear) for (const k of poly) { if (k === a || k === b || k === c) continue; const q = V[k]; if ((q[0] === V[a][0] && q[1] === V[a][1]) || (q[0] === V[b][0] && q[1] === V[b][1]) || (q[0] === V[c][0] && q[1] === V[c][1])) continue; if (inTri(q, a, b, c)) { ear = false; break } }
    if (ear || guard > 15000) { out.push(a, b, c); poly.splice(i % n, 1); n--; i = Math.max(0, (i % (n + 1)) - 1) } else i = (i + 1) % n;
  }
  if (n === 3) out.push(poly[0], poly[1], poly[2]);
  return out;
}
/* ------------------------------------------------------------ 🧩 組合件：3D → 爆炸 → 攤平；零件清單（要不要、數量）→ 確定匯入左邊 */
function asmIs(j) { return !j.dxf && j.parts.some(p => p.place && p.place.length) && (j.parts.length > 1 || j.parts.some(p => p.qty > 1)) }
function asmView(A, onOK) {
  const PAL = [[229, 30, 99], [67, 217, 255], [69, 212, 131], [240, 173, 78], [170, 120, 255], [255, 120, 80], [90, 160, 255], [220, 220, 90], [255, 105, 180], [80, 220, 200]];
  const P = A.parts.filter(p => p.place && p.place.length);
  const sel = A.sel; for (const p of A.parts) if (!sel[p.id]) sel[p.id] = { on: true, qty: p.qty || 1 };
  const Ts = [...new Set(A.parts.map(p => p.thickness))].sort((a, b) => a - b);
  A.open = A.open || {};
  const gsum = T => { const ps = A.parts.filter(p => p.thickness === T && sel[p.id].on); return `${ps.length} 種，一套 ${ps.reduce((a, p) => a + sel[p.id].qty, 0)} 片` };
  const list = () => Ts.map(T => `<details class="ag" data-gt="${T}" ${A.open[T] !== false ? 'open' : ''}><summary><b>${T > 0 ? T + ' mm' : '板厚＝板材'}</b>　<span class="mut" data-gs="${T}">${gsum(T)}</span></summary>` + A.parts.map((p, i) => p.thickness !== T ? '' : `<div class="arow${sel[p.id].on ? '' : ' off'}" data-ai="${i}">
      <input type="checkbox" class="ck" data-on="${i}" ${sel[p.id].on ? 'checked' : ''}><span class="sw" style="background:rgb(${PAL[i % PAL.length]})"></span>
      <span class="an">${esc(p.name)}<small>${(p.bbox[2] - p.bbox[0]).toFixed(1)} × ${(p.bbox[3] - p.bbox[1]).toFixed(1)}${p.place ? `　組合件裡 ${p.place.length} 個` : ''}${p.holes ? `　孔 ${p.holes}` : ''}${p.pockets && p.pockets.length ? `　槽 ${pkSum(p.pockets)}` : ''}</small></span>
      <span class="qty"><button data-aq="${i}" data-d="-1">−</button><input data-av="${i}" inputmode="numeric" value="${sel[p.id].qty}"><button data-aq="${i}" data-d="1">＋</button></span><button class="b sm" data-solo="${i}" title="單獨看這個零件">🔍</button></div>`).join('') + '</details>').join('');
  modal(`<h2>🧩 ${esc(A.name)}</h2>
    <div class="asm"><div class="a3"><canvas class="sim" id="c3" style="height:min(56vh,520px)"></canvas>
      <div class="row" style="margin-top:8px;gap:10px"><span class="mut">組合</span><input type="range" id="ex" min="0" max="100" value="0" style="flex:1"><span class="mut">爆炸</span><span class="mut">攤平</span><button class="b sm" id="aBack" hidden>↩ 回組合件</button></div>
      <div class="mut" style="font-size:12px">左鍵拖曳旋轉、右鍵拖曳平移、滾輪縮放，點兩下回原狀；點清單的零件會亮起來。</div></div>
    <div class="al"><div class="row" style="justify-content:space-between;margin-bottom:6px;gap:6px;flex-wrap:wrap"><b>零件清單</b><span><button class="b sm" id="aOpen">全部展開</button> <button class="b sm" id="aFold">全部收合</button> <button class="b sm" id="aAll">全選</button> <button class="b sm" id="aNone">全不選</button></span></div>
      <div id="alist">${list()}</div>
      <div class="row afoot"><label class="f" style="align-items:center;gap:6px">套數<span class="qty"><button id="aSm">−</button><input id="aSets" inputmode="numeric" value="${Math.max(1, +((S.form || {}).sets) || 1)}"><button id="aSp">＋</button></span></label><span class="mut" id="aSum"></span><button class="b acc" id="aOK">✔ 確定（匯入左邊）</button></div></div></div>`, true);
  let cv = $('#c3'); const ctx = cv.getContext('2d');
  let yaw = -0.7, pitch = 0.55, zoom = 1, ex = 0, hi = -1;
  // 每個零件的外形（點數太多就抽稀）
  const thin = pl => { const k = Math.max(1, Math.ceil(pl.length / 72)); return pl.filter((_, i) => i % k === 0) };
  const geo = P.map(p => ({ p, i: A.parts.indexOf(p), loops: p.outline.map(thin).filter(l => l.length >= 3), T: p.thickness || 1, cx: (p.bbox[0] + p.bbox[2]) / 2, cy: (p.bbox[1] + p.bbox[3]) / 2 }));
  for (const g of geo) { g.flat = g.loops.flat(); try { g.tri = triCap(g.loops) } catch (e) { g.tri = [] } }
  const mul = (m, x, y, z) => [m[0] * x + m[1] * y + m[2] * z + m[3], m[4] * x + m[5] * y + m[6] * z + m[7], m[8] * x + m[9] * y + m[10] * z + m[11]];
  let inst = []; for (const g of geo) for (const m of g.p.place) inst.push({ g, m, c: mul(m, g.cx, g.cy, -g.T / 2) });
  let C = [0, 1, 2].map(k => inst.reduce((a, q) => a + q.c[k], 0) / inst.length);
  let Rr = 1; for (const q of inst) Rr = Math.max(Rr, Math.hypot(q.c[0] - C[0], q.c[1] - C[1], q.c[2] - C[2]) + Math.hypot(q.g.p.bbox[2] - q.g.p.bbox[0], q.g.p.bbox[3] - q.g.p.bbox[1]) / 2);
  // 攤平：依板厚、零件排成一排一排（平放在地上）
  { const gap = Rr * 0.06; let ord = inst.slice().sort((a, b) => a.g.T - b.g.T || a.g.i - b.g.i), area = ord.reduce((a, q) => a + (q.g.p.bbox[2] - q.g.p.bbox[0] + gap) * (q.g.p.bbox[3] - q.g.p.bbox[1] + gap), 0);
    const rowW = Math.max(Math.sqrt(area) * 1.4, ...ord.map(q => q.g.p.bbox[2] - q.g.p.bbox[0])); let x = 0, y = 0, rh = 0, lastT = null, W = 0;
    for (const q of ord) { const w = q.g.p.bbox[2] - q.g.p.bbox[0], h = q.g.p.bbox[3] - q.g.p.bbox[1];
      if (x > 0 && (x + w > rowW || q.g.T !== lastT)) { x = 0; y += rh + gap * (q.g.T !== lastT ? 2.5 : 1); rh = 0 }
      q.fx = x + w / 2; q.fy = y + h / 2; x += w + gap; rh = Math.max(rh, h); lastT = q.g.T; W = Math.max(W, x) }
    const H = y + rh; for (const q of ord) { q.fx += C[0] - W / 2; q.fy = C[1] + H / 2 - q.fy }
    Rr = Math.max(Rr, Math.hypot(W, H) / 2) }
  const ALL = { inst, C, Rr }; let solo = -1;
  function soloOn(i) {
    const g = geo.find(g => g.i === i); if (!g) return;
    if (solo === i) return soloOff();
    solo = i; inst = [{ g, m: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0], c: [g.cx, g.cy, -g.T / 2], fx: g.cx, fy: g.cy }]; C = inst[0].c;
    Rr = Math.hypot(g.p.bbox[2] - g.p.bbox[0], g.p.bbox[3] - g.p.bbox[1]) / 2 * 1.05; ex = 0; zoom = 1; $('#ex').value = 0; $('#ex').disabled = true; $('#aBack').hidden = false; draw()
  }
  function soloOff() { solo = -1; ({ inst, C, Rr } = ALL); $('#ex').disabled = false; $('#aBack').hidden = true; draw() }
  function vert(q, x, y, z) {
    const a = mul(q.m, x, y, z), e1 = Math.min(1, ex / 0.5), e2 = Math.max(0, (ex - 0.5) / 0.5), k = 1.2 * e1;
    const b = [a[0] + (q.c[0] - C[0]) * k, a[1] + (q.c[1] - C[1]) * k, a[2] + (q.c[2] - C[2]) * k];
    if (!e2) return b;
    const f = [x - q.g.cx + q.fx, y - q.g.cy + q.fy, C[2] - Rr * 0.3 + z + q.g.T];
    return [b[0] + (f[0] - b[0]) * e2, b[1] + (f[1] - b[1]) * e2, b[2] + (f[2] - b[2]) * e2];
  }
  function proj(v) {
    const x = v[0] - fitC[0], y = v[1] - fitC[1], z = v[2] - fitC[2], cyw = Math.cos(yaw), syw = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const X = x * cyw - y * syw, Y = x * syw + y * cyw, Y2 = Y * cp - z * sp, Z2 = Y * sp + z * cp, s = Math.min(cv.width, cv.height) / (2.1 * fitR) * zoom;
    return [cv.width / 2 + X * s, cv.height / 2 - Z2 * s, Y2];
  }
  const L3 = [0.4, -0.5, 0.77]; let fitC = C, fitR = Rr;
  // WebGL：有深度緩衝，前後遮擋才會對（2D 一面一面排序會破圖）
  const glc = document.createElement('canvas'); glc.className = cv.className; glc.style.cssText = cv.style.cssText; glc.id = 'c3';
  let gl = null; try { gl = glc.getContext('webgl', { antialias: true, alpha: false }) } catch (e) { }
  let GP = null;
  if (gl) {
    cv.replaceWith(glc); cv.id = ''; 
    const sh = (t, src) => { const o = gl.createShader(t); gl.shaderSource(o, src); gl.compileShader(o); return o };
    GP = gl.createProgram();
    gl.attachShader(GP, sh(gl.VERTEX_SHADER, 'attribute vec3 p;attribute vec4 c;varying vec4 v;void main(){gl_Position=vec4(p,1.0);v=c;}'));
    gl.attachShader(GP, sh(gl.FRAGMENT_SHADER, 'precision mediump float;varying vec4 v;void main(){gl_FragColor=v;}'));
    gl.linkProgram(GP); GP.p = gl.getAttribLocation(GP, 'p'); GP.c = gl.getAttribLocation(GP, 'c'); GP.b1 = gl.createBuffer(); GP.b2 = gl.createBuffer();
  }
  let apx = 0, apy = 0;
  function drawGL() {
    const W = glc.clientWidth * devicePixelRatio, H = glc.clientHeight * devicePixelRatio; glc.width = W; glc.height = H;
    { const cs = inst.map(q => [vert(q, q.g.cx, q.g.cy, -q.g.T / 2), Math.hypot(q.g.p.bbox[2] - q.g.p.bbox[0], q.g.p.bbox[3] - q.g.p.bbox[1]) / 2]);
      const cc = [0, 1, 2].map(k => cs.reduce((a, c) => a + c[0][k], 0) / cs.length); fitC = cc; fitR = Math.max(...cs.map(([c, r]) => Math.hypot(c[0] - cc[0], c[1] - cc[1], c[2] - cc[2]) + r)) }
    const cvw = { width: W, height: H }, Z = fitR * 2.2 / zoom + 1;
    const P3 = v => { const x = v[0] - fitC[0], y = v[1] - fitC[1], z = v[2] - fitC[2], cyw = Math.cos(yaw), syw = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
      const X = x * cyw - y * syw, Y = x * syw + y * cyw, Y2 = Y * cp - z * sp, Z2 = Y * sp + z * cp, s = Math.min(W, H) / (2.1 * fitR) * zoom;
      return [(X * s + apx) / (W / 2), (Z2 * s - apy) / (H / 2), Math.max(-1, Math.min(1, -Y2 / Z))] };
    const tri = [], col = [], tri2 = [], col2 = [], ln = [], lc = [];
    const shade = (a, b, c) => { const n = [(b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]), (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]), (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])], nl = Math.hypot(...n) || 1; return 0.5 + 0.5 * Math.abs((n[0] * L3[0] + n[1] * L3[1] + n[2] * L3[2]) / nl) };
    for (const q of inst) {
      const on = sel[q.g.p.id].on || solo >= 0, hl = q.g.i === hi, base = on ? PAL[q.g.i % PAL.length] : [120, 128, 140], al = on ? 1 : 0.25;
      const T = tri, Cc = on ? col : col2, TT = on ? tri : tri2;
      const top = q.g.flat.map(([x, y]) => vert(q, x, y, 0)), bot = q.g.flat.map(([x, y]) => vert(q, x, y, -q.g.T));
      const pT = top.map(P3), pB = bot.map(P3);
      const put = (a, b, c, s) => { for (const v of [a, b, c]) TT.push(v[0], v[1], v[2]); const k = s * (hl ? 1.3 : 1); for (let r = 0; r < 3; r++) Cc.push(Math.min(1, base[0] * k / 255), Math.min(1, base[1] * k / 255), Math.min(1, base[2] * k / 255), al) };
      if (q.g.tri.length >= 3) {
        const sT = shade(top[q.g.tri[0]], top[q.g.tri[1]], top[q.g.tri[2]]);
        for (let i = 0; i < q.g.tri.length; i += 3) { const [a, b, c] = [q.g.tri[i], q.g.tri[i + 1], q.g.tri[i + 2]]; put(pT[a], pT[b], pT[c], sT); put(pB[a], pB[b], pB[c], sT * 0.8) }
      }
      let o = 0;
      for (const l of q.g.loops) { for (let k = 0; k < l.length; k++) { const a = o + k, b = o + (k + 1) % l.length; const s2 = shade(top[a], top[b], bot[b]);
          put(pT[a], pT[b], pB[b], s2 * 0.85); put(pT[a], pB[b], pB[a], s2 * 0.85);
          if (on) { ln.push(...pT[a], ...pT[b], ...pB[a], ...pB[b]); for (let r = 0; r < 4; r++) lc.push(hl ? 1 : 0.04, hl ? 1 : 0.05, hl ? 1 : 0.07, hl ? 1 : 0.55) } }
        o += l.length }
    }
    gl.viewport(0, 0, W, H); gl.clearColor(0.043, 0.059, 0.078, 1); gl.clearDepth(1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(GP); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
    const send = (pos, cc, mode, n) => { gl.bindBuffer(gl.ARRAY_BUFFER, GP.b1); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pos), gl.STREAM_DRAW); gl.enableVertexAttribArray(GP.p); gl.vertexAttribPointer(GP.p, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, GP.b2); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(cc), gl.STREAM_DRAW); gl.enableVertexAttribArray(GP.c); gl.vertexAttribPointer(GP.c, 4, gl.FLOAT, false, 0, 0); gl.drawArrays(mode, 0, n) };
    gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(1, 1); gl.disable(gl.BLEND); gl.depthMask(true);
    if (tri.length) send(tri, col, gl.TRIANGLES, tri.length / 3);
    gl.disable(gl.POLYGON_OFFSET_FILL); gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    if (ln.length) send(ln, lc, gl.LINES, ln.length / 3);
    if (tri2.length) { gl.depthMask(false); send(tri2, col2, gl.TRIANGLES, tri2.length / 3); gl.depthMask(true) }
  }
  function draw() {
    if (GP) return drawGL();
    cv.width = cv.clientWidth * devicePixelRatio; cv.height = cv.clientHeight * devicePixelRatio;
    ctx.fillStyle = '#0b0f14'; ctx.fillRect(0, 0, cv.width, cv.height);
    { const cs = inst.map(q => [vert(q, q.g.cx, q.g.cy, -q.g.T / 2), Math.hypot(q.g.p.bbox[2] - q.g.p.bbox[0], q.g.p.bbox[3] - q.g.p.bbox[1]) / 2]);   // 自動對準目前的範圍
      const cc = [0, 1, 2].map(k => cs.reduce((a, c) => a + c[0][k], 0) / cs.length); fitC = cc; fitR = Math.max(...cs.map(([c, r]) => Math.hypot(c[0] - cc[0], c[1] - cc[1], c[2] - cc[2]) + r)) }
    const F = [];
    for (const q of inst) {
      const on = sel[q.g.p.id].on || solo >= 0, col = PAL[q.g.i % PAL.length], hl = q.g.i === hi;
      const tops = q.g.loops.map(pl => pl.map(([x, y]) => vert(q, x, y, 0))), bots = q.g.loops.map(pl => pl.map(([x, y]) => vert(q, x, y, -q.g.T)));
      const face = (pts3, holes) => { const pr = pts3.map(pl => pl.map(proj)); const all = pr.flat();
        const a = pts3[0][0], b = pts3[0][Math.floor(pts3[0].length / 3)] || a, c = pts3[0][Math.floor(pts3[0].length * 2 / 3)] || a;
        const n = [(b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]), (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]), (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])], nl = Math.hypot(...n) || 1;
        F.push({ d: all.reduce((s, v) => s + v[2], 0) / all.length, pr, col, on, hl, sh: 0.55 + 0.45 * Math.abs((n[0] * L3[0] + n[1] * L3[1] + n[2] * L3[2]) / nl) }) };
      face(tops); face(bots);
      for (let li = 0; li < q.g.loops.length; li++) { const t = tops[li], b = bots[li]; for (let k = 0; k < t.length; k++) { const k2 = (k + 1) % t.length; face([[t[k], t[k2], b[k2], b[k]]]) } }
    }
    F.sort((a, b) => b.d - a.d);
    for (const f of F) {
      ctx.beginPath(); for (const pl of f.pr) { pl.forEach((v, i) => i ? ctx.lineTo(v[0], v[1]) : ctx.moveTo(v[0], v[1])); ctx.closePath() }
      const [r, g, b] = f.on ? f.col : [120, 128, 140], s = f.sh * (f.hl ? 1.25 : 1);
      ctx.globalAlpha = f.on ? 1 : 0.28; ctx.fillStyle = `rgb(${Math.min(255, r * s) | 0},${Math.min(255, g * s) | 0},${Math.min(255, b * s) | 0})`; ctx.fill('evenodd');
      ctx.strokeStyle = f.hl ? '#fff' : '#0b0f1488'; ctx.lineWidth = f.hl ? 1.5 : 1; ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  const sets = () => Math.max(1, parseInt($('#aSets').value) || 1);
  const sum = () => { const on = A.parts.filter(p => sel[p.id].on), n = on.reduce((a, p) => a + sel[p.id].qty, 0); $('#aSum').textContent = `一套 ${n} 片${sets() > 1 ? `，${sets()} 套共 ${n * sets()} 片` : ''}`; for (const T of Ts) { const e = $(`[data-gs="${T}"]`); if (e) e.textContent = gsum(T) } };
  function bind() {
    $$('[data-on]').forEach(e => e.onchange = () => { const p = A.parts[+e.dataset.on]; sel[p.id].on = e.checked; e.closest('.arow').classList.toggle('off', !e.checked); sum(); draw() });
    $$('[data-av]').forEach(e => e.oninput = () => { const p = A.parts[+e.dataset.av]; sel[p.id].qty = Math.max(0, parseInt(e.value) || 0); sum() });
    $$('[data-aq]').forEach(e => e.onclick = () => { const p = A.parts[+e.dataset.aq]; sel[p.id].qty = Math.max(0, sel[p.id].qty + +e.dataset.d); $(`[data-av="${e.dataset.aq}"]`).value = sel[p.id].qty; sum() });
    $$('.arow').forEach(e => { e.onmouseenter = () => { hi = +e.dataset.ai; draw() }; e.onmouseleave = () => { hi = -1; draw() };
      e.querySelector('.an').onclick = () => { hi = hi === +e.dataset.ai ? -1 : +e.dataset.ai; draw() } });
    $$('[data-solo]').forEach(e => e.onclick = () => soloOn(+e.dataset.solo));
    $$('details.ag').forEach(d => d.ontoggle = () => { A.open[d.dataset.gt] = d.open });
  }
  bind(); sum(); draw();
  const all = on => { for (const p of A.parts) sel[p.id].on = on; $('#alist').innerHTML = list(); bind(); sum(); draw() };
  $('#aAll').onclick = () => all(true); $('#aNone').onclick = () => all(false);
  const fold = o => { for (const T of Ts) A.open[T] = o; $$('details.ag').forEach(d => d.open = o) };
  $('#aOpen').onclick = () => fold(true); $('#aFold').onclick = () => fold(false);
  $('#aSets').oninput = sum; $("#aSm").onclick = () => { $('#aSets').value = Math.max(1, sets() - 1); sum() }; $("#aSp").onclick = () => { $('#aSets').value = sets() + 1; sum() };
  $('#aBack').onclick = soloOff;
  $('#ex').oninput = e => { ex = e.target.value / 100; draw() };
  let drag = null, pts = new Map(), pd = 0;
  if (GP) cv = glc;
  cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = [e.clientX, e.clientY, yaw, pitch] };
  cv.onpointermove = e => { if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const [a, b] = [...pts.values()]; const d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pd) zoom = Math.max(.3, Math.min(8, zoom * d / pd)); pd = d; draw(); return }
    if (drag && drag[4]) { const r = devicePixelRatio || 1; apx = drag[5] + (e.clientX - drag[0]) * r; apy = drag[6] + (e.clientY - drag[1]) * r; draw(); return }
    if (drag) { yaw = drag[2] + (e.clientX - drag[0]) * 0.01; pitch = Math.max(-1.5, Math.min(1.5, drag[3] + (e.clientY - drag[1]) * 0.01)); draw() } };
  cv.onpointerup = cv.onpointercancel = e => { pts.delete(e.pointerId); pd = 0; if (!pts.size) drag = null };
  cv.onwheel = e => { e.preventDefault(); zoom = Math.max(.3, Math.min(8, zoom * wheelK(e))); draw() };
  $('#aOK').onclick = () => { A.sets = sets(); closeModal(); onOK(A) };
  // 打開時自己爆炸一次（看得出有哪些零件），停在一半
  let t0 = null; const anim = ts => { if (!$('#c3') || solo >= 0) return; t0 = t0 || ts; const k = Math.min(1, (ts - t0) / 1400); ex = 0.5 * (1 - Math.pow(1 - k, 3)); $('#ex').value = ex * 100; draw(); if (k < 1) requestAnimationFrame(anim) };
  setTimeout(() => requestAnimationFrame(anim), 500);
}

/* 滾輪縮放倍率：滾一格約 8%；觸控板、高解析滑鼠一次送很多小格，照實際滾的量算，一次最多 12% */
/* 手動排版套用／取消（電腦版、網頁版共用）：記在 S.form.manual[板厚]，每一片的大小一起記；零件對不上被退回就清掉 */
function manApply(run) { return (T, man, sizes) => { const f = S.form; f.manual = Object.assign({}, f.manual); if (man) { f.manual[T] = man; f.tsize = Object.assign({}, f.tsize); if (sizes && Object.keys(sizes).length) f.tsize[T] = sizes; else delete f.tsize[T] } else delete f.manual[T]; run() } }
function manAfter(j) { const f = S.form; for (const T of (j.result && j.result.manual_rej) || []) if (f.manual) delete f.manual[T] }
const manBtn = s => `<button class="b sm${s.manual ? ' on' : ''}" data-mn="${s.index - 1}" title="自己拖零件排（也可以拖到別片）；排個大概再按「🧲 全部整理」讓程式靠緊">✋ 手動排</button>`;
/* ------------------------------------------------------------ ✋ 手動排版
   同一種板厚的每一片並排在一起：零件用拖的（也可以拖到別片、最右邊多一片空的），選起來可以轉 90°、往上下左右「靠過去」（滑到剛好離間距）；
   「🧲 全部整理」＝程式接手：拉回板子裡、解開重疊、往左下靠緊。距離用真的外形算（刀心路徑之間 ≥ 間距－刀徑），放進別的零件挖穿的洞裡也可以。 */
function layoutEdit(R, T, apply) {
  const r = R.result, G = r.sheets.filter(s => Math.abs((s.T || R.sheet.T) - T) <= 0.05).sort((a, b) => (a.gi || 0) - (b.gi || 0)); if (!G.length) return;
  const [sp, mg] = String(r.spacing || '').split('／').map(Number), dia = R.tool.dia, need = Math.max(0.3, (sp || dia + 0.3) - dia) - 0.002, M = mg || 0, GAP = 30;
  const SH = G.map(s => ({ L: s.L || R.sheet.L, W: s.W || R.sheet.W })); SH.push({ L: R.sheet.L, W: R.sheet.W });   // 最後多一片空的，要分片就拖過去
  let X = 0; for (const s of SH) { s.x = X; X += s.L + GAP }
  const HW = Math.max(...SH.map(s => s.W)), P = [];
  const area = l => { let a = 0; for (let i = 0; i < l.length; i++) { const p = l[i], q = l[(i + 1) % l.length]; a += p[0] * q[1] - q[0] * p[1] } return Math.abs(a) / 2 };
  G.forEach((s, k) => s.parts.forEach((p, i) => { const rc = s.rects[i], ox = SH[k].x, loops = p.paths.map(pa => pa.map(([x, y]) => [x + ox, y])), kd = p.kind || '';
    const oi = loops.reduce((b, l, j) => kd[j] === 'o' && (b < 0 || area(l) > area(loops[b])) ? j : b, -1);
    P.push({ uid: p.uid, name: p.name, rot: +p.rot || 0, n: P.length + 1, rect: [rc[0] + ox, rc[1], rc[2] + ox, rc[3]], loops, nt: kd.length, outer: oi < 0 ? null : loops[oi], ar: oi < 0 ? 0 : area(loops[oi]), holes: loops.filter((l, j) => kd[j] === 'h'), bad: '' }) }));   // 大的先畫、小的在上面：放在別人洞裡的小零件才點得到
  const mv = (p, dx, dy) => { for (const l of p.loops) for (const q of l) { q[0] += dx; q[1] += dy } p.rect[0] += dx; p.rect[2] += dx; p.rect[1] += dy; p.rect[3] += dy };
  const bb = l => { let a = 1e30, b = 1e30, c = -1e30, d = -1e30; for (const q of l) { if (q[0] < a) a = q[0]; if (q[0] > c) c = q[0]; if (q[1] < b) b = q[1]; if (q[1] > d) d = q[1] } return [a, b, c, d] };
  function sd(ax, ay, bx, by, cx, cy, dx, dy) {          // 兩線段最短距離（相交＝0）
    const cr = (ox, oy, px, py, qx, qy) => (px - ox) * (qy - oy) - (py - oy) * (qx - ox);
    const d1 = cr(cx, cy, dx, dy, ax, ay), d2 = cr(cx, cy, dx, dy, bx, by), d3 = cr(ax, ay, bx, by, cx, cy), d4 = cr(ax, ay, bx, by, dx, dy);
    if (((d1 > 0) !== (d2 > 0)) && ((d3 > 0) !== (d4 > 0))) return 0;
    const pd = (px, py, ux, uy, vx, vy) => { const ex = vx - ux, ey = vy - uy, L = ex * ex + ey * ey, t = L ? Math.max(0, Math.min(1, ((px - ux) * ex + (py - uy) * ey) / L)) : 0; return Math.hypot(px - ux - t * ex, py - uy - t * ey) };
    return Math.min(pd(ax, ay, cx, cy, dx, dy), pd(bx, by, cx, cy, dx, dy), pd(cx, cy, ax, ay, bx, by), pd(dx, dy, ax, ay, bx, by));
  }
  function near(A, B, lim) {                             // 兩圈邊界有沒有比 lim 近
    const q = bb(B), n = A.length, m = B.length;
    for (let i = 0; i < n; i++) { const a = A[i], b = A[(i + 1) % n], x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]), y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
      if (x1 < q[0] - lim || x0 > q[2] + lim || y1 < q[1] - lim || y0 > q[3] + lim) continue;
      for (let j = 0; j < m; j++) { const c = B[j], d = B[(j + 1) % m];
        if (Math.max(c[0], d[0]) < x0 - lim || Math.min(c[0], d[0]) > x1 + lim || Math.max(c[1], d[1]) < y0 - lim || Math.min(c[1], d[1]) > y1 + lim) continue;
        if (sd(a[0], a[1], b[0], b[1], c[0], c[1], d[0], d[1]) < lim) return true } }
    return false;
  }
  const ins = (p, l) => { let k = false; for (let i = 0, n = l.length; i < n; i++) { const a = l[i], b = l[(i + 1) % n]; if ((a[1] > p[1]) !== (b[1] > p[1]) && a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) > p[0]) k = !k } return k };
  function clash(A, B) {                                 // 兩個零件太近或疊在一起（A 在 B 挖穿的洞裡、離洞邊夠遠＝可以）
    if (!A.outer || !B.outer) return false;
    const g = need + dia + 0.5; if (A.rect[2] + g < B.rect[0] || B.rect[2] + g < A.rect[0] || A.rect[3] + g < B.rect[1] || B.rect[3] + g < A.rect[1]) return false;
    if (near(A.outer, B.outer, need)) return true;
    for (const [p, q] of [[A, B], [B, A]]) if (ins(p.outer[0], q.outer)) { const w = q.holes.find(h => ins(p.outer[0], h)); if (!w || near(p.outer, w, need)) return true }
    return false;
  }
  const sheetOf = p => { const cx = (p.rect[0] + p.rect[2]) / 2, cy = (p.rect[1] + p.rect[3]) / 2; return SH.findIndex(s => cx >= s.x && cx <= s.x + s.L && cy >= 0 && cy <= s.W) };
  function why(p, others) {
    const k = sheetOf(p); if (k < 0) return '不在板子上';
    const s = SH[k], e = 0.005; if (p.rect[0] < s.x + M - e || p.rect[1] < M - e || p.rect[2] > s.x + s.L - M + e || p.rect[3] > s.W - M + e) return `超出板子（離板邊要 ≥ ${M}）`;
    for (const q of others) if (q !== p && clash(p, q)) return `跟 ${q.n} 號太近或疊在一起`;
    return '';
  }
  function slide(p, ux, uy, others) {                    // 往 (ux, uy) 滑到剛好不能再靠近
    if (why(p, others)) return 0; let go = 0; const st = 0.5;
    while (go < 3000) { mv(p, ux * st, uy * st); if (why(p, others)) { mv(p, -ux * st, -uy * st); break } go += st }
    let lo = 0, hi = st; for (let i = 0; i < 7; i++) { const m = (lo + hi) / 2; mv(p, ux * m, uy * m); const b = why(p, others); mv(p, -ux * m, -uy * m); if (b) hi = m; else lo = m }
    mv(p, ux * lo, uy * lo); return go + lo;
  }
  function tidy() {                                      // 程式接手：一片一片、從左下角開始，拉回板子 → 解開重疊 → 往下往左靠緊
    SH.forEach((s, k) => { const done = [];
      for (const p of P.filter(p => sheetOf(p) === k).sort((a, b) => (a.rect[0] + a.rect[1]) - (b.rect[0] + b.rect[1]))) {
        mv(p, Math.max(0, s.x + M - p.rect[0]) - Math.max(0, p.rect[2] - (s.x + s.L - M)), Math.max(0, M - p.rect[1]) - Math.max(0, p.rect[3] - (s.W - M)));
        if (why(p, done)) find: for (let d = 1; d <= 400; d++) for (let a = 0; a < 16; a++) { const dx = Math.cos(a * Math.PI / 8) * d, dy = Math.sin(a * Math.PI / 8) * d; mv(p, dx, dy); if (!why(p, done)) break find; mv(p, -dx, -dy) }
        if (!why(p, done)) for (let i = 0; i < 4; i++) if (slide(p, 0, -1, done) + slide(p, -1, 0, done) < 0.02) break;
        done.push(p) } });
  }
  function rot90(p) {                                    // 繞外框中心逆時針轉 90°
    const cx = (p.rect[0] + p.rect[2]) / 2, cy = (p.rect[1] + p.rect[3]) / 2, hw = (p.rect[2] - p.rect[0]) / 2, hh = (p.rect[3] - p.rect[1]) / 2;
    for (const l of p.loops) for (const q of l) { const x = q[0] - cx, y = q[1] - cy; q[0] = cx - y; q[1] = cy + x }
    p.rect = [cx - hh, cy - hw, cx + hh, cy + hw]; p.rot = (p.rot + 90) % 360;
  }
  // ---- 畫面
  modal(`<h2>✋ 手動排版　<span class="mut" style="font-size:13px">${T} mm　間距 ${sp}、離板邊 ${M}</span></h2>
    <svg id="lySvg" class="ly"></svg>
    <div class="row" style="margin-top:8px"><button class="b" id="lyRot" title="選到的零件轉 90°（鍵盤 R）">⟳ 轉 90°</button>
      <div class="seg" id="lyDir" title="選到的零件往那邊滑，滑到剛好離間距"><button data-d="-1,0">⬅</button><button data-d="0,-1">⬇</button><button data-d="0,1">⬆</button><button data-d="1,0">➡</button></div>
      <button class="b" id="lyTidy" title="程式接手：拉回板子裡、解開重疊、全部往左下靠緊">🧲 全部整理</button><span style="flex:1"></span>
      <button class="b" id="lyAuto" title="不要手動的，回到程式自己排">↩ 回到自動排</button><button class="b acc" id="lyOK">✔ 套用、重算刀路</button></div>
    <p class="mut" style="font-size:12.5px;margin:6px 0 0" id="lyMsg"></p>
    <p class="mut" style="font-size:12px;margin:2px 0 0">拖零件移動（可以拖到別片；最右邊那片是空的，要多一片就拖過去）。點一下選起來 → 轉 90°、按箭頭靠過去（鍵盤方向鍵＝移 1 mm，Shift＝0.1）。空白處拖曳平移、滾輪縮放。紅色＝太近、重疊或超出板子。</p>`, true);
  const svg = $('#lySvg'); let v = [-10, -HW - 16, X - GAP + 20, HW + 30], sel = null;
  const setV = () => svg.setAttribute('viewBox', v.map(x => x.toFixed(2)).join(' '));
  const d = (p, f) => p.loops.filter((l, j) => f(j)).map(l => 'M' + l.map(q => q[0].toFixed(2) + ',' + (-q[1]).toFixed(2)).join('L') + 'Z').join('');
  function draw() {
    for (const p of P) p.bad = why(p, P);
    const cnt = SH.map((s, k) => P.filter(p => sheetOf(p) === k).length), fs = Math.max(6, HW * 0.035);
    svg.innerHTML = SH.map((s, k) => `<rect x="${s.x}" y="${-s.W}" width="${s.L}" height="${s.W}" fill="#1b232d" stroke="#5a6676" stroke-width=".8" ${k === SH.length - 1 && !cnt[k] ? 'stroke-dasharray="6 4" opacity=".55"' : ''}/>
      <rect x="${s.x + M}" y="${-s.W + M}" width="${Math.max(0, s.L - 2 * M)}" height="${Math.max(0, s.W - 2 * M)}" fill="none" stroke="#43d9ff33" stroke-width=".5" stroke-dasharray="3 3"/>
      <text x="${s.x}" y="${-s.W - fs * 0.45}" font-size="${fs}" fill="#9aa7b5">第 ${k + 1} 片　${+s.L.toFixed(1)}×${+s.W.toFixed(1)}　${cnt[k]} 個</text>`).join('') +
      P.map((p, i) => [p, i]).sort((a, b) => b[0].ar - a[0].ar).map(([p, i]) => `<g data-i="${i}" class="lyp${p.bad ? ' bad' : ''}${p === sel ? ' sel' : ''}"><path class="hit" d="${p.outer ? 'M' + p.outer.map(q => q[0].toFixed(2) + ',' + (-q[1]).toFixed(2)).join('L') + 'Z' : ''}"/><path d="${d(p, j => j < p.nt)}" fill-rule="evenodd"/><path class="pk" d="${d(p, j => j >= p.nt)}"/>
        <text x="${(p.rect[0] + p.rect[2]) / 2}" y="${-(p.rect[1] + p.rect[3]) / 2}" font-size="${Math.max(4, Math.min(12, (p.rect[2] - p.rect[0]) / 6))}" text-anchor="middle" dominant-baseline="middle">${p.n}</text><title>${esc(p.n + '　' + p.name + (p.bad ? '\n⛔ ' + p.bad : ''))}</title></g>`).join('');
    const bad = P.filter(p => p.bad);
    $('#lyMsg').innerHTML = bad.length ? `<span style="color:#ff6b8f">⛔ ${bad.length} 個零件要調：${bad.slice(0, 3).map(p => `${p.n} 號${esc(p.bad)}`).join('；')}${bad.length > 3 ? '…' : ''}</span>　可以按「🧲 全部整理」讓程式處理` : `✅ 可以套用${sel ? `　選到 ${sel.n} 號 ${esc(sel.name)}` : ''}`;
    $('#lyOK').disabled = !!bad.length; for (const e of [$('#lyRot'), ...$$('#lyDir button')]) e.disabled = !sel;
  }
  const W2 = e => { const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; const q = pt.matrixTransform(svg.getScreenCTM().inverse()); return [q.x, -q.y] };
  let drag = null; const pts = new Map(); let pinch = 0;
  svg.addEventListener('pointerdown', e => { e.preventDefault(); pts.set(e.pointerId, [e.clientX, e.clientY]); try { svg.setPointerCapture(e.pointerId) } catch (_) { }
    const g = e.target.closest('[data-i]'), w = W2(e);
    if (pts.size === 1 && g) { sel = P[+g.dataset.i]; drag = { p: sel, x: w[0], y: w[1], tx: 0, ty: 0 }; draw() } else { if (pts.size === 1 && sel) { sel = null; draw() } drag = { pan: 1, cx: e.clientX, cy: e.clientY, v: v.slice() } } });
  svg.addEventListener('pointermove', e => { if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const [a, b] = [...pts.values()], dd = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pinch) zoomAt((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, pinch / dd); pinch = dd; drag = null; return }
    if (!drag) return;
    if (drag.p) { const w = W2(e), p = drag.p, g = svg.querySelector(`[data-i="${P.indexOf(p)}"]`); mv(p, w[0] - drag.x, w[1] - drag.y); drag.tx += w[0] - drag.x; drag.ty += w[1] - drag.y; drag.x = w[0]; drag.y = w[1];
      p.bad = why(p, P); if (g) { g.setAttribute('transform', `translate(${drag.tx.toFixed(2)},${(-drag.ty).toFixed(2)})`); g.classList.toggle('bad', !!p.bad) } }   // 拖的時候只動這一個，放手再整個重畫
    else { const s = v[2] / svg.getBoundingClientRect().width; v[0] = drag.v[0] - (e.clientX - drag.cx) * s; v[1] = drag.v[1] - (e.clientY - drag.cy) * s; setV() } });
  const up = e => { pts.delete(e.pointerId); pinch = 0; if (!pts.size) { const moved = drag && drag.p; drag = null; if (moved) draw() } };
  svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
  const zoomAt = (cx, cy, k) => { const pt = svg.createSVGPoint(); pt.x = cx; pt.y = cy; const q = pt.matrixTransform(svg.getScreenCTM().inverse()); v = [q.x - (q.x - v[0]) * k, q.y - (q.y - v[1]) * k, v[2] * k, v[3] * k]; setV() };
  svg.addEventListener('wheel', e => { e.preventDefault(); zoomAt(e.clientX, e.clientY, 1 / wheelK(e)) }, { passive: false });
  $('#lyRot').onclick = () => { if (sel) { rot90(sel); draw() } };
  $$('#lyDir button').forEach(b => b.onclick = () => { if (!sel) return; const [x, y] = b.dataset.d.split(',').map(Number); if (sel.bad) return toast('這個零件現在的位置不行（' + sel.bad + '），先拖到空的地方'); slide(sel, x, y, P); draw() });
  $('#lyTidy').onclick = () => { tidy(); draw(); toast(P.some(p => p.bad) ? '⛔ 還有零件放不下，拖到別片試試' : '🧲 整理好了') };
  $('#lyAuto').onclick = () => { closeModal(); apply(T, null) };
  $('#lyOK').onclick = () => { if (P.some(p => p.bad)) return;
    const man = {}, sizes = {}; let n = 0;
    SH.forEach((s, k) => { const on = P.filter(p => sheetOf(p) === k); if (!on.length) return;
      man[n] = on.map(p => [p.uid, +(p.rect[0] - s.x).toFixed(3), +p.rect[1].toFixed(3), p.rot]).sort((a, b) => (Math.round(a[2] * 10) - Math.round(b[2] * 10)) || (a[1] - b[1])); if (s.L !== R.sheet.L || s.W !== R.sheet.W) sizes[n] = [s.L, s.W]; n++ });   // 大小跟預設不一樣的片才記
    closeModal(); apply(T, man, sizes) };
  const key = e => { if (!$('#lySvg')) return removeEventListener('keydown', key); if (!sel) return;
    const k = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
    if (k) { e.preventDefault(); const s = e.shiftKey ? 0.1 : 1; mv(sel, k[0] * s, k[1] * s); draw() } else if (e.key === 'r' || e.key === 'R') { rot90(sel); draw() } };
  addEventListener('keydown', key);
  S._ly = { P, SH, tidy, slide, rot90, mv, draw, why, need, sel: p => { sel = p; draw() } };   // 給測試用
  setV(); draw();
}

function wheelK(e) {
  const d = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaMode === 2 ? e.deltaY * 400 : e.deltaY;
  return Math.min(1.12, Math.max(1 / 1.12, Math.exp(-d * 0.0008)));
}
/* 排版圖：滾輪縮放（以游標為中心）、拖曳平移、兩指縮放、點兩下回原狀；有拖動就不算點擊 */
/* 每一片自己的大小、鎖定（鎖了就不能拖，大小固定） */
function sheetKey(s, sh) { return `${+(s.T || (sh || {}).T || 0)}|${s.gi || 0}` }
function sheetLocked(s, sh) { return !!(S.form && S.form.tlock && S.form.tlock[sheetKey(s, sh)]) }
function setSheetSize(f, T, gi, L, W) {
  const cur = (f.tsize || {})[T]; const m = Array.isArray(cur) ? { 0: cur } : Object.assign({}, cur || {});
  if (L) m[gi] = [L, W]; else delete m[gi];
  f.tsize = Object.assign({}, f.tsize, { [T]: m });
}
/* 拖排版圖右上角的紅點：改這種板厚的板材大小，拖的時候顯示 X／Y（mm），放開後 onDone(T, L, W)；點兩下 onDone(T, null) */
function sheetResize(svg, onDone) {
  const h = svg.querySelector('.rh'); if (!h) return;
  const box = svg.querySelector('.rbox'), lab = svg.querySelector('.rlab'), T = +h.dataset.t; let L = 0, W = 0, on = false;
  const at = e => { const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY; const q = pt.matrixTransform(svg.getScreenCTM().inverse()); return [Math.max(20, Math.round(q.x)), Math.max(20, Math.round(-q.y))] };
  h.addEventListener('pointerdown', e => { e.stopPropagation(); e.preventDefault(); on = true; h.setPointerCapture(e.pointerId); box.setAttribute('opacity', '1') });
  h.addEventListener('pointermove', e => { if (!on) return; e.stopPropagation(); [L, W] = at(e);
    box.setAttribute('y', -W); box.setAttribute('width', L); box.setAttribute('height', W); h.setAttribute('cx', L); h.setAttribute('cy', -W);
    lab.setAttribute('x', L); lab.setAttribute('y', -W - h.r.baseVal.value * 1.6); lab.textContent = `X ${L} × Y ${W} mm` });
  h.addEventListener('pointerup', e => { if (!on) return; on = false; e.stopPropagation(); if (L && W) onDone(T, L, W, svg) });
  h.addEventListener('click', e => e.stopPropagation());
  h.addEventListener('dblclick', e => { e.stopPropagation(); e.preventDefault(); onDone(T, null, null, svg) });
}
/* 手機：✏ 編輯範圍 → 固定不動的大圖，直接拉紅點 */
function editRange(s, sh, onDone) {
  modal(`<h2>✏ 編輯範圍${s.tlabel ? '　' + s.tlabel : ''}</h2><div class="mut" style="font-size:13px;margin-bottom:8px">拉右上角的紅點，放開就照這個大小排（2 秒後開始）。</div><div class="sheet edit">${sheetSvg(s, sh, 'frame')}</div>`, true);
  const sv = $('#mbox svg'); sv.style.touchAction = 'none';
  const h = sv.querySelector('.rh'); h.setAttribute('r', h.r.baseVal.value * 1.8);
  sheetResize(sv, (T, L, W) => { closeModal(); onDone(T, L, W) });
}
/* 放開後倒數 2 秒再排（中間又拖就重新倒數） */
let cdT = 0;
function countdown(card, go) {
  clearInterval(cdT); $$('.cdov').forEach(x => x.remove());
  const ov = document.createElement('div'); ov.className = 'cdov'; card.appendChild(ov); let n = 2;
  const tick = () => { if (n > 0) { ov.innerHTML = `<b>${n}</b><span>秒後開始排列</span>`; n-- } else { clearInterval(cdT); ov.innerHTML = '<b>⏳</b><span>開始排列…</span>'; go() } };
  tick(); cdT = setInterval(tick, 1000);
}
function svgNav(svg) {
  const vb0 = svg.getAttribute('viewBox'); let v = vb0.split(/[ ,]+/).map(Number);
  const set = () => svg.setAttribute('viewBox', v.map(x => x.toFixed(3)).join(' '));
  const at = (cx, cy) => { const r = svg.getBoundingClientRect(), s = Math.max(v[2] / r.width, v[3] / r.height), ox = (r.width - v[2] / s) / 2, oy = (r.height - v[3] / s) / 2; return [v[0] + (cx - r.left - ox) * s, v[1] + (cy - r.top - oy) * s, s] };
  const zoomAt = (cx, cy, k) => { const [x, y] = at(cx, cy); v = [x - (x - v[0]) * k, y - (y - v[1]) * k, v[2] * k, v[3] * k]; set() };
  svg.addEventListener('wheel', e => { e.preventDefault(); zoomAt(e.clientX, e.clientY, 1 / wheelK(e)) }, { passive: false });
  const pts = new Map(); let last = null, pd = 0;
  svg.addEventListener('pointerdown', e => { if (S.drawing === svg.dataset.sheet) return; pts.set(e.pointerId, [e.clientX, e.clientY]); last = [e.clientX, e.clientY]; svg._moved = 0; try { svg.setPointerCapture(e.pointerId) } catch (_) { } });
  svg.addEventListener('pointermove', e => { if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pd) zoomAt((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, pd / d); pd = d; svg._moved = 99; return }
    if (pts.size === 1 && (e.pointerType === 'mouse' || svg.dataset.zoomed)) { const s = at(0, 0)[2], dx = e.clientX - last[0], dy = e.clientY - last[1]; svg._moved += Math.abs(dx) + Math.abs(dy); if (svg._moved > 4) { v[0] -= dx * s; v[1] -= dy * s; set() } }
    last = [e.clientX, e.clientY] });
  const up = e => { pts.delete(e.pointerId); pd = 0; if (svg.getAttribute('viewBox') !== vb0) svg.dataset.zoomed = 1 };
  svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
  svg.addEventListener('dblclick', e => { e.preventDefault(); v = vb0.split(/[ ,]+/).map(Number); set(); delete svg.dataset.zoomed });
}
