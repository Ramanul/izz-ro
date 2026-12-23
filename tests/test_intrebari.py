"""Blocul „Întrebări despre această știre" și contractul lui cu static/pasaje.js.

Ce fixează: un rând apare numai dacă are răspuns; un nume prea general nu devine întrebare;
pe subiect greu nu invităm la căutat oameni; blocul nu adaugă un al doilea element Surse;
textul întrebării nu ajunge la server.
"""
import pathlib
import re
import shutil
import subprocess

import pytest

from generator import intrebari, render
from tests.test_render_dialectic import _articol

RADACINA = pathlib.Path(__file__).resolve().parents[1]


def _ents(**nr):
    return {slug: {"name": slug, "articles": [{"url": f"/x/{slug}-{i}/"} for i in range(n)]}
            for slug, n in nr.items()}


def _nume(a, ents, total=10_000):
    return [s["nume"] for s in intrebari.subiecte(a, ents, total)]


def test_subiectul_din_titlu_apoi_cel_mai_rar():
    a = {"url": "/x/a/", "title": "Lazio pierde la Roma", "entities": ["Serie A", "Italia", "Lazio"]}
    assert _nume(a, _ents(**{"serie-a": 40, "italia": 15, "lazio": 90})) == ["Lazio", "Italia", "Serie A"]


def test_numele_prea_general_nu_devine_intrebare():
    a = {"url": "/x/a/", "title": "România are buget", "entities": ["România", "Bihor"]}
    assert _nume(a, _ents(romania=900, bihor=12)) == ["Bihor"]


def test_stirea_nu_se_numara_pe_sine():
    ents = _ents(bihor=2)
    a = {"url": "/x/bihor-0/", "title": "Bihor", "entities": ["Bihor"]}
    assert _nume(a, ents) == []
    assert intrebari.subiecte({**a, "url": "/x/alta/"}, ents, 10_000)[0]["altele"] == 2


@pytest.mark.parametrize("greu, extra", [(True, {}), (False, {"_anonimizat_privat": True})])
def test_fara_nume_pe_subiect_greu_sau_anonimizat(greu, extra):
    a = {"url": "/x/a/", "title": "Bihor", "entities": ["Bihor"], **extra}
    r = intrebari.randuri(a, _ents(bihor=12), 10_000, greu)
    assert r["subiecte"] == [] and r["bara"] is (not greu)


def test_provenienta_numai_la_sinteza():
    assert intrebari.provenienta({"model": "B", "dialectic": {"state": "SYNTHESIS_VALID"}}) is None
    assert intrebari.provenienta(_articol("SYNTHESIS_VALID"))["publicatii"] == 3


def _pagina(state="SYNTHESIS_VALID", greu=False, **kw):
    a = _articol(state, url="/economic/bihorul-are-buget/", entities=["Bihor"], **kw)
    return render._env().get_template("article.html").render(**render._base_ctx(
        f"/{a['category']}/{a['slug']}/", a=a, active_cat=a["category"], topics=[], people=[],
        related=[], nav_section="stiri", zile_arhiva=90,
        intrebari=intrebari.randuri(a, _ents(bihor=20), 10_000, greu)))


def _bloc(html):
    m = re.search(r'<section class="intrebari".*?</section>', html, re.S)
    return m.group(0) if m else ""


def test_blocul_sta_dupa_corp_si_inainte_de_surse():
    html = _pagina()
    assert html.index('class="dialectic') < html.index('<section class="intrebari"') < html.index('class="sources-box"')


def test_blocul_nu_intra_in_index_si_nu_dubleaza_sursele():
    html, bloc = _pagina(), _bloc(_pagina())
    assert "data-pagefind-ignore" in bloc
    assert "/subiect/bihor/" in bloc and "20 de știri" in bloc
    assert html.count('id="surse"') == 1 and "https://" not in bloc


def test_fara_javascript_ramane_un_link_nu_un_camp_mort():
    bloc = _bloc(_pagina())
    assert "<input" not in bloc and '/cauta/">' in bloc


def test_subiectul_greu_nu_are_nici_bara_nici_scriptul_ei():
    html = _pagina(greu=True)
    for interzis in ("intrebari-bara", "intreaba.js", "Ce s-a mai scris"):
        assert interzis not in html


@pytest.mark.parametrize("stare", ["SYNTHESIS_VALID", "ASSUMED_SILENCE", "SINGLE_ORIGIN"])
def test_fiecare_stare_are_o_provenienta_scrisa(stare):
    bloc = _bloc(_pagina(stare))
    assert "De unde vine această știre?" in bloc and "nu a verificat la fața locului" in bloc


def test_textul_intrebarii_nu_ajunge_la_server():
    js = (RADACINA / "static/intreaba.js").read_text(encoding="utf-8")
    assert "#intreb=" in js
    for interzis in ('"?q=', "fetch(", "sendBeacon", "XMLHttpRequest"):
        assert interzis not in js


def test_pasaje_js_citeste_clase_care_exista_in_pagina():
    """Dacă șablonul redenumește o clasă, pasajele ar dispărea în tăcere."""
    html = _pagina()
    for semn in ('<article class="article"', "<h1", "dialectic-common", "dialectic-diverg",
                 "dialectic-axis", "dialectic-single", "dialectic-src", "sources-box", "<time"):
        assert semn in html, semn
    for fisier, semne in (("templates/article.html", ('class="subiect-greu-nota"', "data-pagefind-body")),
                          ("static/pasaje.js", (".subiect-greu-nota", "p.body[data-pagefind-body]"))):
        text = (RADACINA / fisier).read_text(encoding="utf-8")
        for semn in semne:
            assert semn in text, (fisier, semn)


@pytest.mark.skipif(shutil.which("node") is None, reason="node lipseste")
def test_potrivirea_pasajelor_in_node():
    rez = subprocess.run(["node", "--test", "tests/pasaje.test.cjs"], cwd=RADACINA, timeout=60,
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert rez.returncode == 0, rez.stdout[-2000:]
