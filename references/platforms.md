# Public reading routes

Start with the exact public URL. Try the original in a guest session only if the execution environment supports one, and use a public web tool for indexed text. Do not attach the user's signed-in session or share a private, signed, or invite URL with a lookup provider. Use an already-authorized service connector only for public read scopes relevant to the requested item. Follow current platform documentation if a route changes.

| Platform | Text and articles | Video and visual media |
|---|---|---|
| Facebook | Resolve `fb.watch`, `/share/...`, mobile links and permalinks using the platform's public redirect when available. Read the guest post body and expand “See more.” If blocked, look for the exact post ID or an independently public copy by the creator. | Read the public watch page, Reel, or official public player if available. Inspect public captions, playback or provided media. A description, thumbnail, or player shell by itself does not establish video content. |
| X / Twitter | Open the canonical status and expand long text. Read X Articles at their linked article URL. If ordinary guest reading is incomplete and permitted, try X Publish for the exact status. | Use guest playback or the public player linked by the original. Check native captions and inspect frames if available. The X Publish text may omit the quoted post, article, or attached media. |
| Threads | Resolve the `threads.net` alias to the post on `threads.com`. Open the guest post, expand text and read replies separately if requested. Try a matching public search result or creator copy if needed. | Follow the guest media interface and distinguish the post text from attached audio and frames. |
| Instagram | Open the exact public `/p/`, `/reel/`, or `/tv/` URL, including links with an account prefix. Resolve `/share/` on Instagram first. Expand its post caption and inspect the requested carousel item when accessible. | Use native public playback, visible captions and sampled frames. A Reel caption usually describes the post, separate from the speech. |
| YouTube | Normalize `youtu.be`, Shorts and embeds to the watch page. Keep a supplied start time. Title and description are useful for identification and scope. | Open the watch page and use “Show transcript” in the description when available. For Shorts, try the ordinary watch surface on the same ID. Read the relevant range. The Data API's caption download requires edit permission, so it is unsuitable for arbitrary public videos. |
| TikTok | Resolve the short link on the public site. Read the guest post description or creator copy. Treat [oEmbed](https://developers.tiktok.com/doc/embed-videos/) as a player/preview route and verify the provider's permitted use before using its data. | Use native guest playback, native captions if shown, and sampled frames. Handle photo posts as images. A music title or description is not spoken dialogue. |
| Bluesky | Verify both the actor and record key for a `/profile/<actor>/post/<record-key>` link. If a handle redirects or has changed, verify the returned actor before attributing the post. | Follow media attached to that exact post and keep quoted-post media attributed to its own post. |
| Other sites | Read the canonical public post or article. If a site has a documented read API or supports a public feed applicable to the use, use that as available. | Look for a creator-published transcript, public captions, or permitted playback. Use provided media if public access is unavailable. |

## General web reading

1. Open the exact public URL using an available web reader. Verify the destination and inspect the body or relevant full section. Search results, page titles and previews alone support only metadata.
2. For a PDF or other document exposed publicly, follow the actual document link and use the available document reader. When a web reader returns only a client-rendered shell, use an approved guest browser if appropriate. Inspect the visible main content or a document outline in one pass before using individual expand or pagination controls. Treat unloaded or collapsed sections as unread.
3. If the user provides saved UTF-8 HTML, run `python3 scripts/read_social.py article -- '/path/to/article.html'`. The parser selects one article or main region and omits scripts and common navigation elements. Use `--offset` and `--limit` for text blocks. It does not run page code or load remote assets. If the file has multiple candidate regions, select the relevant section from the available context or read the page with an approved web reader.
4. Report what was retrieved. A server error, an explicit access restriction, and missing readable text are different observations. For a known restriction, use only an authorized source or user-provided material. For a share that fails upstream, request a separately shared relevant reply or a selected export if the platform provides one.

## Guest page checks from live tests

- **Facebook and Instagram.** An explicit close button on a sign-up prompt may reveal the public post. Facebook Reels can expose an excerpt in the page text and run a video whose picture is obscured by a login overlay. Record the excerpt and report visual coverage as unavailable when the overlay prevents frame inspection.
- **Threads.** Shared permalinks can include a title slug after the post ID. Quoted posts and replies can appear immediately next to the target. Confirm the attachment or text belongs to the requested post before using it as evidence.
- **TikTok.** A blank player can be a loading state. Wait for the selected video or a visible error before reporting availability. A single page can contain several video players and recommendations. Match the target video ID and creator before reading its caption or sampling its frames.

## Recover incomplete or unavailable content

1. **Try official public rendering.** If the guest page shows an overlay, incomplete content, or a generic unavailable message, try the documented public embed for the exact item when the platform allows it. Use `playback_url` for [Meta's public player](https://developers.facebook.com/docs/plugins/embedded-video-player/) or [TikTok Embed Player](https://developers.tiktok.com/docs/en/embed-player). Use `embed_url` for Facebook's [public post embed](https://developers.facebook.com/docs/plugins/embedded-posts/); its scope is the parent post. Verify the visible title, author or permalink and look for the target's playback controls and advancing frames. An HTTP 200, preview image, unrelated recommendation, or player URL alone is insufficient. If TikTok shows a playback error and exposes the original post link, open that link once after verifying the same media ID. A TikTok player can present photos or video. If the original or public renderer reports unavailable and supplies no verified alternative, retain that result. Stop on a known privacy, geographic, age or security restriction.
2. **Check independent public evidence.** Follow a publisher's own outbound link or search the exact permalink, ID, author, date and distinctive words. Attribute a verified copy, transcript or excerpt to where it was read. Mark a reference to the link, a description, a paper's coded observations, or coverage of the same event as related evidence. A longer event livestream cannot establish what was in a separate teaser clip.
3. **Escalate only for a verified account use case.** A generic unavailable message does not establish that a new account would expose the item. For a legitimate credentialed route with evidence it serves the requested content, use an isolated, authorized workspace service credential within its scope. Start a supported registration only if needed, authorized by the user, and backed by a valid provider-supported account identity. Use workspace secret storage. Follow any required verification, terms acceptance, or payment confirmation in the environment. Keep the user's social account out of this workflow.
4. **Give the best available result.** State the target and what was available, the observed obstacle, and whether each source is the original, a verified copy, or related material. If needed, ask for a current link or the smallest authorized attachment that supplies the missing content.

## X Publish fallback

X documents [public embeds](https://help.x.com/en/using-x/how-to-embed-a-post). If the current endpoint and your use are supported, run:

```bash
python3 scripts/read_social.py x-embed -- 'https://x.com/<handle>/status/<id>'
```

This makes a single cookie-free request to `publish.x.com/oembed` (no redirects) and yields only text within a matching status embed, without evaluating scripts. Record it as an excerpt. X embeds may retain text after an original becomes unavailable. Skip this fallback if the original is known to be private, deleted, or audience-restricted. If the runtime has no outbound access, use its public web surface or an approved guest browser when available. An embed error alone does not determine the post's visibility.

## ChatGPT conversations

- **Public share.** For a ChatGPT conversation `/share/<share-id>`, request the public HTML document and read its structured conversation transcript locally. The reader uses a single guest request, verifies the share identity, follows zero redirects and executes no page code. Report `partial` if the page supplies fallback Markdown, is still streaming, or includes content beyond the extracted text. A share can contain a single response or a conversation snapshot. Files, images, interactive widgets, other branches and project contents are outside the reader's coverage.
- **Original conversation.** `/c/<conversation-id>` and `/g/<project>/c/<conversation-id>` identify the original chat. For guest reading, ask for a link created using the conversation's Share action when suitable. Personal-account shares can be viewed by anyone with the link. A managed or shared-project link may require membership. For sensitive content, use the selected portion pasted by the user or an explicitly provided local JSON export. Read only the exact conversation ID and its active branch. Avoid requesting an entire account export when a selected conversation or pasted text is sufficient.
- **Unavailable.** Report the reason returned for that link. An HTTP success without a transcript is insufficient evidence. Stop if the share is restricted or unavailable. Request the relevant pasted text or a permitted export when needed. See [ChatGPT sharing](https://help.openai.com/en/articles/7925741-sharing-conversations-and-scheduled-tasks-in-chatgpt) and [ChatGPT data export](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data).

```bash
python3 scripts/read_social.py chatgpt --index -- 'https://chatgpt.com/share/<share-id>'
python3 scripts/read_social.py chatgpt-select --export '/path/to/export.zip' --output './one-chat.json' -- 'https://chatgpt.com/c/<conversation-id>'
python3 scripts/read_social.py chatgpt --export '/path/to/conversations.json' -- 'https://chatgpt.com/c/<conversation-id>'
```

Use `--index` to inspect short message previews when the task targets specific parts of a long chat. Read the matching offsets without `--index` for evidence. Use `--offset` and `--limit` to page through messages, and follow `next_offset` when the task needs the full available text. Mark incomplete pagination as partial coverage. `chatgpt-select` reads the full export on the user's own computer and writes only the selected active branch's visible user and assistant text. Keep the original account archive on the user's computer.

## Claude conversations

Use `python3 scripts/read_social.py claude --index -- 'https://claude.ai/share/<share-id>'` for a public [Claude chat snapshot](https://support.claude.com/en/articles/16762437-public-links-for-shared-chats). The reader requests the public viewer's same-origin JSON and verifies the snapshot ID. Use `--offset` and `--limit` to read the desired messages. An explicitly provided matching public JSON snapshot can be read locally with `--snapshot '/path/to/snapshot.json'`.

An original `/chat/` link requires an authorized source. If the service returns a verification challenge or access restriction, stop and ask for permitted material, such as selected visible text. On snapshots with attachments, interactive elements or tool blocks, report that the extracted coverage is the available conversation text.

## Verify conversation shares

Run `python3 scripts/verify_shares.py` to check the built-in public ChatGPT and Claude controls from the current environment. Pass one or more public share URLs after `--` to check those instead. Reports contain only check results and message counts. `live_guest` tests retrieval and parsing. `--snapshot` checks parsing of one explicitly provided matching Claude snapshot offline. A challenge or rate limit stops subsequent checks for that platform during the run.

## Platform references

- [Meta announcement in the Facebook Graph API reference](https://developers.facebook.com/docs/graph-api/reference/oembed-post/) covers tokenless oEmbed and scope. [Facebook's public player](https://developers.facebook.com/docs/plugins/embedded-video-player/) describes captions in the public UI. Use Meta oEmbed only for the documented display purpose, not as an ingestion API. [Instagram](https://developers.facebook.com/documentation/instagram-platform/oembed) and [Threads](https://developers.facebook.com/documentation/threads/tools-and-resources/embed-a-threads-post) explicitly restrict reuse of their endpoint data.
- [YouTube transcript help](https://support.google.com/youtube/answer/15930243) describes the guest-facing transcript control and [caption download requirements](https://developers.google.com/youtube/v3/docs/captions/download) document why this API does not replace it.
- An official [X posts API](https://docs.x.com/x-api/posts/lookup/introduction) or another platform's public-read API may be available through preconfigured app credentials. Confirm current permissions, terms and billing before using a credentialed route.

## Speech and subtitle reading

1. Read visible transcript cues or the creator's transcript for the exact video. A disabled captions button or an empty track exposes no words. A creator's transcript that has no timecodes still supports a speech summary. Use video times only when observed or explicitly provided.
2. For authorized local MP4, M4V, MOV, MKV, or WebM files, run `media-captions` with FFmpeg and ffprobe installed. The command reads a unique non-forced text track automatically. On `select_track`, choose the demonstrated match from its listed language, title and flags. Pass the exact stream index with `--stream`. A forced track can cover only selected dialogue. Image-based subtitles require OCR. For supplied VTT/SRT files, run `captions`. Use `--offset` and `--limit` for both commands and keep the same selected stream through all pages.
3. When automatic speech recognition is available, apply it to authorized local audio or video and keep its timecodes. The optional `transcribe` command uses FFmpeg, `pywhispercpp` and a locally provisioned [Whisper GGML model](https://github.com/ggml-org/whisper.cpp/tree/master/models). Use a multilingual model for Mandarin or mixed speech. Choose the audio track ordinal and language when known. For a long file, process consecutive time ranges with `--start` and `--duration`, with up to 300 seconds per call. Label its output as machine transcription and flag unclear terms. Speech captions, text burned into frames and machine transcription have different provenance. Report any missing coverage when the source or runtime supplies no readable speech evidence.

Use actual frames for claims about visuals. A screenshot of a caption is evidence for that displayed line at the sampled position.

```bash
python3 scripts/read_social.py media-captions -- '/absolute/path/video.mkv'
python3 scripts/read_social.py media-captions --stream 2 --offset 0 -- '/absolute/path/video.mkv'
python3 scripts/read_social.py captions -- '/absolute/path/subtitles.vtt'
python3 scripts/read_social.py transcribe --model '/absolute/path/model.bin' --language zh \
  --start 30 --duration 60 -- '/absolute/path/video.mp4'
ffmpeg -nostdin -v error -ss 12.5 -i INPUT -frames:v 1 frame-12.5.png
```
