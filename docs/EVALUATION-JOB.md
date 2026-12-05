# Restricted Kubernetes model evaluation

The evaluation module has its own non-root, multistage, SHA-labelled image at jobs/evaluation/Dockerfile. It runs the installed Qwen base and tuned models sequentially on the frozen 60 reviewed inputs and compares each with its actual experimental baseline. Human score labels are used locally for metrics and are never included in model requests. No hosted API key is mounted and no Gemini request is made.

The CronJob template is suspended by default. A named Job can be launched after verification; each execution creates a new output directory on the evaluation-reports PVC and refuses to overwrite one. A provider/identity/input failure is retained as failed, and no absent model result is invented. The report always keeps release_ready=false: no-regression against a limited experimental baseline is not release acceptance. The supplied independent/reconciled whole-idea reviews are finalized by owner instruction on 6 December under declared rubric limitations; official M11 calibration is not established.

NetworkPolicy allows only private laptop Ollama TCP 11434; namespace DNS is permitted separately. There is no ingress rule, service-account token, public internet route or registry/API credential in the Pod. The container has a read-only root filesystem, a bounded temporary volume and a writable report PVC. Resource settings are initial bounds, not claimed measured load-test sizing.

From this repository, build the evaluation image using the exact clean commit SHA, load it into the scd-idea-generator minikube profile, then replace COMMIT_SHA in k8s/evaluation.yaml before applying it to idea-validator. Preview with --dry-run=server first. Use a new Job name for every run:

```powershell
kubectl --context scd-idea-generator -n idea-validator create job --from=cronjob/model-evaluation model-eval-YOUR_UNIQUE_RUN
kubectl --context scd-idea-generator -n idea-validator get job model-eval-YOUR_UNIQUE_RUN
kubectl --context scd-idea-generator -n idea-validator logs job/model-eval-YOUR_UNIQUE_RUN --tail=90
```

Do not unsuspend automatic runs until the intended experiment is reviewed. The Jenkins nightly job separately runs real local models with a unique build-number output path, followed by the human-query retrieval baseline. Actual native Jenkins run 1 passed 283 tests, both local model regression checks and retrieval Recall@5=0.63333; its evidence is docs/evidence/jenkins/nightly-1.json. Its source is retained by the evidence/local-model-experiment-20261204 tag. The nightly job now tracks dev.

Manual screenshots: open local Jenkins â†’ scd-nightly â†’ 1 and capture successful stages and the regression report keeping release_ready=false visible. For the cluster Job capture the actual Complete status, followed by its final model regression summary. A pending/running Job is not completion evidence.

## Actual cluster execution — 4 December 2026

Job model-eval-20261204-4993c70 completed 1/1 in about 3 minutes 9 seconds using source image 4993c70cfa6e236c281ea23a0ce15c9a35c6a2f0. Both local model regressions matched their experimental baselines. A separate read-only Pod read the persisted evaluation report, and its public HTTPS attempt timed out. The temporary reader was then removed; the PVC and Job evidence remain. See docs/evidence/scoring/kubernetes-evaluation.json. The results still record release_ready=false.

## Nightly5 authentication test boundary failure

The actual merged-dev run5 completed with425 passing tests and1 failure out of426. Its rotating-cookie login-limit assertion used real wall-clock time and could cross the fixed-minute boundary, where the limiter resets. Aoun's test-only follow-up pins that test's limiter-module clock and separately verifies1259.999 ->1260 rollover; production limits and authentication behavior are unchanged. The failure is retained at docs/evidence/jenkins/nightly-5.json. Model/retrieval stages did not execute after the failure. Jenkins archived an older root retrieval.json from its persistent workspace; it is explicitly excluded from new-pass evidence.

## Actual nightly recovery — 6 December 2026

Retry6 reached a nested in-process fixture-client portal wait and was aborted after timed thread dumps; superseded diagnostic7 was stopped before a source checkout. Both statuses and exclusions are retained, not replaced by later success. Aoun's reviewed PR165 manages the four native service TestClient lifetimes with ExitStack; the two implicated tests passed five consecutive collections before full verification.

Actual diagnostic nightly8 succeeded in480.479 seconds with427 tests, zero failures/errors/skips, both strict local base/tuned regression checks and the human retrieval baseline. The exact source commit8a0460ab8128ac6938dede7048057050d9477c60 has the identical complete Git tree as integrated dev d5f2b1f (full commit/tree identity in docs/evidence/jenkins/nightly-8.json). Retrieval Recall@5 remains0.63333; covered fraction0.8. These are no-regression results, not sufficient model quality or final human acceptance.

All six archived files in run8 are under outputs/nightly/8/. Test XML, retrieval, both reports and both regression summaries are build-specific; no older root artifact is counted. The scheduled job was restored to dev after diagnostic checkout. No hosted API key, publication, deployment or main-release smoke was used by this nightly. Evidence includes sanitized abort summaries6/7 and success8 plus actual model/regression reports. Original failing5, prior successful4 and known model failures remain available. Source-owned scripts and public evidence contain no Jenkins account or model key.
