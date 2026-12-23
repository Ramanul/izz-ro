"""Doua publicatii din lista scriu in maghiara; textul lor ajunge pe site doar tradus.

Masurat pe 2026-12-23: `szekelyhon` era declarata implicit in romana, deci garda ii respingea
titluri normale si ii taia tot feedul, iar 4 din 44.828 de articole ramasesera in maghiara.
"""
import json

import pytest

from generator import config, guard, process, select

NETRADUS = ("Hargita megyében elindul a téli útkarbantartás november közepétől",
            "A Hargita Megyei Tanács szerződést kötött a téli útkarbantartásra.")
TRADUS = ("Harghita începe întreținerea drumurilor pe timp de iarnă",
          "Consiliul Județean a semnat contractul pentru deszăpezire.")


@pytest.mark.parametrize("cheie", ["szekelyhon", "haromszek"])
def test_publicatiile_maghiare_isi_declara_limba(cheie):
    assert config.SOURCES[cheie]["lang"] == "hu"


def test_titlul_normal_al_unei_publicatii_maghiare_trece_de_garda():
    titlu = "Leó pápa szenteste a Szent Péter-bazilikában mutat be misét"
    assert guard.anomalie(titlu, "ro"), "premisa: declarata in romana, era respins"
    assert guard.anomalie(titlu, "hu") is None


@pytest.mark.parametrize("text, asteptat", [
    (" ".join(NETRADUS), True),
    (" ".join(TRADUS), False),
    ("Filmul „November, az utolsó bál” a avut premiera în vara anului 1989", False),
    ("Fotbalistul Janos Hegedűs s-a despărțit de FK Csíkszereda", False),
    ("Achizitie van transport persoane", False),
    ("Hegyimentők figyelmeztetnek a veszélyekre a hosszú hétvégén", True),
    ("Oferta vanzare teren Szabó László Árpád, comuna Bálványos", False),
    ("REZULTAT SELECTIE DOSARE CONCURS ASISTENT SOCIAL", False),
    ("", False),
])
def test_doar_maghiara(text, asteptat):
    assert guard.doar_maghiara(text) is asteptat


class _Raspunde:
    name = "gemini"

    def __init__(self, titlu, rezumat, lot=False):
        obj = {"id": 0, "title": titlu, "teaser": rezumat, "category": "judetean"}
        self.raspuns = json.dumps([obj] if lot else obj, ensure_ascii=False)

    def complete(self, system, user):
        return self.raspuns


def _stire():
    return {"original_title": NETRADUS[0], "description": NETRADUS[1], "source": "szekelyhon",
            "category": "judetean", "source_lang": "hu", "original_link": "https://szekelyhon.ro/a"}


def test_raspunsul_netradus_se_amana_iar_cel_tradus_se_publica():
    assert process.process_single(_stire(), _Raspunde(*NETRADUS)) is None
    assert process.process_single(_stire(), _Raspunde(*TRADUS))["title"] == TRADUS[0]


def test_in_lot_doar_articolul_netradus_se_amana():
    process.reset_stats_b()
    assert process.process_batch([_stire()], _Raspunde(*NETRADUS, lot=True)) == []
    assert process.stats_b()["netradus"] == 1
    assert len(process.process_batch([_stire()], _Raspunde(*TRADUS, lot=True))) == 1


def test_articolul_netradus_deja_publicat_nu_se_mai_afiseaza():
    baza = {"model": "B", "source": "szekelyhon", "processed_by": "gemini",
            "original_link": "https://szekelyhon.ro/a", "category": "judetean"}
    assert not select._quality_gate({**baza, "title": NETRADUS[0], "teaser": NETRADUS[1]})
    assert select._quality_gate({**baza, "title": TRADUS[0], "teaser": TRADUS[1]})


def test_anuntul_oficial_in_maghiara_ramane_publicat():
    """Primăriile bilingve publică legitim în maghiară; acolo nu există text AI de tradus."""
    assert select._quality_gate({"model": "B", "source": "pl_covasna_municipiul_targu_secuiesc",
                                 "processed_by": "official", "category": "local",
                                 "original_link": "https://exemplu.ro/a",
                                 "title": NETRADUS[0], "teaser": NETRADUS[1]})
