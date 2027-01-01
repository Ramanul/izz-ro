"""Felia 3 (D3 Fable): schemă, activare doar pe verificare oficială, potrivire."""
from datetime import date, timedelta

import pytest

from generator import ajutor

CFG = ajutor._incarca()


def _articol(titlu, corp="", rubrica="local"):
    return {"title": titlu, "display_title": titlu, "teaser": corp,
            "synthesis": "", "category": rubrica, "model": "A"}


def test_schema_are_cei_20_de_candidati_cu_iduri_unice():
    intrari = CFG["intrari"]
    assert len(intrari) == 20
    assert len({e["id"] for e in intrari}) == 20
    for e in intrari:
        assert e["categorii"], e["id"]
        assert all(c in ajutor.ORDINE_CATEGORII for c in e["categorii"]), e["id"]


def test_nicio_intrare_activa_fara_verificare_oficiala():
    # Regula D3: activ cere url_oficial + verificat_la; restul e de_verificat.
    for e in CFG["intrari"]:
        if e["stare"] == "activ":
            assert e["url_oficial"], e["id"]
            assert e["verificat_la"], e["id"]
            # Politica 15.12.2026: activ doar cu temei intr-un act normativ.
            assert e.get("act_normativ"), e["id"]
            date.fromisoformat(str(e["verificat_la"])[:10])
        else:
            assert e["stare"] == "de_verificat", e["id"]


def test_sinuciderea_cu_forma_definita_primeste_112():
    # Regresie live (15.12.2026): titlul real are forma definita
    # „sinuciderea", care nu se potrivea pe cuvantul de baza din lista.
    ids = [e["id"] for e in ajutor.intrari_pentru(_articol(
        "O anchetă oficială a fost deschisă după sinuciderea unei femei",
        "Autoritățile verifică circumstanțele tragediei.", "extern"))]
    assert ids == ["urgenta-112"]


def test_sinucidere_primeste_112_fallback():
    # antisuicid nu mai e activ (fara temei in act normativ, 15.12.2026):
    # categoria suicid ramane acoperita de fallback-ul 112.
    ids = [e["id"] for e in ajutor.intrari_pentru(
        _articol("Tentativă de sinucidere, un tânăr a fost salvat de polițiști"))]
    assert ids == ["urgenta-112"]


def test_accident_rutier_obisnuit_primeste_lista_goala():
    assert ajutor.intrari_pentru(_articol(
        "Accident rutier pe DN1, la intrarea în oraș",
        "Două autoturisme s-au ciocnit. Nimeni nu a murit, șoferii sunt teferi.")) == []


def test_copil_in_pericol_limiteaza_la_doua_si_face_fara_112():
    ids = [e["id"] for e in ajutor.intrari_pentru(
        _articol("Copil bătut de educatoare, anchetă deschisă la inspectorat"))]
    assert ids == ["copil-119", "copil-116111"]


def test_intrarile_neactivate_nu_apar_niciodata():
    # ana-antidrog (neconfirmat curent) si joc-responsabil (fara act normativ)
    # raman de_verificat — nu au voie sa ajunga la cititori; categoria
    # dependente ramane acoperita de fallback-ul 112.
    ids = [e["id"] for e in ajutor.intrari_pentru(
        _articol("Tânăr a murit după o supradoză de droguri, anchetă deschisă"))]
    assert "ana-antidrog" not in ids
    assert "joc-responsabil" not in ids
    assert ids == ["urgenta-112"]


def test_intrarea_expirata_dupa_190_de_zile_nu_se_randeaza():
    articol = _articol("Tentativă de sinucidere, un tânăr a fost salvat")
    # data pusa de _ajutor_proaspat din conftest, citita de acolo ca sa nu depinda de miezul noptii
    verificat = date.fromisoformat(next(e["verificat_la"] for e in ajutor._incarca()["intrari"] if e.get("verificat_la")))
    assert ajutor.intrari_pentru(articol, acum=verificat + timedelta(days=190))
    assert ajutor.intrari_pentru(articol, acum=verificat + timedelta(days=191)) == []


def test_violenta_domestica_primeste_linia_anes():
    ids = [e["id"] for e in ajutor.intrari_pentru(
        _articol("Bărbat reținut pentru violență domestică, partenera la spital"))]
    assert ids[0] == "anes-violenta-domestica"
    assert len(ids) <= 2


@pytest.mark.parametrize("titlu,asteptat", [
    ("Tentativă de sinucidere", "suicid"),
    ("Copil bătut de educatoare", "copil_in_pericol"),
    ("Campanie împotriva violenței domestice", "violenta_domestica"),
    ("Accident rutier pe DN1", None),
])
def test_categorii_in_ordinea_de_prioritate(titlu, asteptat):
    potrivite = ajutor.categorii_potrivite(titlu, "local")
    assert (potrivite[0] if potrivite else None) == asteptat
