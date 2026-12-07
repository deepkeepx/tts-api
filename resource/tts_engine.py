import io
import json
import os
import threading
from typing import Optional, Tuple

import numpy as np
import soundfile as sf
import torch

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from kokoro import KModel, KPipeline

LOCAL_MODEL_DIR = os.environ.get("KOKORO_MODEL_DIR", "/app/models/Kokoro-82M")
CONFIG_PATH = os.path.join(LOCAL_MODEL_DIR, "config.json")
WEIGHTS_PATH = os.path.join(LOCAL_MODEL_DIR, "kokoro-v1_0.pth")
VOICES_DIR = os.path.join(LOCAL_MODEL_DIR, "voices")


class KokoroTTSEngine:
    def __init__(self):
        self._pipelines: dict[str, KPipeline] = {}
        self._lock = threading.Lock()
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        for path, name in [(CONFIG_PATH, "config.json"), (WEIGHTS_PATH, "kokoro-v1_0.pth")]:
            if not os.path.isfile(path):
                raise FileNotFoundError(
                    f"Local model file missing: {name} not found at {path}"
                )

        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            config = json.load(f)

        print(f"[Kokoro] Loading KModel from local path: {LOCAL_MODEL_DIR}  device={self.device}")
        self._kmodel = KModel(
            repo_id="hexgrad/Kokoro-82M",
            config=config,
            model=WEIGHTS_PATH,
        ).to(self.device).eval()

        self._voicepacks: dict[str, torch.Tensor] = {}
        if os.path.isdir(VOICES_DIR):
            for fname in sorted(os.listdir(VOICES_DIR)):
                if not fname.endswith(".pt"):
                    continue
                name = fname[:-3]
                try:
                    self._voicepacks[name] = torch.load(
                        os.path.join(VOICES_DIR, fname),
                        map_location=self.device,
                        weights_only=True,
                    )
                except Exception as e:
                    print(f"[Kokoro] Failed to load voice '{fname}': {e}")
        print(f"[Kokoro] Preloaded {len(self._voicepacks)} local voices")

    def _get_pipeline(self, lang_code: str) -> KPipeline:
        if lang_code not in self._pipelines:
            with self._lock:
                if lang_code not in self._pipelines:
                    pipeline = KPipeline(
                        lang_code=lang_code,
                        repo_id="hexgrad/Kokoro-82M",
                        model=self._kmodel,
						device=self.device,
                    )
                    pipeline.voices.update(self._voicepacks)
                    self._pipelines[lang_code] = pipeline
        return self._pipelines[lang_code]

    @staticmethod
    def _infer_lang_code(voice: str) -> str:
        prefix_map = {
            "af": "a", "am": "a", "bf": "b", "bm": "b",
            "ef": "e", "em": "e", "ff": "f", "hf": "h", "hm": "h",
            "if": "i", "im": "i", "jf": "j", "jm": "j", "pf": "p", "pm": "p",
            "zf": "z", "zm": "z",
        }
        prefix = voice[:2] if len(voice) >= 2 else ""
        if prefix not in prefix_map:
            raise ValueError(
                f"Cannot infer language from voice='{voice}'. Please provide lang_code explicitly."
            )
        return prefix_map[prefix]

    def synthesize(
        self,
        text: str,
        voice: str = "af_heart",
        lang_code: Optional[str] = None,
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> Tuple[bytes, int]:
        if lang_code is None:
            lang_code = self._infer_lang_code(voice)

        pipeline = self._get_pipeline(lang_code)
        voice_input = self._voicepacks.get(voice, voice)

        segments: list[np.ndarray] = []
        sample_rate = 24000
        for _, _, audio in pipeline(text, voice=voice_input, speed=speed):
            if isinstance(audio, torch.Tensor):
                audio = audio.detach().cpu().numpy()
            segments.append(audio)

        if not segments:
            raise RuntimeError("Kokoro generated no audio segments.")

        waveform = np.concatenate(segments)
        buffer = io.BytesIO()
        sf.write(buffer, waveform, sample_rate, format=output_format.upper())
        return buffer.getvalue(), sample_rate


engine = KokoroTTSEngine()