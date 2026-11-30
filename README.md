# Idea Generator with Go / No-Go

CS4032 semester project by Aoun Muhammad (24I-3065) and Nofal (24I-3117).

Integration baseline: pending.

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
