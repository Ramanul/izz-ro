"""tools/gemini_chat.py: rotația cheilor și căderea pe modelul de rezervă (fără rețea)."""
import importlib.util
import io
import json
import pathlib
import urllib.error

import pytest

SPEC = importlib.util.spec_from_file_location(
    "gemini_chat", pathlib.Path(__file__).resolve().parent.parent / "tools" / "gemini_chat.py")
gc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gc)


class _Raspuns(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _ok(text):
    return _Raspuns(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())


def _err(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"error":"x"}'))


@pytest.fixture
def apeluri(monkeypatch):
    log = []
    monkeypatch.setattr(gc.time, "sleep", lambda s: None)
    monkeypatch.setattr(gc, "MODELS", ["gemini-4-hydrogen", "gemini-flash-lite-latest"])

    def instaleaza(raspunsuri):
        def urlopen(req, timeout=0):
            url = req.full_url
            model = url.split("/models/")[1].split(":")[0]
            key = url.split("key=")[1]
            log.append((model, key))
            r = raspunsuri(model, key)
            if isinstance(r, Exception):
                raise r
            return r
        monkeypatch.setattr(gc.urllib.request, "urlopen", urlopen)
    return log, instaleaza


def test_cota_epuizata_trece_la_cheia_urmatoare(apeluri):
    log, instaleaza = apeluri
    instaleaza(lambda m, k: _err(429) if k == "K1" else _ok("salut"))
    assert gc._intreaba(["K1", "K2"], "q") == ("gemini-4-hydrogen", "salut")
    assert log == [("gemini-4-hydrogen", "K1"), ("gemini-4-hydrogen", "K2")]


def test_toate_cheile_incercate_pe_hydrogen_inainte_de_rezerva(apeluri):
    log, instaleaza = apeluri
    instaleaza(lambda m, k: _err(503) if m == "gemini-4-hydrogen" else _ok("rezerva"))
    assert gc._intreaba(["K1", "K2", "K3"], "q") == ("gemini-flash-lite-latest", "rezerva")
    hydrogen = [k for m, k in log if m == "gemini-4-hydrogen"]
    assert set(hydrogen) == {"K1", "K2", "K3"}
    assert log[-1] == ("gemini-flash-lite-latest", "K1")


def test_cheile_goale_si_duplicate_sunt_ignorate(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "A")
    monkeypatch.setenv("GEMINI_API_KEY_2", "")
    monkeypatch.setenv("GEMINI_API_KEY_3", "A")
    monkeypatch.setenv("GEMINI_API_KEY_4", "B")
    assert gc._chei() == ["A", "B"]


def test_bugetul_de_timp_lasa_loc_rezervei(monkeypatch):
    """Hydrogen care nu răspunde deloc nu are voie să consume tot jobul (Codex P2, #612)."""
    ceas = [0.0]
    monkeypatch.setattr(gc.time, "monotonic", lambda: ceas[0])
    monkeypatch.setattr(gc.time, "sleep", lambda s: ceas.__setitem__(0, ceas[0] + s))
    monkeypatch.setattr(gc, "MODELS", ["gemini-4-hydrogen", "gemini-flash-lite-latest"])

    def urlopen(req, timeout=0):
        model = req.full_url.split("/models/")[1].split(":")[0]
        if model == "gemini-4-hydrogen":
            ceas[0] += timeout  # fiecare cerere așteaptă până la timeout
            raise TimeoutError("timed out")
        return _ok("rezerva")
    monkeypatch.setattr(gc.urllib.request, "urlopen", urlopen)
    assert gc._intreaba(["K1", "K2", "K3", "K4"], "q") == ("gemini-flash-lite-latest", "rezerva")
    assert ceas[0] <= gc.BUGET_PRINCIPAL
