"""Reclame puse de atacatori pe site-uri de primarii (seini.ro, primariabeclean.ro, 2026-12-23).

Treceau de garda fiindca titlul avea un singur „marker romanesc", cuvantul „in", care e si
englezesc, si nemtesc. 44 de pagini au ajuns pe izz.ro. Acum se judeca textul intreg.
"""
import pytest

from generator import config, guard, moderation


@pytest.mark.parametrize("titlu, corp", guard._CORPUS_LIMBA_OSTIL)
def test_reclamele_reale_sunt_respinse(titlu, corp):
    assert guard.verdict(titlu, corp) or guard.text_strain("pl_maramures_oras_seini", titlu, corp)


@pytest.mark.parametrize("titlu, corp", guard._CORPUS_LIMBA_CURAT)
def test_textele_romanesti_si_maghiare_trec(titlu, corp):
    assert guard.limba_straina(titlu, corp) is None


def test_stirea_in_engleza_a_unei_publicatii_nu_ii_blocheaza_feedul():
    titlu = "Over 4,500 firefighters will be deployed daily, nationwide, during the holiday period for you and them"
    assert guard.limba_straina(titlu) == "engleza"
    assert guard.text_strain("stiripesurse", titlu) is None
    assert guard.text_strain("pl_test", titlu)


def test_un_citat_strain_intr_un_text_romanesc_nu_respinge():
    corp = ("Primarul a declarat ca proiectul „Together for the future of our children and their "
            "schools" + "\" este finantat din fonduri europene si va fi gata pana la vara, in cartierul nou, "
            "cu sprijinul consiliului local, dupa ce a fost amanat de doua ori")
    assert guard.limba_straina("Proiect european pentru scolile din oras", corp) is None


@pytest.mark.parametrize("titlu", [
    "Vavada Recenzja Kasyna Online i Oferty Gier",
    "Казино Пинко: правда о выгодах и рисках – отзывы",
    "Делимся опытом 1win казино: написание отзывов",
])
def test_cazinourile_in_poloneza_si_rusa_sunt_recunoscute(titlu):
    assert "jocuri de noroc" in guard.verdict(titlu)


def test_articolul_deja_publicat_dispare_la_randare():
    titlu, corp = guard._CORPUS_LIMBA_OSTIL[2]
    reclama = {"title": titlu, "teaser": corp, "source": "pl_x", "source_lang": "ro_hu", "category": "local",
               "slug": "x", "url": "https://x.ro/a", "original_link": "https://x.ro/a"}
    anunt = {**reclama, "title": "Program colectare deseuri", "teaser": "Colectarea se face marti.",
             "slug": "y", "url": "https://x.ro/b", "original_link": "https://x.ro/b"}
    ramase = moderation.apply([reclama, anunt], dict(moderation.DEFAULTS))
    assert [a["slug"] for a in ramase] == ["y"]


def test_sursele_compromise_nu_mai_sunt_citite_iar_paginile_injectate_se_retrag():
    mod = moderation.load()
    for cheie in ("pl_maramures_oras_seini", "pl_ilfov_oras_chitila"):
        assert cheie not in config.SOURCES and cheie in mod["suppress_sources"]
    assert "pl_dambovita_contesti" not in config.SOURCES
    retrase = moderation.pagini_retrase(mod)
    assert "/local/diaformrx-bestellen-und-bezahlen-osterreich/" in retrase
    assert "/local/kazino-pinko-pravda-vygodakh-i-riskakh-otzyvy/" in retrase
