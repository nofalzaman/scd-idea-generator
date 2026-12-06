# Local platform

This is the phase-one **fixture** path, not real idea validation. Every returned card carries `synthetic=true`.
The default real mode refuses to silently substitute fixture evidence. Full sources, agent behavior, UI and
model evaluation remain separate workstreams.

## Prerequisites

Docker Desktop running, kubectl, minikube and Python 3.12. Install the repository's `requirements-dev.txt` in an
isolated environment. Use a clean committed checkout: images are tagged by the full source commit SHA.

## Compose development

```powershell
python scripts/init_local.py
$env:IMAGE_TAG = git rev-parse HEAD
docker compose up --build --wait
python scripts/phase1_smoke.py --base-url http://127.0.0.1:18090 --out outputs/compose-smoke.json
```

The generated `.env` is ignored and never printed. Compose is a development environment; it does not claim
to enforce the Kubernetes egress policy. The gateway binds only the laptop loopback address. Its local HTTP
cookie setting is explicit; use secure cookies with HTTPS when exposing the application beyond the laptop.

## Kubernetes

Use the isolated profile; commands explicitly select it and leave other project contexts alone.

```powershell
minikube start -p scd-idea-generator --driver=docker --cni=calico --cpus=4 --memory=6144 --keep-context --addons=metrics-server,ingress
python scripts/build_images.py --context scd-idea-generator
python scripts/init_local.py --context scd-idea-generator
$tag = git rev-parse HEAD
python scripts/render_k8s.py --tag $tag --out outputs/phase1.yaml
kubectl --context scd-idea-generator apply -f outputs/phase1.yaml
kubectl --context scd-idea-generator -n idea-validator wait --for=condition=Available deployment --all --timeout=300s
kubectl --context scd-idea-generator -n idea-validator get pods
```

In one terminal, forward the only public API:

```powershell
kubectl --context scd-idea-generator -n idea-validator port-forward service/gateway 18090:8000 --address 127.0.0.1
```

Then run the same smoke command in another terminal. It creates a temporary synthetic account, saves a
profile, validates the wired fixture and checks GO/70.5. Reducing available effort to 20 person-hours must
produce NO-GO with an 80-hour gap. Output excludes passwords and session tokens.

The root kustomization reads the single `config/verdict-v1.json` source and mounts its hashed ConfigMap.
Postgres and Redis use PVCs. All application pods run non-root with dropped capabilities and read-only root
filesystems. Probes distinguish liveness/readiness. Resources are labelled provisional until measured.

## Required checks and evidence

`quality`: native tests, lint, formatting, strict types and schema drift. `images`: every discovered module
Dockerfile builds and its CRITICAL vulnerability scan passes. `manifests`: strict validation of the rendered,
SHA-tagged objects. Retrieval quality is added only when a measured, human-query baseline exists.

Record observed commands/results under `docs/evidence/platform/`; do not save `.env`, kubeconfig or Secret
manifests. Manual screenshots later need the healthy pods, actual rollout/rollback, enforcing egress test and
passing/failing pipelines. A namespace policy file alone is not evidence that egress is enforced.

## Observed phase-one result

On 2026-11-30, committed images `3923255b6b43ac11af052c15a786301301e13e3f` passed the same API smoke on Kubernetes (1.695 seconds) and Compose (1.604 seconds). Six pods were Ready without restarts, and all six Compose containers were healthy before the temporary Compose environment was stopped with volumes preserved. Hosted run [46393062424](https://github.com/nofalzaman/scd-idea-generator/actions/runs/46393062424) passed every current check. See `docs/evidence/platform/phase1-verification.json`. These are fixture transport checks, not real source or model-quality results.

## Deployed student interface

The UI is a separate non-root image. Compose exposes it only at `http://127.0.0.1:18091`.
For Kubernetes, after applying the SHA-tagged manifests, forward the UI:

```powershell
kubectl --context scd-idea-generator -n idea-validator port-forward service/ui 18092:8080 --address 127.0.0.1
```

Open `http://127.0.0.1:18092`. The browser uses `/api` on that same origin; Nginx forwards it
only to the gateway and preserves streaming events. The UI pod can reach the gateway and DNS,
not the data services or the public internet. The ingress route uses `idea-lab.local` when
local ingress networking and name resolution are configured. Do not expose plain HTTP beyond
this laptop; a remotely accessible deployment requires HTTPS and secure cookies.

Verify the proxied contract independently of the browser:

```powershell
python scripts/phase1_smoke.py --base-url http://127.0.0.1:18092/api --origin http://127.0.0.1:18092 --out outputs/ui-smoke.json
```

This is still fixture mode. A successful proxy smoke is not completion of the real agent workflows.
