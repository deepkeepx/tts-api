import os
import sys
import threading
from typing import Optional, Tuple

import numpy as np
import soundfile as sf
import torch

# 1. 强制离线模式
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

# 2. 必须在导入 kokoro 之前，先劫持 huggingface_hub
import huggingface_hub
from huggingface_hub import hf_hub_download

LOCAL_MODEL_DIR = "/app/models/Kokoro-82M"
_original_hf_hub_download = huggingface_hub.hf_hub_download

def patched_hf_hub_download(*args, **kwargs):
    filename = kwargs.get('filename') or (args[1] if len(args) > 1 else '')
    if filename:
        # 尝试直接拼接路径
        local_file = os.path.join(LOCAL_MODEL_DIR, filename)
        if os.path.exists(local_file):
            print(f"[Patch Success] Loaded {filename} from local disk.")
            return local_file
        
        # 如果找不到，暴力遍历整个本地模型文件夹搜索同名文件
        base_name = os.path.basename(filename)
        for root, dirs, files in os.walk(LOCAL_MODEL_DIR):
            if base_name in files:
                found_path = os.path.join(root, base_name)
                print(f"[Patch Success] Found {filename} at {found_path}")
                return found_path
                
    return _original_hf_hub_download(*args, **kwargs)

# 替换全局的下载函数
huggingface_hub.hf_hub_download = patched_hf_hub_download

# 遍历并替换掉 sys.modules 里所有已经被导入的 huggingface_hub 相关的引用
for module_name, module in list(sys.modules.items()):
    if module_name.startswith('huggingface_hub'):
        if hasattr(module, 'hf_hub_download'):
            module.hf_hub_download = patched_hf_hub_download

# 3. 此时再导入 kokoro！这样 kokoro 内部使用的就是被我们替换过的函数了
from kokoro import KPipeline
import kokoro

print(">>> HuggingFace Offline Patch applied successfully!")
# ==========================================

class KokoroTTSEngine:
    """
    Wrapper for the Kokoro KPipeline.
    Supports lazy loading and automatic device detection (CPU/GPU).
    """

    def __init__(self):
        self._pipelines: dict[str, KPipeline] = {}
        self._lock = threading.Lock()
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

    def _get_pipeline(self, lang_code: str) -> KPipeline:
        if lang_code not in self._pipelines:
            with self._lock:
                if lang_code not in self._pipelines:
                    # 不再传 local_dir，因为劫持函数会处理路径
                    self._pipelines[lang_code] = KPipeline(
                        lang_code=lang_code,
                        device=self.device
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