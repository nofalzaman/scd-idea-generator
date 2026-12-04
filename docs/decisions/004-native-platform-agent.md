# ADR 004: Container controller, native laptop platform agent

Status: implemented; actual agent probe passed on 4 December 2026.

Docker Desktop, minikube and the supported Windows toolchain live on Nofal's laptop. A containerized Jenkins controller satisfies the guide while a native agent preserves these tools and credentials. Running shell builds in the Linux controller would break Windows commands and require host Docker privileges.

Use a pinned loopback controller with zero executors and no Docker socket. One authenticated WebSocket Windows agent labelled nofal-laptop builds and operates the cluster. Only the minified project context is installed as a Jenkins secret-file credential and bound during deploy/smoke. Source-SHA authorization and disabled publish/deploy defaults remain.

The agent deliberately retains Nofal's Docker/minikube access; it is not an unprivileged host account. Only the team's reviewed jobs belong on it. Accounts, agent secrets and controller data remain under ignored outputs. Original native-controller history is retained. The real probe verifies tools, readiness and credential cleanup. Main-SHA publication/deployment remains separate acceptance work.
