"""Logica editoriala din render.py — cea care decide CE APARE PE SITE.

Din 39 de functii, doar `_dedup` si `_grupeaza_pe_regiuni` aveau teste; `_quality_gate`,
`_diversify`, `_pick_hero` si `sources_coherent` decid ce se publica si ce se arunca (regula
„filtru de calitate", CLAUDE.md §7) si nu erau acoperite deloc.
Intrari/iesiri: functii pure — dict/lista in, bool/lista out. Zero disk, zero retea.
Acceptare: testele INGHEATA comportamentul actual. Daca unul pica dupa un refactor,
comportament vizibil s-a schimbat — asta e o decizie, nu un detaliu.
"""
from generator import config, render


def _ok(**over):
    """Articol care trece gate-ul; testele il strica pe cate un camp o data."""
    a = {
        "title": "Primaria a aprobat bugetul",
        "teaser": "Consiliul local a votat bugetul pe 2026 in sedinta de joi.",
        "original_link": "https://ex.ro/buget-2026",
        "processed_by": "gemini",
        "model": "A",
    }
    a.update(over)
    return a


# --- _quality_gate: ce se publica --------------------------------------------

def test_gate_passes_a_complete_article():
    assert render._quality_gate(_ok())


def test_gate_rejects_an_empty_or_whitespace_title():
    assert not render._quality_gate(_ok(title=""))
    assert not render._quality_gate(_ok(title="   "))


def test_gate_rejects_mixed_latin_han_tokens_but_allows_separate_scripts():
    assert not render._quality_gate(_ok(title="p计划 a fost aprobat"))
    assert not render._quality_gate(_ok(teaser="Compania p计划 a lansat produsul"))
    assert render._quality_gate(_ok(teaser="Compania 東京 a lansat produsul"))


def test_gate_reads_synthesis_for_model_c_and_teaser_otherwise():
    # Un cluster C are `synthesis`; `teaser` nu-l salveaza daca sinteza lipseste.
    assert render._quality_gate(_ok(model="C", synthesis="Sinteza din trei surse.",
                                    sources=[{"url": "https://a.ro/x-buget"},
                                             {"url": "https://b.ro/y-buget"}]))
    assert not render._quality_gate(_ok(model="C", synthesis="",
                                        teaser="teaser bun dar irelevant aici"))


def test_gate_rejects_placeholder_bodies():
    # Astea sunt exact textele de umplutura; publicarea lor e output degradat.
    for ph in ("Detalii pe sursa.", "Detalii pe surse.", ""):
        assert not render._quality_gate(_ok(teaser=ph)), ph


def test_gate_rejects_a_body_identical_to_the_title():
    t = "Primaria a aprobat bugetul"
    assert not render._quality_gate(_ok(title=t, teaser=t))


def test_gate_requires_at_least_one_source():
    assert not render._quality_gate(_ok(original_link="", sources=[]))
    # oricare dintre cele doua e de ajuns
    assert render._quality_gate(_ok(original_link="", sources=[{"url": "https://a.ro/x"}]))


def test_gate_rejects_fallback_processing_in_any_language():
    # Fallback = titlu/body brut din RSS, fara sinteza AI. Ramane in state si se reia.
    assert not render._quality_gate(_ok(processed_by="fallback"))


def test_gate_rejects_a_truncated_title():
    assert not render._quality_gate(_ok(title="Primaria a aprobat..."))
    assert not render._quality_gate(_ok(title="Primaria a aprobat…"))   # elipsa unicode


def test_gate_rejects_model_c_with_incoherent_sources():
    a = _ok(model="C", synthesis="Sinteza.",
            sources=[{"url": "https://a.ro/buget-local-aprobat"},
                     {"url": "https://b.ro/meteo-vremea-maine"}])
    assert not render.sources_coherent(a)
    assert not render._quality_gate(a)


def test_gate_does_not_apply_source_coherence_outside_model_c():
    # Un articol cu o singura sursa nu are ce sa fie „incoerent".
    assert render._quality_gate(_ok(model="A",
                                    sources=[{"url": "https://a.ro/buget"},
                                             {"url": "https://b.ro/cu-totul-altceva"}]))


# --- sources_coherent: prinde mis-clustering ---------------------------------

def test_coherence_is_vacuous_below_two_sources():
    assert render.sources_coherent({"sources": []})
    assert render.sources_coherent({"sources": [{"url": "https://a.ro/x"}]})
    assert render.sources_coherent({})


def test_coherence_accepts_sources_sharing_a_word():
    assert render.sources_coherent({"sources": [
        {"url": "https://a.ro/buget-local-aprobat"},
        {"url": "https://b.ro/aprobat-bugetul-local"},
    ]})


def test_coherence_rejects_one_unrelated_source_among_related_ones():
    assert not render.sources_coherent({"sources": [
        {"url": "https://a.ro/incendiu-depozit-vaslui"},
        {"url": "https://b.ro/incendiu-depozit-vaslui-pompieri"},
        {"url": "https://c.ro/campionatul-national-scrima"},
    ]})


def test_coherence_ignores_a_source_whose_url_yields_no_tokens():
    # Un URL fara slug util nu are voie sa condamne clusterul.
    assert render.sources_coherent({"sources": [
        {"url": "https://a.ro/buget-local"},
        {"url": "https://b.ro/"},
        {"url": "https://c.ro/buget-local-vot"},
    ]})


def test_coherence_ignores_opaque_ids_bbc_and_dw():
    """URL-uri reale: BBC si DW pun un id in loc de slug, deci nu spun nimic despre subiect.
    Cat timp erau judecate, ORICE sinteza care le citeaza era aruncata — 30 + 16 surse in
    arhiva, si 10 sinteze corroborate real pierdute din cauza asta."""
    assert render.sources_coherent({"sources": [
        {"url": "https://www.bbc.co.uk/news/articles/c8j2vmzxezro"},
        {"url": "https://www.dw.com/en/a-77798543"},
    ]})
    assert render.sources_coherent({"sources": [
        {"url": "https://www.digi24.ro/stiri/atac-masiv-asupra-kievului"},
        {"url": "https://www.bbc.co.uk/news/articles/c8j2vmzxezro"},
        {"url": "https://www.theguardian.com/world/2026/atac-asupra-kievului-morti"},
    ]})


def test_coherence_still_rejects_a_wordy_but_unrelated_source():
    """Contra-proba: relaxarea e strict pe slug-urile fara cuvinte. Un slug cu doua cuvinte
    reale, dar despre altceva, trebuie sa taie clusterul ca inainte."""
    assert not render.sources_coherent({"sources": [
        {"url": "https://a.ro/atac-asupra-kievului"},
        {"url": "https://b.ro/atac-kiev-victime"},
        {"url": "https://c.ro/campionat-scrima"},
    ]})


def test_slug_stems_strips_query_and_fragment():
    assert render._slug_stems("https://a.ro/buget-local?utm=x#top") == \
           render._slug_stems("https://a.ro/buget-local")


# --- _diversify: nu monopoliza vizual ----------------------------------------

def _art(dom, i):
    return {"original_link": f"https://{dom}/stire-{i}", "source_name": dom}


def test_diversify_never_drops_or_duplicates_items():
    items = [_art("digi24.ro", i) for i in range(4)] + [_art("hotnews.ro", i) for i in range(2)]
    out = render._diversify(list(items))
    assert len(out) == len(items)
    assert {id(x) for x in out} == {id(x) for x in items}


def test_diversify_breaks_a_run_longer_than_max_run():
    items = [_art("digi24.ro", i) for i in range(4)] + [_art("hotnews.ro", 0)]
    doms = [render.domain_of(a["original_link"]) for a in render._diversify(items, max_run=2)]
    # nicaieri trei la rand de la aceeasi sursa, desi intrarea avea patru
    assert not any(doms[i] == doms[i + 1] == doms[i + 2] for i in range(len(doms) - 2))


def test_diversify_leaves_an_already_varied_list_in_order():
    items = [_art("a.ro", 0), _art("b.ro", 0), _art("a.ro", 1), _art("b.ro", 1)]
    assert render._diversify(list(items), max_run=2) == items


def test_diversify_tolerates_a_single_source_list():
    # Nu exista alta sursa spre care sa comute; nu trebuie sa se blocheze.
    items = [_art("a.ro", i) for i in range(5)]
    assert len(render._diversify(list(items), max_run=2)) == 5


# --- _pick_hero: ce ajunge sus pe prima pagina -------------------------------

def _hero(pb="gemini", model="A", pub="2026-08-01", featured=False, tag=""):
    return {"processed_by": pb, "model": model, "published": pub,
            "featured": featured, "title": tag}


def test_hero_caps_at_six():
    assert len(render._pick_hero([_hero(tag=str(i)) for i in range(20)])) == 6


def test_hero_puts_featured_first_regardless_of_the_rest():
    featured = _hero(featured=True, pb="fallback", pub="2020-01-01", tag="F")
    fresh = _hero(pub="2026-08-02", tag="N")
    assert [a["title"] for a in render._pick_hero([fresh, featured])] == ["F", "N"]


def test_hero_prefers_ai_processed_over_fallback():
    out = render._pick_hero([_hero(pb="fallback", pub="2026-08-02", tag="FB"),
                             _hero(pb="gemini", pub="2026-01-01", tag="AI")])
    assert [a["title"] for a in out] == ["AI", "FB"]


def test_hero_prefers_cluster_c_within_the_same_processing():
    out = render._pick_hero([_hero(model="A", pub="2026-08-02", tag="A"),
                             _hero(model="C", pub="2026-01-01", tag="C")])
    assert [a["title"] for a in out] == ["C", "A"]


def test_hero_falls_back_to_recency_when_rank_ties():
    out = render._pick_hero([_hero(pub="2026-01-01", tag="vechi"),
                             _hero(pub="2026-08-02", tag="nou")])
    assert [a["title"] for a in out] == ["nou", "vechi"]


def test_hero_tolerates_a_missing_published_field():
    out = render._pick_hero([_hero(pub=None, tag="fara-data"), _hero(pub="2026-08-02", tag="cu")])
    assert [a["title"] for a in out] == ["cu", "fara-data"]


# --- _entity_index: pragul de aparitii (config.SUBJECT_MIN_ARTICLES) ----------
# Pragul a urcat 2 -> 3 pe 2026-09-09: o entitate cu doua aparitii nu e un subiect, e o
# coincidenta, iar pagina ei e thin content. Testele citesc pragul din config, nu il
# rescriu — altfel ar trebui rescrise la fiecare recalibrare, si tocmai atunci trebuie sa taie.

def test_entity_index_pastreaza_doar_entitatile_peste_prag():
    prag = config.SUBJECT_MIN_ARTICLES
    iohannis = [{"entities": ["Klaus Iohannis", "Cluj"]}] + [{"entities": ["Klaus Iohannis"]}] * (prag - 1)
    idx = render._entity_index(iohannis + [{"entities": ["Timisoara"]}])
    assert set(idx) == {render.slugify("Klaus Iohannis")[:60]}
    assert len(idx[render.slugify("Klaus Iohannis")[:60]]["articles"]) == prag


def test_NEGATIV_o_entitate_sub_prag_nu_primeste_pagina():
    """Cazul negativ: exact un articol sub prag trebuie sa cada, altfel pragul nu taie."""
    sub_prag = [{"entities": ["Cluj"]}] * (config.SUBJECT_MIN_ARTICLES - 1)
    assert render._entity_index(sub_prag) == {}


def test_entity_index_skips_entities_that_slugify_to_nothing():
    assert render._entity_index([{"entities": ["!!!"]}] * config.SUBJECT_MIN_ARTICLES) == {}


# --- praguri de dedup si de taiere: doua granite gasite prin mutation testing ------
#
# DE CE EXISTA (masurat 2026-09-02): `_dedup` — functia care implementeaza chiar promisiunea
# de brand („filtru de calitate", deduplicat) — nu avea NICIUN test direct. Antetul acestui fisier
# afirma contrariul; afirmatia e veche si a devenit falsa. Dovada nu e o citire, ci un mutant:
# schimband `inter >= 4` in `inter > 4` (select.py:37), toata suita ramanea verde. In productie
# mutantul inseamna ca doua titluri care impart EXACT 4 cuvinte nu mai sunt vazute ca duplicat
# — deci un duplicat ajunge publicat. Duplicatele sunt exact bug-ul numit in sect. 7.
#
# Al doilea mutant, `len(text) <= limit` -> `<` (select.py:108): un titlu de fix `limit`
# caractere si-ar pierde ultimul cuvant si ar primi „…", adica titlu trunchiat pe site —
# interzis de sect. 7 („Fara output stricat"). Ambele sunt off-by-one pe granita: exact
# clasa de defect pe care testele „la mijlocul intervalului" nu o prind niciodata.


def _titlu(cuvinte):
    return " ".join(cuvinte)


def test_dedup_prinde_exact_pragul_de_patru_cuvinte_comune():
    """Fix 4 tokeni comuni = duplicat. Ucide mutantul `>= 4` -> `> 4`.

    Proportia e tinuta DELIBERAT sub 0.55, ca al doilea termen al lui `or` sa nu decida:
    altfel testul ar trece si cu mutantul, masurand alta ramura decat cea vizata.
    """
    comune = ["primaria", "aprobat", "bugetul", "investitii"]
    a = {"title": _titlu(comune + ["metrou", "tramvai", "autobuz", "transport",
                                   "public", "urban", "modernizare", "licitatie"])}
    b = {"title": _titlu(comune + ["scoala", "spital", "gradinita", "cladire",
                                   "reabilitare", "termica", "izolatie", "acoperis"])}
    from generator.util import title_tokens
    ta, tb = title_tokens(a["title"]), title_tokens(b["title"])
    assert len(ta & tb) == 4, f"fixtura trebuie sa aiba fix 4 comune, are {len(ta & tb)}"
    assert len(ta & tb) / len(ta | tb) < .55, "fixtura nu trebuie sa treaca pragul Jaccard"
    assert len(render._dedup([a, b])) == 1, "4 cuvinte comune = acelasi eveniment, nededuplicat"


def test_dedup_lasa_in_pace_titluri_cu_trei_cuvinte_comune():
    """Cealalta parte a granitei: 3 comune NU e duplicat. Fara asta, primul test ar trece
    si daca `_dedup` ar deduplica tot — sect. 7 cere ambele directii, nu doar over-merge."""
    comune = ["primaria", "aprobat", "bugetul"]
    a = {"title": _titlu(comune + ["metrou", "tramvai", "autobuz", "transport",
                                   "public", "urban", "modernizare", "licitatie"])}
    b = {"title": _titlu(comune + ["scoala", "spital", "gradinita", "cladire",
                                   "reabilitare", "termica", "izolatie", "acoperis"])}
    from generator.util import title_tokens
    assert len(title_tokens(a["title"]) & title_tokens(b["title"])) == 3
    assert len(render._dedup([a, b])) == 2, "3 cuvinte comune nu fac acelasi eveniment"


def test_titlu_de_exact_limita_nu_e_trunchiat():
    """Ucide mutantul `<=` -> `<`: un titlu de fix `limit` caractere ramane INTREG.

    Sect. 7: nimic trunchiat pe site. Granita e cea mai probabila sa se strice tacut, fiindca
    orice titlu mai scurt sau mai lung se comporta corect si cu mutantul.
    """
    from generator.select import _titlu_scurt
    for limita in (84, 110):        # cele doua limite folosite in select.py
        text = "a" * (limita - 6) + " final"
        assert len(text) == limita
        assert _titlu_scurt(text, limita) == text, f"taiat la exact {limita} caractere"
        assert _titlu_scurt(text, limita - 1).endswith("…"), "cu un caracter peste, TREBUIE taiat"


def test_titluri_la_fel_la_saptamani_distanta_raman_doua_stiri():
    """„Evenimentele zilei de 14 noiembrie" nu ascunde pagina celor din 25 decembrie."""
    titlu = "Evenimentele istorice marcante ale zilei din judetul Salaj"
    a = {"title": titlu, "model": "B", "published": "2026-11-14T08:00:00+00:00", "url": "/a"}
    b = {"title": titlu, "model": "B", "published": "2026-12-25T08:00:00+00:00", "url": "/b"}
    aproape = dict(b, url="/c", published="2026-12-26T08:00:00+00:00")
    assert len(render._dedup([a, b])) == 2
    assert len(render._dedup([b, aproape])) == 1
