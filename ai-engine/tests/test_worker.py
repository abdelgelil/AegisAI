from app.worker import _safe_audit_fields


def test_async_audit_payload_whitelists_metadata_only():
    payload = _safe_audit_fields({
        "request_id": "33333333-3333-4333-8333-333333333333",
        "requested_mode": "byok",
        "enforced_mode": "local",
        "auto_rerouted": True,
        "threat_category": "API_KEY_OR_SECRET",
        "model_used": "llama3.2",
        "provider_used": "test-provider",
        "faithfulness_score": 0.91,
        "latency_ms": 25.0,
        "prompt": "must not be queued",
        "context": "must not be queued",
        "provider_api_key": "must not be queued",
    })
    assert "prompt" not in payload
    assert "context" not in payload
    assert "provider_api_key" not in payload
    assert payload["faithfulness_score"] == 0.91


def test_worker_exposes_health_ping_task():
    from app.worker import ping

    assert ping.run() == "pong"
