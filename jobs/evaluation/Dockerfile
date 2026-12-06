FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
WORKDIR /build
COPY requirements/common.txt requirements/evaluation.txt ./requirements/
RUN --mount=type=cache,target=/root/.cache/pip pip wheel --wheel-dir /wheels -r requirements/evaluation.txt

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
ENV SOURCE_COMMIT=$VCS_REF PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN useradd --create-home --uid 10001 app && mkdir -p /data/evaluation && chown -R app:app /data
WORKDIR /app
COPY --from=build /wheels /wheels
COPY requirements/common.txt requirements/evaluation.txt ./requirements/
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements/evaluation.txt && rm -rf /wheels
COPY shared/ ./shared/
COPY services/ ./services/
COPY jobs/ ./jobs/
COPY config/ ./config/
COPY rubrics/ ./rubrics/
COPY eval/scoring/human-held-out.jsonl ./eval/scoring/human-held-out.jsonl
COPY data/snapshots/public-cards.jsonl ./data/snapshots/public-cards.jsonl
COPY docs/evidence/scoring/local-lora/qwen-base-comparison.json docs/evidence/scoring/local-lora/qwen-tuned-comparison.json ./docs/evidence/scoring/local-lora/
USER 10001:10001
CMD ["python", "-m", "jobs.evaluation.run"]

COPY docs/evidence/scoring/budget-refresh-20261205/ ./docs/evidence/scoring/budget-refresh-20261205/
