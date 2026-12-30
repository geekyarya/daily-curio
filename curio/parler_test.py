"""Try Indic Parler-TTS Hindi male speakers with per-line delivery descriptions; writes one MP3 per speaker.

    python -m curio.parler_test OUTDIR
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from parler_tts import ParlerTTSForConditionalGeneration
from transformers import AutoTokenizer

MID = "ai4bharat/indic-parler-tts"
SPEAKERS = ["Rohit", "Aman"]
TAIL = "The recording is of very high quality, with very clear audio and no background noise; the speaker is very close to the microphone."
STYLES = {
    "energetic": "{s} speaks in an excited, energetic and expressive tone at a fast pace with a slightly high pitch.",
    "suspense": "{s} speaks slowly in a deep, low-pitched, mysterious and suspenseful tone, softly, almost whispering.",
    "normal": "{s} speaks in a clear, confident and engaging storytelling tone at a moderate pace with a moderate pitch.",
    "reveal": "{s} speaks slowly and dramatically in a deep, low-pitched, serious and weighty tone.",
    "calm": "{s} speaks in a calm, warm and reflective tone at a slightly slow pace with a low pitch.",
}
LINES = [
    ("energetic", "साल 1872. अटलांटिक महासागर के बीचों-बीच, एक जहाज़ बिना किसी इंसान के तैर रहा था!"),
    ("suspense", "खाना मेज़ पर लगा था, कप्तान का केबिन वैसा ही था।"),
    ("suspense", "लेकिन जहाज़ पर, कोई नहीं था।"),
    ("normal", "इस जहाज़ का नाम था मैरी सेलेस्ट। इसमें शराब के सत्रह सौ बैरल लदे थे, और ये न्यूयॉर्क से इटली जा रहा था।"),
    ("reveal", "तो आखिर उस दिन हुआ क्या था? वैज्ञानिकों का मानना है, कि सबने एक छोटी नाव में जान बचाने की कोशिश की।"),
    ("calm", "लेकिन वो नाव, कभी नहीं मिली। आपको क्या लगता है? कमेंट में ज़रूर बताइए।"),
]


def main() -> int:
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(4)
    t = time.time()
    model = ParlerTTSForConditionalGeneration.from_pretrained(MID).eval()
    tok = AutoTokenizer.from_pretrained(MID)
    dtok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    sr = model.config.sampling_rate
    print(f"model loaded in {time.time() - t:.0f}s, {sr} Hz", flush=True)
    for spk in SPEAKERS:
        parts, gen_t, audio_t = [], 0.0, 0.0
        for style, text in LINES:
            torch.manual_seed(7)
            d = dtok(STYLES[style].format(s=spk) + " " + TAIL, return_tensors="pt")
            p = tok(text, return_tensors="pt")
            t = time.time()
            with torch.inference_mode():
                a = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                   prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask)
            a = a.cpu().numpy().squeeze().astype(np.float32)
            gen_t += time.time() - t; audio_t += len(a) / sr
            print(f"  {spk} {style}: {len(a) / sr:.1f}s audio in {time.time() - t:.0f}s", flush=True)
            parts += [a, np.zeros(int(sr * (0.6 if style in ("suspense", "reveal") else 0.35)), np.float32)]
        wav = out / f"{spk}.wav"
        sf.write(wav, np.concatenate(parts), sr)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-af", "loudnorm=I=-16",
                        "-c:a", "libmp3lame", "-b:a", "160k", str(out / f"parler_{spk}.mp3")], check=True)
        wav.unlink()
        print(f"{spk}: {audio_t:.0f}s of speech in {gen_t:.0f}s -> {gen_t / audio_t:.1f}x realtime", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
