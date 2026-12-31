# YouTube Partner Program (YPP) checklist: Daily Curio

Reviewers judge the channel as a whole (theme, most-viewed and newest videos, titles, thumbnails, descriptions, About page).
Sources: support.google.com/youtube/answer/72851 and /1311392.

## Eligibility
- 1,000 subscribers AND 4,000 public watch hours in 12 months (or 10M Shorts views in 90 days).
- No active Community Guidelines strikes. 2-Step Verification on. Linked AdSense account.

## What the pipeline now does (code)
- Each script must carry its own `angle` (original thesis), 3+ named `sources`, and `claims_checked`; validation rejects scripts without them.
- Fact-checker also rejects titles/thumbnail text that promise more than the video delivers and invented-looking sources.
- Titles: varied patterns, no "Scientists Found..." template unless literally true; banned words (shocking, banned, exposed...); rejected if too close to any of the last 120 titles or if the same 2-word opener is used in 2 of the last 5.
- Description always ends with: sources list, AI disclosure, stock-footage credit, Kevin MacLeod CC-BY music credit.
- `containsSyntheticMedia` is set on every upload (`ai_label: true`).
- Cadence is 1 video/day (`videos_per_day: 1`), not 2 near-identical ones.

## Do manually in YouTube Studio
1. Customization > Basic info: write a real About text (what the channel is, that videos are researched Hindi documentaries with sources, that narration is AI-voiced and images are AI/stock), add a business contact email, links, banner and profile picture.
2. Settings > Channel > Advanced: country India; not made for kids.
3. Enable 2-Step Verification on the Google account. Create/link AdSense when invited.
4. Review the existing back catalogue. Old videos (generic "Top 5 / Top 10 facts" lists, emoji-heavy clickbait titles, titles like "डरावने सच") look templated. Make private or delete the weakest ones; the reviewer sees the whole channel.
5. Add 2-3 playlists by theme; pin a trailer-style best video.
6. Check Studio > Content for copyright claims and "Reused content" flags; fix before applying.
7. Do NOT use sub4sub, view bots or comment-baiting.

## Rejection and appeals
- Appeal within 21 days of the rejection if you believe the decision was wrong; the appeal is decided in about a week.
- Otherwise fix the issues and reapply after 30 days.
- After a second rejection you must wait 90 days.
- Use the waiting time to publish genuinely varied, sourced videos; reviewers re-check the newest uploads.

## Known remaining risks (cannot be fixed in code)
- Narration is AI voice over stock/AI images: YouTube accepts this only if the script adds real value. Keep each video's analysis distinct; add occasional human touches (your own voiceover intro, on-screen source citations).
- Realistic AI images of historical events must never look like real photographs of real events.
- Watch-hours threshold and audience retention are outside the pipeline.
