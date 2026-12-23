import threading

from generator import config, fetch

# Sursa blocata asteapta un semnal, nu un numar de milisecunde: pragul vechi (0,12 s reale) pica
# pe un calculator aglomerat, desi codul era bun. Plafonul e doar plasa, ca suita sa nu atarne.
PLASA_S = 30


def _blocheaza(elibereaza, terminate, key):
    elibereaza.wait(PLASA_S)
    terminate.append(key)


def test_fetch_batch_timeout_does_not_block_all_sources(monkeypatch):
    sources = {
        "hung": {"url": "https://hung.invalid/feed"},
        "fast": {"url": "https://fast.invalid/feed"},
    }
    monkeypatch.setattr(config, "SOURCES", sources)
    monkeypatch.setattr(fetch, "MAX_WORKERS", 2)
    monkeypatch.setattr(fetch, "FETCH_BATCH_TIMEOUT_S", 1.0)
    monkeypatch.setattr(fetch, "_cache_load", lambda: {})
    monkeypatch.setattr(fetch, "_cache_save", lambda cache: None)

    elibereaza, terminate = threading.Event(), []

    def fake_fetch_one(key, source, cache=None, pacer=None):
        if key == "hung":
            _blocheaza(elibereaza, terminate, key)
        return ([{"src": key}], None)

    monkeypatch.setattr(fetch, "_fetch_one_guarded", fake_fetch_one)
    try:
        items, dead = fetch.fetch_all()
        assert terminate == []          # s-a intors fara sa astepte sursa blocata
    finally:
        elibereaza.set()

    assert {item["src"] for item in items} == {"fast"}
    assert any(err.startswith("hung: fetch batch timeout") for err in dead)


def test_fetch_global_deadline_bounds_entire_run(monkeypatch):
    sources = {
        "hung-a": {"url": "https://hung-a.invalid/feed"},
        "hung-b": {"url": "https://hung-b.invalid/feed"},
    }
    monkeypatch.setattr(config, "SOURCES", sources)
    monkeypatch.setattr(fetch, "MAX_WORKERS", 2)
    monkeypatch.setattr(fetch, "FETCH_BATCH_TIMEOUT_S", 1.0)
    monkeypatch.setattr(fetch, "FETCH_GLOBAL_DEADLINE_S", 0.03)
    monkeypatch.setattr(fetch, "_cache_load", lambda: {})
    monkeypatch.setattr(fetch, "_cache_save", lambda cache: None)

    elibereaza, terminate = threading.Event(), []

    def fake_fetch_one(key, source, cache=None, pacer=None):
        _blocheaza(elibereaza, terminate, key)
        return ([{"src": key}], None)

    monkeypatch.setattr(fetch, "_fetch_one_guarded", fake_fetch_one)
    try:
        items, dead = fetch.fetch_all()
        assert terminate == []          # s-a intors fara sa astepte sursa blocata
    finally:
        elibereaza.set()

    assert items == []
    assert {err.split(":", 1)[0] for err in dead} == {"hung-a", "hung-b"}
    assert all("global deadline" in err for err in dead)
