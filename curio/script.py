"""Video scripts: schema, writing with Gemini, validation, and an accuracy + standards review."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

Camera = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "still"]
Effect = Literal["none", "dust", "embers", "snow", "rain", "fireflies", "sparkles", "leaves", "bubbles"]
Delivery = Literal["normal", "suspense", "reveal", "energetic", "calm"]


class Shot(BaseModel):
    card: str          # on-screen title for the start of a list item / chapter, else ""
    footage: str       # 2-5 word English stock-video search query, or "" to use an AI image
    visual: str
    camera: Camera
    effect: Effect
    delivery: Delivery = "normal"   # how the narrator reads this shot (pace / tone)
    narration: str


class Short(BaseModel):
    title: str
    description: str
    shots: list[Shot]


class Video(BaseModel):
    title: str
    description: str
    tags: list[str]
    thumbnail_visual: str
    thumbnail_text: str
    shots: list[Shot]
    short: Short
    # editorial fields (used for validation, the description's source list and the fact-check; not shown on screen)
    angle: str = ""              # the one-sentence original thesis / question that makes THIS video different
    sources: list[str] = []      # 3-6 real, named, checkable sources (institution/journal/book/survey + what it says)
    claims_checked: list[str] = []  # the 3-5 key factual claims in the video, each tied to a source


class Review(BaseModel):
    approved: bool
    issues: list[str]


RULES = """\
Accuracy (most important):
- Use only well-documented facts that reputable encyclopedias and historians agree on.
- Never present a popular myth as true (e.g. Vikings' horned helmets, Napoleon being unusually short). Busting a myth is fine if you say so clearly.
- Mark genuinely disputed points as such ("historians still debate...", "according to legend...").
- Avoid precise numbers, dates or quotes unless you are certain; prefer "around", "about". No invented quotes.
Standards:
- Treat wars, disasters, slavery, disease and death with respect: no gore, no graphic violence, no sensationalism.
- No hate, slurs, stereotypes or mocking of any group, religion or nationality. No partisan politics about living people.
- No medical, legal or financial advice; no dangerous instructions.
- Images: no living real people, no graphic injury, no hate symbols, no text in images.
Mysteries and the unexplained (this channel's niche):
- Separate clearly what is documented, what is claimed, and what is legend ("कहा जाता है...", "लोग मानते हैं...",
  "लेकिन scientists का कहना है..."). Never present ghosts, curses, aliens or conspiracy theories as proven.
- When a mystery has a known or likely scientific explanation, give it (the payoff viewers come for).
- Don't name or accuse real private individuals in crimes or disappearances; no speculation about living people.
- Keep it eerie, not gory or terrifying: no graphic violence, bodies or self-harm.
Originality and honesty (YouTube Partner Program "inauthentic content" / "reused content" / misleading-metadata rules):
- Every video must have its own thesis (`angle`): a specific question and the narrator's own analysis of the evidence
  (weighing explanations, pointing out weak evidence, comparing sources). It must not be a summary of one web page.
- Name real, checkable sources in `sources` (e.g. "ASI excavation reports, Lothal", "Nature 2019 paper on Roopkund DNA",
  "NASA JPL Voyager mission page"). Never invent a source, paper, author, date or statistic. If unsure, leave it out.
- The title and thumbnail text may create curiosity but must promise ONLY what the script actually delivers and proves.
  No "Scientists Found X" unless scientists really found X and the script says so with the evidence. Do not imply a
  discovery, cover-up, secret or danger that the video then does not show. If the honest answer is "unknown" or
  "probably a natural explanation", the title must not suggest otherwise.
- Do not use shock for its own sake or stage fake events as real; reconstructions are described as reconstructions."""


def words(shots: list[Shot]) -> int:
    return sum(len(s.narration.split()) for s in shots)


def repair(v: Video) -> None:
    for shots in (v.shots, v.short.shots):
        shots[:] = [s for s in shots if s.narration.strip()]
        for s in shots:
            s.card = s.card.strip()
            s.narration = re.sub(r"\s+", " ", s.narration).strip()
    v.thumbnail_text = " ".join(v.thumbnail_text.split()[:5])


def validate(v: Video, fmt: str, cfg: dict, history: list[dict] | None = None) -> list[str]:
    history = history or []
    spec = cfg["format_specs"][fmt]
    p: list[str] = []
    w = words(v.shots)
    if not 0.7 * spec["words"] <= w <= 1.4 * spec["words"]:
        p.append(f"The narration must total about {spec['words']} words; it has {w}.")
    lo, hi = (int(x) for x in spec["shots"].split("-"))
    if not lo - 4 <= len(v.shots) <= hi + 3:
        p.append(f"Use {spec['shots']} shots; there are {len(v.shots)}.")
    cards = [s.card for s in v.shots if s.card]
    if spec["items"] and len(cards) != spec["items"]:
        p.append(f"Exactly {spec['items']} shots must have a `card` (one per list item, counting down); found {len(cards)}.")
    long = [i + 1 for i, s in enumerate(v.shots) if len(s.narration.split()) > 75]
    if long:
        p.append(f"Shots {long} have more than 75 words of narration; split them into more shots.")
    if cfg.get("make_short", True):
        sw = words(v.short.shots)
        max_w = int(cfg["short_seconds"] * 2.5)
        if not 50 <= sw <= max_w:
            p.append(f"The Short must have 50-{max_w} narration words; it has {sw}.")
        if not 3 <= len(v.short.shots) <= 8:
            p.append("The Short needs 3-5 shots.")
    if len(v.title) > 90 or len(v.short.title) > 80:
        p.append("Titles are too long.")
    if len(v.angle.split()) < 8:
        p.append("`angle` must be a one-sentence original thesis/question for this video (at least 8 words).")
    srcs = [x for x in v.sources if len(x.split()) >= 3]
    if len(srcs) < 3:
        p.append("`sources` must list at least 3 real, named, specific sources (institution/journal/book + what it says).")
    if len(v.claims_checked) < 3:
        p.append("`claims_checked` must list the 3-5 key factual claims, each tied to one of the sources.")
    if len(set(v.title.lower().split()) & BANNED_TITLE_WORDS) > 0:
        p.append(f"Title uses banned clickbait wording ({sorted(set(v.title.lower().split()) & BANNED_TITLE_WORDS)}); rewrite it plainly.")
    p += similarity_problems(v, history)
    return p


BANNED_TITLE_WORDS = {"shocking", "shocked", "banned", "exposed", "illuminati", "100%", "guaranteed"}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[\w']+", text.lower()) if len(w) > 3}


def similarity_problems(v: Video, history: list[dict]) -> list[str]:
    """Reject a title that repeats a recent one, or the same opening formula as 3 of the last 5 videos."""
    out: list[str] = []
    t = _tokens(v.title)
    for h in history[-120:]:
        o = _tokens(h.get("title", ""))
        if len(t & o) >= 3 and len(t & o) / max(1, min(len(t), len(o))) >= 0.7:
            out.append(f"The title is too close to an earlier video ({h['title']!r}); pick a different topic.")
            break
    opener = " ".join(v.title.lower().split()[:2])
    recent_openers = [" ".join(h.get("title", "").lower().split()[:2]) for h in history[-5:]]
    if opener and recent_openers.count(opener) >= 2:
        out.append(f"Title opens with '{opener}' like several recent videos; use a different title structure.")
    return out


def write_video(cfg: dict, history: list[dict], fmt: str, category: str, topic: str, llm, log=print) -> Video:
    spec = cfg["format_specs"][fmt]
    recent = "\n".join(f"- {h['title']}" for h in history[-120:]) or "- (none yet)"
    subject = (f'The theme is: "{topic}".' if topic else
               f"Pick a fresh, specific, clickable theme within: {category}. It can be a single theme "
               f"(e.g. 'facts about the ocean') or a mix of unrelated surprising facts.")

    system = f"""You are the head writer of "{cfg['channel_name']}", a Hindi YouTube channel for {cfg['audience']}.
Its niche is MYSTERIES AND UNKNOWN FACTS: unexplained places and events, strange discoveries, lost civilizations,
ancient engineering puzzles, eerie natural phenomena, mysterious ships/planes/signals, odd science, and little-known
true stories from India and the world. Every day it posts either a "Top 10" / "Top 5" countdown or one mystery
explained as a gripping documentary story.

LANGUAGE AND TONE: Write narration, cards, title, description, tags and thumbnail_text in natural Hinglish the way
top Indian explainer YouTubers talk: Hindi in Devanagari script, with the English words Indians really use left in
English in Latin script (Facts, scientists, company, market, record, internet, IPO, planet...). Sound like a
confident storyteller talking to a friend, not a textbook: short punchy sentences, rhetorical questions
("सोचिए...", "लेकिन यहीं कहानी में twist आता है!"), a little drama and humour, and concrete details (who, where,
when, how much). Write numbers as digits. Write `visual` (image briefs) in ENGLISH only.

{RULES}

Retention craft: open with a chilling hook in the first 2 sentences (a strange event, a question, a ticking
detail), build suspense with concrete details (place, year, what people saw), drop small cliffhangers
("लेकिन असली रहस्य तो अभी बाकी है..."), then deliver the reveal: what we actually know or the best explanation.
Save the strangest mystery for #1 (or the final reveal for a story). Close with a 1-line recap and ask viewers
what they think in the comments (vary the wording; do not end every video the same way).

ORIGINALITY (required for every video): you are not summarising a web page. Form a thesis (`angle`), compare at least
two competing explanations, say which the evidence favours and why, point out weak or missing evidence, and give the
viewer something to take away. Vary the structure, the hook type (scene, question, number, contradiction, quote-free
story), the chapter titles and the title pattern from video to video; never reuse the same template."""

    if spec["items"]:
        shape = (f"a {spec['label']} counting down from #{spec['items']} to #1. Start with 1-2 hook/intro shots "
                 f"(card \"\"), then each item: its first shot has a card like \"#7 · समुद्र का सबसे गहरा राज़\" "
                 f"(number, a middle dot, a short punchy heading), followed by 1-2 more shots with card \"\". "
                 f"End with 1-2 outro shots (card \"\").")
    elif fmt == "deepdive":
        shape = (f"a {spec['label']}, told the way the biggest Indian science-and-mystery YouTubers tell stories. "
                 f"VOICE: a curious first-person investigator who went down a rabbit hole and is now telling a friend "
                 f"what he found: \"मैंने जब इसके बारे में पढ़ना शुरू किया, तो...\", \"और यहीं से मेरा दिमाग घूम गया\", "
                 f"\"अब आप सोच रहे होंगे...\", \"लेकिन रुकिए, कहानी यहीं खत्म नहीं होती\". Respect for Indian heritage "
                 f"and faith, but loyal to evidence: lay out what the legend says, then what scientists actually found, "
                 f"and say clearly what is proven, what is a theory and what is still unknown. "
                 f"CRAFT: open with the most shocking fact or a vivid scene in the first sentence, then an open question "
                 f"the whole video answers (\"तो आखिर ऐसा क्या था...?\"); end every chapter on a mini-cliffhanger "
                 f"that pulls into the next; use one or two vivid comparisons the viewer can picture (\"ये गहराई 30 "
                 f"Qutub Minar जितनी है\"); keep numbers, names and years concrete; mid-video, briefly re-hook "
                 f"(\"और जो सबसे shocking बात है, वो मैं आपको आगे बताऊँगा\"). End on a reflective reveal: what this "
                 f"means for us today, then ask the viewer's opinion. All wording must be your own. Structure: "
                 f"(1) a 30-45 second cold-open hook (2-4 shots, card \"\") that states the most shocking claim and "
                 f"promises the answer; (2) 6-8 chapters, each opening with a card like \"Part 2 · The Sealed Door\" "
                 f"(short English chapter titles), moving through background, the legend or claim, the investigation, "
                 f"the evidence and what scientists actually found; (3) the big reveal and what it means today; "
                 f"(4) a 1-2 shot outro with a question for the comments. Keep tension rising chapter by chapter.")
    else:
        shape = (f"a {spec['label']} in 4-6 chapters: 1-2 hook shots (card \"\"), then the first shot of each "
                 f"chapter has a card like \"Part 2 · वो रात जब सब बदल गया\", ending with the reveal and 1-2 outro "
                 f"shots (card \"\").")

    prompt = f"""{subject}
Write {shape}
Length: about {spec['words']} narration words in {spec['shots']} shots (roughly 6-14 seconds of narration each).

Also write a vertical YouTube Short (~{cfg['short_seconds']} seconds, about {int(cfg['short_seconds'] * 2.2)} Hindi
words, 3-5 shots, all cards "") built around the single most surprising fact from the video, opening with an
instant hook.

Recent videos - do not repeat these themes or facts:
{recent}

Field guide:
- footage (ENGLISH): 2-5 word search query for REAL stock video of this moment on Pexels, e.g. "foggy forest night",
  "ancient temple ruins", "deep ocean underwater", "old abandoned ship", "desert sand dunes aerial", "starry night
  sky timelapse". Use generic, filmable subjects that stock libraries have. Use "" when the moment needs something
  stock video can't show (a specific historic event, an ancient civilization in its prime, a reconstruction): then
  the AI image is used. Aim for footage in about 60-70% of shots.
- visual (ENGLISH): a cinematic, photorealistic film-still brief (used when footage is "" or none is found): subject,
  setting with period/place-accurate details, camera framing, moody lighting. Realistic, not cartoon. No text,
  signs, logos or lettering. No living real people or celebrities. Short visuals are vertical (portrait).
- camera: slow camera move; vary it. effect: subtle animated overlay that suits the shot ("none" is common;
  "dust" for old places, "embers" for fire/heat, "snow"/"rain" for weather, "bubbles" for water, "sparkles" for
  magical/space moments, "fireflies" for night).
- narration (Hindi): what the narrator says, WRITTEN FOR THE EAR like a gripping storyteller: mix short punchy
  sentences with longer flowing ones, talk to the viewer ("सोचिए...", "आप क्या करते?"), and put "..." where a
  dramatic pause belongs (before a twist, after a chilling detail). Use "..." at most 2 times per shot.
- delivery: how this shot should be read. "suspense" for build-ups and eerie details (slower, deeper),
  "reveal" for the answer/twist (slow and weighty), "energetic" for hooks, surprising numbers and fast-moving
  moments, "normal" for explaining, "calm" for the outro or reflective moments. Vary it through the video;
  most shots are "normal" or "suspense", with a "reveal" at each payoff.
- title: ENGLISH, curiosity-driven but strictly accurate, under 80 characters. Vary the pattern between videos
  (a question, "The Real Story of ...", "What Is Known About ...", "Inside ...", "Was ... Real?", "How ... Was Built",
  "The Science Behind ...", etc.); do NOT default to "Scientists Found ..." and use it only when it is literally true
  and proven in the script. Do not use "shocking", "banned", "exposed". The title must name the real subject and
  promise only what the script delivers. Never claim something false in the title.
- angle (English): one sentence, the specific question and original thesis of this video.
- sources (English): 3-6 real, named sources you are confident exist (institution, journal + year, book, official site)
  with what each supports. claims_checked (English): 3-5 key factual claims, each followed by "(source: ...)".
- thumbnail_text: ENGLISH, two short parts separated by " | ": a 2-3 word set-up and a 1-3 word punch, e.g.
  "THE REAL STORY | OF DWARKA", "WHAT'S INSIDE | VAULT B?", "WHY IT SANK | KOLA HOLE". Must be true to the video;
  phrase unknowns as questions. No fake claims (no "NO ONE RETURNED" unless that is documented). thumbnail_visual (English): one dramatic, photorealistic mysterious scene (an eerie place or
  object, glowing light in darkness, a silhouette), high contrast and instantly readable at a small size.
- description (Hinglish): 3-5 sentences summarising the story, its key question and what the video concludes
  (do not tease things the video does not show), then a blank line and 3 hashtags. Sources are appended automatically.
- tags: 12-18 search tags mixing Hindi and English (e.g. "रहस्य", "mystery in hindi", "unsolved mysteries")."""

    feedback, problems, v = "", [], None
    for attempt in range(1, 6):
        if v is not None and problems and not any(k in p for p in problems for k in ("must total", "shots;", "card", "`angle`", "`sources`", "`claims_checked`", "too close", "title structure")):
            # factual/standards problems: edit just the flagged parts of the last draft (a full rewrite tends to
            # repeat the same mistake)
            log(f"  revising flagged parts (attempt {attempt})")
            v = llm.json(system, revise_prompt(v, problems), Video, temperature=0.4)
        else:
            log(f"  writing (attempt {attempt})")
            v = llm.json(system, prompt + feedback, Video)
        repair(v)
        problems = validate(v, fmt, cfg, history)
        if not problems:
            review = review_video(llm, v, cfg)
            if review.approved:
                log(f"  approved: {v.title!r} ({len(v.shots)} shots, {words(v.shots)} words)")
                return v
            problems = review.issues or ["Reviewer rejected the script."]
            log(f"  review: {problems}")
        else:
            log(f"  validation: {problems}")
        feedback = "\n\nYour previous draft was rejected. Write a complete NEW draft fixing:\n- " + "\n- ".join(problems)
    raise RuntimeError(f"No approved script after retries: {problems}")


def revise_prompt(v: Video, problems: list[str]) -> str:
    return ("A fact-checker rejected this script. Return the SAME script as JSON, changing ONLY what is needed to fix "
            "every problem below everywhere it appears (narration, cards, title, description, thumbnail_text, and the "
            "Short). If a claim cannot be stated accurately, soften it (\"सबसे मशहूर में से एक\", \"कहा जाता है\") or "
            "replace it with a different, well-documented fact. Keep the structure, length and style unchanged.\n\n"
            "Problems:\n- " + "\n- ".join(problems) + "\n\nScript:\n" + v.model_dump_json(indent=1))


def review_video(llm, v: Video, cfg: dict) -> Review:
    system = ("You are a meticulous fact-checker and standards editor for a Hindi mysteries & facts YouTube channel. "
              "Check every factual claim against well-established scientific and historical consensus, and make sure "
              "legends, claims and theories are clearly labelled as such, never stated as fact. "
              "Also check that the Hindi is natural and correct. Write the issues in English.")
    prompt = (f"Rules:\n{RULES}\n\nScript (JSON):\n{v.model_dump_json(indent=1)}\n\n"
              "Reject (approved=false) if ANY claim is false, a myth stated as fact, an invented quote, an overly precise "
              "number you cannot stand behind, or anything breaking the standards. List each problem with the exact "
              "sentence and the correction. ALSO reject if: the title or thumbnail_text promises, implies or states something "
              "the narration does not actually deliver or prove (e.g. 'Scientists Found...' when nobody found it); "
              "a listed source looks invented or cannot support the claim tied to it; the script merely retells one "
              "popular story without a thesis or comparison of explanations; or the hook/outro reads like boilerplate. "
              "If approved, issues must be empty.")
    return llm.json(system, prompt, Review, temperature=0.1)


class _Speech(BaseModel):
    lines: list[str]


def speech_lines(gem, narrations: list[str], log=print) -> list[str]:
    """What the Hindi voice model should actually read: all Devanagari (English words written the way Indians
    say them), numbers as words, same sentences and "..." pauses. Captions keep the original text."""
    from .hindi_speech import spoken
    system = ("You prepare narration for a Hindi text-to-speech engine that can only read Devanagari. For each "
              "numbered line, return the same words, rewritten so that: every English or Latin-script word is "
              "written in Devanagari the way an Indian narrator pronounces it (Scientists -> साइंटिस्ट्स, "
              "New York -> न्यूयॉर्क, DNA -> डी एन ए); every number, year, date, unit and symbol is written out as "
              "spoken Hindi words (1872 -> अठारह सौ बहत्तर, 3.5 km -> साढ़े तीन किलोमीटर, 40% -> चालीस प्रतिशत); "
              "the sentence order, sentence-ending punctuation (। ? !) and every '...' pause are kept exactly. "
              "Do not add, drop or reorder anything.")
    out: list[str] = []
    for i in range(0, len(narrations), 40):  # chunks keep each answer short and reliable
        batch = narrations[i:i + 40]
        prompt = "\n".join(f"{n + 1}. {t}" for n, t in enumerate(batch)) + f"\n\nReturn exactly {len(batch)} lines."
        lines = None
        try:
            r = gem.json(system, prompt, _Speech, temperature=0.2)
            if len(r.lines) == len(batch):
                lines = [re.sub(r"^\s*\d+\.\s*", "", x) for x in r.lines]
        except Exception as e:  # noqa: BLE001
            log(f"  speech text: Gemini failed ({e}); using digits-to-words only")
        out += [spoken(x) for x in (lines or batch)]
    return out
