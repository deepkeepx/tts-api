# ==========================================
# Stage 1: 下载模型（纯 CPU，避免 CUDA 初始化）
# ==========================================
FROM python:3.11-slim-bookworm AS model_downloader

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# CPU 版 torch，避免在下载阶段拉取 CUDA 依赖
RUN pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
    --index-url https://download.pytorch.org/whl/cpu

# 预装 spacy 模型
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# 下载完整 Kokoro 仓库到固定目录（包含 config.json、kokoro-v1_0.pth、voices/）
ENV HF_ENDPOINT=https://huggingface.co
RUN pip install --no-cache-dir huggingface_hub && \
    python -c "\
from huggingface_hub import snapshot_download; \
snapshot_download(repo_id='hexgrad/Kokoro-82M', local_dir='/models/Kokoro-82M')"


# ==========================================
# Stage 2: 最终生产镜像
# ==========================================
FROM python:3.11-slim-bookworm

# 系统依赖：espeak-ng (G2P) + curl (healthcheck) + libgomp (torch 运行时)
RUN apt-get update && \
    apt-get install -y --no-install-recommends espeak-ng curl libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1. 业务依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. 按目标设备安装 torch
ARG TARGET_DEVICE=cpu
RUN if [ "$TARGET_DEVICE" = "gpu" ]; then \
        pip install --no-cache-dir --force-reinstall torch==2.6.0+cu118 \
            --index-url https://download.pytorch.org/whl/cu118 ; \
    else \
        pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
            --index-url https://download.pytorch.org/whl/cpu ; \
    fi

# 3. 版本自检（非致命）
RUN python -c "import torch; print('TORCH =', torch.__version__, 'CUDA =', torch.cuda.is_available())" \
    || echo ">>> torch import check failed, continuing build"

# 4. 预装 spacy 模型
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# 5. 非 root 用户
RUN useradd -m -u 1000 appuser && \
    mkdir -p /app/data && \
    chown -R appuser:appuser /app

# 6. 复制模型：确保 config.json、kokoro-v1_0.pth、voices/ 都在 /app/models/Kokoro-82M 下
COPY --from=model_downloader --chown=appuser:appuser /models/Kokoro-82M /app/models/Kokoro-82M

# 7. 切换用户并强制离线
USER appuser
ENV HOME=/home/appuser
ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1
# 显式指定本地模型目录，与 Python 代码中的 LOCAL_MODEL_DIR 保持同步
ENV KOKORO_MODEL_DIR=/app/models/Kokoro-82M

# 8. 复制源码
COPY --chown=appuser:appuser . .

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=5s --retries=3 --start-period=30s \
    CMD curl -f http://127.0.0.1:8080/health || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
