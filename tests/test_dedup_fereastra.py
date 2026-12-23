"""Granita de 48 h si anunturile oficiale in dedup, dupa indexarea pe transe (2026-12-23).

Indexul cauta candidatii doar in transa de 48 h a articolului si in cele doua vecine. Daca
transele ar fi gresite, doua relatari ale aceluiasi eveniment ar ramane amandoua pe site.
"""
from datetime import datetime, timedelta, timezone

import pytest

from generator import moderation, select

TITLU = "Incendiu puternic la depozitul fabricii din Ploiesti, pompierii intervin"
# Inceput exact de transa, mijloc de transa, capat de transa, si inainte de 1970.
PORNIRI = [datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(hours=48 * 10_400 + h, microseconds=us)
           for h, us in ((0, 0), (17, 3), (47, 3_599_999_999))] + [
           datetime(1969, 12, 31, 12, tzinfo=timezone.utc)]


def _art(n, cand, **extra):
    return {"title": TITLU, "url": f"https://ziar{n}.example/{n}", "model": "B",
            "published": cand.isoformat(), **extra}


@pytest.mark.parametrize("start", PORNIRI)
@pytest.mark.parametrize("distanta,raman", [
    (timedelta(0), 1),
    (timedelta(hours=47, minutes=59), 1),
    (timedelta(hours=48), 1),                       # inclusiv, ca inainte
    (timedelta(hours=48, microseconds=1), 2),
    (timedelta(hours=96), 2),
])
def test_acelasi_titlu_se_uneste_doar_in_48h(start, distanta, raman):
    doua = [_art(1, start), _art(2, start + distanta)]
    assert len(moderation._dedup_visible(doua)) == raman
    assert len(moderation._dedup_visible(doua[::-1])) == raman


@pytest.mark.parametrize("oficiale", [(True, False), (False, True), (True, True)])
@pytest.mark.parametrize("dedup", [moderation._dedup_visible, select._dedup])
def test_anuntul_oficial_nu_se_uneste_pe_titlu_in_niciun_sens(dedup, oficiale):
    doua = [_art(n, PORNIRI[1], **({"processed_by": "official"} if o else {}))
            for n, o in enumerate(oficiale)]
    assert len(dedup(doua)) == 2


def test_anuntul_oficial_cu_acelasi_url_ramane_duplicat():
    a = _art(1, PORNIRI[1], processed_by="official")
    assert len(moderation._dedup_visible([a, dict(a)])) == 1


def test_oficialul_dintre_doua_stiri_nu_le_impiedica_sa_se_uneasca():
    trei = [_art(1, PORNIRI[1]), _art(2, PORNIRI[1], processed_by="official"), _art(3, PORNIRI[1])]
    for dedup in (moderation._dedup_visible, select._dedup):
        assert len(dedup(trei)) == 2
