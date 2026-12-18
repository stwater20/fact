# 持平 LEVEL — 轉傳之前，先停三秒

網站：https://fact.sectools.tw

一頁式的媒體識讀提醒頁。本站不替任何訊息判斷真假，只用四個動作（停、查、比、溯）、六種常見手法、一張轉傳前檢查清單，提醒大家轉傳之前先查一下。頁面由四位原創角色（小停、阿查、比比、小溯）解說。

## 專案結構

```
site/                     靜態網站（GitHub Pages 直接部署這個資料夾）
  index.html              唯一的頁面
  404.html
  assets/style.css        樣式（墨、紙、朱，避開政黨色）
  assets/chars/           角色立繪（ting / cha / bi / su，.webp＋.png）
scripts/characters.json   角色設定與 ComfyUI 提示詞
scripts/comfy_generate.py 用本機 ComfyUI 批次產生立繪
.github/workflows/        推送到 main 就部署
.github/ISSUE_TEMPLATE    回報錯誤（含看到政治類廣告）
docs/                     早期的競品研究（已封存）
```

沒有建置步驟、沒有 JavaScript 檔案，也沒有 npm 相依套件。

## 本機預覽

```bash
python3 -m http.server 8765 --directory site
```

接著打開 http://127.0.0.1:8765 。

## 角色立繪（ComfyUI）

立繪還沒放進 `site/assets/chars/` 之前，頁面會顯示角色的代表字（停、查、比、溯）當作佔位，不會破圖。

在裝有 ComfyUI 的電腦上：

1. 在 `scripts/characters.json` 的 `checkpoint` 填入你的 SDXL 動漫模型檔名，並確認該模型的授權**允許商業使用**（本站有廣告）。
2. 啟動 ComfyUI（預設 `http://127.0.0.1:8188`），每個角色先產生 4 張候選圖，存到 `generated/`（不會提交）：

```bash
python3 scripts/comfy_generate.py --count 4
```

3. 挑好之後裝進網站。有安裝 Pillow 會裁成 768×1152 並輸出 WebP：

```bash
python3 scripts/comfy_generate.py --install generated/ting-1101.png ting
```

角色都是本站原創，請不要在提示詞加入既有作品的角色名、畫風名或 LoRA。頁面「關於本站」已註明插圖由 AI 生成。

## 廣告

上線廣告前：

- 把聯播網提供的程式碼加進 `site/index.html` 的 `<head>`，並在 `site/` 放 `ads.txt`。
- 廣告位置不要放在「四個動作」與「檢查清單」中間，並標示「廣告」。
- 在廣告後台封鎖政治、選舉類別（頁面上已這樣承諾）。
- 若聯播網不是 Google AdSense，修改「關於本站 → 隱私權」的說明。

## 部署

GitHub Pages 的來源設為 **GitHub Actions**，自訂網域 `fact.sectools.tw`。推送到 `main` 時 workflow 會把 `site/` 部署到 Pages。

## 自訂網域（Cloudflare DNS）

Cloudflare 上一筆 CNAME `fact → stwater20.github.io`。開啟 Cloudflare Proxy 時，SSL/TLS 模式請設為 **Full (strict)**，否則會無限重新導向。

## 授權

- 程式碼：MIT
- 本站原創內容與角色：CC BY-SA 4.0
