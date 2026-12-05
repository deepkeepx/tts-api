# ==========================================
# Stage 1: Download models (pure CPU, avoids CUDA init in CI)
# ==========================================
FROM python:3.11-slim-bookworm AS model_downloader

WORKDIR /app

# Install business dependencies first
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install CPU build of torch last, overriding whatever requirements.txt pulled in
RUN pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
    --index-url https://download.pytorch.org/whl/cpu

# Pre-install spacy model
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# Download Kokoro models (using Python API to avoid CLI not found errors)
ENV HF_ENDPOINT=https://huggingface.co
ENV HF_HOME=/root/.cache/huggingface

# 核心修改：显式安装 huggingface_hub，并使用 Python 代码完整下载模型到 /models 目录
RUN pip install --no-cache-dir huggingface_hub && \
    python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='hexgrad/Kokoro-82M', local_dir='/models/Kokoro-82M')"


# ==========================================
# Stage 2: Final production image
# ==========================================
FROM python:3.11-slim-bookworm

# System dependencies: espeak-ng (TTS) + curl (healthcheck) + libgomp (torch runtime)
RUN apt-get update && \
    apt-get install -y --no-install-recommends espeak-ng curl libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1. Install business dependencies first
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Install the target-device torch build last, overriding whatever was pulled in
ARG TARGET_DEVICE=cpu
RUN if [ "$TARGET_DEVICE" = "gpu" ]; then \
        echo ">>> Installing torch 2.6.0+cu118" && \
        pip install --no-cache-dir --force-reinstall torch==2.6.0+cu118 \
            --index-url https://download.pytorch.org/whl/cu118 ; \
    else \
        echo ">>> Installing torch 2.6.0+cpu" && \
        pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
            --index-url https://download.pytorch.org/whl/cpu ; \
    fi

# 3. Build-time version check (non-fatal: print error but do not break the build)
RUN python -c "import torch; print('TORCH =', torch.__version__, 'CUDA =', torch.cuda.is_available())" \
    || echo ">>> torch import check failed (see logs above), continuing build"

# 4. Pre-install spacy model
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# 5. Non-root user
RUN useradd -m -u 1000 appuser && \
    mkdir -p /app/data && \
    chown -R appuser:appuser /app

# 6. Copy pre-downloaded models from Stage 1 (直接复制到 /app/models 避免权限问题)
COPY --from=model_downloader --chown=appuser:appuser /models/Kokoro-82M /app/models/Kokoro-82M

# 7. Switch user & set environment variables
USER appuser
ENV HOME=/home/appuser
# 强制离线模式，防止运行时去联网
ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1

# 8. Copy source code
COPY --chown=appuser:appuser . .

EXPOSE 8080

# 9. Built-in image healthcheck (independent of compose)
HEALTHCHECK --interval=10s --timeout=5s --retries=3 --start-period=30s \
    CMD curl -f http://127.0.0.1:8080/health || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]