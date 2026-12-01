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

- [Skill instructions](SKILL.md)
- [Platform routes](references/platforms.md)
- [20 則免登入試讀結果](docs/guest-read-audit-2026-12-01.md)
