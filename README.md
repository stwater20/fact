# 持平 LEVEL — 台灣事實查核索引

網站：https://fact.sectools.tw

貼上收到的訊息，一次查看台灣各家事實查核單位是否查過。持平只做索引：
不自己查核、不替任何單位下評等、不換算各家標籤、不判斷各家結論是否一致。

- 收錄規則：[`site/rules.html`](site/rules.html)

## 專案結構

```
site/                  靜態網站（GitHub Pages 直接部署這個資料夾）
  index.html           首頁：查詢、最新查核、可能是同一則訊息
  rules.html           收錄規則
  about.html           關於：誰在維運、資金、隱私
  assets/              樣式、前端程式、favicon（只用系統字，不載入第三方資源）
  data/feed.json       索引資料（由 GitHub Actions 自動產生並提交）
scripts/fetch_feeds.py 資料抓取（只用 Python 標準函式庫）
.github/workflows/     每 3 小時更新資料並部署
.github/ISSUE_TEMPLATE 更正或移除申請
```

沒有建置步驟，也沒有任何 npm 相依套件。

## 本機預覽

```bash
python3 scripts/fetch_feeds.py
```

```bash
python3 -m http.server 8765 --directory site
```

接著打開 http://127.0.0.1:8765 。

## 資料來源

| 來源 | 方式 | 預設 |
|---|---|---|
| 台灣事實查核中心 | RSS `/fact-check-reports/feed/` | 啟用 |
| MyGoPen | Blogger RSS | 啟用 |
| Cofacts 真的假的 | GraphQL API（CC BY-SA 4.0） | 設定 `COFACTS_APP_ID` 後啟用 |
| 法新社中文查核＋TFC 自己標示的 ClaimReview 標籤 | Google Fact Check Tools API | 設定 `GOOGLE_FACTCHECK_API_KEY` 後啟用 |

選用的金鑰放在 GitHub → Settings → Secrets and variables → Actions。

- Cofacts app ID：向 Cofacts 團隊申請（見 https://github.com/cofacts/rumors-api ）。
- Google Fact Check Tools API 金鑰：在 Google Cloud Console 啟用 “Fact Check Tools API” 後建立 API 金鑰。

RSS 只提供最新數十篇，所以由本站自行累積存檔（保留 180 天），每次資料變動都會成為一筆公開的 Git 提交。

資料格式：每則查核只有 `id`、`source`、`title`、`original_title`、`url`、`date`、`label`。
`label` 是該單位自己標示的標籤；原文沒有標籤時為 `null`，本站不推定。

## 部署

GitHub Pages 的來源設為 **GitHub Actions**。`main` 分支有推送時，或每 3 小時排程一次，workflow 會：

1. 執行 `scripts/fetch_feeds.py` 抓取最新資料；
2. 資料有變動就提交回 `main`；
3. 把 `site/` 部署到 Pages。

> 注意：公開倉庫如果連續 60 天沒有活動，GitHub 會停用排程。只要資料持續更新、機器人持續提交，排程通常會維持運作；萬一被停用，到 Actions 頁面重新啟用即可。

## 自訂網域（Cloudflare DNS）

目前使用 `fact.sectools.tw`：Cloudflare 上一筆 CNAME `fact → stwater20.github.io`（通過 Proxy），GitHub Pages 自訂網域設為 `fact.sectools.tw`。

若要改用其他網域，在 Cloudflare 的 DNS 設定中新增：

**子網域**（例如 `fact.example.com`）

| 類型 | 名稱 | 內容 | Proxy |
|---|---|---|---|
| CNAME | `fact` | `stwater20.github.io` | DNS only（灰色雲朵） |

**根網域**（例如 `example.com`）

| 類型 | 名稱 | 內容 |
|---|---|---|
| A | `@` | `185.199.108.153` |
| A | `@` | `185.199.109.153` |
| A | `@` | `185.199.110.153` |
| A | `@` | `185.199.111.153` |
| AAAA | `@` | `2606:50c0:8000::153` |
| AAAA | `@` | `2606:50c0:8001::153` |
| AAAA | `@` | `2606:50c0:8002::153` |
| AAAA | `@` | `2606:50c0:8003::153` |
| CNAME | `www` | `stwater20.github.io` |

接著在 GitHub 的 repo → Settings → Pages 填入自訂網域，等憑證核發後勾選 **Enforce HTTPS**。

- 先用 **DNS only**，讓 GitHub 能順利核發 Let's Encrypt 憑證；之後若要開 Cloudflare Proxy，SSL/TLS 模式請設為 **Full (strict)**，否則會無限重新導向。
- 建議在 GitHub 帳號的 Settings → Pages 驗證網域（新增 `_github-pages-challenge-stwater20` TXT 記錄），防止網域被他人接管。

## 授權

- 程式碼：MIT
- 本站文字：CC BY-SA 4.0
- 收錄內容：著作權屬各原單位，本站只引用標題與連結；Cofacts 資料依 CC BY-SA 4.0 標示出處。
