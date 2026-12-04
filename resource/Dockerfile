# ==========================================
# Stage 1: Download models (pure CPU, avoids CUDA init in CI)
# ==========================================
FROM python:3.11-slim-bookworm AS model_downloader

WORKDIR /app

# Install business dependencies first (allow pip to resolve torch to any version)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install CPU build of torch last, overriding whatever requirements.txt pulled in
# Use the official PyTorch CPU index; version is 2.6.0 (no +cpu local suffix)
RUN pip install --no-cache-dir --force-reinstall --no-deps torch==2.6.0 \
    --index-url https://download.pytorch.org/whl/cpu

# Pre-install spacy model
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# Download Kokoro models from official HuggingFace
ENV HF_ENDPOINT=https://huggingface.co
ENV HF_HOME=/root/.cache/huggingface
RUN python -c "from kokoro import KPipeline; KPipeline(lang_code='a'); KPipeline(lang_code='z')"


# ==========================================
# Stage 2: Final production image
# ==========================================
FROM python:3.11-slim-bookworm

# System dependencies: espeak-ng (TTS) + curl (healthcheck)
RUN apt-get update && \
    apt-get install -y --no-install-recommends espeak-ng curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1. Install business dependencies first
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Install the target-device torch build last, overriding whatever was pulled in
#    GPU uses the cu118 index: covers Pascal (1060, CC6.1) and Turing (1660, CC7.5)
#    Version is 2.6.0 (no +cu118/+cpu local suffix; index determines the build)
ARG TARGET_DEVICE=cpu
RUN if [ "$TARGET_DEVICE" = "gpu" ]; then \
        echo ">>> Installing torch 2.6.0 (CUDA 11.8 build)" && \
        pip install --no-cache-dir --force-reinstall --no-deps torch==2.6.0 \
            --index-url https://download.pytorch.org/whl/cu118 ; \
    else \
        echo ">>> Installing torch 2.6.0 (CPU build)" && \
        pip install --no-cache-dir --force-reinstall --no-deps torch==2.6.0 \
            --index-url https://download.pytorch.org/whl/cpu ; \
    fi

# 3. Build-time version check (visible directly in build logs)
RUN python -c "import torch; print('TORCH =', torch.__version__, 'CUDA =', torch.cuda.is_available())"

# 4. Pre-install spacy model
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# 5. Non-root user
RUN useradd -m -u 1000 appuser && \
    mkdir -p /app/data && \
    chown -R appuser:appuser /app

# 6. Copy pre-downloaded models from Stage 1
RUN mkdir -p /home/appuser/.cache
COPY --from=model_downloader --chown=appuser:appuser /root/.cache/huggingface /home/appuser/.cache/huggingface

# 7. Switch user & set environment variables
USER appuser
ENV HOME=/home/appuser
ENV HF_HOME=/home/appuser/.cache/huggingface
ENV HF_HUB_OFFLINE=1

# 8. Copy source code
COPY --chown=appuser:appuser . .

EXPOSE 8080

# 9. Built-in image healthcheck (independent of compose)
HEALTHCHECK --interval=10s --timeout=5s --retries=3 --start-period=30s \
    CMD curl -f http://127.0.0.1:8080/health || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]