import io
import json
import os
import re
import sys
import threading
from typing import Optional, Tuple

import numpy as np
import soundfile as sf
import torch

# 1. Force offline mode
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

# 2. Monkey patch: intercept all network requests
import huggingface_hub
from huggingface_hub import hf_hub_download

LOCAL_MODEL_DIR = os.environ.get("KOKORO_MODEL_DIR", "/app/models/Kokoro-82M")
_original_hf_hub_download = huggingface_hub.hf_hub_download

def patched_hf_hub_download(*args, **kwargs):
    filename = kwargs.get('filename') or (args[1] if len(args) > 1 else '')
    if filename:
        local_file = os.path.join(LOCAL_MODEL_DIR, filename)
        if os.path.exists(local_file):
            return local_file
        
        base_name = os.path.basename(filename)
        for root, dirs, files in os.walk(LOCAL_MODEL_DIR):
            if base_name in files:
                return os.path.join(root, base_name)
                
    return _original_hf_hub_download(*args, **kwargs)

huggingface_hub.hf_hub_download = patched_hf_hub_download
for module_name, module in list(sys.modules.items()):
    if module_name.startswith('huggingface_hub'):
        if hasattr(module, 'hf_hub_download'):
            module.hf_hub_download = patched_hf_hub_download

# 3. Import Kokoro
from kokoro import KModel, KPipeline


class KokoroTTSEngine:
    def __init__(self):
        self._pipelines: dict[str, KPipeline] = {}
        self._lock = threading.Lock()
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        config_path = os.path.join(LOCAL_MODEL_DIR, "config.json")
        weights_path = os.path.join(LOCAL_MODEL_DIR, "kokoro-v1_0.pth")
        voices_dir = os.path.join(LOCAL_MODEL_DIR, "voices")

        if not os.path.isfile(config_path) or not os.path.isfile(weights_path):
            raise FileNotFoundError(f"Model file is missing. Please check {LOCAL_MODEL_DIR}")

        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

        self._kmodel = KModel(
            repo_id="hexgrad/Kokoro-82M",
            config=config,
            model=weights_path,
        ).to(self.device).eval()

        self._voicepacks: dict[str, torch.Tensor] = {}
        if os.path.isdir(voices_dir):
            for fname in sorted(os.listdir(voices_dir)):
                if fname.endswith(".pt"):
                    name = fname[:-3]
                    try:
                        self._voicepacks[name] = torch.load(
                            os.path.join(voices_dir, fname),
                            map_location=self.device,
                            weights_only=True,
                        )
                    except Exception as e:
                        print(f"[Kokoro Warning] Failed to load voice '{fname}': {e}")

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
            raise ValueError(f"Unknown voice prefix: {voice}")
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

        # Core defense: split text by punctuation at the code level to avoid split_with_sizes bug
        sentences = [s.strip() for s in re.split(r'(?<=[.!?。！？])\s*', text) if s.strip()]
        if not sentences:
            sentences = [text]

        for sentence in sentences:
            try:
                # Pass split_pattern=None for each sentence to ensure single sentence processing
                for _, _, audio in pipeline(sentence, voice=voice_input, speed=speed, split_pattern=None):
                    if isinstance(audio, torch.Tensor):
                        audio = audio.detach().cpu().numpy()
                    segments.append(audio)
            except Exception as e:
                # Log the error and skip the sentence to prevent total failure
                print(f"[Kokoro Warning] Failed to synthesize sentence: '{sentence[:30]}...' - Error: {e}")
                continue

        if not segments:
            raise RuntimeError("Failed to generate audio for all sentences.")

        waveform = np.concatenate(segments)
        buffer = io.BytesIO()
        sf.write(buffer, waveform, sample_rate, format=output_format.upper())
        return buffer.getvalue(), sample_rate


engine = KokoroTTSEngine()