"""Felia 5 minima: jurnalul AI scrie un rand per apel si nu rupe nimic."""
import json

import pytest

from generator import config
from generator.jurnal_ai import jurnalizeaza
from generator.providers.base import Provider


class _ProviderFake(Provider):
    name = "fake"
    model = "model-fake-1"

    def available(self):
        return True

    def _complete(self, system, user):
        if user == "picat":
            raise RuntimeError("quota moarta")
        return "{}"


def test_jurnal_per_apel_ok_si_picat(tmp_path, monkeypatch):
    cale = tmp_path / "jurnal_ai.jsonl"
    monkeypatch.setenv("IZZ_JURNAL_AI", str(cale))
    p = _ProviderFake()
    assert p.complete("s", "bine") == "{}"
    with pytest.raises(RuntimeError):
        p.complete("s", "picat")

    linii = [json.loads(x) for x in cale.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(linii) == 2
    assert linii[0]["ok"] is True and linii[0]["error"] is None
    assert linii[0]["provider"] == "fake" and linii[0]["model"] == "model-fake-1"
    assert linii[0]["prompt_version"] == str(config.PROMPT_VERSION)
    assert linii[0]["calls"] == 1 and linii[0]["failures"] == 0
    assert linii[1]["ok"] is False and "quota moarta" in linii[1]["error"]
    assert linii[1]["calls"] == 2 and linii[1]["failures"] == 1
    assert all(isinstance(x["duration_ms"], int) for x in linii)


def test_jurnalul_nu_arunca_niciodata(tmp_path, monkeypatch):
    # Calea e un director: scrierea esueaza, apelul trebuie sa mearga inainte.
    monkeypatch.setenv("IZZ_JURNAL_AI", str(tmp_path))
    jurnalizeaza(provider="x", model=None, ok=True)  # nu ridica
    p = _ProviderFake()
    assert p.complete("s", "bine") == "{}"
