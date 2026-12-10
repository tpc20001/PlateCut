// 計算核心：Pyodide 在背景跑 PlateCut 的 Python（跟電腦版同一份），畫面不卡
const PYO = 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/';
let py = null, engine = null;
async function init(ver, files) {
  postMessage({ prog: '下載計算核心…' });
  importScripts(PYO + 'pyodide.js');
  py = await loadPyodide({ indexURL: PYO });
  postMessage({ prog: '載入 PlateCut…' });
  py.FS.mkdirTree('/pc');
  for (const f of files) {
    const r = await fetch('py/' + f + '?v=' + ver); if (!r.ok) throw new Error('少了 ' + f);
    py.FS.writeFile('/pc/' + f, await r.text());
  }
  py.runPython(`import sys\nsys.path.insert(0, '/pc')\nimport engine\nengine.VERSION = ${JSON.stringify(ver)}`);
  engine = py.pyimport('engine');
}
onmessage = async e => {
  const { id, cmd, arg, raw, ver, files } = e.data;
  try {
    if (cmd === '__init') { await init(ver, files); return postMessage({ id, res: '{"ok":true}' }) }
    const res = raw ? engine.call(cmd, arg, new Uint8Array(raw)) : engine.call(cmd, arg);
    postMessage({ id, res });
  } catch (ex) { postMessage({ id, res: JSON.stringify({ ok: false, message: '計算核心出錯：' + (ex && ex.message || ex) }) }) }
};
