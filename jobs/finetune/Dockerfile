FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
ARG TORCH_VERSION=2.11.0+cu128
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cu128
WORKDIR /build
COPY training/requirements.txt ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip pip wheel --wheel-dir /wheels --extra-index-url "$TORCH_INDEX_URL" "torch==$TORCH_VERSION" -r requirements.txt

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false HF_HOME=/tmp/hf TORCH_HOME=/tmp/torch
RUN useradd --create-home --uid 10001 app && mkdir -p /data/training && chown -R app:app /data
WORKDIR /app
COPY training/requirements.txt ./training-requirements.txt
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels,readonly pip install --no-cache-dir --no-index --find-links=/wheels torch -r training-requirements.txt
COPY training/ ./training/
COPY eval/scoring/training-labelled.manifest.json eval/scoring/training-labelled.jsonl eval/scoring/train-chat.jsonl eval/scoring/validation-chat.jsonl eval/scoring/human-held-out.jsonl ./eval/scoring/
ARG VCS_REF
ENV SOURCE_COMMIT=$VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
USER 10001:10001
ENTRYPOINT ["python", "-m", "training.train_lora"]
