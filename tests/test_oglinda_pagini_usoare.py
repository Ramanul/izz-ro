"""Pe oglinda GitHub Pages, pagina de articol e scrisa usor (`ARTICLE_LIGHT_PAGES=1`).

DE CE EXISTA. Masurat 2026-12-23: 34.882 de articole in fereastra TTL x 19,3 KB, plus restul
paginilor, umpleau singure plafonul oglinzii. Fiecare publicare le readucea pe toate, pasul `plafon` taia cele mai vechi
~8.000, iar paginile expirate — singurele care exista DOAR pe oglinda — se pierdeau primele.
Pagina usoara pastreaza stirea, provenienta si ce cer `bannerArhiva` din worker si
`curata_oglinda.data_pagina`; restul (meniu, JSON-LD, scripturi, data zilei) nu ajunge acolo.
"""
import re
from pathlib import Path

import pytest
import yaml

from generator import config, editorial, publication, render
from tools import curata_oglinda

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def articol():
    return {"model": "B", "category": "local", "slug": "anunt-pilot",
            "url": "https://institution.example/notice/",
            "title": "Instituția anunță un calendar pentru serviciul public",
            "teaser": "Calendarul este o informație anunțată, nu un rezultat verificat.",
            "original_link": "https://institution.example/notice/", "source_name": "Instituția",
            "published": "2026-10-14T08:00:00Z", "processed_by": "gemini"}


def _randeaza(monkeypatch, iesire, articol, usoare):
    monkeypatch.setattr(config, "ARTICLE_LIGHT_PAGES", usoare)
    monkeypatch.setattr(config, "ARTICLE_IMAGE_FILES", False)
    monkeypatch.setattr(render, "OUT_DIR", str(iesire))
    monkeypatch.setattr(render, "_quality_gate", lambda _a: True)
    monkeypatch.setattr(editorial, "load_annotations", lambda: {})
    monkeypatch.setattr(publication, "load", lambda: {})
    render.build([dict(articol)])

    def citeste(cale):
        return (iesire / cale / "index.html").read_text(encoding="utf-8")
    return citeste("local/anunt-pilot"), citeste("local")


def test_primarul_pastreaza_pagina_intreaga(monkeypatch, tmp_path, articol):
    pagina, _ = _randeaza(monkeypatch, tmp_path / "o", articol, usoare=False)
    for bucata in ("application/ld+json", 'class="subnav"', 'class="dateline"', 'class="share"',
                   "data-pagefind-filter", "izz-editorial-version", "/static/push.js?v="):
        assert bucata in pagina, bucata


def test_pagina_usoara_pastreaza_stirea_si_provenienta(monkeypatch, tmp_path, articol):
    pagina, categorie = _randeaza(monkeypatch, tmp_path / "o", articol, usoare=True)
    assert articol["title"] in pagina and articol["teaser"] in pagina
    assert pagina.count('class="sources-box"') == 1
    assert f'href="{articol["original_link"]}"' in pagina
    assert 'rel="canonical" href="https://izz.ro/local/anunt-pilot/"' in pagina
    assert 'name="digitalSourceType"' in pagina and "sintetizate automat" in pagina
    for legal in ("/legal/corrections/", "/legal/takedown/", "/legal/contact/", "/legal/ranit/"):
        assert legal in pagina, legal
    # Restul paginilor raman intregi: doar articolul supravietuieste expirarii.
    assert "application/ld+json" in categorie and 'class="subnav"' in categorie


def test_pagina_usoara_e_valida_pentru_worker_si_pentru_taiere(monkeypatch, tmp_path, articol):
    pagina, _ = _randeaza(monkeypatch, tmp_path / "o", articol, usoare=True)
    assert curata_oglinda.data_pagina(pagina.encode("utf-8")) == "2026-10-14"
    assert 'article:published_time" content="2026-10-14T08:00:00Z"' in pagina   # bannerArhiva
    assert pagina.count("<main") == 1 and pagina.rstrip().endswith("</html>")
    for deschis, inchis in (("<header", "</header>"), ("<div", "</div>"), ("<nav", "</nav>"),
                            ("<footer", "</footer>")):
        assert pagina.count(deschis) == pagina.count(inchis), deschis


def test_pagina_usoara_are_sub_jumatate_din_volum(monkeypatch, tmp_path, articol):
    intreaga, _ = _randeaza(monkeypatch, tmp_path / "a", articol, usoare=False)
    usoara, _ = _randeaza(monkeypatch, tmp_path / "b", articol, usoare=True)
    assert len(usoara.encode()) < len(intreaga.encode()) * 0.45


def test_pagina_usoara_nu_se_schimba_cand_se_schimba_doar_site_ul(monkeypatch, tmp_path, articol):
    """Altfel fiecare publicare ar rescrie toate paginile si ar umfla istoricul git al oglinzii."""
    prima, _ = _randeaza(monkeypatch, tmp_path / "a", articol, usoare=True)
    monkeypatch.setattr(render, "_asset_ver", lambda: dict.fromkeys(_versiuni, "ffffffff"))
    monkeypatch.setattr(publication, "revisions", lambda _c: {**_revizii, "version": "alta"})
    a_doua, _ = _randeaza(monkeypatch, tmp_path / "b", articol, usoare=True)
    assert prima == a_doua
    assert not re.search(r"/static/[^\"]+\?v=", prima)
    # Neversionate, deci cu numele lor si cu viata scurta in cache: `/static/styles.css` e
    # `immutable` 30 de zile si ar lasa pagina din arhiva cu stilul vechi.
    assert re.findall(r'/static/([^"?]+\.(?:css|js))', prima) == ["arhiva.css", "arhiva.js"]
    for script in ("push.js", "pwa.js", "judet.js", "intreaba.js", "editorial-updates.js"):
        assert script not in prima


_versiuni = render._asset_ver()
_revizii = publication.revisions({})


def test_fisierele_arhivei_au_tot_stilul_si_viata_scurta_in_cache(monkeypatch, tmp_path, articol):
    _randeaza(monkeypatch, tmp_path / "o", articol, usoare=False)   # si primarul le are
    stil = (tmp_path / "o" / "static" / "arhiva.css").read_text(encoding="utf-8")
    for sursa in ("fonts.css", "styles.css"):
        assert (ROOT / "static" / sursa).read_text(encoding="utf-8") in stil, sursa
    tema = (ROOT / "static" / "theme.js").read_text(encoding="utf-8")
    assert (tmp_path / "o" / "static" / "arhiva.js").read_text(encoding="utf-8") == tema
    antete = (tmp_path / "o" / "_headers").read_text(encoding="utf-8")
    regula = antete.split("/static/arhiva.*\n", 1)[1].split("\n/", 1)[0]
    assert "! Cache-Control" in regula and "max-age=86400" in regula and "immutable" not in regula


def test_doar_jobul_mirror_scrie_pagini_usoare():
    joburi = yaml.safe_load((ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8"))["jobs"]
    pasi = [(nume, pas) for nume, job in joburi.items() for pas in job.get("steps", [])]
    cu_comutator = [nume for nume, pas in pasi if "ARTICLE_LIGHT_PAGES" in (pas.get("env") or {})]
    assert cu_comutator == ["mirror"]
    assert config.ARTICLE_LIGHT_PAGES is False
