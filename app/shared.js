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
function toast(t, ms = 2600) { const e = $('#toast'); e.textContent = t; e.classList.add('on'); clearTimeout(toast.h); toast.h = setTimeout(() => e.classList.remove('on'), ms) }

function outlineSvg(p, w = 84, h = 60) {
  const [x0, y0, x1, y1] = p.bbox, k = Math.min((w - 8) / (x1 - x0 || 1), (h - 8) / (y1 - y0 || 1));
  const P = pl => pl.map(([x, y]) => `${((x - x0) * k + 4).toFixed(1)},${(h - 4 - (y - y0) * k).toFixed(1)}`).join(' ');
  return `<svg viewBox="0 0 ${w} ${h}">${p.outline.map(pl => `<polygon points="${P(pl)}" fill="none" stroke="#c4cdd8" stroke-width="1"/>`).join('')}${(p.pocket_outline || []).map(pl => `<polygon points="${P(pl)}" fill="#43d9ff22" stroke="#43d9ff" stroke-width=".8"/>`).join('')}</svg>`;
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
    const r = S.res, m = r.mat || {}, sh = s.T ? Object.assign({}, r.sheet, { T: s.T }) : r.sheet;
    // 範圍：L 形（或直切）裁板線切下來的那塊 X × Y；沒有裁板就用刀路範圍；Z＝板厚
    let X = s.range ? s.range[2] : sh.L, Y = s.range ? s.range[3] : sh.W;
    if (s.trim && s.trim.path) { const px = s.trim.path.map(p => p[0]).filter(v => v > 0 && v < sh.L), py = s.trim.path.map(p => p[1]).filter(v => v > 0 && v < sh.W); X = px.length ? Math.max(...px) : sh.L; Y = py.length ? Math.max(...py) : sh.W }
    const vb = svg.viewBox.baseVal, Wd = 1600, Hd = Math.round(Wd * vb.height / vb.width), top = 64, rowH = 44;
    const rows = [['檔名', s.saved || s.file, '', ''], ['X（長）', `${X.toFixed(2)} mm`, '板材', `${sh.L} × ${sh.W} × ${sh.T}`], ['Y（寬）', `${Y.toFixed(2)} mm`, '數量', `${s.count} 個`],
      ['Z（厚 T）', `${(+sh.T).toFixed(2)} mm`, '刀具／材料', `${r.tool.id} Ø${r.tool.dia}　${r.mat_name}`], ['裁板', s.trim ? s.trim.kind : '不裁', '轉速／進給／下刀', `S${m.rpm}　F${m.feed}　F${m.plunge}　每層≤${m.step}`],
      ['時間', fmtT(s.stats.time_s), '日期', new Date().toLocaleString()]];
    if (r.result && r.result.how) rows.splice(5, 0, ['排法', r.result.how, '間距／離板邊', `${r.result.spacing != null ? r.result.spacing : ''}`]);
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
function modal(html, wide) { $('#mbox').innerHTML = `<button class="x" onclick="closeModal()">✕</button>` + html; $('#mbox').style.width = wide ? 'min(1200px,100%)' : ''; $('#modal').hidden = false }
function closeModal() { $('#modal').hidden = true; $('#mbox').innerHTML = ''; if (S.simStop) S.simStop() }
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
  svg.onwheel = e => { e.preventDefault(); zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 0.8 : 1.25) };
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
async function simulate(box, name, title = name) {
  modal(`<h2>▶ 模擬：${esc(title)}</h2><p class="mut">讀取中…</p>`, true);
  const j = await PCX.sim(box, name); if (!j.ok) return modal(`<div class="msg e">${esc(j.message)}</div>`);
  const sm = j.sim, M = sm.moves, T = sm.time || 1;
  const sh = (S.res && S.res.sheet) || null;
  modal(`<h2>▶ 模擬：${esc(title)}</h2>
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
  const re = async (axis, flip) => { const j = await PCX.orient(p.id, axis, flip); if (!j.ok) return toast('❌ ' + j.message);
    const i = S.parts.findIndex(x => x.id === p.id); j.part.qty = S.parts[i].qty; j.part.rot90 = S.parts[i].rot90; j.part.ask = []; S.parts[i] = j.part; drawParts(); view3d(j.part) };
  $('#flip').onclick = () => re(p.axis || 0, !p.flipped);
  if ($('#axis')) $('#axis').onclick = () => re(((p.axis || 0) + 1) % p.axes, false);
  $('#ok3').onclick = () => { const i = S.parts.findIndex(x => x.id === p.id); if (i >= 0) S.parts[i].ask = []; closeModal(); drawParts() };
}

