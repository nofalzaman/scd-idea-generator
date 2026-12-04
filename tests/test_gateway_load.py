import httpx
import pytest

from scripts.gateway_load import measure, validate


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/api",
        "http://localhost/api",
        "http://user@127.0.0.1/api",
        "http://127.0.0.1/api?key=x",
        "http://127.0.0.1/admin",
    ],
)
def test_load_refuses_remote_or_credential_urls(url):
    with pytest.raises(ValueError):
        validate(url, 10, 2)


def test_load_bounds_and_failed_reads_remain_in_latency_denominator():
    for count, workers in [(101, 1), (1, 6), (0, 1)]:
        with pytest.raises(ValueError):
            validate("http://127.0.0.1:18092/api", count, workers)
    validate("http://127.0.0.1:18092/api", 100, 5)
    with httpx.Client(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(lambda _: httpx.Response(429))
    ) as client:
        value = measure(client, 4, 2)
    assert value["statuses"] == {"429": 4} and not value["all_reads_valid"]
    assert value["latency_p95_seconds"] >= 0 and value["requests"] == 4
