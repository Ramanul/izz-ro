"""O adresa deja publicata nu devine 404 cand articolul e ascuns ca dublura sau absorbit."""
import pytest

from generator import redirectari, render, select
from tools import a11y_static


def _a(slug, url, **kw):
    d = {"slug": slug, "url": url, "category": "local", "model": "B",
         "published": "2026-12-30T10:00:00+00:00", "title": "Accident grav pe drumul national din Botosani azi"}
    d.update(kw)
    return d


def test_dublura_ascunsa_trimite_la_articolul_pastrat(tmp_path):
    ascunse: list = []
    pastrate = select._dedup([_a("nou", "/n", published="2026-12-31T10:00:00+00:00"), _a("vechi", "/v")], ascunse)
    plan = redirectari.planifica(pastrate, ascunse)
    assert list(plan) == ["local/vechi"]
    assert redirectari.scrie(str(tmp_path), plan) == 1
    text = (tmp_path / "local" / "vechi" / "index.html").read_text(encoding="utf-8")
    assert 'content="0; url=https://izz.ro/local/nou/"' in text
    assert 'rel="canonical" href="https://izz.ro/local/nou/"' in text


def test_absorbitul_pastreaza_adresa_si_lantul():
    grup = [_a("sinteza", "/s", redirect_de_la=["local/mai-vechi"]), _a("stire", "/b"), _a(None, "/nepublicat")]
    assert redirectari.cai_absorbite(grup) == ["local/mai-vechi", "local/sinteza", "local/stire"]
    rep = _a("sinteza", "/s", redirect_de_la=redirectari.cai_absorbite(grup))
    plan = redirectari.planifica([rep], [])
    assert sorted(plan) == ["local/mai-vechi", "local/stire"]


def test_nu_suprascrie_o_pagina_publicata_si_nu_trimite_in_gol():
    rep = _a("a", "/a", redirect_de_la=["local/b"])
    alt = _a("b", "/b")
    assert redirectari.planifica([rep, alt], [(_a("c", "/c"), {"url": "/disparut"})]) == {}


def test_scrie_nu_calca_peste_un_fisier_si_ignora_caile_straine(tmp_path):
    (tmp_path / "local" / "a").mkdir(parents=True)
    (tmp_path / "local" / "a" / "index.html").write_text("pagina buna", encoding="utf-8")
    plan = {"local/a": ("https://izz.ro/local/b/", ""), "../afara": ("https://izz.ro/local/b/", "")}
    assert redirectari.scrie(str(tmp_path), plan) == 0
    assert (tmp_path / "local" / "a" / "index.html").read_text(encoding="utf-8") == "pagina buna"


def test_pagina_de_mutare_are_imagine_sociala():
    """Garda `og_image_audit` trece prin toate paginile randate, si prin cele de mutare."""
    text = redirectari.pagina("https://izz.ro/local/a/", "2026-12-30")
    assert 'property="og:image" content="https://izz.ro/static/og-image.png"' in text


def test_pagina_de_mutare_trece_poarta_de_accesibilitate(tmp_path):
    """`tools/a11y_static.py` cade pe orice pagina fara un singur h1 si lang=ro."""
    p = tmp_path / "index.html"
    p.write_text(redirectari.pagina("https://izz.ro/local/a/", "2026-12-30"), encoding="utf-8")
    r = a11y_static.verifica(str(p))
    assert r["tari"] == [] and r["slabe"] == []


def test_un_articol_nepublicabil_nu_ascunde_unul_bun(monkeypatch):
    """Altfel cel bun dispare si nici pagina de mutare nu apare: tinta nu se publica."""
    slab = _a("slab", "/s", published="2026-12-31T10:00:00+00:00", teaser="", original_link="https://e.ro/s")
    bun = _a("bun", "/b", teaser="Doua masini s-au ciocnit.", original_link="https://e.ro/b")
    vazute: list = []

    def opreste(articles, ascunse=None):
        vazute.extend(a["url"] for a in articles)
        raise StopIteration

    monkeypatch.setattr(render, "_dedup", opreste)
    with pytest.raises(StopIteration):
        render.build([slab, bun])
    assert vazute == ["/b"]
