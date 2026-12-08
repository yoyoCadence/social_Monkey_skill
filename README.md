# Social Monkey Skill

讓 Agent 讀取公開社群貼文、文章、影片和共享對話，優先使用可直接取得的正文、對話資料或字幕。輸出標明實際讀到的範圍。

## 使用

在支援 Agent Skills 的環境匯入本目錄，或把本目錄的技能檔放進名為 `read-public-social` 的技能目錄。對話中貼上原始連結，要求 Agent 讀取並標明覆蓋範圍。

```
用 $read-public-social 讀這則公開貼文，整理原文重點。
如果是影片，標明有讀到哪些畫面或字幕。
```

```bash
python3 scripts/read_social.py route -- 'https://www.threads.com/@threads/post/DCkkKl_OGb1'
python3 -m unittest discover -s tests -v
```

### 一次擷取、搜尋和交接

```bash
python3 scripts/social_evidence.py read 'https://chatgpt.com/share/<share-id>' --output evidence.json
python3 scripts/social_evidence.py search evidence.json '原文關鍵詞'
python3 scripts/social_evidence.py handoff evidence.json --notes notes.json --output handoff.md
python3 scripts/verify_matrix.py
```

新增入口整合公開分享、網頁讀取提示和本機附件。ChatGPT 和 Claude 分享可嘗試直接擷取結構化文字，儲存後可離線搜尋及製作含引用的 Markdown。也可匯入 HTML 表格、PDF 文字、圖片 OCR、字幕、語音轉錄和影片影格，證據保留訊息編號、頁碼或時間。驗證矩陣分別呈現網址辨識、即時訪客驗證及已保存資料的內容覆蓋。

[證據、交接與驗證使用方式](references/evidence.md)

### ChatGPT 對話

ChatGPT 公開分享網址 `/share/<share-id>` 可直接解析文字。用 `--index` 快速看有編號的訊息預覽，或用 `--offset` 和 `--limit` 讀指定訊息。

```bash
python3 scripts/read_social.py chatgpt --index -- 'https://chatgpt.com/share/<share-id>'
python3 scripts/read_social.py chatgpt --offset 2 --limit 3 -- 'https://chatgpt.com/share/<share-id>'
```

專案內或一般對話的 `/c/<conversation-id>` 可搭配你提供的 ChatGPT 對話 JSON 匯出檔。指令會在本機比對指定 ID 並讀取該對話的目前分支。

```bash
python3 scripts/read_social.py chatgpt --export './one-chat.json' -- 'https://chatgpt.com/c/<conversation-id>'
```

#### 取出單一對話 JSON

在 ChatGPT 的設定中選「資料控制 → 匯出資料」，下載 [官方資料匯出 ZIP](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data) 到自己電腦。從本 repo 目錄執行下列指令。最後一個網址使用原對話的 `/c/` 或 `/g/.../c/` 網址。

```bash
python3 scripts/read_social.py chatgpt-select --export './data-export.zip' --output './one-chat.json' -- 'https://chatgpt.com/c/<conversation-id>'
```

指令離線依原對話 ID 比對，產出該對話目前分支的可見使用者與助理文字。可以只提供產出的 `one-chat.json`。

### Claude 分享及一般網頁

```bash
python3 scripts/read_social.py claude --index -- 'https://claude.ai/share/<share-id>'
python3 scripts/read_social.py article -- '/path/to/saved-article.html'
```

Claude 分享讀取公開快照。網站要求驗證時，回報該狀態。一般網頁優先使用環境提供的讀網頁功能。若已取得本機 UTF-8 HTML，`article` 可讀單一文章或主區塊。

### 自動驗證分享讀取

```bash
python3 scripts/verify_shares.py
python3 scripts/verify_shares.py --expected-count 16 -- 'https://claude.ai/share/<share-id>'
python3 scripts/verify_shares.py --snapshot './snapshot.json' -- 'https://claude.ai/share/<share-id>'
```

預設會跑 ChatGPT 和 Claude 各一個已知公開樣本，檢查正文、角色、訊息數量與來源。也可傳入一個或多個分享網址。JSON 報告保留平台、狀態、已驗證則數及耗時。對話標題、網址與正文省略。

- `live_guest` 實測訪客能否取到並解析正文。 `offline_snapshot` 只驗證已取得的 Claude 快照。
- 退出碼 `0` 代表全部通過，`1` 代表有結果未達驗證條件，`2` 代表驗證未完成，例如部分讀取、網站驗證或上游錯誤。命令用法錯誤也以 `2` 結束，並在標準錯誤顯示原因。
- 遇到驗證頁或流量限制時，同一輪會跳過該平台剩下的樣本。對於長對話，單次驗證上限為 250 則可讀訊息，仍有後續則標記為部分讀取。

### 網頁閱讀策略

1. 先使用公開正文、平台提供的對話快照或字幕。文字能直接取得時，優先用文字，長內容先看索引再讀相關段落。
2. 客戶端動態渲染才切到核准的訪客瀏覽器，優先讀畫面目前載入的正文。逐段操作用於可見正文仍有展開、切頁或播放需求時。
3. 回報實際涵蓋的正文、附件與媒體範圍，分辨上游錯誤、權限限制及頁面只有預覽的情形。依這些失敗類型新增平台適配，並用可用對照樣本和受限樣本驗證。

這個流程可在已載入工具的 ChatGPT Work 網頁環境使用。其他 ChatGPT 環境的讀取能力取決於當前提供的工具。

### 本機影片與音訊

安裝 FFmpeg 和 ffprobe 後可讀取影片內嵌字幕。多軌影片可用 `--stream` 選擇指定語言的字幕軌。

```bash
python3 scripts/read_social.py media-captions -- '/path/to/video.mkv'
```

無字幕時，可在獨立的 Python 環境安裝 `pywhispercpp`（實測版本 1.5.1），並提供本機 [Whisper GGML 模型](https://github.com/ggml-org/whisper.cpp/tree/master/models)。中文或中英混合語音請使用多語模型。音訊在本機處理。

```bash
python3 scripts/read_social.py transcribe --model '/path/to/ggml-model.bin' --language zh -- '/path/to/audio.wav'
```

- [Skill instructions](SKILL.md)
- [Platform routes](references/platforms.md)
- [20 則免登入試讀結果](docs/guest-read-audit-2026-12-01.md)
- [網址與字幕審查修正及驗證紀錄](docs/review-verification-2026-12-01.md)
