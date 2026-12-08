# 網址讀取與證據

## 擷取一次，離線搜尋

在技能目錄中執行，將輸出放到該任務的私有目錄。

```bash
python3 scripts/social_evidence.py read 'https://chatgpt.com/share/<share-id>' --output evidence.json
python3 scripts/social_evidence.py index evidence.json
python3 scripts/social_evidence.py search evidence.json '原文關鍵詞' --context 180
python3 scripts/social_evidence.py search evidence.json '原文關鍵詞' --offset 20 --limit 20
```

公開 ChatGPT、Claude 分享可直接嘗試取得結構化對話，並保存這次能解析的所有可見文字。搜尋會比對訊息全文，支援中英文。英文比對不區分大小寫。搜尋結果的 `citation` 可以原樣用於 Markdown 交接。沒有命中時可改用同義詞、原始拼寫或較短詞組。索引及搜尋都不會向來源網站再發送請求。

| 狀態 | 後續處理 |
|---|---|
| `text` | 使用取得的正文或結構化文字。 |
| `partial` | 以 `coverage` 說明附件、影音、短摘錄等範圍。X 公開嵌入只提供可核對的貼文摘錄。 |
| `needs_web` | 使用當前環境可用且未登入的網頁讀取工具，取得原文或同一來源的公開嵌入。若取得相符的 HTML 或附件，可在新紀錄中加上 `--file` 重跑。 |
| `unavailable` | 依 `reason`、`http_status` 和 `next_actions` 說明。分享持續回傳 503 時，可請使用者分享同一串的關鍵回覆或提供該對話的匯出。網站驗證、權限限制及其他平台處理見 [平台指引](platforms.md)。 |

`read` 在標準輸出顯示摘要。指定 `--output` 才會保存可搜尋的證據，路徑須為新檔案。需要保存其他合法來源取得的文字時，可提供 UTF-8 HTML、Markdown 或純文字，同時保留已核對的原始 URL。有缺頁、截斷或其他限制時，答覆仍應說明實際涵蓋範圍。原始 ChatGPT 對話可用 `--file` 搭配匯出的 JSON 或 ZIP，使用該串 `/c/` 網址比對對話 ID。Claude 公開分享可搭配相同分享 ID 的已取得快照 JSON。

## Markdown 交接

先用索引和搜尋判讀決策及未完成事項。建立 `notes.json`，每一條結論至少引用一段具體文字。下列位置只是格式範例，實際請使用搜尋結果中的引用位置。可用 `--context` 調整引文長度。

```json
{
  "decisions": [
    {
      "text": "本次驗收使用未登入訪客。",
      "citations": [{"id": "s6", "start": 0, "end": 22}]
    }
  ],
  "open_items": []
}
```

```bash
python3 scripts/social_evidence.py handoff evidence.json --notes notes.json --output handoff.md
```

交接內含原始來源、讀取範圍、決策、未完成事項及可點回的引文。需要附上全部已擷取內容時可加 `--full-text`。訊息、原始檔案和交接可能含敏感資料，依使用者指定的範圍提供。

## 圖片、表格、文件與影片

```bash
python3 scripts/social_evidence.py read 'https://example.com/article' --file article.html --output article.json
python3 scripts/social_evidence.py read --file manual.pdf --pdf-pages 10 --output manual.json
python3 scripts/social_evidence.py read --file screenshot.png --ocr-language chi_tra+eng --output screenshot.json
python3 scripts/social_evidence.py read --file subtitles.vtt --output subtitles.json
python3 scripts/social_evidence.py read --file clip.mp4 --frame-time 10 --frame-time 30 \
  --frame-dir frames --ocr-language chi_tra+eng --output clip.json
python3 scripts/social_evidence.py read --file clip.mp4 --model ./ggml-model.bin \
  --language zh --start 120 --duration 180 --output speech.json
```

- HTML 保留主區域的文章文字、表格列、欄和跨欄資訊。PDF 使用 Poppler 讀取有文字層的頁面，紀錄頁碼和頁數範圍。掃描頁可用已授權的頁面圖片做 OCR。
- 圖片 OCR 使用 Tesseract，保留文字、像素框和辨識信心值。繁體中文須安裝 `chi_tra`，混合英文時可加 `eng`。需判讀構圖、物件、圖表趨勢或數字時，同時檢視原圖。
- 影片使用 FFmpeg 與 ffprobe。保存內嵌字幕時間、抽取的 PNG 及實際影格時間。若有多條字幕軌，依列出的索引加 `--track` 再讀。可單次指定最多 12 個時間點。逐段影片分析時，依問題選取畫面與語音時間範圍。
- 語音轉錄使用本機 `pywhispercpp` 與相容的 Whisper GGML 語音模型。可把轉錄與影格參數用在同一次讀取中。中文使用多語模型，每次音訊區段最長 300 秒。字幕與機器語音轉錄各自保留來源，重要數字及人名以原音或畫面核對。

## 驗證

```bash
python3 -m unittest discover -s tests -v
python3 scripts/verify_matrix.py
python3 scripts/verify_matrix.py --live chatgpt --live claude --record clip.json
```

`route_only` 檢查平台、內容類型及原始物件 ID。 `live_guest` 實際以訪客讀取公開對照樣本。 `saved_evidence` 統計證據檔內的段落類型，省略檔案名稱、網址和正文。退出碼 0 代表全部通過，1 代表規則檢查失敗，2 代表部分或無法驗證，也用於命令使用錯誤。
