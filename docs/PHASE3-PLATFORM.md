# Phase 3 scoring platform

M9 validators and the M10 scorer each have an image, internal service and constrained pod. Four validators call the scorer; only the scorer can reach the laptop Ollama endpoint. Public internet egress remains confined to M5. The private model connection is not an internet source connector.

This laptop profile resolves host.minikube.internal to 192.168.65.254 (verified with minikube SSH). The scorer policy permits only that /32 address on TCP 11434, plus existing cluster DNS. A different host mapping requires changing that narrow destination and checking it again; do not broaden the policy. The laptop must have the existing llama3.2:3b base model available. No model weights or credentials are committed. Model inference uses laptop resources outside the pod; pod resource samples do not measure total model GPU/RAM usage.

Kubernetes runtime settings select real workflows. The reviewed UI labels them experimental and shows true source evidence/abstentions. This is not a fine-tuned/calibrated release. Runtime readiness requires the real KB and registered model; missing dependencies cannot silently substitute fixtures. The initial empty KB must be ingested through kb-ingest first, as documented for Phase 2.

Compose now supports the same scorer/validators modules and defaults to real workflows. For an older existing .env that says fixture, set WORKFLOW_MODE=real explicitly for Compose; do not regenerate or replace retained-volume credentials. To reproduce historical Phase 1 fixture checks, explicitly select WORKFLOW_MODE=fixture. Local secrets initialization preserves existing files. The old phase1_smoke command is only for that deliberate fixture mode.

Pods use non-root users, read-only filesystems, dropped capabilities, bounded memory/CPU and internal authentication. Initial scorer/validators requests are 128Mi each, limits 384Mi each; these remain provisional until measured. The scorer limits concurrent requests to four and each attempt to ninety seconds, at most two attempts. A missing hosted provider is surfaced as fallback unavailable.

Actual deployment, private-host connectivity, failure/success handling and real gateway/UI-proxy results will be captured under docs/evidence/phase3. Do not infer execution from these manifests. Discover/critic, versioned caching and full U1-U10 release acceptance remain separate work.
