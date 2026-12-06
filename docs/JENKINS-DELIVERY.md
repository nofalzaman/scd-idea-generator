# Laptop Jenkins delivery

The delivery pipeline runs on the nofal-laptop Windows node because Docker Desktop, minikube, Ollama and the registry login belong to Nofal's laptop. Jenkinsfile runs application checks, the measured human retrieval baseline and per-module image builds. Publishing and deployment are explicit parameters. Deploy and smoke require HEAD to equal the current remote main SHA; a branch preview can build without promoting dev. Images use nofalz/scd-idea-generator-MODULE:FULL_SHA, retain an OCI source-revision label and are verified before publishing. Existing GitHub required scans remain a separate merge requirement.

The delivery helper rejects dirty or changed source, altered image plans, missing modules, old image labels, unresolved image placeholders and stale/incomplete rollouts. It targets only the scd-idea-generator context and idea-validator namespace. Database/registry/service credentials are not accepted as command-line values or written to the plan. The registry login is provided by Docker Desktop. Required Kubernetes Secrets must already exist. The smoke verifies every service deployment's planned image/readiness and the real-mode gateway endpoint; it is not full U1-U10 or model-quality acceptance.

Jenkinsfile.nightly schedules native tests, both installed local models against their frozen experimental baselines, and retrieval regression checks. Each build uses a new output directory; it cannot pass by reusing a previous night’s model responses. Identity changes, missing rows and drops in validity, coverage, within-one agreement or correct abstention fail regression. This checks for deterioration against a known limited baseline; it is not release acceptance. It makes no hosted-model request. Recurring Gemini comparison is not enabled. The schedule should track the intended dev/main job after integration.

The isolated local Jenkins runtime is under ignored outputs/jenkins-runtime. Its HTTP listener is 127.0.0.1:18080, with login required and remote agent TCP disabled. A generated local account is stored privately at outputs/jenkins-runtime/home/local-account.json; open that local file to sign in, and never commit or paste it. Portable Java/Jenkins downloads were checksum-verified. This is a project demonstration instance, not a production Jenkins installation.

Use `python -m scripts.jenkins_local lint`, then configure the SCD-prefixed job with `--branch BRANCH --pipeline Jenkinsfile`. Start a build without publish/deploy for branch verification. Enabling --deploy on a non-main commit must fail authorization. After the fully verified release PR is merged, configure main and enable both --publish and --deploy for the actual release. A configured pipeline is not proof of successful execution; preserve actual build results and screenshots separately.

Native builds explicitly select Python 3.12 through the Windows py launcher and use .venv-jenkins312. They must not inherit an arbitrary system Python. The local controller must start with process-local GIT_CONFIG_COUNT/KEY/VALUE overrides removed: an inherited empty Git config value caused the first checkout failure. Remove only child-process overrides, not the user's saved Git configuration. The initial failed run is retained; a preview stopped during the unintended Python 3.14 download is recorded as aborted, not a failed application check.

All tracked text checks out as LF through .gitattributes. The Checkout stage compares tracked UI files with their exact HEAD blobs and restores LF bytes only when the sole difference is CRLF conversion. Other source differences fail the job. Ignored virtual environments and build evidence are retained. This fixes the real frontend-format failure without relaxing Prettier checks.

## Actual preview evidence â€” 4 December 2026

Build 7 passed on source `6845b366021dcebcd8fb9c958a596543bde879fe`: Python validation, 15 UI tests, the pinned human-query retrieval baseline and all 15 SHA-tagged module image builds. Publishing, deployment and smoke were disabled and skipped. Build 8 intentionally requested deployment from that feature branch and failed at authorization with `Deployment requires the exact current origin/main commit`; no image publication or deployment followed. The JSON evidence records actual local run URLs, durations and console hashes. These localhost links work only while this laptop's Jenkins instance is running.

Manual screenshots: sign in at http://127.0.0.1:18080, open **scd-delivery â†’ 7**, and capture the successful stage view including the skipped release stages. Open **8 â†’ Console Output** and capture the exact main-commit rejection and failed result. A successful main release screenshot remains pending; the branch preview does not satisfy that requirement.


## Container controller and native Windows agent

The controller now runs in the pinned Jenkins 2.580.2 LTS JDK21 container on 127.0.0.1:18080. It has zero executors, no Docker socket mount and no anonymous API read. Nofal's hidden Windows WebSocket agent owns the single nofal-laptop executor, Docker Desktop and minikube. New agent processes strip provider keys and inherited Git overrides. A core-only startup hook locks access before reading the private account; plugin-dependent agent setup is separate.

The original native controller home remains a backup. Completed build history was copied, not recreated. Actual scd-agent-smoke run 1 passed native tools and read-only access to all 15 ready deployments using Jenkins secret-file credential scd-kubeconfig. Its temporary credential file was cleaned up. See docs/evidence/jenkins/container-agent-smoke.json. This is not main-release deployment evidence.

Fresh private setup from the repository root:

```powershell
python -m scripts.prepare_jenkins --home outputs/controller-home
$env:SCD_JENKINS_HOME = (Resolve-Path outputs/controller-home).Path
$env:SCD_AGENT_ROOT = Join-Path (Get-Location) 'outputs\native-agent'
docker compose -f compose.jenkins.yaml up -d
```

The helper installs the exact 67-plugin set and generates a strong local account only if none exists. Read outputs/controller-home/local-account.json locally to sign in; never paste or commit it. The migrated instance retains its original private account. Java 21 is required. Start the native agent with --runtime pointing to the existing verified private Java/account directory, or supply --java and --account-file for a fresh setup:

```powershell
python -m scripts.jenkins_agent --runtime PATH_TO_PRIVATE_RUNTIME --agent-root outputs/native-agent --account-file outputs/controller-home/local-account.json --java PATH_TO_JAVA_21_EXE
python -m scripts.jenkins_kubeconfig --runtime PATH_TO_PRIVATE_RUNTIME
```

The credential helper minifies/flattens only the scd-idea-generator context and uploads it to authenticated loopback Jenkins. It refuses unrelated contexts, nonlocal endpoints and silent replacement. Deployment/smoke bind the temporary file with withCredentials. Failed process lookup preserves the agent PID record; a verified stale record can be replaced without touching another process. Restart the native agent after Windows restarts.

For screenshots open /computer/ and capture controller 0 executors plus online nofal-laptop 1 executor. Open scd-agent-smoke / 1 for the managed-credential check. Capture the completed delivery preview and final main release separately.

Actual container-controller delivery preview **9** passed application/retrieval checks and all **16** module image builds on `684a557de10579770447e5a785d4c85632b4ec33`. Publishing, deployment and release smoke were disabled and skipped. Evidence: `docs/evidence/jenkins/container-preview-9.json`. Capture **scd-delivery / 9** for the current container-controller preview; retain runs 7 and 8 as earlier success/fail evidence.

Actual container-controller nightly **2** passed on `b46ca74efd383dbf57372e67700896aeee718ce7` in **668.971 seconds**: **300 tests**, zero failures/errors/skips, both frozen local-model regressions, and the human retrieval baseline. Reports: `docs/evidence/jenkins/nightly-2.json` and its base/tuned regression files. This retains the limited baseline rather than establishing model quality or final release acceptance. Screenshot: **scd-nightly / 2**, successful stages and test summary; keep model regression limitations visible.

## Submission evaluation, 6 December 2026

A fresh restricted evaluation Job `model-eval-submission-20261206-7355165` completed 1/1 on the local `scd-idea-generator` cluster. It used the clean integrated dev image `scd/evaluation:7355165cdc4c9461551df9b91154ce401a85e72b` and both actual base/tuned regression checks passed. The complete parsed result and timestamps are in `docs/evidence/release/kubernetes-evaluation-20261206.json`. This is pre-release model evidence, not proof of final main-SHA delivery. No hosted generation was used.

## Initial main publication and packaging correction

Reviewed PR #172 promoted main 9900bbc. Delivery 10 passed 430 Python tests, UI/retrieval checks, all 17 builds and the critical GPU-training scan, then was intentionally stopped during its slow first CUDA-layer upload. Only one completed push receipt was recorded; deploy and smoke did not run. The 11.78 GB uncompressed training image installed the whole CUDA stack in a new application layer. See docs/evidence/jenkins/delivery-10-aborted.json.

The replacement packaging pins the official PyTorch 2.11.0 / CUDA 12.8 runtime digest, adds only project packages in a system-site-packages virtualenv, and retains a pinned slim/CPU CI variant. This changes packaging, not training data, algorithm or model settings. Actual GPU preflight, scan and upstream layer reuse must pass before accepting the replacement. Final receipts and report are exported as tagged assets rather than repeatedly changing the deployed SHA to attach its own evidence.

Actual default GPU image validation is recorded in docs/evidence/jenkins/shared-gpu-runtime-validation.json: non-root UID 10001, offline aligned BF16 NF4/LoRA forward/backward on the RTX 5060 laptop GPU, clean pip dependency check, dataset preflight with the existing coverage limitation, and critical scan exit 0. Initial GPU build lacked ensurepip; bootstrap now uses inherited pip. The upstream candidate was rejected for 125 critical findings in development headers, certificate/Pillow packages and uv binaries; runtime cleanup/security pins removed the findings without suppressions. This validates packaging and a small real GPU kernel path, not a repeat of full fine-tuning or a promotion of experimental weights. Registry reuse is now verified by the publication receipt.

Before the first publication, OCI server-side mounting registered the six pinned public parent-layer references in the project repository (4,261,679,795 bytes); the credential was used only with Docker Hub and was never recorded. The automatic first push had not reused the upstream references. After this one-time repository bootstrap, the push was intentionally restarted and completed in 5.985 seconds; anonymous manifest retrieval returned HTTP200. Final main-SHA pushes reuse these persistent references. Receipts: shared-gpu-upstream-mount.json and shared-gpu-publication.json in docs/evidence/jenkins. A new registry namespace must initialize its parent-layer cache or allow time for the initial large upload; total image size is not claimed to have shrunk.
