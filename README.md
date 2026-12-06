# Idea Generator with Go / No-Go

CS4032 semester project by Aoun Muhammad (24I-3065) and Nofal (24I-3117).

Submission snapshot: student workflows, evidence retrieval, deterministic verdicts and the local platform are implemented; measured model-quality and acceptance limitations are recorded below.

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
development. The integrated `dev` branch has a running local deployment. Promote to `main` only
through a reviewed release PR; consult the tagged submission artifacts for final delivery status.

## Implementation and evidence

- [Requirements and outstanding human checks](docs/REQUIREMENTS.md)
- [API contracts and ownership](docs/API.md)
- [AI involvement](docs/AI-USAGE.md)
- [Design decisions](docs/decisions/)

Aoun owns application, persistence, KB/analyst, deterministic verdicts and evaluation. Nofal owns agent
workflows, controlled source access, models and all Docker/Kubernetes/Jenkins work on this laptop.
Use issue-linked Conventional Commits and merge PRs into `dev`; promote to `main` only through the
reviewed release PR. Cross-account automated reviews are labelled AI-assisted, with human sign-off separate.

Never commit secrets, downloaded model weights or private source data. Never present synthetic fixtures as measured evidence.
Synthetic fixtures are labelled. Human-written queries, hand-checked labels and signatures must come from the students.

## Student interface

The UI supports account sessions, editable profiles, Validate and Discover, approval/clarification decisions, cited verdict cards, challenge, applied what-if versions, six-dimension comparisons and owned history. Actual missing-evidence and cache/challenge screenshots are retained. See [local platform commands](docs/LOCAL-PLATFORM.md).

With the gateway forwarded to localhost:18090, run `npm ci` and `npm run dev` in `services/ui`, then open the printed local URL. The browser uses the runtime `/api` base through its proxy; no model/source key or internal service address goes into the client. `npm run lint`, `npm run generate:check`, `npm run build` and `npm test` validate the UI.

## Current evaluation and release status

The public corpus contains more than 1,500 deduplicated cards from three sources, and retrieval is checked against 20 student-supplied questions. Nofal completed a real two-epoch Qwen2.5-1.5B QLoRA experiment with 300 AI-labelled dimension examples, keeping all 60 reviewed scoring rows separate. Both base and tuned models were imported into Ollama; an isolated M10 container served the tuned model and could not reach public HTTPS.

[The actual three-model results](docs/LOCAL-FINETUNING.md) are mixed: tuning improved output validity and numeric coverage but worsened correct abstention. Training score-level coverage is incomplete. The experiment is **not release-ready**, and the student-facing default model has not been replaced. Useful Discover recommendations and some full acceptance scenarios remain unverified.

[Jenkins delivery](docs/JENKINS-DELIVERY.md) retains the passing 16-image preview, actual non-main deployment rejection, and aborted first 17-image publication attempt. Shared pinned upstream GPU layers address the large first-upload bottleneck. Final publishing, deployment and smoke results are recorded against their exact main SHA in the submission artifacts; a preview or aborted run is not a release pass. The [supplied whole-idea verdict packet](docs/VERDICT-REVIEW.md) was finalized unchanged by the owner on 6 December, with the two-comparator/official-M11 mismatch declared as a limitation. All twelve independent/reconciled decisions and actual limited-scope matrices are available; official rubric calibration is not claimed and replacement reviews are not requested. These verdicts remain separate from the completed sixty dimension reviews.

## Submission artifacts

The canonical report and SHA-bound delivery receipts are assembled after verification in the [6 December submission snapshot](https://github.com/nofalzaman/scd-idea-generator/releases/tag/submission-20261206). Source-tree DRAFT PDFs preserve earlier measurements; use the tagged artifacts for final delivery status. Scientific/acceptance limitations and unsigned contribution spaces remain explicit. The snapshot is a prerelease, not a claim that all model-quality and user-acceptance requirements passed.
