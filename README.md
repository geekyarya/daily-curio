# Daily Curio: automated Hindi long-form mystery documentaries (free services only)

Twice a day a GitHub Actions workflow writes, fact-checks, finds footage for, narrates **in Hindi** (Aman, a realistic
AI voice whose mood, pitch and pace change line by line), edits and uploads one **long-form deep dive** (about 12 minutes, one topic) in the style of top Indian
science-and-mystery channels: Indian legends and sites investigated through science (Dwarka, Ram Setu, Kumari Kandam,
sealed temple vaults...) and world mega-mysteries (the deepest hole on Earth, lost cities, strange signals...).
English titles in the proven "Scientists Found... / Why ... Stopped..." style, a cold-open hook, 6-8 chapters
(shown as YouTube chapters), and thumbnails with a glowing scene and a white + neon-green headline.
Shorts and Instagram/Facebook Reels are switched off (`make_short`, `instagram.enabled`, `facebook.enabled`).

**Visuals are documentary-style, not cartoons:** real stock video from **Pexels** for most scenes (free API key,
free to use, no attribution needed), and **photorealistic cinematic images** from FLUX.2 where no footage fits,
with one cinematic colour grade and vignette over both. Because some images are realistic AI images, uploads carry
YouTube's "altered or synthetic content" label (`"ai_label": true` in `config.json`).

| Step | Service | Free allowance |
|---|---|---|
| Script and a separate fact-check review | Google **Gemini API** free tier | plenty: a few requests per run |
| Illustrations (painted documentary style) | **Cloudflare Workers AI**, FLUX.2 [klein] | 10,000 neurons/day ≈ 60 images; a run uses 30–47 |
| Narration: speaker Aman, with a mood, pitch and pace for every line (fast hooks, slow whispered build-ups, weighty reveals) | Indic Parler-TTS (ai4bharat, Apache-2.0), run on the GitHub runner's CPU | free; needs a free Hugging Face token (`HF_TOKEN`) |
| Backup narration if the realistic voice fails: `hi-IN-MadhurNeural` | Microsoft Edge neural voices (`edge-tts`) | free, no key |
| Stock footage | **Pixabay** video API (`PIXABAY_API_KEY` secret; free key at pixabay.com/api/docs once logged in). Pexels (`PEXELS_API_KEY`) also works if you have a key | Pixabay: 100 requests/minute |
| Music | 8 suspense/ambient Kevin MacLeod tracks (incompetech.com, CC BY 4.0) in `assets/music/`, credited automatically in each description | free |
| Animation and encoding | Python + ffmpeg on GitHub Actions | free for public repos |
| Publishing | YouTube Data API | 10,000 units/day; about 3,600 used per run |

## What the videos look like

- Vivid digital illustrations with slow camera moves, crossfades and subtle dust, embers or snow.
- A title card, then an animated **"#7 · समुद्र का सबसे गहरा राज़"** card at the start of each fact.
- The narrator ends with a recap and a comments question. English captions are uploaded, and the thumbnail is the image plus 2–4 huge words.
- Shorts are 9:16 with burned-in captions. They're scheduled to go live 6 hours after the main video.

## Accuracy

Gemini writes each script under strict rules:
- well-documented facts only
- no myths presented as true
- disputed points flagged as disputed
- no invented quotes, and no over-precise numbers

A **second Gemini pass works as a fact-checker** and rejects the script if any claim is doubtful. That catches a lot, but it is still AI, so **watch videos before making them public**, especially early on.

## Setup

1. **Secrets** (repo Settings → Secrets and variables → Actions):
   - `GEMINI_API_KEY`: from https://aistudio.google.com/apikey
   - `CLOUDFLARE_API_TOKEN`: Cloudflare → Manage account → Account API tokens → Create token, with the **Workers AI** permission. The account ID is looked up automatically. You can also set `CLOUDFLARE_ACCOUNT_ID`.
   - `YT_TOKEN`: one JSON secret, `{"client_id": "...", "client_secret": "...", "refresh_token": "...", "token_uri": "https://oauth2.googleapis.com/token"}`. Get the refresh token from https://developers.google.com/oauthplayground using your own **Web application** OAuth client (redirect URI `https://developers.google.com/oauthplayground`). Use the scopes `youtube.upload`, plus `youtube.force-ssl` for captions. Sign in as the channel owner and pick this channel. The consent screen must be **In production**, or the token expires in 7 days. Separate `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET` / `YOUTUBE_REFRESH_TOKEN` secrets also work.
2. **Variables** (optional): `PRIVACY_STATUS` (`public` by default: uploads are scheduled to go live at `publish_times_utc` in `config.json`, Short 12:30 IST and video 18:30 IST; set `private` to review first), and `YOUTUBE_PLAYLIST_ID`.
3. **Channel art**: upload `assets/branding/banner.png` and `assets/branding/profile.png` in YouTube Studio → Customization → Branding.

## Running it

- **Automatically** every day at 13:23 UTC (18:53 IST). A backup run at 16:23 UTC posts only if nothing went up that day. Keep extra runs to a minimum: Cloudflare's free image allowance behaves like a rolling 24-hour window, so two big runs close together can run out. Change the `cron` line in `.github/workflows/daily-video.yml`.
- **By hand:** Actions → *Daily video + Short* → *Run workflow*. You can pick the format (`auto`, `top10`, `top5`), give a theme such as *"समुद्र के रहस्य"* or *"facts about the brain"*, and tick *dry run* to make the videos without uploading.
- **Preview without uploading:** edit `.github/preview-request` and push. Optional lines `format=top5` and `topic=...` choose what to make.
- Download the results from the run page → **Artifacts**: `video.mp4`, `short.mp4`, `thumbnail.jpg`, `video.srt`, `video.json`.

## YouTube notes

- **Upload audit.** API projects created after July 2020 upload as **private** until they pass Google's free [YouTube API audit](https://support.google.com/youtube/contact/yt_api_form). Apply early, and publish by hand in YouTube Studio until then.
- **AI label:** `"ai_disclosure": false` in `config.json` leaves AI wording out of descriptions and leaves the "altered or synthetic content" box unticked. YouTube requires that box when content **looks realistic**, such as realistic scenes of real places or events. The painted style is meant to read as illustration. If you switch to a photo-realistic style, set `ai_disclosure` to `true`.
- **Made for Kids** is off (`"made_for_kids": false`), because the channel targets teens and adults.
- **Monetization:** YouTube can refuse to monetize repetitive, mass-produced videos. Review videos, vary topics, and add your own voice or edits where you can.

## Customising (`config.json`)

| Setting | What it does |
|---|---|
| `channel_name`, `tagline` | Shown in videos, descriptions and channel art |
| `formats`, `format_specs` | Which formats rotate, and their length and shot counts |
| `categories` | The topic pool |
| `narrator` | `engine: parler` uses the realistic voice; `speaker` picks it (e.g. `Aman`, `Rohit`). Remove it to use only edge-tts |
| `narrator_voice` | The backup edge-tts voice, e.g. `hi-IN-MadhurNeural` |
| `image.style` | The art style prompt used for every image |
| `burn_captions` | Burn captions into the long video too |

After changing the name or tagline, run `python -m curio.branding` to regenerate the banner and profile picture.

## Run locally

```bash
pip install -r requirements.txt   # also needs ffmpeg
```

```bash
export GEMINI_API_KEY=... CLOUDFLARE_API_TOKEN=...
```

```bash
python -m curio.pipeline --no-upload --format top5 --topic "Odd jobs that no longer exist"
```

Output goes to `out/`.
