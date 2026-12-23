import io
import json
import os
import urllib.error

from tools import check_gemini_keys as check


class Response:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, *_args):
        return self.data


def test_catalog_uses_header_and_reports_known_models():
    def opener(request, timeout):
        assert "secret-value" not in request.full_url
        assert request.get_header("X-goog-api-key") == "secret-value"
        assert timeout == 20
        return Response({"models": [{"name": "models/gemini-3.5-flash-lite",
                                     "supportedGenerationMethods": ["generateContent"]}]})

    assert check.check_key("secret-value", opener) == ("ok", {"gemini-3.5-flash-lite"})


def test_errors_do_not_disclose_key_or_response(capsys, monkeypatch):
    # Un calculator cu toate cheile setate nu are nicio cheie lipsa; testul isi face singur mediul.
    for nume in [n for n in os.environ if n.startswith("GEMINI_API_KEY")]:
        monkeypatch.delenv(nume)
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    monkeypatch.setattr(check, "check_key", lambda key: ("http_403", set()) if key else ("missing", set()))
    check.main()
    output = capsys.readouterr().out
    assert "secret-value" not in output
    assert "catalog=http_403" in output
    assert "catalog=missing" in output


def test_http_error_details_not_returned():
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "secret-value", {}, io.BytesIO(b"secret-value"))

    assert check.check_key("secret-value", opener) == ("http_403", set())


def test_baseline_25_is_in_catalog_check():
    assert "gemini-2.5-flash" in check.MODELS


def test_model_legend_matches_catalog_order(monkeypatch, capsys):
    monkeypatch.setattr(check, "MODELS", ("model-b", "model-a"))
    monkeypatch.setattr(check, "check_key", lambda key: ("ok", {"model-a"}))
    check.main()
    output = capsys.readouterr().out
    assert "modele 1=nu, 2=da" in output
    assert "1=model-b; 2=model-a" in output


def test_new_models_listed_and_only_matching_ones_probed(monkeypatch, capsys):
    catalog = {
        "gemini-3.8-flash": {}, "gemini-4-hydrogen": {"inputTokenLimit": 1000},
        "gemini-exp-1": {}, "text-embedding-9": {},
    }
    probed = []

    def opener(request, timeout):
        probed.append(request.full_url)
        assert request.get_header("X-goog-api-key") == "secret-value"
        assert "secret-value" not in request.full_url
        return Response({"candidates": [{"finishReason": "STOP",
                                         "content": {"parts": [{"text": '{"ok": true}'}]}}],
                         "usageMetadata": {"thoughtsTokenCount": 7, "candidatesTokenCount": 4}})

    assert check.new_models(catalog) == ["gemini-4-hydrogen", "gemini-exp-1"]
    check.report_new("secret-value", catalog, opener)
    output = capsys.readouterr().out
    assert len(probed) == 1 and "gemini-4-hydrogen:generateContent" in probed[0]
    assert "2: gemini-4-hydrogen(in=1000" in output
    assert "http=200" in output and "json_ok=True" in output and "thoughts=7" in output
    assert "secret-value" not in output


def test_probe_reports_only_status_on_http_error():
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 429, "secret-value", {}, io.BytesIO(b"secret-value"))

    result = check.probe("secret-value", "gemini-4-hydrogen", opener)
    assert result["http"] == 429 and "secret-value" not in str(result)


def test_probe_ignores_thought_parts():
    def opener(request, timeout):
        assert json.loads(request.data)["generationConfig"]["maxOutputTokens"] >= 1024
        return Response({"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": "ma gandesc", "thought": True}, {"text": '{"ok": true}'}]}}]})

    assert check.probe("k", "gemini-4-x", opener)["json_ok"] is True


def test_hydrogen_probed_on_every_key_with_model_in_message(monkeypatch, capsys):
    for name, value in (("GEMINI_API_KEY", "k1"), ("GEMINI_API_KEY_2", "k2"), ("GEMINI_API_KEY_3", ""), ("GEMINI_API_KEY_4", "k4")):
        monkeypatch.setenv(name, value)
    seen = []

    def fake_probe(key, model, opener=None):
        seen.append((key, model))
        return {"http": 429} if key == "k2" else {"http": 200, "ms": 5}

    monkeypatch.setattr(check, "probe", fake_probe)
    codes = check.probe_hydrogen_all_keys()
    out = capsys.readouterr().out
    assert codes == [200, 429, "missing", 200]
    assert seen == [("k1", "gemini-4-hydrogen"), ("k2", "gemini-4-hydrogen"), ("k4", "gemini-4-hydrogen")]
    assert "model=gemini-4-hydrogen" in out and "k1" not in out and "k2" not in out


def test_pipeline_models_match_gemini_provider_defaults():
    from generator.providers import gemini

    assert check.PIPELINE_MODELS == gemini.DEFAULT_MODELS


def test_probe_safe_error_meta_allowlist_and_redaction():
    payload = [{
        "error": {
            "code": 429,
            "status": "RESOURCE_EXHAUSTED",
            "message": "Quota exceeded for secret-key-val, limit: 0, model: x",
            "details": [
                {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                 "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "42.7s"},
            ],
        }
    }]

    def opener(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 429, "Too Many Requests", {},
            io.BytesIO(json.dumps(payload).encode()),
        )

    res = check.probe("secret-key-val", "gemini-4-hydrogen", opener)
    assert res["http"] == 429
    assert res["status"] == "RESOURCE_EXHAUSTED"
    assert res["quota_zero"] is True
    assert res["scope"] == "PerDay"
    assert res["retry_s"] == 42
    assert "secret-key-val" not in str(res)


def test_probe_drops_hostile_status_and_handles_edge_bodies():
    def bad_status_opener(request, timeout):
        body = json.dumps({"error": {"status": "EVIL_RAW_TEXT", "message": "limit: 0.5 and limit: 20"}}).encode()
        raise urllib.error.HTTPError(request.full_url, 429, "x", {}, io.BytesIO(body))

    res1 = check.probe("k", "m", bad_status_opener)
    assert "status" not in res1 and "quota_zero" not in res1

    def truncated_opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 503, "x", {}, io.BytesIO(b'{"error": {"status":'))

    res2 = check.probe("k", "m", truncated_opener)
    assert set(res2.keys()) == {"http", "ms"}

    def none_fp_opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 429, "x", {}, None)

    res3 = check.probe("k", "m", none_fp_opener)
    assert set(res3.keys()) == {"http", "ms"}


def test_probe_pipeline_models_all_keys_order_dup_and_deadline(monkeypatch, capsys):
    for name, value in (
        ("GEMINI_API_KEY", "secret-a"),
        ("GEMINI_API_KEY_2", "secret-b"),
        ("GEMINI_API_KEY_3", "secret-a"),
        ("GEMINI_API_KEY_4", ""),
    ):
        monkeypatch.setenv(name, value)
    seen = []

    def fake_probe(key, model, opener=None):
        seen.append((key, model))
        return {"http": 429, "status": "RESOURCE_EXHAUSTED", "quota_zero": True} if model == "gemini-4-hydrogen" else {"http": 200, "ms": 4}

    monkeypatch.setattr(check, "probe", fake_probe)
    models = ("gemini-4-hydrogen", "gemini-3.8-flash")
    res = check.probe_pipeline_models_all_keys(models=models, pause=0, deadline_s=60, sleep=lambda _s: None)
    # Cheia 3 e duplicat al cheii 1 -> reutilizeaza rezultatele fara apeluri suplimentare.
    assert seen == [
        ("secret-a", "gemini-4-hydrogen"), ("secret-a", "gemini-3.8-flash"),
        ("secret-b", "gemini-4-hydrogen"), ("secret-b", "gemini-3.8-flash"),
    ]
    assert res[(3, "gemini-4-hydrogen")] == 429
    assert res[(4, "gemini-4-hydrogen")] == "missing"
    out = capsys.readouterr().out
    assert "same_as=1" in out
    assert "secret-a" not in out and "secret-b" not in out

    # Respecta GEMINI_MODELS din mediu cand e setat.
    monkeypatch.setenv("GEMINI_MODELS", "m-one, m-two m-one")
    assert check._pipeline_models() == ("m-one", "m-two")

    # Deadline 0 -> celulele sunt sarite
    res_skip = check.probe_pipeline_models_all_keys(models=models, pause=0, deadline_s=0, sleep=lambda _s: None)
    assert res_skip[(1, "gemini-4-hydrogen")] == "skipped"


def test_probe_sends_thinking_low_only_for_supported_models():
    sent = []

    def opener(request, timeout):
        sent.append(json.loads(request.data.decode("utf-8"))["generationConfig"])
        return Response({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"ok": true}'}]}}]})

    assert check.probe("k", "gemini-4-hydrogen", opener)["http"] == 200
    assert check.probe("k", "gemini-3.8-flash", opener)["http"] == 200
    assert check.probe("k", "gemini-3.5-flash-lite", opener)["http"] == 200
    assert sent[0]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert sent[1]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingConfig" not in sent[2]
