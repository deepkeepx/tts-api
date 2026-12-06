import io
import os
import threading
from typing import Optional, Tuple

import numpy as np
import soundfile as sf
import torch
from kokoro import KModel, KPipeline

# ==========================================
# 强制离线：禁止任何运行时网络请求
# ==========================================
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

# ==========================================
# 本地模型根目录（与 Dockerfile 中的 COPY 目标一致）
# ==========================================
LOCAL_MODEL_DIR = os.environ.get(
    "KOKORO_MODEL_DIR", "/app/models/Kokoro-82M"
)
CONFIG_PATH = os.path.join(LOCAL_MODEL_DIR, "config.json")
WEIGHTS_PATH = os.path.join(LOCAL_MODEL_DIR, "kokoro-v1_0.pth")
VOICES_DIR = os.path.join(LOCAL_MODEL_DIR, "voices")


class KokoroTTSEngine:
    """
    完全离线的 Kokoro TTS 引擎。
    使用 KModel 直接加载本地 config.json + kokoro-v1_0.pth，
    KPipeline 复用该 KModel 实例，音色文件也从本地 voices/ 目录加载。
    """

    def __init__(self):
        self._pipelines: dict[str, KPipeline] = {}
        self._lock = threading.Lock()
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        # 1. 校验本地文件完整性
        for path, label in [
            (CONFIG_PATH, "config.json"),
            (WEIGHTS_PATH, "kokoro-v1_0.pth"),
            (VOICES_DIR, "voices/ 目录"),
        ]:
            if not os.path.exists(path):
                raise FileNotFoundError(
                    f"本地模型文件缺失: {label} 不存在于 {path}。"
                    "请检查 Dockerfile 中模型复制步骤是否完整。"
                )

        # 2. 直接用本地文件初始化 KModel（绝不触发 hf_hub_download）
        print(f"[Kokoro] 从本地加载 KModel: {LOCAL_MODEL_DIR}  (device={self.device})")
        self._kmodel = KModel(
            repo_id="hexgrad/Kokoro-82M",  # 仅用于内部兼容性标识，不会触发下载
            config=CONFIG_PATH,
            model=WEIGHTS_PATH,
        ).to(self.device).eval()

        # 3. 预加载本地 voices/ 下的音色张量，避免 KPipeline 内部下载音色
        self._voicepacks: dict[str, torch.Tensor] = {}
        if os.path.isdir(VOICES_DIR):
            for fname in os.listdir(VOICES_DIR):
                if fname.endswith(".pt"):
                    voice_name = fname[:-3]  # 去掉 .pt
                    try:
                        self._voicepacks[voice_name] = torch.load(
                            os.path.join(VOICES_DIR, fname),
                            map_location=self.device,
                            weights_only=True,
                        )
                        print(f"[Kokoro] 已加载本地音色: {voice_name}")
                    except Exception as e:
                        print(f"[Kokoro] 跳过音色 {fname}: {e}")

    def _get_pipeline(self, lang_code: str) -> KPipeline:
        """按语言代码缓存 KPipeline，复用同一个 KModel 实例。"""
        if lang_code not in self._pipelines:
            with self._lock:
                if lang_code not in self._pipelines:
                    # model 参数直接传入 KModel 实例，KPipeline 不会再创建或下载模型
                    self._pipelines[lang_code] = KPipeline(
                        lang_code=lang_code,
                        model=self._kmodel,
                        device=self.device,
                    )
        return self._pipelines[lang_code]

    @staticmethod
    def _infer_lang_code(voice: str) -> str:
        """从音色前缀推断 lang_code。"""
        prefix_map = {
            "af": "a", "am": "a",
            "bf": "b", "bm": "b",
            "ef": "e", "em": "e",
            "ff": "f", "hf": "h", "hm": "h",
            "if": "i", "im": "i",
            "jf": "j", "jm": "j",
            "pf": "p", "pm": "p",
            "zf": "z", "zm": "z",
        }
        prefix = voice[:2] if len(voice) >= 2 else ""
        if prefix not in prefix_map:
            raise ValueError(
                f"无法从 voice='{voice}' 推断语言，请显式传入 lang_code。"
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

        # 如果本地预加载了该音色，优先传入 Tensor，彻底杜绝下载
        voice_input = self._voicepacks.get(voice, voice)

        segments: list[np.ndarray] = []
        for _, _, audio in pipeline(text, voice=voice_input, speed=speed):
            if isinstance(audio, torch.Tensor):
                audio = audio.cpu().numpy()
            segments.append(audio)

        if not segments:
            raise RuntimeError("Kokoro 未生成任何音频片段。")

        waveform = np.concatenate(segments)
        buffer = io.BytesIO()
        sf.write(buffer, waveform, 24000, format=output_format.upper())

        return buffer.getvalue(), 24000


# 全局单例（与你的原有用法保持一致）
engine = KokoroTTSEngine()
