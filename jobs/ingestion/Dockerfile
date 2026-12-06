FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
WORKDIR /build
COPY requirements/common.txt requirements/ingestion.txt ./requirements/
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements/ingestion.txt

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /wheels /wheels
COPY requirements/common.txt requirements/ingestion.txt ./requirements/
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements/ingestion.txt && rm -rf /wheels
COPY shared/ ./shared/
COPY jobs/ ./jobs/
COPY config/ ./config/
COPY data/snapshots/ ./data/snapshots/
USER 10001:10001
CMD ["python", "-m", "jobs.ingestion.run"]
