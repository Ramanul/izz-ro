"""Starea se scrie compact: GitHub refuza fisierele peste 100 MiB."""
from __future__ import annotations

import json

from generator import state


def test_un_articol_pe_linie_si_acelasi_continut():
    arts = [{"url": "https://a.ro/1", "title": "Știre\u2028cu separator", "n": [1, 2]}, {"url": "b"}]
    text = state.serializeaza(arts)
    assert json.loads(text) == arts
    assert text.split("\n")[0] == "[" and len(text.rstrip("\n").split("\n")) == len(arts) + 2
    assert '": ' not in text


def test_lista_goala():
    assert json.loads(state.serializeaza([])) == []
