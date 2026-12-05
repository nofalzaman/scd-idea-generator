import threading

from scripts import concurrent_inference_probe as probe


def test_two_owners_overlap_and_both_sessions_are_closed(monkeypatch):
    lock, overlap = threading.Lock(), threading.Barrier(2)

    class Store:
        def __init__(self):
            self.owners = []
            self.closed = []

        def call(self, method, path, body=None, params=None):
            if path == "/auth/register":
                with lock:
                    owner = str(len(self.owners) + 1)
                    self.owners.append(owner)
                return {"user": {"id": owner}, "token": "secret-" + owner}
            if path.startswith("/profiles/"):
                return body
            if path == "/runs":
                return {"run_id": body["user_id"]}
            if method == "GET":
                return {"status": "SUCCEEDED", "result": {"verdict": "INSUFFICIENT_EVIDENCE"}}
            if path == "/auth/logout":
                self.closed.append(body["token"])

    class Flow:
        def __init__(self, *args, **kwargs):
            self.observer = args[3]

        def execute(self, run):
            overlap.wait(timeout=3)
            for role in probe.ROLES:
                self.observer.rows.append({"role": role, "status": 200, "error": False})

    monkeypatch.setattr(probe, "ValidateWorkflow", Flow)
    monkeypatch.setattr(probe, "NativeValidators", lambda observer: observer)
    store = Store()
    rows = probe.execute_pair({"store": store, "scorer": object(), "kb": object(), "verdict": object()})
    assert len(set(store.owners)) == 2
    assert set(store.closed) == {"secret-1", "secret-2"}
    assert all(r["all_roles_valid"] and r["session_logged_out"] for r in rows)
    assert "secret" not in str(rows)


def test_failure_output_does_not_expose_private_errors(monkeypatch):
    def fail(*args):
        raise RuntimeError("private-token-and-profile")

    monkeypatch.setattr(probe, "student", fail)
    rows = probe.execute_pair({})
    assert all(r["diagnostic_error"] and not r["all_roles_valid"] for r in rows)
    assert "private" not in str(rows)
