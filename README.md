# Idea Generator with Go / No-Go

CS4032 semester project by Aoun Muhammad (24I-3065) and Nofal (24I-3117).

Integration baseline: profile and verdict contracts and local platform verified.

An evidence-backed student project assistant with Discover and Validate workflows. Models supply six
dimension scores; deterministic code supplies GO, PIVOT, NO-GO or INSUFFICIENT_EVIDENCE. BORDERLINE
describes stability, not a fifth verdict.

## Development

Python 3.12 is required. From a clean checkout:

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
.venv/Scripts/python -m shared.export_schemas --check
.venv/Scripts/ruff check .
.venv/Scripts/mypy
```

Deployment target: a local Kubernetes namespace `idea-validator` with an enforcing CNI. Compose is for
development. Service and image commands are added as each implementation is verified; this initial
bootstrap is not a running product or a completed assignment.

## Implementation and evidence

- [Requirements and outstanding human checks](docs/REQUIREMENTS.md)
- [API contracts and ownership](docs/API.md)
- [AI involvement](docs/AI-USAGE.md)
- [Design decisions](docs/decisions/)

Aoun owns application, persistence, KB/analyst, deterministic verdicts and evaluation. Nofal owns agent
workflows, controlled source access, models and all Docker/Kubernetes/Jenkins work on this laptop.
Use issue-linked Conventional Commits and merge PRs into `dev`; promote to `main` only through the
reviewed release PR. Cross-account automated reviews are labelled AI-assisted, with human sign-off separate.

Never commit secrets, downloaded model weights, private source data or generated test results as measured evidence.
Synthetic fixtures are labelled. Human-written queries, hand-checked labels and signatures must come from the students.

## Student interface

The initial UI supports account sessions, editable profiles, Validate, cited verdict cards, retained event activity and owned history. During phase one, the deployed workflow is explicitly synthetic; it is not market research. See [local platform commands](docs/LOCAL-PLATFORM.md).

With the gateway forwarded to localhost:18090, run `npm ci` and `npm run dev` in `services/ui`, then open the printed local URL. The browser uses the runtime `/api` base through its proxy; no model/source key or internal service address goes into the client. `npm run lint`, `npm run generate:check`, `npm run build` and `npm test` validate the UI.

Discover, approvals, challenge, applied what-if version 2, comparisons and real model-backed evidence remain in their workstreams. Source data and human/model evaluation results are not substituted with the fixture.
