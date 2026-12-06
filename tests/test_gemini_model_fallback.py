"""Regresii pentru lista ordonată și fallback-ul serial al providerului Gemini."""
import io
import json
import socket
import urllib.error
from pathlib import Path

from generator.providers import gemini


class _Response:
    def __init__(self, text="ok", parts=None, finish_reason="STOP", raw=None):
        payload = raw if raw is not None else {
            "candidates": [{
                "finishReason": finish_reason,
                "content": {"parts": parts if parts is not None else [{"text": text}]},
            }],
        }
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, *_args):
        return self._body


def _http_error(request, code):
    return urllib.error.HTTPError(
        request.full_url, code, f"HTTP {code}", hdrs=None,
        fp=io.BytesIO(b"model unavailable"),
    )


def _model_from_url(url, models):
    return next(model for model in models if f"/models/{model}:" in url)


def test_models_configured_are_ordered_and_duplicates_removed(monkeypatch):
    monkeypatch.setenv(
        "GEMINI_MODELS",
        "gemini-3.8-flash, gemini-3.6-flash,gemini-3.8-flash gemini-3.5-flash-lite",
    )
    monkeypatch.setenv("GEMINI_MODEL", "legacy-model")

    assert gemini._models() == [
        "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite",
    ]


def test_legacy_single_model_setting_remains_supported(monkeypatch):
    monkeypatch.delenv("GEMINI_MODELS", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "legacy-model")

    assert gemini._models() == ["legacy-model"]


def test_default_models_match_local_and_github_configuration(monkeypatch):
    monkeypatch.delenv("GEMINI_MODELS", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    assert gemini._models() == [
        "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite",
    ]


def test_models_are_tried_serially_after_404_and_timeout(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    models = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]
    monkeypatch.setattr(gemini, "MODELS", models)
    monkeypatch.setattr(gemini, "THROTTLE", 0)
    monkeypatch.setattr(gemini, "REQUEST_TIMEOUT", 30)
    monkeypatch.setattr(gemini, "RETRIES_PER_KEY", 1)
    calls = []

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        calls.append((model, timeout))
        if model == models[0]:
            raise _http_error(request, 404)
        if model == models[1]:
            raise socket.timeout("test timeout")
        return _Response("ok from last model")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)

    result = gemini.GeminiProvider()._complete("system", "user")

    assert result == "ok from last model"
    assert calls == [(model, 30) for model in models]


def test_rate_limit_retries_same_model_with_backoff_before_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    models = ["gemini-3.8-flash", "gemini-3.6-flash"]
    monkeypatch.setattr(gemini, "MODELS", models)
    monkeypatch.setattr(gemini, "THROTTLE", 0)
    monkeypatch.setattr(gemini, "RETRIES_PER_KEY", 2)
    sleeps = []
    calls = []

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        calls.append(model)
        if len(calls) == 1:
            raise _http_error(request, 429)
        return _Response("retry succeeded")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(gemini.time, "sleep", sleeps.append)

    result = gemini.GeminiProvider()._complete("system", "user")

    assert result == "retry succeeded"
    assert calls == [models[0], models[0]]
    assert sleeps == [2]


def test_actions_and_local_example_share_gemini_configuration():
    root = Path(__file__).resolve().parents[1]
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    workflow = (root / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    settings = (
        ("GEMINI_MODELS=gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite",
         "GEMINI_MODELS: ${{ vars.GEMINI_MODELS }}"),
        ("GEMINI_MAX_OUTPUT_TOKENS=8192", "GEMINI_MAX_OUTPUT_TOKENS: ${{ vars.GEMINI_MAX_OUTPUT_TOKENS }}"),
        ("GEMINI_TIMEOUT=30", "GEMINI_TIMEOUT: ${{ vars.GEMINI_TIMEOUT }}"),
    )

    assert "GEMINI_API_KEY=\n" in env_example
    assert workflow.count("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}") == 4
    for local_setting, actions_setting in settings:
        assert local_setting in env_example
        assert workflow.count(actions_setting) == 4


def test_extra_keys_are_opt_in_and_preserve_legacy_list(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "primary, legacy")
    monkeypatch.setenv("GEMINI_API_KEY_2", "second, primary")
    monkeypatch.setenv("GEMINI_API_KEY_3", "third second")
    monkeypatch.setenv("GEMINI_API_KEY_4", "fourth third")
    monkeypatch.delenv("GEMINI_EXTRA_KEYS_ENABLED", raising=False)
    assert gemini._keys() == ["primary", "legacy"]
    monkeypatch.setenv("GEMINI_EXTRA_KEYS_ENABLED", "true")
    assert gemini._keys() == ["primary", "legacy", "second", "third", "fourth"]


def test_fallback_uses_header_and_redacts_errors(monkeypatch):
    import pytest

    monkeypatch.setenv("GEMINI_API_KEY", "secret-first")
    monkeypatch.setenv("GEMINI_API_KEY_2", "secret-second")
    monkeypatch.setenv("GEMINI_EXTRA_KEYS_ENABLED", "true")
    monkeypatch.setattr(gemini, "MODELS", ["model"])
    monkeypatch.setattr(gemini, "THROTTLE", 0)
    monkeypatch.setattr(gemini, "RETRIES_PER_KEY", 1)
    seen = []

    def fake_urlopen(request, timeout):
        assert "secret-first" not in request.full_url
        assert "secret-second" not in request.full_url
        seen.append(request.get_header("X-goog-api-key"))
        if len(seen) == 1:
            raise _http_error(request, 429)
        return _Response("second worked")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    assert gemini.GeminiProvider()._complete("system", "user") == "second worked"
    assert seen == ["secret-first", "secret-second"]

    def leaking_error(request, timeout):
        raise urllib.error.URLError("upstream exposed secret-first and secret-second")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", leaking_error)
    with pytest.raises(RuntimeError) as exc:
        gemini.GeminiProvider()._complete("system", "user")
    assert "secret-first" not in str(exc.value)
    assert "secret-second" not in str(exc.value)
    assert "[REDACTED]" in str(exc.value)


def test_workflow_gates_extra_secrets():
    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    assert workflow.count("GEMINI_EXTRA_KEYS_ENABLED: ${{ vars.GEMINI_EXTRA_KEYS_ENABLED || 'true' }}") == 4
    for n in (2, 3, 4):
        assert workflow.count(f"vars.GEMINI_EXTRA_KEYS_ENABLED != 'false' && secrets.GEMINI_API_KEY_{n}") == 4


def _breaker_setup(monkeypatch, models, keys="k1,k2"):
    monkeypatch.setenv("GEMINI_API_KEY", keys)
    monkeypatch.delenv("GEMINI_EXTRA_KEYS_ENABLED", raising=False)
    monkeypatch.setattr(gemini, "MODELS", models)
    monkeypatch.setattr(gemini, "THROTTLE", 0)
    monkeypatch.setattr(gemini, "RETRIES_PER_KEY", 1)
    monkeypatch.setattr(gemini, "MODELE_OPRITE", {})


def test_breaker_skips_404_model_after_first_call(monkeypatch):
    models = ["gemini-4-new", "gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models)
    calls = []

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        calls.append(model)
        if model == "gemini-4-new":
            raise _http_error(request, 404)
        return _Response("ok")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    provider = gemini.GeminiProvider()
    for _ in range(3):
        assert provider._complete("s", "u") == "ok"
    assert calls.count("gemini-4-new") == 1
    assert gemini.MODELE_OPRITE == {"gemini-4-new": "404"}


def test_breaker_disables_model_exhausted_on_all_keys_twice(monkeypatch):
    models = ["gemini-4-new", "gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models)
    calls = []

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        calls.append(model)
        if model == "gemini-4-new":
            raise _http_error(request, 429)
        return _Response("ok")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    provider = gemini.GeminiProvider()
    for _ in range(4):
        assert provider._complete("s", "u") == "ok"
    # 2 apeluri x 2 chei, apoi modelul e sărit
    assert calls.count("gemini-4-new") == 4
    assert "gemini-4-new" in gemini.MODELE_OPRITE


def test_breaker_400_needs_consecutive_strikes_and_success_resets(monkeypatch):
    models = ["gemini-4-new", "gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models, keys="k1")
    script = iter([400, 400, None, 400, 400, 400])

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        if model == "gemini-4-new":
            code = next(script)
            if code:
                raise _http_error(request, code)
            return _Response("new")
        return _Response("old")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    provider = gemini.GeminiProvider()
    results = [provider._complete("s", "u") for _ in range(6)]
    assert results == ["old", "old", "new", "old", "old", "old"]
    assert gemini.MODELE_OPRITE == {"gemini-4-new": "400 x3"}
    assert provider._complete("s", "u") == "old"  # sărit, fără să mai consume scriptul


def test_breaker_never_leaves_run_without_models(monkeypatch):
    models = ["gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models, keys="k1")
    provider = gemini.GeminiProvider()
    provider._disable("gemini-3.8-flash", "test")
    assert provider._active_models() == ["gemini-3.8-flash"]


def test_breaker_reset_keeps_404_models_off(monkeypatch):
    models = ["gemini-4-new", "gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models, keys="k1")
    provider = gemini.GeminiProvider()
    provider._disable("gemini-4-new", "404")
    provider._disable("gemini-3.8-flash", "toate cheile epuizate x2")
    assert provider._active_models() == ["gemini-3.8-flash"]
    assert gemini.MODELE_OPRITE == {"gemini-4-new": "404"}
    provider._record_failure("gemini-3.8-flash", None)
    provider._record_failure("gemini-3.8-flash", None)
    assert gemini.MODELE_OPRITE["gemini-3.8-flash"] == "toate cheile epuizate x2"


def test_breaker_reports_ordered_failure_codes_and_redacts_secrets(monkeypatch, capsys):
    models = ["gemini-4-new", "gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models, keys="secret-k1,secret-k2")
    monkeypatch.setattr(gemini, "RETRIES_PER_KEY", 2)
    monkeypatch.setattr(gemini.time, "sleep", lambda _s: None)
    seq = iter([503, 503, 429, 429, 429, 429, 503, 503])

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        if model == "gemini-4-new":
            code = next(seq)
            raise urllib.error.HTTPError(
                request.full_url, code, f"HTTP {code}", hdrs=None,
                fp=io.BytesIO(b"secret-k1 raw body leak"),
            )
        return _Response("ok")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    provider = gemini.GeminiProvider()
    assert provider._complete("s", "u") == "ok"
    assert provider._complete("s", "u") == "ok"
    assert gemini.MODELE_OPRITE["gemini-4-new"] == "toate cheile epuizate x2 (429=2,503=2)"
    out = capsys.readouterr().out
    assert "secret-k1" not in out
    assert "raw body leak" not in out


def test_breaker_labels_urlerror_timeout_and_resets_counts_on_success(monkeypatch):
    models = ["gemini-4-new", "gemini-3.8-flash"]
    _breaker_setup(monkeypatch, models, keys="k1")
    step = {"n": 0}

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        if model == "gemini-4-new":
            step["n"] += 1
            if step["n"] == 1:
                raise urllib.error.URLError(TimeoutError("connect timed out"))
            if step["n"] == 2:
                return _Response("recovered")
            raise _http_error(request, 429)
        return _Response("fallback")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    provider = gemini.GeminiProvider()
    assert provider._complete("s", "u") == "fallback"   # strike 1: timeout=1
    assert provider._complete("s", "u") == "recovered"  # 200 resets strike & timeout count
    assert provider._complete("s", "u") == "fallback"   # strike 1: 429=1
    assert provider._complete("s", "u") == "fallback"   # strike 2: 429=2
    assert gemini.MODELE_OPRITE["gemini-4-new"] == "toate cheile epuizate x2 (429=2)"


def test_thinking_config_applied_per_model_on_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k1")
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    models = ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    monkeypatch.setattr(gemini, "MODELS", models)
    monkeypatch.setattr(gemini, "THROTTLE", 0)
    monkeypatch.setattr(gemini, "RETRIES_PER_KEY", 1)
    monkeypatch.setattr(gemini, "MODELE_OPRITE", {})
    captured = []

    def fake_urlopen(request, timeout):
        model = _model_from_url(request.full_url, models)
        body = json.loads(request.data.decode("utf-8"))
        captured.append((model, body["generationConfig"]))
        if model == "gemini-4-hydrogen":
            raise _http_error(request, 404)
        return _Response("ok")

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    assert gemini.GeminiProvider()._complete("s", "u") == "ok"
    assert captured[0][0] == "gemini-4-hydrogen"
    assert captured[0][1]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingBudget" not in captured[0][1]
    assert captured[1][0] == "gemini-3.5-flash-lite"
    assert "thinkingConfig" not in captured[1][1]

    # Parametrizat pe modele si override-uri
    for model_name in ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash"):
        cfg = json.loads(gemini.GeminiProvider()._payload("s", "u", model_name))["generationConfig"]
        assert cfg["thinkingConfig"] == {"thinkingLevel": "low"}
    for excluded in (
        "gemini-3.5-flash-lite",
        "gemini-2.5-flash",
        "legacy-model",
        "gemini-3.8-flash-lite",
        "gemini-4-x-tts",
    ):
        cfg = json.loads(gemini.GeminiProvider()._payload("s", "u", excluded))["generationConfig"]
        assert "thinkingConfig" not in cfg

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "off")
    cfg_off = json.loads(gemini.GeminiProvider()._payload("s", "u", "gemini-4-hydrogen"))["generationConfig"]
    assert "thinkingConfig" not in cfg_off

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "bogus")
    cfg_bad = json.loads(gemini.GeminiProvider()._payload("s", "u", "gemini-4-hydrogen"))["generationConfig"]
    assert "thinkingConfig" not in cfg_bad

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "xhigh")
    for xhigh_model in ("gemini-4-hydrogen", "gemini-4-neon"):
        cfg_xh = json.loads(gemini.GeminiProvider()._payload("s", "u", xhigh_model))["generationConfig"]
        assert cfg_xh["thinkingConfig"] == {"thinkingLevel": "xhigh"}
    for clamped_model in ("gemini-4-carbon", "gemini-3.8-flash", "gemini-3.6-flash"):
        cfg_cl = json.loads(gemini.GeminiProvider()._payload("s", "u", clamped_model))["generationConfig"]
        assert cfg_cl["thinkingConfig"] == {"thinkingLevel": "high"}


def test_thought_parts_filtered_and_empty_200_falls_back_without_disabling(monkeypatch):
    models = ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    _breaker_setup(monkeypatch, models, keys="k1")

    def fake_thought_then_text(request, timeout):
        return _Response(parts=[{"thought": True, "text": "plan intern"}, {"text": "final json"}])

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_thought_then_text)
    assert gemini.GeminiProvider()._complete("s", "u") == "final json"

    for bad_raw in (
        {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"thought": True, "text": "doar gandire"}]}}]},
        {"candidates": [{"finishReason": "MAX_TOKENS", "content": {}}]},
        {"candidates": []},
    ):
        monkeypatch.setattr(gemini, "MODELE_OPRITE", {})
        seen = []

        def fake_empty_then_ok(request, timeout, payload=bad_raw):
            model = _model_from_url(request.full_url, models)
            seen.append(model)
            if model == "gemini-4-hydrogen":
                return _Response(raw=payload)
            return _Response("ok from lite")

        monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_empty_then_ok)
        assert gemini.GeminiProvider()._complete("s", "u") == "ok from lite"
        assert seen == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
        assert "gemini-4-hydrogen" not in gemini.MODELE_OPRITE
