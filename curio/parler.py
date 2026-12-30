"""Realistic Hindi narration with Indic Parler-TTS (ai4bharat, Apache-2.0), run on the CPU.

Every line gets a written "direction" (mood, pitch, pace) from its delivery style, lines are generated in
batches for speed, then each clip is trimmed, levelled and re-timed (faster for hooks, slower for reveals).
Needs HF_TOKEN (free Hugging Face read token; the model is gated behind a one-click agreement).
"""
from __future__ import annotations

import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

MID = "ai4bharat/indic-parler-tts"
SR_OUT = 24000
TAIL = ("The recording is of very high quality, with very clear audio and no background noise; "
        "the speaker is very close to the microphone.")

# direction for the model, extra tempo after generation, level offset in dB
STYLES = {
    "energetic": ("{s} speaks in an excited, energetic and highly expressive tone at a fast pace with a slightly "
                  "high pitch.", 1.18, 0.0),
    "normal": ("{s} speaks in a clear, confident and engaging storytelling tone at a moderately fast pace with a "
               "moderate pitch.", 1.12, 0.0),
    "suspense": ("{s} speaks slowly in a deep, low-pitched, mysterious and suspenseful tone, softly, almost "
                 "whispering.", 1.0, -2.5),
    "reveal": ("{s} speaks slowly and dramatically in a deep, low-pitched, serious and weighty tone.", 0.98, 0.0),
    "calm": ("{s} speaks in a calm, warm and reflective tone at a moderate pace with a low pitch.", 1.04, -1.0),
}


class Narrator:
    def __init__(self, speaker: str = "Aman", batch: int = 6, log=print):
        import torch
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer
        torch.set_num_threads(max(1, __import__("os").cpu_count() or 4))
        t = time.time()
        self.torch = torch
        self.model = ParlerTTSForConditionalGeneration.from_pretrained(MID).eval()
        self.tok = AutoTokenizer.from_pretrained(MID)
        self.dtok = AutoTokenizer.from_pretrained(self.model.config.text_encoder._name_or_path)
        self.sr = self.model.config.sampling_rate
        self.speaker, self.batch, self.log = speaker, batch, log
        log(f"  voice: Indic Parler-TTS ({speaker}) loaded in {time.time() - t:.0f}s")

    # ------------------------------------------------------------------ generation
    def _gen(self, items: list[tuple[str, str]]) -> list[np.ndarray]:
        descs = [STYLES.get(st, STYLES["normal"])[0].format(s=self.speaker) + " " + TAIL for _, st in items]
        d = self.dtok(descs, return_tensors="pt", padding=True)
        p = self.tok([t for t, _ in items], return_tensors="pt", padding=True)
        with self.torch.inference_mode():
            g = self.model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                    prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask,
                                    do_sample=True, return_dict_in_generate=True)
        if len(items) == 1 and not hasattr(g, "audios_length"):
            return [g.cpu().numpy().squeeze().astype(np.float32)]
        return [g.sequences[i, :g.audios_length[i]].cpu().numpy().astype(np.float32) for i in range(len(items))]

    def _ok(self, a: np.ndarray, text: str) -> bool:
        dur = len(a) / self.sr
        return 0.03 * len(text) < dur < 0.16 * len(text) + 2.0  # catches mumbles and runaway generations

    def synth_many(self, items: list[tuple[str, str]]) -> list[np.ndarray]:
        """items: (spoken text, delivery style) -> finished 24 kHz clips, in the same order."""
        out: list[np.ndarray | None] = [None] * len(items)
        order = sorted(range(len(items)), key=lambda i: len(items[i][0]))  # similar lengths batch well
        t0, done = time.time(), 0
        for b in range(0, len(order), self.batch):
            idx = order[b:b + self.batch]
            self.torch.manual_seed(1000 + b)
            try:
                clips = self._gen([items[i] for i in idx])
            except Exception as e:  # noqa: BLE001
                self.log(f"  voice batch failed ({e}); one by one")
                clips = [self._gen([items[i]])[0] for i in idx]
            for i, a in zip(idx, clips):
                if not self._ok(a, items[i][0]):  # one retry with a new seed
                    self.torch.manual_seed(77 + i)
                    a = self._gen([items[i]])[0]
                out[i] = self._finish(a, items[i][1])
            done += len(idx)
            if b // self.batch % 5 == 0:
                self.log(f"  voice: {done}/{len(items)} lines ({time.time() - t0:.0f}s)")
        return out  # type: ignore[return-value]

    # ------------------------------------------------------------------ polish
    def _finish(self, a: np.ndarray, style: str) -> np.ndarray:
        a = _trim(a, self.sr)
        tempo, gain_db = STYLES.get(style, STYLES["normal"])[1:]
        rms = float(np.sqrt(np.mean(a ** 2))) or 1e-6
        a = a * (10 ** ((-20 + gain_db) / 20) / rms)  # even loudness line to line
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td) / "a.f32", Path(td) / "b.f32"
            src.write_bytes(np.clip(a, -1, 1).astype(np.float32).tobytes())
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(self.sr), "-ac", "1",
                            "-i", str(src), "-af", f"atempo={tempo},aresample={SR_OUT}", "-f", "f32le", str(dst)],
                           check=True)
            return np.frombuffer(dst.read_bytes(), np.float32).copy()


def _trim(a: np.ndarray, sr: int, thresh: float = 0.01) -> np.ndarray:
    """Cut leading/trailing silence, keeping a few ms so words aren't clipped."""
    loud = np.where(np.abs(a) > thresh * (np.abs(a).max() or 1))[0]
    if not len(loud):
        return a
    return a[max(0, loud[0] - int(0.03 * sr)): loud[-1] + int(0.08 * sr)]
