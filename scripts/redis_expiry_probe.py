"""Bounded RedisCache expiry verification inside the fixed project supervisor pod."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

REMOTE = r"""
import hashlib, json, os, secrets, time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from services.orchestrator.cache import RedisCache
import services.orchestrator.cache as module
url = os.environ['REDIS_URL']
parsed = urlsplit(url)
allowed = ('redis', 'redis.idea-validator', 'redis.idea-validator.svc',
           'redis.idea-validator.svc.cluster.local')
if parsed.hostname not in allowed or parsed.port not in (None, 6379):
    raise RuntimeError('Unexpected project Redis endpoint')
cache = RedisCache(url)
nonce = secrets.token_hex(24)
short = 'idea-validator:diagnostic:expiry:' + nonce
control = 'idea-validator:diagnostic:control:' + nonce
value = {'synthetic': True, 'purpose': 'isolated Redis TTL verification', 'nonce': nonce}
started = datetime.now(UTC).isoformat()
if cache.client.exists(short, control):
    cache.client.close()
    raise RuntimeError('Diagnostic key collision')
try:
    cache.put(short, value, 2)
    cache.put(control, value, 30)
    ttl = cache.client.pttl(short)
    if cache.get(short) != value or cache.get(control) != value or not 0 < ttl <= 2000:
        raise RuntimeError('Initial cache hit or TTL invariant failed')
    began = time.monotonic()
    while cache.client.exists(short) and time.monotonic() - began < 8:
        time.sleep(0.1)
    elapsed = time.monotonic() - began
    expired = cache.get(short) is None and cache.client.pttl(short) == -2
    survived = cache.get(control) == value and cache.client.pttl(control) > 0
    if not expired or not survived:
        raise RuntimeError('Expiry/control invariant failed')
    adapter_digest = hashlib.sha256(Path(module.__file__).read_text().encode()).hexdigest()
    proof = {'started_at': started, 'completed_at': datetime.now(UTC).isoformat(),
             'short_ttl_seconds': 2, 'control_ttl_seconds': 30,
             'observed_initial_pttl_ms': ttl, 'poll_elapsed_seconds': elapsed,
             'hit_before_expiry': True, 'miss_after_expiry': expired,
             'control_survived': survived, 'keys_created': 2,
             'adapter_sha256_lf': adapter_digest,
             'redis_version': cache.client.info('server')['redis_version']}
finally:
    cache.client.delete(short, control)
    cache.client.close()
check = RedisCache(url)
try:
    if check.client.exists(short, control):
        raise RuntimeError('Diagnostic cleanup failed')
finally:
    check.client.close()
proof['diagnostic_keys_absent_after_cleanup'] = True
print(json.dumps(proof))
"""


def run(args: list[str]) -> str:
    result = subprocess.run(args, text=True, capture_output=True, check=False, timeout=30)
    if result.returncode:
        raise RuntimeError("Project Redis diagnostic command failed; raw output not published")
    return result.stdout


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    repo, root = Path(__file__).resolve().parents[1], args.out.resolve()
    if Path.cwd().resolve() != repo or not root.is_relative_to((repo / "outputs").resolve()):
        raise ValueError("Run from the project root and choose a new ignored outputs directory")
    if run(
        ["git", "status", "--porcelain", "--untracked-files=no", "--", "services", "shared", "scripts"]
    ).strip():
        raise ValueError("Diagnostic source must be clean and committed")
    root.mkdir(parents=True, exist_ok=False)
    commit = run(["git", "rev-parse", "HEAD"]).strip()
    prefix = ["kubectl", "--context", "scd-idea-generator", "-n", "idea-validator"]
    before = json.loads(run([*prefix, "get", "deployment", "orchestrator", "-o", "json"]))
    image = before["spec"]["template"]["spec"]["containers"][0]["image"]
    proof = json.loads(run([*prefix, "exec", "deployment/orchestrator", "--", "python", "-c", REMOTE]))
    after = json.loads(run([*prefix, "get", "deployment", "orchestrator", "-o", "json"]))
    if after["metadata"]["generation"] != before["metadata"]["generation"]:
        raise RuntimeError("Supervisor changed during diagnostic; do not accept identity")
    adapter = repo / "services/orchestrator/cache.py"
    digest = hashlib.sha256(adapter.read_text(encoding="utf-8").replace("\r\n", "\n").encode()).hexdigest()
    if digest != proof["adapter_sha256_lf"]:
        raise RuntimeError("Deployed RedisCache adapter differs from captured source")
    proof.update(
        source_commit=commit,
        deployed_image=image,
        scope="Actual project RedisCache hit/TTL expiry/control/cleanup; not workflow quality or load",
        model_calls=0,
        hosted_calls=0,
    )
    (root / "summary.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(proof))


if __name__ == "__main__":
    main()
