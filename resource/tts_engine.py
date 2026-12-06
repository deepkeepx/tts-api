import io
import os
import threading
from typing import Optional, Tuple

import numpy as np
import soundfile as sf
import torch
import huggingface_hub
from huggingface_hub import hf_hub_download
from kokoro import KPipeline

# 强制 HuggingFace 离线模式
os.environ["HF_HUB_OFFLINE"] = "1"

# ==========================================
# 核心补丁：劫持 hf_hub_download
# 因为 kokoro 0.9.4 不支持直接传 local_dir，我们用它来强制读取本地文件
# ==========================================
LOCAL_MODEL_DIR = "/app/models/Kokoro-82M"

_original_hf_hub_download = huggingface_hub.hf_hub_download

def patched_hf_hub_download(*args, **kwargs):
    repo_id = kwargs.get('repo_id') or (args[0] if args else '')
    if repo_id == 'hexgrad/Kokoro-82M':
        filename = kwargs.get('filename') or (args[1] if len(args) > 1 else '')
        local_file = os.path.join(LOCAL_MODEL_DIR, filename)
        if os.path.exists(local_file):
            print(f"[Patch] Successfully loaded {filename} from local disk.")
            return local_file
        else:
            print(f"[Patch] Warning: {filename} not found in {LOCAL_MODEL_DIR}")
            
    return _original_hf_hub_download(*args, **kwargs)

# 应用补丁
huggingface_hub.hf_hub_download = patched_hf_hub_download
# ==========================================

class KokoroTTSEngine:
    def __init__(self):
        self._pipelines: dict[str, KPipeline] = {}
        self._lock = threading.Lock()
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

    def _get_pipeline(self, lang_code: str) -> KPipeline:
        if lang_code not in self._pipelines:
            with self._lock:
                if lang_code not in self._pipelines:
                    self._pipelines[lang_code] = KPipeline(
                        lang_code=lang_code,
                        device=self.device
                        # 注意：这里千万不要写 local_dir
                    )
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
            raise ValueError(f"Cannot infer language from voice='{voice}'. Please provide lang_code explicitly.")
        return prefix_map[prefix]

    def synthesize(self, text: str, voice: str = "af_heart", lang_code: Optional[str] = None, speed: float = 1.0, output_format: str = "wav") -> Tuple[bytes, int]:
        if lang_code is None:
            lang_code = self._infer_lang_code(voice)

        pipeline = self._get_pipeline(lang_code)
        segments: list[np.ndarray] = []
        sample_rate = 24000

        for _, _, audio in pipeline(text, voice=voice, speed=speed):
            if isinstance(audio, torch.Tensor):
                audio = audio.cpu().numpy()
            segments.append(audio)

        if not segments:
            raise RuntimeError("Kokoro generated no audio segments.")

        waveform = np.concatenate(segments)
        buffer = io.BytesIO()
        sf.write(buffer, waveform, sample_rate, format=output_format.upper())

        return buffer.getvalue(), sample_rate

engine = KokoroTTSEngine()