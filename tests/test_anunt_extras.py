"""Fragmentul de anunt e copiat din pagina, niciodata compus."""
from __future__ import annotations

from generator import anunt_extras as ae

PAGINA = """Bine ați venit pe site-ul primăriei noastre dragi cetățeni și vizitatori.
Primăria comunei Alunis anunță întreruperea alimentării cu apă pe strada Principală nr. 5 din sat.
Lucrările sunt executate de operatorul regional și vizează rețeaua veche de distribuție.
Întreruperea are loc în 5 ianuarie 2027, între ora 8 și ora 16, pentru toți abonații.
Descarcă fișierele atașate de mai jos pentru mai multe detalii despre anunț."""


def test_copiaza_fraze_din_pagina_cu_data_si_fara_sablon():
    text = ae.extrage(PAGINA, "Întrerupere apă")
    assert "5 ianuarie 2027" in text and "nr. 5" in text
    assert "Bine ați venit" not in text and "Descarcă" not in text
    for fraza in text.split(". "):
        assert fraza.rstrip(".") in " ".join(PAGINA.split())


def test_nimic_sigur_inseamna_nimic():
    assert ae.extrage("Meniu\nAcasă\nContact", "Anunț") == ""
    assert ae.extrage("", "Anunț") == ""


def _anunt(titlu, sursa="pl_x", **extra):
    return {"processed_by": "official", "source": sursa, "title": titlu, "teaser": "Detalii pe sursa.",
            "url": "https://x.ro/" + titlu, "published": "2026-12-30", **extra}


def test_completeaza_numai_ce_trebuie_si_o_singura_data():
    plin = _anunt("b", teaser=" ".join(["cuvant"] * 20))
    arts = [_anunt("a"), plin, _anunt("c", processed_by="gemini")]
    assert ae.completeaza(arts, 10, descarca=lambda url, titlu: PAGINA) == 1
    assert "2027" in arts[0]["teaser"] and plin["teaser"].startswith("cuvant")
    assert arts[0]["anunt_incercat"] is True
    assert ae.completeaza(arts, 10, descarca=lambda url, titlu: PAGINA) == 0


def test_fragment_identic_la_doua_anunturi_e_sablon():
    arts = [_anunt("a"), _anunt("b")]
    assert ae.completeaza(arts, 10, descarca=lambda url, titlu: PAGINA) == 0
    assert arts[0]["teaser"] == "Detalii pe sursa."


def test_limita_ia_cele_mai_noi():
    arts = [_anunt("vechi", published="2026-11-01"), _anunt("nou")]
    assert ae.completeaza(arts, 1, descarca=lambda url, titlu: PAGINA) == 1
    assert "anunt_incercat" not in arts[0]


def test_sirul_de_meniu_nu_e_anunt():
    meniu = "Monitorul Oficial Local Statut Reglementari Hotararile Autoritatii Dispozitiile Executive Informatii Financiare."
    assert ae.extrage(meniu, "Autorizație") == ""


def test_textul_de_prezentare_al_primariei_nu_e_anunt():
    prezentare = "Vizitatorilor din țară și străinătate le urăm să descopere oportunitățile comunei noastre frumoase."
    assert ae.extrage(prezentare, "Autorizație de construire parc eolian") == ""
