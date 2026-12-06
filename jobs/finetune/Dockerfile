ARG TRAINING_BASE=pytorch/pytorch:2.11.0-cuda12.8-cudnn9-runtime@sha256:eee11b3b3872a8c838e35ef48f08b2d5def2080902c7f666831310ca1a0ef2be
FROM ${TRAINING_BASE} AS build
ARG TORCH_VERSION=2.11.0+cu128
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cu128
WORKDIR /build
COPY training/requirements.txt ./requirements.txt
COPY training/runtime-security.txt ./runtime-security.txt
RUN python -m pip install --no-cache-dir --break-system-packages -r runtime-security.txt
# The GPU base supplies Torch/CUDA. Copy only the additional environment into runtime.
# CI selects the pinned slim base and CPU Torch instead of downloading GPU layers.
RUN python -m venv --without-pip --system-site-packages /opt/training-env
RUN --mount=type=cache,target=/root/.cache/pip /opt/training-env/bin/python -m pip install --extra-index-url "$TORCH_INDEX_URL" "torch==$TORCH_VERSION" -r requirements.txt

FROM ${TRAINING_BASE}
ENV PATH=/opt/training-env/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false HF_HOME=/tmp/hf TORCH_HOME=/tmp/torch
COPY training/runtime-security.txt /tmp/runtime-security.txt
# Keep binary-wheel training; omit inherited development headers and unused uv installers.
RUN if dpkg-query -W -f='${Status}' linux-libc-dev 2>/dev/null | grep -q 'install ok installed'; then apt-get purge -y linux-libc-dev; fi && python -m pip install --no-cache-dir --break-system-packages -r /tmp/runtime-security.txt && python -m pip uninstall --yes --break-system-packages uv spin && rm -f /usr/local/bin/uv /usr/local/bin/uvx /tmp/runtime-security.txt && useradd --create-home --uid 10001 app && mkdir -p /data/training && chown -R app:app /data
WORKDIR /app
COPY --from=build /opt/training-env /opt/training-env
COPY training/ ./training/
COPY eval/scoring/training-labelled.manifest.json eval/scoring/training-labelled.jsonl eval/scoring/train-chat.jsonl eval/scoring/validation-chat.jsonl eval/scoring/human-held-out.jsonl ./eval/scoring/
ARG VCS_REF
ENV SOURCE_COMMIT=$VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
USER 10001:10001
ENTRYPOINT ["python", "-m", "training.train_lora"]
