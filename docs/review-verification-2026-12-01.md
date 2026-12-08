# 社群網址與字幕審查驗證

2026-12-01（台灣時間）。輸入為使用者提供的 `Social_Monkey_Review_V1.0.0.md`。重新實作以 [main 基準 `56dfd5b`](https://github.com/yoyoCadence/social_Monkey_skill/tree/56dfd5bce8149603eb894160b81000eca5f19290) 開始。報告所列的獨立補丁未隨附件提供，也未從檔案搜尋取得。本次依報告的重現步驟、預期行為及目前程式實作與驗證。

## 修正與防回歸

| 審查項目 | 行為與驗證 |
|---|---|
| YouTube 網址指向 | `v` 衝突、空值與另一 ID 並列、短網址或 Shorts 多餘子路徑、路徑 ID 與查詢 ID 相異時，保留原網址並回報 `page`。相同 ID 重複出現可正常解析。時間、清單位置及留言參數保留。 |
| Instagram 帳號前綴 | 支援帳號前綴與一般貼文或 Reel 的短碼。保留輪播位置、留言、時間等選項。`/share/` 交由平台解析。 |
| TikTok 播放器輸入 | `/player/v1/<ID>` 回傳 `media` 和原 ID。遇到播放錯誤時，可用播放器可見的同 ID 原貼文連結複查實際內容。 |
| Facebook 貼文備援 | 數字與 `pfbid` 永久連結提供 `embed_url`。嵌入網址以母貼文為目標。原頁保留指定留言，社團及非完整路徑維持原有讀取方式。 |
| Bluesky 貼文 ID | 以作者和 13 碼記錄鍵識別貼文，個人檔案和按讚名單仍回報 `page`。 |
| WebVTT 樣式 | 清除帶樣式的標籤並保留講者名稱、繁體中文與轉義字面文字。 |
| 測試探索 | 加入測試套件標記，讓 repo 根目錄的預設探索與指定 `tests` 探索涵蓋同樣測試。 |

## 本次實跑紀錄

測試環境為 Python 3.12.14、NumPy 2.3.5、FFmpeg 和 ffprobe 7.1.5。字幕整合測試實際建立並讀取單字幕 MP4、雙字幕 MKV 與無字幕 MP4。語音辨識時間範圍及 X Publish 文字解析以測試替身驗證。

| 驗證 | 結果 |
|---|---|
| 乾淨基準版，指定 `-s tests` | 11 項通過。 |
| 乾淨基準版，repo 根目錄預設探索 | 0 項，退出碼 5。 |
| 新增測試對基準版執行 | 11 項既有測試通過。6 項新測試方法重現問題，含子測試合計為 8 個斷言失敗及 2 個缺少欄位錯誤。 |
| 修正後，`python3 -m unittest discover -v` | 17 項通過，0 項跳過。 |
| 修正後，`python3 -m unittest discover -s tests -v` | 17 項通過，0 項跳過。 |
| `git diff --check` 與個人 Skill 格式驗證 | 通過。 |
| 原稽核 URL 比對 | 兩版各跑 Facebook、Instagram、Threads、TikTok 各 5 筆。20 筆的所有既有欄位和值均相同。另確認 FB4 和 FB5 都產出 `embed_url`。 |
| 新增 URL 兩版比對 | 兩版各跑下表 7 條，修正後均符合預期分類和內容 ID。 |

重跑測試與個別網址。

```bash
python3 -m unittest discover -v
python3 -m unittest discover -s tests -v
python3 scripts/read_social.py route -- 'https://www.instagram.com/nasa/reel/Dd1gQBsCWE8/'
python3 scripts/read_social.py route -- 'https://www.tiktok.com/player/v1/6718335390845095173'
git diff --check
```

| 本次執行的網址 | 基準 → 修正版 | 修正版 ID |
|---|---|---|
| [Instagram NASA Reel](https://www.instagram.com/nasa/reel/Dd1gQBsCWE8/) | page → video | `Dd1gQBsCWE8` |
| [TikTok 原影片](https://www.tiktok.com/@scout2015/video/6718335390845095173) | video → video | `6718335390845095173` |
| [TikTok 播放器](https://www.tiktok.com/player/v1/6718335390845095173) | page → media | `6718335390845095173` |
| [Facebook 官方範例貼文](https://www.facebook.com/20531316728/posts/10154009990506729/) | post → post | `10154009990506729` |
| [Threads Meta Compute](https://www.threads.com/@zuck/post/DTa3-B1EbTp) | post → post | `DTa3-B1EbTp` |
| [Bluesky 歡迎畫面](https://bsky.app/profile/bsky.app/post/3mehbtjykb22n) | page → post | `at://bsky.app/app.bsky.feed.post/3mehbtjykb22n` |
| [Bluesky 首篇貼文週年](https://bsky.app/profile/bsky.app/post/3ked2mugsie2u) | page → post | `at://bsky.app/app.bsky.feed.post/3ked2mugsie2u` |

## 附件的訪客觀察與剩餘缺口

附件記錄 NASA Instagram Reel 可讀作者說明，TikTok 範例的官方播放器顯示錯誤時，同 ID 原頁可播放。Facebook 的 FB5 嵌入有正文，FB4 嵌入回報不可用。附件亦記錄新增 Threads 與兩則 Bluesky 原頁可讀。本次實作複驗了網址和測試結果。連結比對只驗證路由，影音可讀性沿用實際訪客觀察。

FB2、FB4、TT3 的已知狀態是原頁與官方嵌入均未提供目標內容。FB4 的官方報告可核對主題，TT3 的研究附錄可核對原連結。目前兩者都只支援相關證據，三筆原始內容仍缺。原 20 筆的正文／片段 17 筆、影片畫面取樣 11 筆沿用[前次訪客稽核與影音複測](guest-read-audit-2026-12-01.md)。

## 2026-12-02 Facebook 分享影片訪客複測

測試一則公開 Facebook Reel 的 `/share/v/` 連結。原連結由 Facebook 重新導向同一則 `/reel/<ID>`，全程使用未登入的訪客。紀錄保留技術結果，樣本網址、貼文原文和逐字稿由原測試對話保留。

| 項目 | 實測結果 |
|---|---|
| 網址路由 | 分享網址由路由器標記為 `share`。追蹤平台轉址後，Reel 正式網址回傳 `video`、相同內容 ID 和 Facebook 官方播放器網址。 |
| 貼文文字 | Reel 原頁與官方公開嵌入皆讀到相同作者及貼文說明。 |
| 影片畫面 | Reel 原頁播放期間出現登入提示。官方公開嵌入可播放同一支約 21 分 40 秒的影片，並從開頭、中段和結尾擷取畫面以核對字幕及數字。 |
| 字幕與音軌 | 播放器沒有獨立文字軌，字幕顯示在畫面上。瀏覽器的媒體下載未取得串流檔案，官方公開播放器回應另提供未登入可取得的 MP4。FFprobe 確認包含 H.264 畫面與 AAC 音軌。 |
| 語音辨識 | 本機用 FFmpeg、pywhispercpp 1.5.1 與 Whisper 多語 small q5 模型，將音軌分成 6 段處理，首段自 0 秒開始，末段接到檔尾。以畫面字幕交叉核對關鍵數字，機器轉錄出現同音字與數字漏字。 |

本次由 Agent 串接網址路由、官方播放器及本機影音處理。路由器本身負責辨識網址並提供讀取入口。

## 2026-12-08 ChatGPT 對話讀取驗證

公開分享由 ChatGPT 網頁的一次訪客 HTTP 請求取得結構化文字。以正式網址比對分享 ID，依序輸出使用者訊息及可讀的助理文字。索引每則最多 120 字元，可用訊息偏移量取回完整文字。

| 項目 | 實測結果 |
|---|---|
| 長公開分享 | 免登入讀到 15 則訊息，完整讀取回傳 `transcript`。全文 135,411 字元，索引預覽合計 1,800 字元，另附每則偏移量、角色和原長度。 |
| 有互動元件的公開分享 | 讀到兩則訊息，助理回覆由網頁提供的備援 Markdown 取得。輸出標記 `partial`。以每頁一則驗證下一頁位置及結尾。 |
| 專案原始對話 | 使用者提供的 `/g/.../c/...` 識別為原始對話。未提供本文來源時回傳 `requires_authorized_source`，無登入和網路請求。 |
| 無效分享及重新導向 | 無效分享實測 HTTP 404。測試替身驗證 302 停止導向、403 停止讀取。只有預覽、不同 ID 或重複對話資料時，均不回傳對話。 |
| 本機對話匯出 | 合成測試驗證指定 ID、主分支順序、過濾隱藏和工具訊息、排除旁支及其他對話、拒絕循環分支。 |
| 本機驗證 | `python3 -m unittest discover -v` 22 項通過。Skill 格式檢查及 `git diff --check` 通過。 |

測試紀錄保留輸入種類與結果。

### 實際分享回傳 HTTP 503

另一次訪客複測中，單一有效格式的分享網址在文字讀取器、一般 HTTP 請求及桌面文件請求均回傳 HTTP 503。文件回應只含 ChatGPT 的載入錯誤頁，未提供可解析的對話正文。相同環境的公開對照樣本仍讀到 15 則訊息，另一個分享也讀到 18 則文字。錯誤頁未揭露原因。

若只有特定分享持續失敗，可使用該對話中關鍵回覆的個別分享網址，或提供指定對話的本機 JSON 匯出。結果以實際取得的文字範圍為準。

## 2026-12-08 擴大公開連結讀取

| 項目 | 驗證結果 |
|---|---|
| 另一個使用者提供的 ChatGPT 分享 | 免登入取得 31 則可讀文字訊息並讀到索引結尾。重新檢查的部分覆蓋原因是附件及未能解析的訊息內容。 |
| Claude 分享資料 | 一份獨立公開的既有 Claude 快照檔離線讀到 16 則文字，驗證訊息結構及 ID 比對。兩個公開分享的即時快照請求在目前環境收到 HTTP 403 驗證頁。測試替身驗證遇到驗證頁只請求一次並回報限制。 |
| 一般文章 | 即時公開讀取 IANA 保留網域說明。將該頁 HTML 另由本機解析器讀取，得到 59 個文字區塊並驗證可分頁。 |
| 單一對話匯出 | 用合成的兩段官方匯出樣式 ZIP 驗證精準 ID 選取、可見文字、重新讀取及防止覆寫。測試確認其他對話、帳號欄位、隱藏訊息和旁支未寫入輸出。 |
| 單元與整合測試 | 27 項通過。格式驗證及 `git diff --check` 通過。 |

## 2026-12-08 分享讀取自動驗證

使用 `python3 scripts/verify_shares.py` 在同一環境運行兩個公開基準樣本。報告只保留技術驗證結果。

| 驗證 | 結果 |
|---|---|
| ChatGPT 即時訪客請求 | 通過。核對來源並取得預期的 15 則正文，包含使用者與助理。 |
| Claude 即時訪客請求 | 未完成。回傳 HTTP 403 和網站驗證頁，取得正文 0 則。 |
| 相同 Claude 樣本的已保存公開快照 | 離線通過，取得預期的 16 則文字。 |
| 單元與整合測試 | 32 項通過，含來源、分頁、非公開輸入、驗證頁停止和報告欄位。 |

即時驗證總結果為 `incomplete`，退出碼是 `2`。這個結果只涵蓋實測樣本與環境。
