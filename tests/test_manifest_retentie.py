"""Manifestul de retenție (tranșa 2): prag 90 de zile UTC, HMAC pe id intern, idempotență.

Ce apără testele, în ordinea deciziei Fable:
  - pragul se măsoară în UTC din `publicat_la`, nu din ziua rulării;
  - `tier_aplicat_la` face a doua rulare inofensivă (idempotență);
  - slug-ul opac e determinist, ASCII și independent de slug-ul vechi;
  - deciziile scrise nu se rescriu la un rebuild;
  - `gone.json` există doar pentru treapta `mediu`.
"""
import re
from datetime import datetime, timezone

from generator import anonimizare
from tools import manifest_retentie as retentie

ACUM = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def _art(titlu, teaser, published="2026-09-01T00:00:00+00:00", slug="a-1", categorie="local",
         nume=None, url="https://example.test/1"):
    return {
        "title": titlu, "display_title": titlu, "teaser": teaser, "synthesis": "",
        "category": categorie, "model": "B", "judet": "CJ", "published": published,
        "slug": slug, "url": url, "entities": [nume] if nume else [],
    }


def _decizie(a, acum=ACUM, secret="s"):
    manifest = retentie.construieste([a], acum=acum, valoare_secret=secret)
    return next(iter(manifest["decizii"].values()))


def test_pragul_e_90_de_zile_masurat_in_utc():
    la_prag = _decizie(_art("T", "Text.", published="2026-09-21T00:00:00+00:00"))
    assert retentie.la_prag(la_prag, ACUM) is True
    sub_prag = _decizie(_art("T", "Text.", published="2026-09-21T13:00:00+00:00"))
    assert retentie.la_prag(sub_prag, ACUM) is False


def test_data_fara_fus_orar_e_tratata_ca_utc():
    rec = _decizie(_art("T", "Text.", published="2026-09-21T00:00:00"))
    assert rec["publicat_la"] == "2026-09-21T00:00:00Z"
    assert retentie.la_prag(rec, ACUM) is True


def test_marcarea_e_idempotenta():
    manifest = retentie.construieste([_art("T", "Text.")], acum=ACUM, valoare_secret="s")
    assert len(retentie.marcheaza_aplicat(manifest, ACUM)) == 1
    assert retentie.marcheaza_aplicat(manifest, ACUM) == []
    rec = next(iter(manifest["decizii"].values()))
    assert rec["tier_aplicat_la"] is not None


def test_sub_prag_nu_se_marcheaza():
    manifest = retentie.construieste(
        [_art("T", "Text.", published="2026-12-01T00:00:00+00:00")], acum=ACUM, valoare_secret="s")
    assert retentie.marcheaza_aplicat(manifest, ACUM) == []
    assert next(iter(manifest["decizii"].values()))["tier_aplicat_la"] is None


def test_slugul_opac_e_determinist_si_ascii():
    a = retentie.slug_opac("secret", "abc123")
    assert a == retentie.slug_opac("secret", "abc123")
    assert re.fullmatch(r"[a-z0-9]{16}", a)
    assert a != retentie.slug_opac("alt-secret", "abc123")


def test_slugul_opac_nu_depinde_de_slugul_vechi():
    # Două articole identice în afară de slug trebuie să dea același slug opac:
    # altfel un slug vechi ar „transpira" în cel nou, exact ce decizia interzice.
    a1 = _art("T", "Text.", slug="ion-popescu-retinut")
    a2 = _art("T", "Text.", slug="cu-tot-alt-slug")
    d1, d2 = _decizie(a1), _decizie(a2)
    assert d1["id_intern"] == d2["id_intern"]
    assert d1["slug_nou"] == d2["slug_nou"]
    assert "popescu" not in (d1["slug_nou"] or "")


def test_deciziile_nu_se_rescriu_la_rebuild():
    articole = [_art("T", "Text.")]
    primul = retentie.construieste(articole, acum=ACUM, valoare_secret="s")
    id_int = next(iter(primul["decizii"]))
    primul["decizii"][id_int]["tier_aplicat_la"] = "2026-12-01T00:00:00Z"
    al_doilea = retentie.construieste(
        articole, acum=datetime(2027, 3, 1, tzinfo=timezone.utc), valoare_secret="s",
        manifest_vechi=primul)
    rec = al_doilea["decizii"][id_int]
    assert rec["decis_la"] == primul["decizii"][id_int]["decis_la"]
    assert rec["slug_nou"] == primul["decizii"][id_int]["slug_nou"]
    assert rec["tier_aplicat_la"] == "2026-12-01T00:00:00Z"


def test_grav_nu_are_slug_nou():
    rec = _decizie(_art("Bărbat reținut după ce un minor a fost rănit",
                        "Un minor e implicat în anchetă."))
    assert rec["tier"] == anonimizare.GRAVITATE_GRAV
    assert rec["slug_nou"] is None and rec["pagina_nou"] is None
    assert any(m.startswith("SEMNAL_MAJOR:") for m in rec["motiv_coduri"])


def test_mediu_are_slug_nou_si_gone():
    rec = _decizie(_art("Ion Popescu, reținut pentru furt",
                        "Ion Popescu a fost reținut de polițiști.", nume="Ion Popescu"))
    assert rec["tier"] == anonimizare.GRAVITATE_MEDIU
    assert rec["slug_nou"] and rec["pagina_nou"] == f"/local/{rec['slug_nou']}/"
    manifest = retentie.construieste(
        [_art("Ion Popescu, reținut pentru furt", "Ion Popescu a fost reținut de polițiști.",
              nume="Ion Popescu")], acum=ACUM, valoare_secret="s")
    gone = retentie.construieste_gone(manifest)
    assert gone == {"/local/a-1/": f"/local/{rec['slug_nou']}/"}


def test_public_nu_apare_in_gone():
    manifest = retentie.construieste(
        [_art("Anunț important: întrerupere temporară a energiei electrice", "Detalii pe sursa.")],
        acum=ACUM, valoare_secret="s")
    assert next(iter(manifest["decizii"].values()))["tier"] == anonimizare.GRAVITATE_PUBLIC
    assert retentie.construieste_gone(manifest) == {}


def test_persoana_privata_fara_penal_cade_pe_mediu():
    a = _art("Ion Popescu a donat o bicicletă școlii", "Ion Popescu a donat o bicicletă.",
             nume="Ion Popescu")
    idx = anonimizare.index_persoane([a])
    assert anonimizare.classify_gravity(a) == anonimizare.GRAVITATE_PUBLIC
    assert retentie.clasifica(a, idx) == anonimizare.GRAVITATE_MEDIU


def test_doar_actionabile_sare_peste_public():
    articole = [
        _art("Anunț: întrerupere de energie", "Detalii pe sursa.", url="https://e.test/1"),
        _art("Ion Popescu, reținut pentru furt", "Ion Popescu a fost reținut.",
             nume="Ion Popescu", url="https://e.test/2"),
    ]
    tot = retentie.construieste(articole, acum=ACUM, valoare_secret="s")
    scurt = retentie.construieste(articole, acum=ACUM, valoare_secret="s", doar_actionabile=True)
    assert len(tot["decizii"]) == 2 and len(scurt["decizii"]) == 1
    assert next(iter(scurt["decizii"].values()))["tier"] == anonimizare.GRAVITATE_MEDIU
