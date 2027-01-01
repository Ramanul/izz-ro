"""Fixturi comune suitei.

Exista pentru un singur motiv: trei fisiere de test citeau `output/` si randau DOAR daca
fisierul cautat lipsea, deci dadeau verdict despre orice artefact ramas pe disc — de la alt
commit, de la un build partial, de la rularea anterioara.

Dovada, masurata pe 2026-08-05 inainte de fix, cu codul neatins: am sters o linie din
`output/sitemap.xml` (`/calendar/`) si eticheta „Verificat:" dintr-un ghid randat. Rezultat:

    FAILED tests/test_sitemap_editorial.py::test_paginile_editoriale_sunt_in_sitemap[/calendar/]
    FAILED tests/test_entities_verified.py::test_eticheta_si_avertismentul_se_exclud_pe_fiecare_ghid
    2 failed, 18 passed in 1.79s

1.79 secunde inseamna ca nu s-a randat nimic: testele raportau despre disc, nu despre cod.
Invers, la fel de rau — un artefact vechi dar complet trece testele si ascunde o regresie reala.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import pytest

import poarta_stare

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output")

# E0 fetch_deep (plan-paradigma-izz.md §3): suitele care cheamă `process_new` direct nu
# trebuie să facă rețea pe URL-urile de fixture și să scrie `data/deep_meta.json`. Cârligul
# citește comutatorul la fiecare apel, deci un test care chiar vrea etapa o poate porni cu
# monkeypatch.setenv("IZZ_FETCH_DEEP", "1"). Verificarea reală a etapei rămâne la
# test_fetch_deep.py (care parchează granita `fetch._deschide`) și la `--dry-run`.
os.environ.setdefault("IZZ_FETCH_DEEP", "0")


# Numerele de ajutor expira la `valabilitate_zile` dupa `verificat_la`: pe site e voit, in
# teste ar fi oprit publicarea in iunie 2027 fara nicio schimbare de cod. In teste sunt mereu
# proaspat verificate; vechimea datelor reale o avertizeaza verifica-ajutor.yml inainte de expirare.
@pytest.fixture(autouse=True)
def _ajutor_proaspat(monkeypatch):
    from generator import ajutor

    incarca = ajutor._incarca
    azi = datetime.now(timezone.utc).date().isoformat()

    def proaspat():
        cfg = dict(incarca())
        cfg["intrari"] = [dict(e, verificat_la=azi) if e.get("verificat_la") else e
                          for e in cfg.get("intrari") or []]
        return cfg

    monkeypatch.setattr(ajutor, "_incarca", proaspat)


# --- garzile care citesc stare COMISA si MUTABILA -----------------------------------
# Motivatia, cifrele si invariantul sunt in `tests/poarta_stare.py`. Aici e doar cablajul.
def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        f"{poarta_stare.MARCAJ}: verdictul depinde de stare comisa si mutabila "
        "(data/articles.json, istoricul de merge al lui main), nu de diff-ul testat.",
    )


def pytest_collection_modifyitems(items):
    motiv = poarta_stare.motiv_neblocant()
    if motiv is None:
        return
    for item in items:
        if item.get_closest_marker(poarta_stare.MARCAJ):
            item.add_marker(pytest.mark.xfail(reason=motiv, strict=False, run=True))


# --- niciun test nu are voie sa scrie starea comisa a productiei ---------------------
#
# Masurat 2026-09-11: `tests/test_slug_stabil.py` chema `main.run(dry_run=False)` cu
# `state.STATE_PATH` redirectionat in `tmp_path`, dar `jurnal_triage.cale()` si-o ia din
# `config.ROOT` — deci FIECARE rulare locala a suitei adauga doua randuri in
# `data/triage_log.jsonl`, fisier pe care `build.yml` il comite. Poluarea nu strica niciun
# test: se strecoara in jurnalul de observabilitate al productiei, adica exact in datele pe
# care se masoara over-blocking-ul la ingestie. Un test care minte despre productie e mai rau
# decat unul care pica.
#
# Garda e pe CLASA, nu pe cazul gasit: acelasi tipar (redirectezi o cale, uiti alta) poate
# reveni oricand prin alt test. Verifica dupa fiecare test, ca sa numeasca vinovatul.
STARE_COMISA = (
    "data/triage_log.jsonl",
    "data/takedown_log.jsonl",
    "data/articles.json",
    "data/feed_cache.json",
    "data/deep_meta.json",
    "data/memory_ledger.json",
)


@pytest.fixture(autouse=True)
def _memoria_subiectelor_in_tmp(tmp_path, monkeypatch):
    """E4: `memorie.CALE` stă în `data/`, comis de `build.yml`. Orice test care trece prin
    `main.run` ar scrie acolo — garda e pe clasă (toate testele), nu pe testele găsite azi."""
    from generator import memorie
    monkeypatch.setattr(memorie, "CALE", str(tmp_path / "memory_ledger.json"))


def _amprenta_stare() -> dict[str, tuple[int, float] | None]:
    amprente: dict[str, tuple[int, float] | None] = {}
    for rel in STARE_COMISA:
        cale = os.path.join(ROOT, rel)
        try:
            st = os.stat(cale)
        except OSError:
            amprente[rel] = None
        else:
            amprente[rel] = (st.st_size, st.st_mtime)
    return amprente


@pytest.fixture(autouse=True)
def _starea_comisa_ramane_neatinsa():
    inainte = _amprenta_stare()
    yield
    schimbate = [rel for rel, a in _amprenta_stare().items() if a != inainte[rel]]
    assert not schimbate, (
        "testul a modificat starea COMISA a productiei: " + ", ".join(schimbate) + ".\n"
        "Redirectioneaza calea in `tmp_path` (monkeypatch), nu lasa testul sa scrie in "
        "fisierele pe care le comite `build.yml`."
    )


# Cat lasam randarea sa dureze. NU o constanta: exact o constanta a rotit tacut aici.
# Cifra dinainte era 600 s, aleasa cand randarea lua ~86 s ("~7x randarea normala"). Pe
# 2026-08-28 aceeasi randare ia 638 s — cu 38 peste plafon — si toate cele cinci fisiere care
# depind de fixtura asta ies ERROR. Nimic nu se stricase: corpusul crescuse de la ~4.600 la
# 10.742 de articole dupa ce `ARTICLE_TTL_DAYS` a trecut 7 -> 30 (#197), iar plafonul fix a
# ramas pe loc. La regim stabilizat (~24.660 de articole, masurat 822/zi x TTL 30) randarea
# ajunge la ~1.450 s, deci orice cifra fixa pe care as pune-o azi ar rota la fel pana in
# octombrie.
#
# De-asta se scaleaza cu corpusul, nu cu calendarul. Masurat 2026-08-28: 638 s / 10.742
# articole = 59 ms/articol pe cutia asta. Factorul de mai jos e 2x acela, ca sa acopere un
# runner de CI mai lent decat mediul de dezvoltare, si tot ramane departe de plafonul implicit
# de 6 ore al GitHub Actions — care e adevaratul lucru de evitat: acolo jobul raporteaza
# "cancelled", nu cauza.
SECUNDE_PER_ARTICOL = 0.12
LIMITA_MINIMA = 900


def _numar_articole() -> int:
    """Cate articole are starea. 0 dacă fisierul lipseste sau nu se poate citi — apelantul
    cade atunci pe LIMITA_MINIMA, care e comportamentul sigur."""
    try:
        with open(os.path.join(ROOT, "data", "articles.json"), encoding="utf-8") as fh:
            date = json.load(fh)
    except (OSError, ValueError):
        return 0
    if isinstance(date, list):
        return len(date)
    if isinstance(date, dict):
        for v in date.values():
            if isinstance(v, list):
                return len(v)
    return 0


def _limita_randare() -> int:
    return max(LIMITA_MINIMA, int(_numar_articole() * SECUNDE_PER_ARTICOL))


@pytest.fixture(scope="session")
def output_randat(tmp_path_factory) -> str:
    """`output/` produs de codul curent, o singura data pe rulare de suita.

    Neconditionat: „randeaza daca lipseste" e exact bug-ul de mai sus, fiindca fisierul
    exista aproape mereu. Un test lent e mai ieftin decat un test care minte.

    O singura randare ajunge fiindca `render.build()` goleste continutul lui `output/` la
    fiecare rulare (generator/render.py, „reset output"), deci artefactul e intreg si
    coerent — nu exista drum prin care un test sa vada jumatate din randarea altcuiva.

    **Adevarat INTR-O rulare; fals intre DOUA rulari concurente** (masurat 2026-08-16).
    `output/` e o cale fixa, partajata, iar „reset output" o goleste fara niciun lock. Doua
    procese `pytest` pornite in paralel pe acelasi clone — tipic: o sesiune si un subagent
    care isi ruleaza fiecare suita — se calca reciproc: unul citeste `output/` exact cand
    celalalt tocmai l-a golit. Simptomul e o ploaie de ERRORS in testele care depind de
    fixtura asta (`test_sitemap_editorial`, `test_pagination`, `test_pagina_404`), care arata
    ca o regresie reala si nu e. Dovada: aceleasi fisiere, rulate SINGURE, dau 12 passed;
    suita intreaga rulata singura dupa aceea, 926 passed / 0 errors.
    **Deci: nu rula doua suite in paralel pe acelasi working tree.** Daca ai nevoie de
    paralelism intre agenti, dă-le `isolation: "worktree"` (CLAUDE.md §19) — clone separate
    inseamna `output/` separate. Inainte de a investiga ERRORS in testele astea, verifica
    intai daca ruleaza altcineva: o suita concurenta e cauza mult mai probabila decat un bug.
    Scope „session", nu „module": inainte se randa de pana la doua ori per suita
    (`test_pagination` neconditionat + `test_entities_verified` cand lipsea `output/ghiduri`),
    acum o singura data pentru toti consumatorii.

    **ESANTION, nu corpus complet (IZZ-0415, 2026-10-03).** Pana azi fixtura randa TOATA
    starea comisa (5.799 articole la masuratoarea din 2026-08-29; ~20.000 in octombrie):
    626 s din 647 s de suita local, ~23 min in CI, pentru ca 6 fisiere de teste sa
    verifice structura (paginare, JSON-LD, 404, ghiduri, garda editoriala, sitemap).
    Acum randeaza cele mai noi `IZZ_RENDER_ESANTION` articole (default 200 — 10 pagini
    la PAGE_SIZE=20), intr-o copie trunchiata a starii redirectata prin IZZ_STATE_PATH
    (generator/state.py). Randarea COMPLETA nu a disparut: o ruleaza de mai multe ori
    pe zi jobul `mirror` din build.yml (--render-only pe starea reala) si poate fi
    ceruta local cu IZZ_RENDER_ESANTION=0. Fixtura ramane neconditionata: randeaza
    mereu, doar corpusul e marginit.
    """
    # `timeout` NU e optional (audit 2026-08-20, [T1]). Fara el, o randare care se blocheaza din
    # ORICE motiv opreste suita la infinit, fara niciun mesaj: masurat 421 s si zero iesire, dupa
    # care sesiunea a fost oprita manual. In CI ar arde pana la plafonul implicit de 6 ore si ar
    # raporta „cancelled", nu cauza. Cazul concret care a produs masuratoarea: un checkout fara
    # `media/`, unde `render.build()` regenereaza cu Pillow doua coperti pentru fiecare dintre
    # cele ~3900 de articole in loc sa le copieze din `media/` (stiva prinsa cu `faulthandler`:
    # PIL/Image.resize <- covers._save <- render.build). 600 s = ~7x randarea normala, deci nu
    # se declanseaza pe o masina incarcata, dar taie bucla infinita.
    limita = _limita_randare()
    esantion = int(os.environ.get("IZZ_RENDER_ESANTION", "200"))
    env = dict(os.environ)
    if esantion > 0:
        # Corpus marginit, DETERMINIST: primele N articole din starea comisa. Starea e
        # sortata desc pe `published` la save (generator/state.py), deci esantionul e
        # "cele mai noi N" si se schimba doar cand se schimba starea comisa.
        with open(os.path.join(ROOT, "data", "articles.json"), encoding="utf-8") as fh:
            stare_comisa = json.load(fh)
        corpus = tmp_path_factory.mktemp("randare") / "articles.json"
        with open(corpus, "w", encoding="utf-8") as fh:
            json.dump(stare_comisa[:esantion], fh, ensure_ascii=False)
        env["IZZ_STATE_PATH"] = str(corpus)
    try:
        r = subprocess.run([sys.executable, "-m", "generator.main", "--render-only"],
                           cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limita, env=env)
    except subprocess.TimeoutExpired:
        corpus_desc = (f"esantion {esantion} articole" if esantion > 0
                       else f"{_numar_articole()} articole (starea completa)")
        raise AssertionError(
            f"TIMEOUT DE RANDARE: a depasit {limita} s (corpus: {corpus_desc}).\n"
            "Astea sunt lucruri DIFERITE, nu le confunda cu un render picat: aici procesul inca "
            "rula cand l-am taiat, deci ori e lent, ori e blocat.\n"
            "  - lent  -> corpusul a crescut peste ce acopera formula din `_limita_randare`; "
            "remasoara si ajusteaza SECUNDE_PER_ARTICOL.\n"
            "  - blocat -> cauza obisnuita e `media/` lipsa din checkout, deci copertile se "
            "regenereaza cu Pillow in loc sa fie copiate. Verifica `git sparse-checkout list`."
        ) from None
    assert r.returncode == 0, (
        f"RANDARE PICATA: a iesit cu cod {r.returncode} in mai putin de {limita} s. "
        "NU e un timeout — procesul a murit singur, cu eroarea de mai jos.\n"
        f"{r.stdout}\n{r.stderr}")
    assert os.path.isdir(OUT), "output/ lipseste si dupa randare"
    return OUT


# Jurnalele pe care pipeline-ul le ADAUGA si le comite alaturi de restul starii. Nu sunt
# artefacte de build: `data/triage_log.jsonl` e baza analizei de over-blocking, iar
# `data/takedown_log.jsonl` e urma de audit a retragerilor. Un rand fals in ele nu se vede
# ca fals — arata exact ca output de pipeline.
#
# De ce exista garda asta, masurat 2026-09-06: fixtura `ruleaza` din `test_slug_stabil.py`
# izola corect `state.STATE_PATH`, providerul, `render.build` si `fetch_all` — tot ce scria
# `main.run` CAND a fost scrisa. `jurnal_triage` a aparut dupa (PLAN UNIFICAT #5) si isi ia
# calea din `config.ROOT`, pe care fixtura nu-l acopera. Rezultat: fiecare rulare locala a
# suitei adauga in jurnalul comis doua randuri cu toate contoarele pe zero, iar `git status`
# le prezinta ca munca de comis. Lectia nu e „fixtura era gresita" — era corecta la scriere.
# E ca izolarea enumerata pe scriitori putrezeste cand apare un scriitor nou, deci trebuie
# verificata mecanic, nu prin recitirea fixturii.
_JURNALE_COMISE = ("triage_log.jsonl", "takedown_log.jsonl")


def _amprenta_jurnale() -> dict:
    """(dimensiune, mtime_ns) per jurnal; None daca lipseste. Stat, nu continut: fisierele
    cresc cu o rulare de pipeline pe ora si suita are ~1500 de teste."""
    amprente = {}
    for nume in _JURNALE_COMISE:
        try:
            st = os.stat(os.path.join(ROOT, "data", nume))
            amprente[nume] = (st.st_size, st.st_mtime_ns)
        except FileNotFoundError:
            amprente[nume] = None
    return amprente


@pytest.fixture(autouse=True)
def jurnalele_comise_raman_neatinse():
    """Pica testul care scrie in jurnalele comise din `data/`, si il numeste.

    Repara si murdaria, dar DOAR pentru cazul curat de append (dimensiunea a crescut,
    fisierul exista si inainte): atunci trunchierea la dimensiunea dinainte reface octet
    cu octet. Orice alta mutatie — rescriere, stergere, fisier aparut din nimic — se
    raporteaza fara sa se atinga, fiindca nu stim ce era acolo.
    """
    inainte = _amprenta_jurnale()
    yield
    dupa = _amprenta_jurnale()
    murdare = [n for n in _JURNALE_COMISE if inainte[n] != dupa[n]]
    if not murdare:
        return
    nereparate = []
    for nume in murdare:
        vechi, nou = inainte[nume], dupa[nume]
        if vechi is not None and nou is not None and nou[0] > vechi[0]:
            with open(os.path.join(ROOT, "data", nume), "r+", encoding="utf-8") as fh:
                fh.truncate(vechi[0])
        else:
            nereparate.append(nume)
    raise AssertionError(
        f"IZOLARE SCAPATA: testul a scris in jurnalul comis data/{', data/'.join(murdare)}.\n"
        "Nu e un fisier temporar: pipeline-ul il comite, deci randul tau ajunge in istoria "
        "reala si arata ca output de pipeline.\n"
        "Fix: izoleaza scriitorul in fixtura testului (ex. monkeypatch pe `jurnal_triage.cale` "
        "sau pe `config.ROOT`), nu adauga o exceptie aici.\n"
        + (f"NEREPARAT (mutatie care nu e append, nu se atinge): {nereparate}"
           if nereparate else "Continutul dinainte a fost refacut prin trunchiere."))
