"""Try Gemini's text-to-speech voices on one Hindi mystery passage; saves one WAV per voice.

    python -m curio.voice_test OUTDIR
"""
from __future__ import annotations

import os
import sys
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

VOICES = ["Charon", "Orus", "Fenrir", "Algenib", "Iapetus", "Alnilam"]

PROMPT = """You are a top Indian mystery-documentary narrator (deep, warm, natural Hindi, Indian accent),
telling this to a friend late at night. Follow the directions in brackets; never read them aloud.

[energetic, fast, gripping hook] साल 1872... अटलांटिक महासागर के बीचों-बीच, एक जहाज़ बिना किसी इंसान के तैर रहा था!
[slow, low, suspenseful, almost whispering] खाना मेज़ पर लगा था... कप्तान का केबिन वैसा ही था। लेकिन जहाज़ पर... कोई नहीं था।
[normal pace, clear, explaining] इस जहाज़ का नाम था Mary Celeste. इसमें शराब के 1,700 बैरल लदे थे, और ये New York से Italy जा रहा था।
[slow, weighty, dramatic reveal, pause before the answer] तो आखिर उस दिन हुआ क्या था? Scientists का मानना है... कि शराब के धुएं से धमाके का डर था, और सबने एक छोटी नाव में जान बचाने की कोशिश की।
[calm, reflective, inviting] लेकिन वो नाव... कभी नहीं मिली। आपको क्या लगता है? Comment में ज़रूर बताइए।"""


NOCFG = False


def main() -> int:
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    allm = list(client.models.list())
    for m in allm:
        print("  model:", (m.name or "").removeprefix("models/"), getattr(m, "supported_actions", None))
    models = sorted({(m.name or "").removeprefix("models/") for m in allm
                     if any(k in (m.name or "") for k in ("tts", "speech", "audio"))},
                    key=lambda n: ("preview" not in n, n), reverse=True)
    req = Path(".github/voice-test").read_text() if Path(".github/voice-test").exists() else ""
    want = [l.split("=", 1)[1].strip() for l in req.splitlines() if l.startswith("model=")]
    models = want + models
    print("TTS models:", models)
    model = models[0] if models else ""
    global NOCFG
    NOCFG = "nocfg" in req
    if NOCFG:
        VOICES[:] = ["deep", "warm"]
    if not model:
        print("No text-to-speech model available to this key"); return 1
    print("using", model)
    for v in VOICES:
        for attempt in range(3):
            try:
                t = time.time()
                r = client.models.generate_content(
                    model=model, contents=(PROMPT if not NOCFG else
                    f"Speak the following aloud as audio only (a {v}, natural adult Indian male voice). " + PROMPT),
                    config=types.GenerateContentConfig(response_modalities=["AUDIO"]) if NOCFG else
                    types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=v)))))
                part = next(p for p in r.candidates[0].content.parts if p.inline_data)
                print(f"  {v}: mime {part.inline_data.mime_type}")
                pcm = part.inline_data.data
                if "wav" in (part.inline_data.mime_type or "") or "mp" in (part.inline_data.mime_type or ""):
                    (out / f"{v}.raw").write_bytes(pcm)
                with wave.open(str(out / f"{v}.wav"), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
                print(f"{v}: {len(pcm) / 48000:.1f}s audio in {time.time() - t:.0f}s")
                break
            except Exception as e:  # noqa: BLE001
                print(f"{v} attempt {attempt + 1}: {str(e)[:300]}")
                if "INVALID_ARGUMENT" in str(e) or "NOT_FOUND" in str(e):
                    return 1
                time.sleep(25)
        time.sleep(21)  # free tier allows only a few requests a minute
    return 0


if __name__ == "__main__":
    sys.exit(main())
