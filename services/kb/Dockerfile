FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
WORKDIR /build
COPY requirements/common.txt requirements/kb.txt ./requirements/
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements/kb.txt
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements/kb.txt
COPY jobs/prepare_embedding.py ./prepare_embedding.py
RUN python prepare_embedding.py --output /models/bge && chmod -R a+rX /models

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 EMBED_MODEL_DIR=/models/bge FASTEMBED_CACHE_PATH=/tmp/fastembed
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /wheels /wheels
COPY requirements/common.txt requirements/kb.txt ./requirements/
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements/kb.txt && rm -rf /wheels
COPY --from=build /models /models
COPY shared/ ./shared/
COPY services/ ./services/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-c", "import onnxruntime; onnxruntime.disable_telemetry_events(); import uvicorn; uvicorn.run('services.kb.api:create_app', factory=True, host='0.0.0.0', port=8000)"]
