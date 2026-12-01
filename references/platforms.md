# Public reading routes

Start with the exact public URL. Try the original in a guest session only if the execution environment supports one, and use a public web tool for indexed text. Do not attach the user's signed-in session or share a private, signed, or invite URL with a lookup provider. Use an already-authorized service connector only for public read scopes relevant to the requested item. Follow current platform documentation if a route changes.

| Platform | Text and articles | Video and visual media |
|---|---|---|
| Facebook | Resolve `fb.watch`, `/share/...`, mobile links and permalinks using the platform's public redirect when available. Read the guest post body and expand “See more.” If blocked, look for the exact post ID or an independently public copy by the creator. | Read the public watch page, Reel, or official public player if available. Inspect public captions, playback or provided media. A description, thumbnail, or player shell by itself does not establish video content. |
| X / Twitter | Open the canonical status and expand long text. Read X Articles at their linked article URL. If ordinary guest reading is incomplete and permitted, try X Publish for the exact status. | Use guest playback or the public player linked by the original. Check native captions and inspect frames if available. The X Publish text may omit the quoted post, article, or attached media. |
| Threads | Resolve the `threads.net` alias to the post on `threads.com`. Open the guest post, expand text and read replies separately if requested. Try a matching public search result or creator copy if needed. | Follow the guest media interface and distinguish the post text from attached audio and frames. |
| Instagram | Open the exact public `/p/`, `/reel/`, or `/tv/` URL. Expand its post caption, and inspect individual carousel items as requested when accessible. | Use native public playback, visible captions and sampled frames. A Reel caption usually describes the post, separate from the speech. |
| YouTube | Normalize `youtu.be`, Shorts and embeds to the watch page. Keep a supplied start time. Title and description are useful for identification and scope. | Open the watch page and use “Show transcript” in the description when available. For Shorts, try the ordinary watch surface on the same ID. Read the relevant range. The Data API's caption download requires edit permission, so it is unsuitable for arbitrary public videos. |
| TikTok | Resolve the short link on the public site. Read the guest post description or creator copy. Treat [oEmbed](https://developers.tiktok.com/doc/embed-videos/) as a player/preview route and verify the provider's permitted use before using its data. | Use native guest playback, native captions if shown, and sampled frames. Handle photo posts as images. A music title or description is not spoken dialogue. |
| Other sites | Read the canonical public post or article. If a site has a documented read API or supports a public feed applicable to the use, use that as available. | Look for a creator-published transcript, public captions, or permitted playback. Use provided media if public access is unavailable. |

## Guest page checks from live tests

- **Facebook and Instagram.** An explicit close button on a sign-up prompt may reveal the public post. Facebook Reels can expose an excerpt in the page text and run a video whose picture is obscured by a login overlay. Record the excerpt and report visual coverage as unavailable when the overlay prevents frame inspection.
- **Threads.** Shared permalinks can include a title slug after the post ID. Quoted posts and replies can appear immediately next to the target. Confirm the attachment or text belongs to the requested post before using it as evidence.
- **TikTok.** A blank player can be a loading state. Wait for the selected video or a visible error before reporting availability. A single page can contain several video players and recommendations. Match the target video ID and creator before reading its caption or sampling its frames.

## Recover incomplete or unavailable content

1. **Try official public rendering.** If the guest page shows an overlay, incomplete content, or a generic unavailable message, try the documented public embed for the exact item when the platform allows it. For numeric Facebook video and Reel links and TikTok media permalinks, use the router's `playback_url` with [Meta's public player](https://developers.facebook.com/docs/plugins/embedded-video-player/) or [TikTok Embed Player](https://developers.tiktok.com/docs/en/embed-player). For an embeddable Facebook post, use the [public post embed](https://developers.facebook.com/docs/plugins/embedded-posts/). Verify the visible title, author or permalink and look for the target's playback controls and advancing frames. An HTTP 200, preview image, unrelated recommendation, or player URL alone is insufficient. If the public renderer also reports unavailable, retain that result. Stop on a known privacy, geographic, age or security restriction.
2. **Check independent public evidence.** Follow a publisher's own outbound link or search the exact permalink, ID, author, date and distinctive words. Attribute a verified copy, transcript or excerpt to where it was read. Mark a reference to the link, a description, a paper's coded observations, or coverage of the same event as related evidence. A longer event livestream cannot establish what was in a separate teaser clip.
3. **Escalate only for a verified account use case.** A generic unavailable message does not establish that a new account would expose the item. For a legitimate credentialed route with evidence it serves the requested content, use an isolated, authorized workspace service credential within its scope. Start a supported registration only if needed, authorized by the user, and backed by a valid provider-supported account identity. Use workspace secret storage. Follow any required verification, terms acceptance, or payment confirmation in the environment. Keep the user's social account out of this workflow.
4. **Give the best available result.** State the target and what was available, the observed obstacle, and whether each source is the original, a verified copy, or related material. If needed, ask for a current link or the smallest authorized attachment that supplies the missing content.

## X Publish fallback

X documents [public embeds](https://help.x.com/en/using-x/how-to-embed-a-post). If the current endpoint and your use are supported, run:

```bash
python3 scripts/read_social.py x-embed -- 'https://x.com/<handle>/status/<id>'
```

This makes a single cookie-free request to `publish.x.com/oembed` (no redirects) and yields only text within a matching status embed, without evaluating scripts. Record it as an excerpt. X embeds may retain text after an original becomes unavailable. Skip this fallback if the original is known to be private, deleted, or audience-restricted. If the runtime has no outbound access, use its public web surface or an approved guest browser when available. An embed error alone does not determine the post's visibility.

## Platform references

- [Meta announcement in the Facebook Graph API reference](https://developers.facebook.com/docs/graph-api/reference/oembed-post/) covers tokenless oEmbed and scope. [Facebook's public player](https://developers.facebook.com/docs/plugins/embedded-video-player/) describes captions in the public UI. Use Meta oEmbed only for the documented display purpose, not as an ingestion API. [Instagram](https://developers.facebook.com/documentation/instagram-platform/oembed) and [Threads](https://developers.facebook.com/documentation/threads/tools-and-resources/embed-a-threads-post) explicitly restrict reuse of their endpoint data.
- [YouTube transcript help](https://support.google.com/youtube/answer/15930243) describes the guest-facing transcript control and [caption download requirements](https://developers.google.com/youtube/v3/docs/captions/download) document why this API does not replace it.
- An official [X posts API](https://docs.x.com/x-api/posts/lookup/introduction) or another platform's public-read API may be available through preconfigured app credentials. Confirm current permissions, terms and billing before using a credentialed route.

## Authorized attachments

Use the available media or transcription tool only if it can process the supplied or authorized media. Prefer local processing when available. If native transcription is unavailable and an approved local model is already installed, use it for audio with timestamps. When capabilities or source media are missing, quote only the evidence available.

For an authorized local video, select the subtitle track matching the language requested. Image-based subtitle tracks require OCR. Sample actual frames at relevant positions for visual claims.

```bash
ffprobe -v error -select_streams s -show_streams -of json INPUT
ffmpeg -nostdin -v error -i INPUT -map 0:s:0 subtitles.vtt
ffmpeg -nostdin -v error -ss 12.5 -i INPUT -frames:v 1 frame-12.5.png
```
