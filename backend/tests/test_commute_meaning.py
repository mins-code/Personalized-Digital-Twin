"""Tests for geocode & routing_provider (OSRM + TomTom), commute webhook idempotency & opt-in/pause, and meaning_checker."""

from __future__ import annotations

import pytest
import requests

import meaning_checker
import routes_meaning
import routing_provider


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


# ── Geocoding & Routing Provider (OSRM + TomTom) ────────────────────────────

def test_geocode_photon_and_nominatim_fallback(monkeypatch):
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params, headers))
        assert headers and "User-Agent" in headers
        if "photon.komoot.io" in url:
            return _FakeResponse({
                "features": [
                    {
                        "geometry": {"coordinates": [-71.1038, 42.3655]},
                        "properties": {"name": "Central Square", "city": "Cambridge", "state": "MA"},
                    }
                ]
            })
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(routing_provider.requests, "get", fake_get)
    results = routing_provider.geocode_place("Central Square")
    assert len(results) == 1
    assert results[0]["provider"] == "photon"
    assert results[0]["lat"] == pytest.approx(42.3655)
    assert results[0]["lng"] == pytest.approx(-71.1038)

    # Now fail Photon and verify Nominatim fallback
    def fake_get_fallback(url, params=None, headers=None, timeout=None):
        assert headers and "User-Agent" in headers
        if "photon.komoot.io" in url:
            raise requests.Timeout("Photon timed out")
        if "nominatim.openstreetmap.org" in url:
            return _FakeResponse([
                {"display_name": "Cambridge, Massachusetts, USA", "lat": "42.3736", "lon": "-71.1097"}
            ])
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(routing_provider.requests, "get", fake_get_fallback)
    fallback_results = routing_provider.geocode_place("Cambridge")
    assert len(fallback_results) == 1
    assert fallback_results[0]["provider"] == "nominatim"
    assert fallback_results[0]["lat"] == pytest.approx(42.3736)


def test_routing_osrm_and_tomtom_adapter(monkeypatch):
    # 1. Default zero-key OSRM mode
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)

    def fake_osrm(url, params=None, headers=None, timeout=None):
        assert "router.project-osrm.org" in url
        # Verify lon,lat order
        assert "-71.1038,42.3655;-71.1054,42.3505" in url
        assert params == {"overview": "false"}
        return _FakeResponse({
            "code": "Ok",
            "routes": [{"duration": 1500.0, "distance": 6400.0}],
        })

    monkeypatch.setattr(routing_provider.requests, "get", fake_osrm)
    est = routing_provider.estimate_route(42.3655, -71.1038, 42.3505, -71.1054)
    assert est["provider"] == "osrm"
    assert est["traffic_aware"] is False
    assert est["expected_duration_min"] == 25.0
    assert est["distance_km"] == 6.4
    assert "fetched_at" in est and "route_metadata" in est

    # 2. Optional TomTom live-traffic adapter
    secret_key = "SUPER_SECRET_TOMTOM_KEY_999"
    monkeypatch.setenv("TOMTOM_API_KEY", secret_key)

    def fake_tomtom(url, params=None, headers=None, timeout=None):
        assert "api.tomtom.com/routing/1/calculateRoute" in url
        assert params["key"] == secret_key
        assert params["traffic"] == "true"
        assert params["departAt"] == "2026-04-10T08:15:00Z"
        return _FakeResponse({
            "routes": [{
                "summary": {
                    "travelTimeInSeconds": 1920,
                    "lengthInMeters": 6800,
                    "trafficDelayInSeconds": 360,
                }
            }]
        })

    monkeypatch.setattr(routing_provider.requests, "get", fake_tomtom)
    tt_est = routing_provider.estimate_route(
        42.3655, -71.1038, 42.3505, -71.1054, depart_at="2026-04-10T08:15:00Z"
    )
    assert tt_est["provider"] == "tomtom"
    assert tt_est["traffic_aware"] is True
    assert tt_est["expected_duration_min"] == 32.0
    assert tt_est["distance_km"] == 6.8
    assert tt_est["traffic_delay_min"] == 6.0
    assert secret_key not in str(tt_est)
    assert secret_key not in str(routing_provider.get_provider_info())

    # 3. Ensure secret is redacted if TomTom request errors
    def fake_tomtom_err(url, params=None, headers=None, timeout=None):
        raise RuntimeError(f"Connection failed for {url}?key={secret_key}")

    monkeypatch.setattr(routing_provider.requests, "get", fake_tomtom_err)
    with pytest.raises(routing_provider.RoutingProviderError) as exc_info:
        routing_provider.estimate_route(42.3655, -71.1038, 42.3505, -71.1054)
    assert secret_key not in str(exc_info.value)


# ── Commute Webhook Idempotency, Opt-in/Pause, and CRUD ────────────────────

def test_commute_webhook_opt_in_pause_idempotency_and_crud(auth_client, monkeypatch):
    def fake_osrm(url, params=None, headers=None, timeout=None):
        return _FakeResponse({
            "code": "Ok",
            "routes": [{"duration": 1200.0, "distance": 5200.0}],  # 20.0 min
        })

    monkeypatch.setattr(routing_provider.requests, "get", fake_osrm)

    # Save locations with opt-in OFF by default
    loc_resp = auth_client.post(
        "/api/commute/locations",
        json={
            "home_location": "Home",
            "home_lat": 42.3655,
            "home_lng": -71.1038,
            "college_location": "College",
            "college_lat": 42.3505,
            "college_lng": -71.1054,
            "commute_tracking_opt_in": False,
            "commute_paused": False,
        },
    )
    assert loc_resp.status_code == 200

    # Estimate endpoint works with saved coordinates
    est_resp = auth_client.post("/api/commute/estimate", json={"direction": "home_to_college"})
    assert est_resp.status_code == 200
    assert est_resp.get_json()["expected_duration_min"] == 20.0

    # Webhook rejected when opt-in is OFF
    blocked_off = auth_client.post(
        "/api/commute/event",
        json={
            "direction": "home_to_college",
            "departure_time": "2026-04-10T08:00:00Z",
            "arrival_time": "2026-04-10T08:30:00Z",
            "idempotency_key": "trip-1",
        },
    )
    assert blocked_off.status_code == 403
    assert blocked_off.get_json()["code"] == "tracking_disabled"

    # Enable opt-in, but set paused=True -> still blocked with 403
    auth_client.post("/api/commute/locations", json={"commute_tracking_opt_in": True, "commute_paused": True})
    blocked_paused = auth_client.post(
        "/api/commute/event",
        json={
            "direction": "home_to_college",
            "departure_time": "2026-04-10T08:00:00Z",
            "arrival_time": "2026-04-10T08:30:00Z",
            "idempotency_key": "trip-1",
        },
    )
    assert blocked_paused.status_code == 403
    assert blocked_paused.get_json()["code"] == "tracking_paused"

    # Unpause -> webhook creates derived trip using mocked OSRM expected_duration_min (20 min)
    auth_client.post("/api/commute/locations", json={"commute_paused": False})
    payload = {
        "direction": "home_to_college",
        "departure_time": "2026-04-10T08:00:00Z",
        "arrival_time": "2026-04-10T08:28:00Z",
        "confidence": 0.94,
        "idempotency_key": "trip-2026-04-10-am",
    }
    first = auth_client.post("/api/commute/event", json=payload)
    assert first.status_code == 201
    d1 = first.get_json()
    assert d1["duplicate"] is False
    assert d1["record"]["expected_duration_min"] == 20.0
    assert d1["record"]["actual_duration_min"] == 28.0
    assert d1["deviation_min"] == 8.0
    assert d1["record"]["provider"] == "osrm"

    # Re-sending exact same idempotency_key deduplicates cleanly
    second = auth_client.post("/api/commute/event", json=payload)
    assert second.status_code == 200
    d2 = second.get_json()
    assert d2["duplicate"] is True
    assert d2["record"]["id"] == d1["record"]["id"]
    assert len(auth_client.get("/api/commute").get_json()["records"]) == 1

    # Update commute record via PUT and verify deviation_min recomputes
    rec_id = d1["record"]["id"]
    upd = auth_client.put(
        f"/api/commute/{rec_id}",
        json={"expected_duration_min": 22.0, "actual_duration_min": 25.0},
    )
    assert upd.status_code == 200
    assert upd.get_json()["deviation_min"] == 3.0

    # Delete commute record
    dele = auth_client.delete(f"/api/commute/{rec_id}")
    assert dele.status_code == 200
    assert auth_client.get("/api/commute").get_json()["records"] == []


# ── Meaning-Preservation Checker ────────────────────────────────────────────

def test_meaning_checker_deterministic_rules_and_labels(monkeypatch):
    # Force deterministic offline path so test never depends on external HuggingFace downloads
    monkeypatch.setenv("MEANING_CHECKER_DISABLE_NLI", "1")

    # 1. Supported claim
    src_supported = [
        {"text": "The adult dose of ibuprofen is 200 mg every 6 hours, taken with food.", "page_number": 14}
    ]
    res_ok = meaning_checker.check_meaning_preservation(
        "The adult dose of ibuprofen is 200 mg every 6 hours with food.",
        src_supported,
    )
    assert res_ok["advisory_notice"]
    assert res_ok["overall_status"] == "supported"
    assert res_ok["summary_counts"]["supported"] >= 1
    assert res_ok["claims"][0]["label"] == "supported"
    assert res_ok["claims"][0]["source_page"] == 14

    # 2. Number & unit mismatch (10 mg vs 100 mg; 5% vs 50%)
    src_num = [
        {"text": "Administer 10 mg of the drug to reduce blood pressure by 5% within 2 hours.", "page_number": 22}
    ]
    res_num = meaning_checker.check_meaning_preservation(
        "Administer 100 mg of the drug to reduce blood pressure by 50% within 2 hours.",
        src_num,
    )
    assert res_num["overall_status"] == "contradicted"
    assert res_num["summary_counts"]["contradicted"] >= 1
    num_flag_types = {f["type"] for c in res_num["claims"] for f in c["flags"]}
    assert any("number" in t or "unit" in t for t in num_flag_types)

    # 3. Negation flip
    src_neg = [
        {"text": "Competitive inhibitors do not alter the maximum reaction velocity Vmax of an enzyme.", "page_number": 88}
    ]
    res_neg = meaning_checker.check_meaning_preservation(
        "Competitive inhibitors alter the maximum reaction velocity Vmax of an enzyme.",
        src_neg,
    )
    assert res_neg["overall_status"] == "contradicted"
    neg_flag_types = {f["type"] for c in res_neg["claims"] for f in c["flags"]}
    assert any("negation" in t or "polarity" in t for t in neg_flag_types)

    # 4. Condition / exception drop
    src_cond = [
        {"text": "Binary search achieves O(log n) lookup time only when the input array is sorted.", "page_number": 45}
    ]
    res_cond = meaning_checker.check_meaning_preservation(
        "Binary search always achieves O(log n) lookup time for any input array.",
        src_cond,
    )
    assert res_cond["overall_status"] in ("contradicted", "insufficiently_supported")
    cond_flag_types = {f["type"] for c in res_cond["claims"] for f in c["flags"]}
    assert any("condition" in t or "exception" in t or "scope" in t or "general" in t for t in cond_flag_types)

    # 5. Technical-term drift (introducing unrelated domain term absent from source)
    src_term = [
        {"text": "Cellular respiration converts glucose into ATP inside mitochondria.", "page_number": 102}
    ]
    res_term = meaning_checker.check_meaning_preservation(
        "Cellular respiration uses CRISPR-Cas9 ribozymes and chloroplasts to synthesize ATP.",
        src_term,
    )
    assert res_term["overall_status"] in ("contradicted", "insufficiently_supported")
    term_flag_types = {f["type"] for c in res_term["claims"] for f in c["flags"]}
    assert any("term" in t for t in term_flag_types)


def test_meaning_endpoints_check_and_revise(auth_client, monkeypatch):
    monkeypatch.setenv("MEANING_CHECKER_DISABLE_NLI", "1")
    passages = [
        {"text": "Penicillin inhibits bacterial cell wall synthesis at a concentration of 10 mg per liter.", "page_number": 7}
    ]

    check_resp = auth_client.post(
        "/api/check-meaning",
        json={
            "simplified_text": "Penicillin does not inhibit bacterial cell wall synthesis at 100 mg per liter.",
            "source_passages": passages,
        },
    )
    assert check_resp.status_code == 200
    check_data = check_resp.get_json()
    assert check_data["overall_status"] == "contradicted"
    assert check_data["summary_counts"]["contradicted"] >= 1

    # Mock Gemini revision response and verify revise-simplification re-checks cleanly
    monkeypatch.setattr(
        routes_meaning,
        "_generate_json",
        lambda prompt, schema: {
            "revised_text": "Penicillin inhibits bacterial cell wall synthesis at a concentration of 10 mg per liter.",
            "changes_summary": "Restored positive polarity and corrected 100 mg to 10 mg.",
        },
    )
    rev_resp = auth_client.post(
        "/api/revise-simplification",
        json={
            "simplified_text": "Penicillin does not inhibit bacterial cell wall synthesis at 100 mg per liter.",
            "source_passages": passages,
            "flagged_claims": check_data["claims"],
            "topic": "Antibiotics",
        },
    )
    assert rev_resp.status_code == 200
    rev_data = rev_resp.get_json()
    assert "10 mg" in rev_data["revised_text"]
    assert rev_data["check_result"]["overall_status"] == "supported"
