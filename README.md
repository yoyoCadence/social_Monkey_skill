# Social Monkey Skill

讓 Agent 讀取公開社群貼文、文章和影片，使用訪客可讀的來源。影片結果會標明實際讀到的是貼文說明、畫面樣本或逐字稿。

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

### ChatGPT 對話

ChatGPT 公開分享網址 `/share/<share-id>` 可直接解析文字。用 `--index` 快速看有編號的訊息預覽，或用 `--offset` 和 `--limit` 讀指定訊息。

```bash
python3 scripts/read_social.py chatgpt --index -- 'https://chatgpt.com/share/<share-id>'
python3 scripts/read_social.py chatgpt --offset 2 --limit 3 -- 'https://chatgpt.com/share/<share-id>'
```

專案內或一般對話的 `/c/<conversation-id>` 可搭配你提供的 ChatGPT 對話 JSON 匯出檔。指令會在本機比對指定 ID 並讀取該對話的目前分支。

```bash
python3 scripts/read_social.py chatgpt --export './conversations.json' -- 'https://chatgpt.com/c/<conversation-id>'
```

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
