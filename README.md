# PlateCut 板材一鍵加工

把 SolidWorks 轉出的 STEP 拖進來 → 自動排版 → 刀路 → 乾淨的 NC（不用 Mastercam；Windows，Python 3.11 + PySide6）。

- `app/`：真正的程式（.py＋網頁畫面），更新包 `PC_V<版本>.zip` 就是這個資料夾。
  - `step2d.py` 讀 STEP（自己解析，不用外部套件）　`dxf2d.py` 讀 DXF、算交點切出區域（點區域選 保留／挖穿／挖槽）　`geom.py` 刀具補正　`cam.py` 排版、刀路、NC　`job.py` 一次工作
  - `upd.py` 線上更新（GitHub Releases）　`web.py` 網頁伺服器（電腦、手機 PIN、裝置互傳）　`sim.py` 模擬　`cfg.py` 設定　`app.py` 主程式（APP_VERSION）
  - `ui.html`／`app.js`／`app.css` 畫面（電腦、手機、平板同一套）
- `build/`：啟動器（PyInstaller 打包成 `PlateCut.exe`）＋本機一鍵安裝 `build.ps1`＋自我測試 `selftest.py`。
- `tests/`：測試用的 STEP（BM0101）。
- `tools/make_release.py`：做更新包、完整安裝包、原始碼安裝包。
- `.github/workflows/build.yml`：推到 main 就在雲端 Windows 打包、發到 Releases。

## 發新版
1. 改 `app/app.py` 的 `APP_VERSION`（0.0.01 → 0.0.99 → 0.1.01，沒有 00、沒有 100），在 `app/CHANGELOG.json` 最上面加這版的說明。
2. `python tools/make_release.py --out out` → `PC_V<版本>.zip`。
3. 推到 GitHub 的 main → Actions 自動打包、發 Release `v<版本>`（附 `update.json`）。
4. 每台電腦：⚙ 設定 → 🆕 版本與更新 → 🔄 檢查更新 → ⬇ 更新（`app/upd.py`：讀最新 Release 的 `update.json` → 下載 `PC_V<版本>.zip`、核對 sha256 → 重新啟動套用；啟動器版本變了會連 `PC_Shell_L<n>.zip` 一起換）。
   也可以手動：選更新檔，或丟進 `UPDATE` 資料夾再開程式。壞了會自動退回上一版。

啟動器（`build/launcher.py`）有改時，把 `LAUNCHER_VERSION` 加 1，要重跑 BUILD_AND_INSTALL.bat。

## 埠
本機 127.0.0.1:8481；Tailscale HTTPS 9481（只動自己這個埠：不碰 443 TikLive、9361 FusionStitch、9461 SortCut）。

## 網頁版（GitHub Pages）
- 瀏覽器裡用 **Pyodide** 跑電腦版同一份 Python（`app/engine.py` → `app/core_api.py` → step2d／dxf2d／cam／job／sim），NC 跟電腦版逐字相同。檔案不上傳。
- 畫面：`web/`（index.html、web.js、web.css、worker.js）＋ `app/shared.js`（3D 選底面、DXF 選區域、模擬、排版圖、JPG；電腦版也用同一份）＋ `app/app.css`。
- 做網站：`python build/make_web.py site` → `site/` 整個資料夾就是網站（不含電腦版專用的程式、不含帳號）。
- 測試：`python tests/test_engine.py`（engine，跟電腦版 NC 比對）、`python tests/test_web.py`（畫面，本機 Python 代替 Pyodide）、`python tests/test_web.py --pyodide`（真的 Pyodide，要能連 cdn.jsdelivr.net）。
- GitHub Actions `web.yml`：push 後自動跑上面全部，網站和截圖放在 artifact。
- 發佈：照 PlateNest 的做法，組織 **PlateCut** 的倉庫 **PlateCut.github.io**（main 根目錄＝網站）→ https://platecut.github.io/ 。把 `site/` 的內容推到那個倉庫的 main（commit 用 `-c user.name=PlateCut -c user.email=platecut@users.noreply.github.com`）。
