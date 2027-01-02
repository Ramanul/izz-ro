"""Masurarea oglinzii, rescrierea paginilor si plafonul automat.

Testele de capat la capat ruleaza pe un repo git REAL, cu clona fara fisiere si push obisnuit,
fiindca exact combinatia asta (bare + shallow + partial + fast-import) e partea care nu se
poate dovedi prin citire. Pe `file://` nu exista GitHub, deci retea si autentificare raman
neacoperite aici; ele se verifica la prima rulare reala.
"""
import subprocess
from datetime import date

import pytest

from tools import curata_oglinda as curata
from tools import masoara_oglinda as masurare

AZI = date(2026, 11, 5)
COPERTA = "https://izz.ro/local/a-1/cover.jpg?v=abc123"
PAGINA_CU_IMAGINI = f"""<html><head>
<meta property="og:image" content="{COPERTA}">
<meta name="twitter:image" content="{COPERTA}">
<script type="application/ld+json">{{"datePublished": "2026-09-20T08:00:00+00:00", "image": ["{COPERTA}"]}}</script>
</head><body><article>
  <h1>Titlu</h1>
  <figure class="article-art-fig">
    <picture>
      <source srcset="/local/a-1/photo.webp?v=11" type="image/webp">
      <img class="article-art" src="/local/a-1/photo.jpg?v=22" alt="Nume">
    </picture>
    <figcaption class="art-credit">Foto: Autor · Wikimedia Commons · CC BY 4.0</figcaption>
  </figure>
  <p>Textul articolului.</p>
</article></body></html>
"""
PAGINA_CURATA = """<html><head><meta property="og:image" content="https://izz.ro/og/local.jpg?v=9">
<script type="application/ld+json">{"datePublished": "2026-10-20T08:00:00+00:00"}</script>
</head><body><article><figure class="arhiva-foto"><img src="/portraits/x.webp"></figure></article></body></html>
"""
PAGINARE_VECHE = ('<article class="card"><a class="card-media card-media--fullbleed" href="/local/a-1/" '
                  'tabindex="-1"><picture><source srcset="/local/a-1/photo.webp?v=1"><img src="/local/a-1/photo.jpg?v=2">'
                  '</picture></a>\n  <p class="card-credit">Foto: Autor</p><h3>Titlu</h3></article>')


def test_rescrierea_scoate_toate_referintele():
    noua = curata.rescrie_pagina(PAGINA_CU_IMAGINI)
    assert not curata.REFERINTA.search(noua)
    assert noua.count("https://izz.ro/og/local.jpg") == 3
    assert "art-credit" not in noua and "<figure" not in noua
    assert "<p>Textul articolului.</p>" in noua


def test_pagina_fara_imagini_ramane_identica_la_octet():
    assert curata.rescrie_pagina(PAGINA_CURATA) == PAGINA_CURATA


def test_cardul_vechi_pierde_imaginea_si_creditul():
    noua = curata.rescrie_pagina(PAGINARE_VECHE)
    assert not curata.REFERINTA.search(noua)
    assert "card-credit" not in noua and "<h3>Titlu</h3>" in noua


@pytest.mark.parametrize("cale,e_imagine", [
    ("local/a-1/cover.jpg", True), ("extern/b/photo.webp", True), ("sport/c/art.jpg", True),
    ("leads/x.jpg", False), ("portraits/x.webp", False), ("og/local.jpg", False),
    ("local/a-1/index.html", False), ("static/cover.jpg", False), ("subiect/x/photo.jpg", False),
])
def test_doar_imaginile_de_articol_sunt_vizate(cale, e_imagine):
    assert bool(curata.IMAGINE.fullmatch(cale)) is e_imagine


@pytest.mark.parametrize("cale,e_articol", [
    ("local/a-1/index.html", True), ("local/130/index.html", False),
    ("subiect/x/index.html", False), ("local/index.html", False),
])
def test_plafonul_taie_doar_pagini_de_articol(cale, e_articol):
    assert bool(curata.ARTICOL.fullmatch(cale)) is e_articol


@pytest.mark.parametrize("mb,stare", [(900, "ok"), (901, "avertizare"), (950, "avertizare"),
                                      (951, "taiere"), (980, "taiere"), (981, "rosu")])
def test_pragurile_garzii(mb, stare):
    assert masurare.verdict(mb * masurare.MB) == stare


def test_masurarea_nu_are_voie_sa_ramana_trunchiata():
    def api(cale):
        if cale.endswith(f"trees/{masurare.RAMURA}"):
            return {"truncated": False, "tree": [{"path": "a.txt", "type": "blob", "size": 5, "sha": "1"},
                                                 {"path": "local", "type": "tree", "sha": "2"}]}
        if cale.endswith("trees/2?recursive=1"):
            return {"truncated": True, "tree": []}
        if cale.endswith("trees/2"):
            return {"truncated": False, "tree": [{"path": "b.html", "type": "blob", "size": 7, "sha": "3"},
                                                 {"path": "x", "type": "tree", "sha": "4"}]}
        return {"truncated": False, "tree": [{"path": "c.html", "type": "blob", "size": 11, "sha": "5"}]}

    assert masurare.arbore(api) == {"a.txt": 5, "local/b.html": 7, "local/x/c.html": 11}


def test_slugul_neobisnuit_nu_scapa_de_verificare():
    html = '<img src="/local/Slug_Vechi/photo.jpg">'
    assert curata.IMAGINE.fullmatch("local/Slug_Vechi/photo.jpg") and curata.REFERINTA.search(html)


def test_masurarea_refuza_o_coborare_fara_sfarsit(monkeypatch):
    monkeypatch.setattr(masurare, "MAX_APELURI", 3)
    fiu = {"truncated": False, "tree": [{"path": f"d{i}", "type": "tree", "sha": str(i)} for i in range(9)]}

    def api(cale):
        return {"truncated": True, "tree": []} if cale.endswith("recursive=1") else fiu

    with pytest.raises(RuntimeError, match="peste 3"):
        masurare.arbore(api)


def test_masurarea_refuza_o_radacina_trunchiata():
    with pytest.raises(RuntimeError):
        masurare.arbore(lambda _cale: {"truncated": True, "tree": []})


def test_taierea_incepe_cu_cele_mai_vechi():
    pagini = [("2026-10-01", "local/c/index.html", 10), ("2026-09-01", "local/a/index.html", 10),
              ("2026-09-02", "local/b/index.html", 10), *[("2026-10-02", f"local/p{i}/index.html", 1)
                                                          for i in range(5)]]
    assert curata.alege_de_taiat(pagini, 15, AZI) == (["local/a/index.html", "local/b/index.html"], 20)


def test_taierea_refuza_paginile_recente():
    with pytest.raises(curata.Refuz, match="ultimele 21 zile"):
        curata.alege_de_taiat([("2026-10-20", "local/a/index.html", 10)], 5, AZI)


def test_taierea_refuza_cand_nu_ajunge():
    with pytest.raises(curata.Refuz, match="elibereaza doar"):
        curata.alege_de_taiat([("2026-09-01", "local/a/index.html", 10)], 50, AZI)


def test_taierea_refuza_o_arhiva_golita():
    pagini = [(f"2026-09-{i + 1:02d}", f"local/p{i}/index.html", 10) for i in range(10)]
    with pytest.raises(curata.Refuz, match="peste 30%"):
        curata.alege_de_taiat(pagini, 40, AZI)


def _git(cwd, *argumente):
    return subprocess.run(["git", *argumente], cwd=cwd, check=True, capture_output=True).stdout.decode().strip()


@pytest.fixture
def oglinda(tmp_path):
    """Un `gh-pages` adevarat, servit ca remote `file://`, cu filtrare permisa ca pe GitHub."""
    lucru = tmp_path / "lucru"
    lucru.mkdir()
    _git(lucru, "init", "-q", "-b", masurare.RAMURA)
    _git(lucru, "config", "user.email", "t@example.org")
    _git(lucru, "config", "user.name", "t")
    fisiere = {
        "og/local.jpg": "o", "leads/x.jpg": "l", "portraits/x.webp": "p",
        "local/a-1/index.html": PAGINA_CU_IMAGINI, "local/a-1/cover.jpg": "c" * 500,
        "local/a-1/photo.jpg": "f" * 500, "local/a-1/photo.webp": "w" * 500,
        "local/orfan/cover.jpg": "x" * 500, "local/b-2/index.html": PAGINA_CURATA,
        "local/130/index.html": PAGINARE_VECHE,
    }
    for cale, continut in fisiere.items():
        tinta = lucru / cale
        tinta.parent.mkdir(parents=True, exist_ok=True)
        tinta.write_text(continut, encoding="utf-8", newline="\n")
    _git(lucru, "add", "-A")
    _git(lucru, "commit", "-qm", "deploy")
    goala = tmp_path / "oglinda.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(lucru), str(goala)], check=True)
    _git(goala, "config", "uploadpack.allowFilter", "true")
    _git(goala, "config", "uploadpack.allowAnySHA1InWant", "true")
    return goala


def test_curatarea_publica_un_commit_normal(oglinda):
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    rezultat = curata.curata_imagini(uri, aplica=True, tinta=uri)
    assert (rezultat["imagini"], rezultat["pagini"]) == (4, 2)

    assert _git(oglinda, "rev-parse", f"{masurare.RAMURA}~1") == inainte   # fara rescriere de istoric
    ramase = _git(oglinda, "ls-tree", "-r", "--name-only", masurare.RAMURA).splitlines()
    assert not [c for c in ramase if curata.IMAGINE.fullmatch(c)]
    assert {"og/local.jpg", "leads/x.jpg", "portraits/x.webp"} <= set(ramase)
    assert not curata.REFERINTA.search(_git(oglinda, "show", f"{masurare.RAMURA}:local/a-1/index.html"))
    assert not curata.REFERINTA.search(_git(oglinda, "show", f"{masurare.RAMURA}:local/130/index.html"))

    # A doua rulare nu mai are ce face, deci nu adauga un commit gol.
    assert curata.curata_imagini(uri, aplica=True, tinta=uri)["commit"] is None


def test_simularea_nu_publica_nimic(oglinda):
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    assert curata.curata_imagini(uri, aplica=False, tinta=uri)["imagini"] == 4
    assert _git(oglinda, "rev-parse", masurare.RAMURA) == inainte


def test_refuza_daca_ramane_o_referinta_necunoscuta(oglinda, tmp_path):
    lucru = tmp_path / "al-doilea"
    subprocess.run(["git", "clone", "-q", str(oglinda), str(lucru)], check=True)
    _git(lucru, "config", "user.email", "t@example.org")
    _git(lucru, "config", "user.name", "t")
    (lucru / "local" / "c-3").mkdir()
    (lucru / "local" / "c-3" / "index.html").write_text(
        '<img src="/local/a-1/photo.jpg">', encoding="utf-8")
    _git(lucru, "add", "-A")
    _git(lucru, "commit", "-qm", "sablon necunoscut")
    _git(lucru, "push", "-q", "origin", masurare.RAMURA)
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    with pytest.raises(curata.Refuz, match="dupa rescriere"):
        curata.curata_imagini(uri, aplica=True, tinta=uri)
    assert _git(oglinda, "rev-parse", masurare.RAMURA) == inainte


def test_plafonul_sterge_directorul_paginii_vechi(oglinda, monkeypatch):
    monkeypatch.setattr(curata, "MAX_FRACTIE", 1.0)
    uri = oglinda.as_uri()
    marimi = {"local/a-1/index.html": 130 * masurare.MB, "local/b-2/index.html": 40 * masurare.MB,
              "portraits/x.webp": 780 * masurare.MB}
    rezultat = curata.taie_la_plafon(uri, True, marimi, AZI.replace(month=12), tinta=uri)
    assert rezultat["sterse"] == ["local/a-1"]
    ramase = _git(oglinda, "ls-tree", "-r", "--name-only", masurare.RAMURA).splitlines()
    assert "local/b-2/index.html" in ramase and not [c for c in ramase if c.startswith("local/a-1/")]
    assert "local/130/index.html" in ramase    # paginarea nu e arhiva, nu se taie


def test_jobul_mirror_ruleaza_plafonul_dupa_publicare():
    """Promisiunea din docstringul uneltei („la fiecare rulare a jobului mirror, după
    publicare") trebuie să existe și în workflow, altfel plafonul e o unealtă pe care nimeni
    n-o cheamă: măsurat 7 nov 2026, arborele publicat ajunsese la 904 MB din plafonul de
    1 GB al platformei, fără ca nimic să-l oprească."""
    import re
    from pathlib import Path

    yml = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "build.yml"
    sursa = yml.read_text(encoding="utf-8")
    potrivire = re.search(r"^  mirror:\n(.*?)(?=^  [a-z][a-z0-9-]*:\n|\Z)", sursa, re.S | re.M)
    assert potrivire, "jobul `mirror` a dispărut din build.yml"
    job = potrivire.group(1)
    assert "curata_oglinda.py plafon --aplica" in job, (
        "jobul `mirror` publică cu keep_files, dar nu cheamă plafonul: oglinda crește până "
        "cade pe plafonul platformei")
    assert job.index("Publica pe mirror") < job.index("curata_oglinda.py plafon --aplica"), (
        "plafonul trebuie să ruleze DUPĂ publicare, altfel măsoară arborele de dinainte")
    assert "MIRROR_DEPLOY_KEY: ${{ secrets.MIRROR_DEPLOY_KEY }}" in job


def test_retragerea_sterge_tot_directorul_paginii(oglinda):
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    rezultat = curata.retrage(uri, aplica=True, pagini={"/local/a-1/", "/sport/lipsa/"}, tinta=uri)
    assert rezultat["sterse"] == ["local/a-1"]
    assert _git(oglinda, "rev-parse", f"{masurare.RAMURA}~1") == inainte   # fara rescriere de istoric
    ramase = _git(oglinda, "ls-tree", "-r", "--name-only", masurare.RAMURA).splitlines()
    assert not [c for c in ramase if c.startswith("local/a-1/")]
    assert "local/b-2/index.html" in ramase
    # A doua rulare nu mai gaseste nimic, deci nu adauga un commit gol.
    assert curata.retrage(uri, aplica=True, pagini={"/local/a-1/"}, tinta=uri)["commit"] is None


def test_simularea_retragerii_nu_publica(oglinda):
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    assert curata.retrage(uri, aplica=False, pagini={"/local/a-1/"}, tinta=uri)["fisiere"] == 4
    assert _git(oglinda, "rev-parse", masurare.RAMURA) == inainte


@pytest.mark.parametrize("pagina", ["/local/", "/local/130/", "/local/../og/", "local/a-1/", "/og/x/",
                                    "/local/a-1?ref=1/", "/local/A-1/"])
def test_retragerea_refuza_o_cale_care_nu_e_articol(pagina):
    with pytest.raises(curata.Refuz):
        curata.selecteaza_retrase({"local/a-1/index.html": "s"}, {pagina})


def test_prefixul_nu_prinde_slugul_vecin():
    fisiere = {"local/a-1/index.html": "s", "local/a-10/index.html": "s"}
    assert curata.selecteaza_retrase(fisiere, {"/local/a-1/"}) == ["local/a-1/index.html"]


def test_calea_gresita_e_refuzata_inainte_de_clonare(tmp_path):
    # Sursa nu exista: daca s-ar clona intai, eroarea ar fi de git, nu Refuz.
    with pytest.raises(curata.Refuz):
        curata.retrage((tmp_path / "nu-exista").as_uri(), aplica=False, pagini={"/local/"})


def test_subdirectoarele_paginii_nu_se_numara_ca_pagini():
    fisiere = ["local/a-1/index.html", "local/a-1/img/x.jpg", "sport/b/index.html"]
    assert curata.pagini_din(fisiere) == ["local/a-1", "sport/b"]


def test_fara_pagini_nu_cloneaza(tmp_path):
    # Sursa nu exista: o clonare ar pica; lista goala trebuie sa iasa inainte.
    rezultat = curata.retrage((tmp_path / "nu-exista").as_uri(), aplica=True, pagini=set())
    assert rezultat == {"fisiere": 0, "commit": None, "sterse": []}


# --- Tranșa 2: orphan-push (commit fără părinte, force-with-lease, doar oglinda) ---

def test_orphanul_rupe_istoricul_si_scoate_pagina(oglinda):
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    rezultat = curata.orphan(uri, aplica=True, pagini={"/local/a-1/"}, tinta=uri)
    assert rezultat["orphan"] is True and rezultat["sterse"] == ["local/a-1"]
    assert _git(oglinda, "rev-parse", masurare.RAMURA) != inainte
    # Commit fără părinte: un singur commit în istoricul ramurii (ancestry rupt).
    assert _git(oglinda, "rev-list", "--count", masurare.RAMURA) == "1"
    ramase = _git(oglinda, "ls-tree", "-r", "--name-only", masurare.RAMURA).splitlines()
    assert not [c for c in ramase if c.startswith("local/a-1/")]
    assert "local/b-2/index.html" in ramase


def test_orphanul_simulat_nu_publica(oglinda):
    inainte = _git(oglinda, "rev-parse", masurare.RAMURA)
    uri = oglinda.as_uri()
    rezultat = curata.orphan(uri, aplica=False, pagini={"/local/a-1/"}, tinta=uri)
    assert rezultat["fisiere"] == 4 and rezultat["commit"]
    assert _git(oglinda, "rev-parse", masurare.RAMURA) == inainte


def test_orphanul_refuza_alta_ramura():
    with pytest.raises(curata.Refuz, match="ramura oglinzii"):
        curata.orphan("file:///nu-exista", aplica=False, pagini={"/local/a-1/"}, ramura="main")


def test_orphanul_fara_pagini_nu_cloneaza(tmp_path):
    rezultat = curata.orphan((tmp_path / "nu-exista").as_uri(), aplica=False, pagini=set())
    assert rezultat == {"fisiere": 0, "commit": None, "sterse": [], "orphan": True}


def test_orphanul_refuza_o_cale_care_nu_e_articol():
    with pytest.raises(curata.Refuz):
        curata.orphan("file:///nu-exista", aplica=False, pagini={"/local/"})


@pytest.mark.parametrize("in_ttl,cod", [(0, 0), (7, 1)])
def test_taierea_paginilor_inca_active_inroseste_jobul(monkeypatch, capsys, in_ttl, cod):
    """Luni la rand plafonul a taiat pagini pe care publicarea urmatoare le readucea, tacut."""
    monkeypatch.setattr(masurare, "arbore", lambda: {"local/a/index.html": 960 * masurare.MB})
    monkeypatch.setattr(masurare, "cere_api", lambda _c: {"size": 1})
    monkeypatch.setattr(masurare, "raport", lambda *_a: "")
    monkeypatch.setattr(masurare, "publica_raport", lambda _t: None)
    monkeypatch.setattr(curata, "taie_la_plafon", lambda *_a: {
        "pagini": 9, "eliberat": 110 * masurare.MB, "commit": "x", "sterse": [], "in_ttl": in_ttl})
    assert curata.comanda_plafon(True) == cod
    assert ("::error::plafon: 7 din paginile taiate" in capsys.readouterr().out) is bool(in_ttl)


def test_taierea_numara_paginile_din_fereastra(oglinda, monkeypatch):
    monkeypatch.setattr(curata, "MAX_FRACTIE", 1.0)
    marimi = {"local/a-1/index.html": 130 * masurare.MB, "portraits/x.webp": 820 * masurare.MB}
    uri = oglinda.as_uri()
    for ttl, asteptat in ((1, 0), (3650, 1)):
        monkeypatch.setattr(curata.config, "ARTICLE_TTL_DAYS", ttl)
        assert curata.taie_la_plafon(uri, False, marimi, AZI.replace(month=12))["in_ttl"] == asteptat
