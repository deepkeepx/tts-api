# ==========================================
# Stage 1: Download models (pure CPU, avoids CUDA init in CI)
# ==========================================
FROM python:3.11-slim-bookworm AS model_downloader

WORKDIR /app

# 安装基础依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 强制安装纯 CPU 版 torch，避免在构建阶段拉取庞大的 CUDA 库
RUN pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
    --index-url https://download.pytorch.org/whl/cpu

# 预装 spacy 模型
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# ==========================================
# 核心修改：完整下载 Kokoro 模型 (包括 pth 和所有 voices/*.pt)
# ==========================================
# 确保安装了 CLI 工具 (一般装完 kokoro 后就会有，但显式安装更保险)
RUN pip install --no-cache-dir huggingface_hub
# 将整个仓库完整下载到 /models 目录下
RUN huggingface-cli download hexgrad/Kokoro-82M --local-dir /models/Kokoro-82M


# ==========================================
# Stage 2: Final production image
# ==========================================
FROM python:3.11-slim-bookworm

# 系统依赖: espeak-ng (TTS) + curl (健康检查) + libgomp (torch 运行时)
RUN apt-get update && \
    apt-get install -y --no-install-recommends espeak-ng curl libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1. 安装基础依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. 根据构建参数安装对应的 Torch 版本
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

# 3. 构建时版本检查
RUN python -c "import torch; print('TORCH =', torch.__version__, 'CUDA =', torch.cuda.is_available())" \
    || echo ">>> torch import check failed (see logs above), continuing build"

# 4. 预装 spacy 模型
RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

# 5. 创建非 root 用户，并创建应用所需目录
RUN useradd -m -u 1000 appuser && \
    mkdir -p /app/data && \
    chown -R appuser:appuser /app

# 6. 核心修改：将模型直接复制到 /app/models 目录下（不再放 .cache 里）
COPY --from=model_downloader --chown=appuser:appuser /models/Kokoro-82M /app/models/Kokoro-82M

# 7. 切换用户与环境变量
USER appuser
ENV HOME=/home/appuser
# 强制离线模式，防止代码意外访问 HuggingFace
ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1

# 8. 复制源代码
COPY --chown=appuser:appuser . .

EXPOSE 8080

# 9. 健康检查
HEALTHCHECK --interval=10s --timeout=5s --retries=3 --start-period=30s \
    CMD curl -f http://127.0.0.1:8080/health || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]