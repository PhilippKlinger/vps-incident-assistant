import ssl

import httpx

from assistant.probe import ProbeResult, probe_allowed, probe_url, tls_context

HOSTS = ("app.example.com",)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _probe(handler, *, tls_days=lambda host: None, resolve=lambda host: ("203.0.113.7",)):
    with _client(handler) as client:
        return probe_url(
            "https://app.example.com/health", client=client, tls_days=tls_days, resolve=resolve
        )


def test_probe_502():
    def handler(request):
        return httpx.Response(
            502, headers={"Server": "Caddy", "X-Other": "no", "Retry-After": "30"}
        )

    result = _probe(handler, tls_days=lambda host: 9)

    assert result.status_code == 502
    assert result.error is None
    assert result.latency_ms is not None
    assert result.headers == {"server": "Caddy", "retry-after": "30"}
    assert result.tls_days_left == 9
    assert result.addresses == ("203.0.113.7",)


def test_probe_does_not_follow_a_redirect_to_a_foreign_host():
    requested = []

    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://evil.example/"})

    result = _probe(handler)

    assert result.status_code == 302
    assert requested == ["https://app.example.com/health"]


def test_probe_connection_refused():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    result = _probe(handler)

    assert result.error == "refused"
    assert result.status_code is None


def test_probe_tls_error():
    def handler(request):
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate has expired")

    assert _probe(handler).error == "tls"


def test_probe_tls_error_from_cause():
    def handler(request):
        error = httpx.ConnectError("connect failed")
        error.__cause__ = ssl.SSLError("bad cert")
        raise error

    assert _probe(handler).error == "tls"


def test_probe_timeout():
    def handler(request):
        raise httpx.ReadTimeout("too slow")

    assert _probe(handler).error == "timeout"


def test_probe_dns_failure():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200)

    result = _probe(handler, resolve=lambda host: ())

    assert result.error == "dns"
    assert calls == []
    assert result.tls_days_left is None


def test_probe_tls_days_failure_is_none():
    def boom(host):
        raise OSError("no route")

    result = _probe(lambda request: httpx.Response(200), tls_days=boom)

    assert result.status_code == 200
    assert result.tls_days_left is None


def test_probe_allowed_for_https_on_a_listed_host():
    assert probe_allowed("https://app.example.com/health", HOSTS)
    assert probe_allowed("HTTPS://App.Example.com:443/", HOSTS)


def test_probe_not_allowed_for_http():
    assert not probe_allowed("http://app.example.com/health", HOSTS)


def test_probe_not_allowed_for_a_foreign_host():
    for url in (
        "https://evil.example/health",
        "https://app.example.com.evil.example/",
        "https://app.example.com@evil.example/",
        "https://evil.example/?next=https://app.example.com/",
    ):
        assert not probe_allowed(url, HOSTS), url


def test_probe_not_allowed_for_internal_addresses():
    for url in (
        "https://localhost/",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://10.0.0.5/",
        "https://169.254.169.254/latest/meta-data/",
        "https://incident-assistant:8080/healthz",
    ):
        assert not probe_allowed(url, HOSTS), url


def test_probe_not_allowed_on_another_port():
    assert not probe_allowed("https://app.example.com:8443/", HOSTS)
    assert not probe_allowed("https://app.example.com:99999/", HOSTS)


def test_probe_not_allowed_with_credentials_in_the_url():
    for url in (
        "https://user:secret@app.example.com/health",
        "https://user@app.example.com/health",
        "https://@app.example.com/health",
    ):
        assert not probe_allowed(url, HOSTS), url


def test_probe_not_allowed_without_a_list_or_a_valid_url():
    assert not probe_allowed("https://app.example.com/", ())
    assert not probe_allowed("https://[::1", HOSTS)
    assert not probe_allowed("app.example.com", HOSTS)


def test_tls_context_requires_tls_1_2_and_verified_certificates():
    context = tls_context()

    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_fact_texts_hide_addresses():
    result = ProbeResult(
        status_code=502,
        error=None,
        latency_ms=120,
        headers={"server": "Caddy"},
        tls_days_left=9,
        addresses=("203.0.113.7", "203.0.113.8"),
    )

    texts = result.fact_texts()

    assert "HTTP 502 in 120 ms" in texts
    assert "Certificate expires in 9 days" in texts
    assert "DNS: 2 addresses" in texts
    assert "Header server: Caddy" in texts
    assert not any("203.0.113" in text for text in texts)


def test_fact_texts_for_errors():
    def result(error, addresses=("203.0.113.7",)):
        return ProbeResult(None, error, None, {}, None, addresses).fact_texts()

    assert "Connection refused" in result("refused")
    assert "Timed out after 10 s" in result("timeout")
    assert "TLS handshake failed" in result("tls")
    assert result("dns", ()) == ["DNS: no address"]
    assert "DNS: 1 address" in result("refused")
