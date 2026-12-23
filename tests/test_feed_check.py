"""Regresie: `tools/feed_check.py` nu are voie sa aiba propriul lui fetch/retry/parsare.

Pana la 2026-07-25, feed_check isi reimplementa citirea RSS (urllib.request + feedparser
proprii), in loc sa cheme `generator.fetch._fetch_one_guarded` -- exact functia pe care
`fetch_all()` o foloseste in productie, pentru orice sursa (RSS, sitemap_news, html_list).

Masurat: doua rulari `feedcheck` la ~15 minute distanta, pe cod aproape identic, au raportat
1 sursa moarta si respectiv 74 -- desi verificare independenta a 4 din cele 74 (contributors,
bookhub, pl_ialomita_bucu, stirilemoldovei) a aratat ca sunt vii. Testele de mai jos nu pot
reproduce acel puseu (e o limitare tranzitorie de retea, nu de cod), dar verifica invariantul
pe care fix-ul il stabileste: rezultatul afisat de feed_check trebuie sa fie EXACT ce intoarce
fetch.py, fara nicio logica de fetch/retry in plus, ascunsa in feed_check insusi. Daca cineva
reintroduce un fetch propriu in feed_check, patch-ul de mai jos nu mai are efect si testele pica.
"""
import contextlib
import io
import sys

import tools.feed_check as feed_check
from generator import config


def _run(monkeypatch, sources, results, argv=()):
    """`results`: {key: (arts, err)} -- ce ar intoarce _fetch_one_guarded pentru fiecare sursa."""
    monkeypatch.setattr(config, "SOURCES", sources)
    monkeypatch.setattr(sys, "argv", ["feed_check.py", *argv])
    monkeypatch.setattr(feed_check, "RETRY_PAUZA_S", 0.0)  # suita nu doarme intre incercari

    def fake_guarded(key, source, cache=None):
        return results[key]

    # Patch DOAR simbolul pe care feed_check il cheama. Daca feed_check ar mai avea un
    # fetch propriu (bug-ul dinainte de fix), acest patch n-ar avea niciun efect vizibil.
    monkeypatch.setattr(feed_check, "_fetch_one_guarded", fake_guarded)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = feed_check.main()
    return code, buf.getvalue()


_SOURCES = {
    "alive":   {"name": "Alive",   "url": "https://example.invalid/alive",   "category": "general"},
    "empty":   {"name": "Empty",   "url": "https://example.invalid/empty",   "category": "general"},
    "limited": {"name": "Limited", "url": "https://example.invalid/limited", "category": "general"},
    "dead":    {"name": "Dead",    "url": "https://example.invalid/dead",    "category": "general"},
}


def test_feed_check_reflects_exactly_what_fetch_one_guarded_returns(monkeypatch):
    results = {
        "alive":   ([{"published": "2026-07-20T00:00:00+00:00"}], None),
        "empty":   ([], None),
        "limited": ([], "limited: HTTP Error 429: Too Many Requests"),
        "dead":    ([], "dead: HTTP Error 404: Not Found"),
    }

    code, out = _run(monkeypatch, _SOURCES, results)

    assert code == 1  # empty + dead -> FAIL
    assert "ok   alive" in out
    assert "GOL  empty" in out
    assert "LIMIT limited" in out and "nu inseamna sursa moarta" in out
    assert "DEAD dead" in out and "https://example.invalid/dead" in out
    assert "FAIL: 2 surse" in out
    assert "ATENTIE: 1 surse rate-limitate" in out


def test_429_dupa_retry_reusit_e_raportat_ok(monkeypatch):
    """Cazul central al bug-ului: o sursa care raspunde 429 o data si reuseste la retry-ul
    din fetch.py TREBUIE sa fie raportata 'ok', pentru ca asta e exact ce vede si productia
    (fetch_all cheama acelasi _fetch_one_guarded, cu acelasi retry). Un verificator cu fetch
    propriu, fara acelasi retry, ar fi raportat-o gresit DEAD sau LIMIT."""
    sources = {"alive": _SOURCES["alive"]}
    results = {"alive": ([{"published": "2026-07-20T00:00:00+00:00"}] * 3, None)}

    code, out = _run(monkeypatch, sources, results)

    assert code == 0
    assert "ok   alive" in out and "3 articole" in out


def test_type_sources_folosesc_acelasi_apel(monkeypatch):
    """sitemap_news / html_list treceau deja prin _fetch_one; testul confirma ca acum si
    RSS-ul simplu trece prin ACELASI apel unic, nu printr-o ramura separata."""
    sources = {
        "sitemap": {"name": "Sitemap", "url": "https://example.invalid/sitemap.xml",
                    "category": "auto", "type": "sitemap_news"},
        "rss":     _SOURCES["alive"],
    }
    results = {
        "sitemap": ([{"published": "2026-07-24T00:00:00+00:00"}], None),
        "rss":     ([{"published": "2026-07-20T00:00:00+00:00"}], None),
    }

    code, out = _run(monkeypatch, sources, results)

    assert code == 0
    assert "ok   sitemap" in out and "sitemap_news," in out
    assert "ok   rss" in out


def test_category_filter_still_works(monkeypatch):
    results = {
        "alive": ([{"published": "2026-07-20T00:00:00+00:00"}], None),
        "empty": ([], None),
    }
    code, out = _run(monkeypatch, {"alive": _SOURCES["alive"], "empty": _SOURCES["empty"]},
                      results, argv=("general",))

    assert code == 1
    assert "alive" in out and "empty" in out


def test_challenge_servit_cu_200_nu_e_sursa_moarta(monkeypatch):
    """Textul „challenge anti-bot servit cu 200 (sursa NU e moarta)" venea din fetch.py, dar
    feed_check il numara DEAD — verificatorul contrazicea sursa de adevar pe care o cheama.
    Efectul masurat: feedcheck rosu la fiecare rulare programata (46 din 46, 25 iul - 10 oct).
    """
    sources = {"challenged": _SOURCES["alive"]}
    results = {"challenged": ([], "challenged: challenge anti-bot servit cu 200 (sursa NU e moarta)")}

    code, out = _run(monkeypatch, sources, results)

    assert code == 0, "un challenge de pe IP de datacenter nu e un esec de sursa"
    assert "BLOCAT challenged" in out
    assert "NEVERIFICABIL de aici" in out
    assert "DEAD" not in out


def test_a_doua_incercare_scapa_de_o_pana_tranzitorie(monkeypatch):
    """Prima incercare poate cadea pe o pana de moment; a doua, pe acelasi cod, raspunde."""
    sources = {"puls": _SOURCES["alive"]}
    apeluri = {"n": 0}

    def fake_guarded(key, source, cache=None):
        apeluri["n"] += 1
        if apeluri["n"] == 1:
            # Pana de ROUTING (nu rate-limit — ala nu se reincearca imediat, gazda limiteaza
            # dupa frecventa si o a doua cerere o incalca din nou).
            return [], f"{key}: <urlopen error timed out>"
        return [{"published": "2026-10-11T00:00:00+00:00"}], None

    monkeypatch.setattr(config, "SOURCES", sources)
    monkeypatch.setattr(sys, "argv", ["feed_check.py"])
    monkeypatch.setattr(feed_check, "_fetch_one_guarded", fake_guarded)
    monkeypatch.setattr(feed_check, "RETRY_PAUZA_S", 0.0)

    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = feed_check.main()

    assert apeluri["n"] == 2, "sursa a fost reincercata o data"
    assert code == 0
    assert "ok   puls" in buf.getvalue()


def _run_pe_incercari(monkeypatch, sources, raspunsuri):
    """`raspunsuri`: {key: [raspunsul 1, 2, ...]}; ultimul se repeta."""
    ramase = {k: list(v) for k, v in raspunsuri.items()}
    apeluri = []

    def fake_guarded(key, source, cache=None):
        apeluri.append(key)
        return ramase[key].pop(0) if len(ramase[key]) > 1 else ramase[key][0]

    monkeypatch.setattr(config, "SOURCES", sources)
    monkeypatch.setattr(sys, "argv", ["feed_check.py"])
    monkeypatch.setattr(feed_check, "_fetch_one_guarded", fake_guarded)
    monkeypatch.setattr(feed_check, "RETRY_PAUZA_S", 0.0)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = feed_check.main()
    return code, buf.getvalue(), apeluri


def test_gazda_lenta_cateva_minute_e_reluata_la_capatul_rularii(monkeypatch):
    """newsbv, 2026-12-23: doua timeout-uri la rand, desi productia citea sursa in aceeasi zi."""
    pana = ([], "lenta: <urlopen error timed out>")
    viu = ([{"published": "2026-12-23T00:00:00+00:00"}], None)
    code, out, apeluri = _run_pe_incercari(
        monkeypatch, {"lenta": _SOURCES["alive"], "vie": _SOURCES["alive"]},
        {"lenta": [pana, pana, viu], "vie": [viu]})

    assert code == 0
    assert apeluri == ["lenta", "lenta", "vie", "lenta"], "reluarea vine dupa celelalte surse"
    assert "REVENIT lenta" in out
    assert "::error" not in out


def test_sursa_moarta_de_trei_ori_ramane_rosie(monkeypatch):
    mort = ([], "moarta: HTTP Error 404: Not Found")
    code, out, apeluri = _run_pe_incercari(monkeypatch, {"moarta": _SOURCES["dead"]},
                                           {"moarta": [mort]})

    assert code == 1
    assert len(apeluri) == 3
    assert "moarta" in out.split("::error title=feed check::")[1]


def test_carantina_nu_e_reluata_la_capat(monkeypatch):
    """Garda a respins continutul, nu reteaua: o noua cerere n-ar schimba decat zgomotul."""
    oprit = ([], "spart: SURSA IN CARANTINA: 3 iteme respinse")
    code, _, apeluri = _run_pe_incercari(monkeypatch, {"spart": _SOURCES["alive"]},
                                         {"spart": [oprit]})

    assert code == 1
    assert apeluri == ["spart"]


def test_esecul_este_adnotat_cu_numele_surselor(monkeypatch, capsys):
    """Jurnalele binare nu sunt accesibile din sandbox; adnotarea da verdictul in UI/API."""
    sources = {"moarta": _SOURCES["dead"], "goala": _SOURCES["empty"]}
    results = {"moarta": ([], "moarta: HTTP Error 404: Not Found"), "goala": ([], None)}

    code, out = _run(monkeypatch, sources, results)

    assert code == 1
    assert "::error title=feed check::" in out
    assert "moarta" in out.split("::error title=feed check::")[1]


def _locale(n, moarte):
    chei = [f"pl_test_{i}" for i in range(n)]
    viu = ([{"published": "2026-12-23T00:00:00+00:00"}], None)
    return ({k: _SOURCES["alive"] for k in chei},
            {k: ([], None) if i < moarte else viu for i, k in enumerate(chei)})


def test_uzura_surselor_locale_e_semnalata_fara_sa_inroseasca(monkeypatch):
    sources, results = _locale(20, moarte=3)
    code, out = _run(monkeypatch, sources, results)
    assert code == 0
    assert "::warning title=feed check:: 3 din 20 surse locale" in out
    assert out.count("  GOL  ") == 3, "fiecare sursa moarta ramane listata"


def test_o_publicatie_moarta_inroseste_si_cu_locale_moarte(monkeypatch):
    """Exact ce a ramas nevazut: stiripesurse si evz moarte printre 80 de primarii."""
    sources, results = _locale(20, moarte=3)
    sources["dead"] = _SOURCES["dead"]
    results["dead"] = ([], "dead: HTTP Error 404: Not Found")
    code, out = _run(monkeypatch, sources, results)
    assert code == 1
    eroare = out.split("::error title=feed check::")[1].splitlines()[0]
    assert "1 surse" in eroare and "dead" in eroare and "pl_test" not in eroare


def test_caderea_in_masa_a_surselor_locale_inroseste(monkeypatch):
    sources, results = _locale(20, moarte=6)
    code, out = _run(monkeypatch, sources, results)
    assert code == 1
    assert "6 surse moarte" in out


def test_sursa_moarta_cunoscuta_nu_inroseste_iar_revenirea_se_spune(monkeypatch):
    monkeypatch.setattr(feed_check, "MOARTE_CUNOSCUTE", {"dead": "motiv masurat"})
    sources = {"dead": _SOURCES["dead"]}
    code, out = _run(monkeypatch, sources, {"dead": ([], "dead: HTTP Error 400: Bad Request")})
    assert code == 0 and "DEAD dead" in out
    code, out = _run(monkeypatch, sources, {"dead": ([{"published": "2026-12-23T00:00:00+00:00"}], None)})
    assert code == 0 and "dead a revenit" in out


def test_sursele_moarte_cunoscute_exista_in_catalog():
    assert set(feed_check.MOARTE_CUNOSCUTE) <= set(config.SOURCES)


def _carantina(key):
    return ([], f"{key}: SURSA IN CARANTINA — garda a respins 2 din 8 iteme in aceeasi rulare; "
                "restul de 6 nu se ingereaza")


def test_carantina_unei_publicatii_cunoscute_se_semnaleaza_fara_sa_inroseasca(monkeypatch):
    """unica.ro, 2026-12-23: doua articole platite despre pariuri, garda le-a oprit."""
    monkeypatch.setattr(feed_check, "CARANTINA_CUNOSCUTA", {"alive": "motiv verificat"})
    code, out = _run(monkeypatch, {"alive": _SOURCES["alive"]}, {"alive": _carantina("alive")})
    assert code == 0
    assert "CARANTINA alive" in out and "respins 2 din 8" in out
    assert "::warning title=feed check:: 1 publicatii cunoscute in carantina" in out


def test_carantina_noua_inroseste(monkeypatch):
    """Asa s-a gasit szekelyhon: declarata in romana, scria in maghiara."""
    code, out = _run(monkeypatch, {"alive": _SOURCES["alive"]}, {"alive": _carantina("alive")})
    assert code == 1 and "alive" in out.split("::error title=feed check::")[1]


def test_primaria_in_carantina_ramane_la_uzura_locala(monkeypatch):
    sources, results = _locale(20, moarte=0)
    cheie = next(iter(sources))
    results[cheie] = _carantina(cheie)
    code, out = _run(monkeypatch, sources, results)
    assert code == 0 and "1 din 20 surse locale" in out


def test_publicatiile_din_carantina_cunoscuta_exista_in_catalog():
    assert set(feed_check.CARANTINA_CUNOSCUTA) <= set(config.SOURCES)


def test_publicatia_care_ne_refuza_e_numita_fara_sa_inroseasca(monkeypatch):
    surse = {
        "ziar": {"name": "Ziar", "url": "https://example.invalid/z", "category": "politic"},
        "pl_x": {"name": "Primaria X", "url": "https://example.invalid/p", "category": "local"},
        "viu": {"name": "Viu", "url": "https://example.invalid/v", "category": "politic"},
    }
    refuz = "challenge anti-bot servit cu 200 (sursa NU e moarta)"
    code, out = _run(monkeypatch, surse, {
        "ziar": ([], f"ziar: {refuz}"),
        "pl_x": ([], f"pl_x: {refuz}"),
        "viu": ([{"title": "t", "published": "2026-12-23"}], None),
    })
    assert code == 0
    avertisment = [r for r in out.splitlines() if "refuza serverul de aici" in r]
    assert len(avertisment) == 1
    assert avertisment[0].startswith("::warning") and "1 surse" in avertisment[0]
    assert "ziar" in avertisment[0] and "pl_x" not in avertisment[0]
