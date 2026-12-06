FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
WORKDIR /build
COPY requirements/common.txt requirements/tools.txt ./requirements/
RUN --mount=type=cache,target=/root/.cache/pip pip wheel --wheel-dir /wheels -r requirements/tools.txt

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN useradd --create-home --uid 10001 app && mkdir /data && chown app:app /data
WORKDIR /app
COPY --from=build /wheels /wheels
COPY requirements/common.txt requirements/tools.txt ./requirements/
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements/tools.txt && rm -rf /wheels
COPY shared/ ./shared/
COPY services/ ./services/
COPY config/ ./config/
COPY rubrics/ ./rubrics/
COPY data/fixtures/ ./data/fixtures/
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "services.tools.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
