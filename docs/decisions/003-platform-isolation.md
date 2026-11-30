# ADR 003: Isolated Calico cluster and closed service network

Status: Accepted for implementation, pending student review.

Context: The laptop has other projects. This application must demonstrate that only its controlled tool layer
can reach the internet, while maintaining a reproducible local deployment.

Options: Reuse an existing namespace/cluster with unknown CNI behavior; create an isolated enforcing cluster.

Decision: Use the separate `scd-idea-generator` minikube profile with Calico and namespace `idea-validator`.
Apply default-deny ingress/egress, allow kube-DNS and only explicit service-to-service edges. The first phase
has no public-egress module; M5's constrained external edge will be added with its actual connectors. UI, model
and workflow pods must not inherit that egress edge. Docker image pulls occur at the node, outside pod policy.

Versioned verdict configuration is generated directly from its single JSON source through the root
kustomization; config hashes update Deployment references. Secret values are generated locally, ignored by Git
and supplied to kubectl via stdin. Only the store receives DB credentials; only Redis clients receive its URL.

Costs: Additional local cluster resources. Initial requests/limits are explicitly provisional until measured.
Phase-one fixture mode verifies the transport/deployment contract; it cannot establish model or market quality.

AI use: Codex wrote manifests and scripts under Nofal's account. Actual cluster results must be recorded separately.
