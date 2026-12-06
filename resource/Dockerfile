FROM python:3.11-slim-bookworm AS model_downloader

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
    --index-url https://download.pytorch.org/whl/cpu

RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

ENV HF_ENDPOINT=https://huggingface.co
RUN pip install --no-cache-dir huggingface_hub && \
    python -c "\
from huggingface_hub import snapshot_download; \
snapshot_download(repo_id='hexgrad/Kokoro-82M', local_dir='/models/Kokoro-82M')"

FROM python:3.11-slim-bookworm

RUN apt-get update && \
    apt-get install -y --no-install-recommends espeak-ng curl libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ARG TARGET_DEVICE=cpu
RUN if [ "$TARGET_DEVICE" = "gpu" ]; then \
        pip install --no-cache-dir --force-reinstall torch==2.6.0+cu118 \
            --index-url https://download.pytorch.org/whl/cu118 ; \
    else \
        pip install --no-cache-dir --force-reinstall torch==2.6.0+cpu \
            --index-url https://download.pytorch.org/whl/cpu ; \
    fi

RUN python -c "import torch; print('TORCH =', torch.__version__, 'CUDA =', torch.cuda.is_available())" \
    || echo ">>> torch import check failed, continuing build"

RUN pip install --no-cache-dir spacy && \
    pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl

RUN useradd -m -u 1000 appuser && \
    mkdir -p /app/data && \
    chown -R appuser:appuser /app

COPY --from=model_downloader --chown=appuser:appuser /models/Kokoro-82M /app/models/Kokoro-82M

USER appuser
ENV HOME=/home/appuser
ENV HF_HUB_OFFLINE=1
ENV TRANSFORMERS_OFFLINE=1
ENV KOKORO_MODEL_DIR=/app/models/Kokoro-82M

COPY --chown=appuser:appuser . .

EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]