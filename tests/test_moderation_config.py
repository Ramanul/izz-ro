from __future__ import annotations

import json

import pytest

from generator import moderation


def test_validate_rejects_unknown_key():
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "unexpected": True})


def test_validate_rejects_wrong_types():
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "hold_important": "true"})
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "blocklist_keywords": ["ok", 1]})


def test_validate_accepts_repo_shape():
    value = moderation._validate({
        "blocklist_urls": [],
        "blocklist_keywords": ["torrent"],
        "suppress_sources": ["example"],
        "corrections": {"https://example.test/a": {"title": "Corect"}},
        "featured": [],
        "hold_important": False,
        "approved": [],
    })
    assert value["blocklist_keywords"] == ["torrent"]


def test_human_gate_env_invalid_is_fail_closed(monkeypatch):
    monkeypatch.setenv(moderation.REQUIRE_HUMAN_GATE_ENV, "yes")
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._human_gate_required()


def test_human_gate_env_true_requires_approval_for_model_c(monkeypatch):
    monkeypatch.setenv(moderation.REQUIRE_HUMAN_GATE_ENV, "true")
    article = {
        "url": "https://example.test/c",
        "original_title": "Alfa Beta Gamma",
        "title": "Alfa Beta Gamma",
        "model": "C",
        "published": "2026-09-05T08:00:00+00:00",
        "sources": [{"url": "https://example.test/source"}],
    }
    result = moderation.apply([article.copy()], moderation.DEFAULTS)
    assert result == []


def test_human_gate_env_true_allows_explicit_approval(monkeypatch):
    monkeypatch.setenv(moderation.REQUIRE_HUMAN_GATE_ENV, "true")
    url = "https://example.test/c"
    article = {
        "url": url,
        "original_title": "Alfa Beta Gamma",
        "title": "Alfa Beta Gamma",
        "model": "C",
        "published": "2026-09-05T08:00:00+00:00",
        "sources": [{"url": "https://example.test/source"}],
    }
    result = moderation.apply([article.copy()], {**moderation.DEFAULTS, "approved": [url]})
    assert len(result) == 1
    assert result[0]["url"] == url


# --- Takedown registry (PLAN UNIFICAT #8) ----------------------------------------

def test_takedown_fara_motiv_e_respins():
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "takedowns": {"https://example.test/a": "  "}})
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "takedowns": ["https://example.test/a"]})


def _articol(url):
    return {"url": url, "title": "Titlu publicat", "model": "B"}


def test_takedown_retrage_articolul_si_scrie_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    url = "https://example.test/a"
    mod = {**moderation.DEFAULTS, "takedowns": {url: "cerere de retragere a materialului"}}
    rezultat = moderation.apply([_articol(url)], mod)
    assert rezultat == []
    jurnal = (tmp_path / "data" / "takedown_log.jsonl").read_text(encoding="utf-8")
    assert '"url": "https://example.test/a"' in jurnal
    assert '"motiv": "cerere de retragere a materialului"' in jurnal


def test_takedown_idempotent_pe_rulari_repetate(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    url = "https://example.test/a"
    mod = {**moderation.DEFAULTS, "takedowns": {url: "cerere de retragere a materialului"}}
    moderation.apply([_articol(url)], mod)
    moderation.apply([_articol(url)], mod)
    linii = [l for l in (tmp_path / "data" / "takedown_log.jsonl")
             .read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(linii) == 1


def test_takedown_castiga_in_fata_aprobarii(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    url = "https://example.test/c"
    mod = {**moderation.DEFAULTS, "approved": [url], "takedowns": {url: "retragere confirmata legal"}}
    assert moderation.apply([_articol(url)], mod) == []


def test_takedown_jurnalul_are_pagina_si_nu_are_titlu(tmp_path, monkeypatch):
    # Repo-ul e public: titlul scris de izz poate fi chiar textul retras.
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    url = "https://example.test/a"
    articol = {**_articol(url), "category": "local", "slug": "titlu-publicat"}
    moderation.apply([articol], {**moderation.DEFAULTS, "takedowns": {url: "date personale"}})
    rand = json.loads((tmp_path / "data" / "takedown_log.jsonl").read_text(encoding="utf-8"))
    assert rand["pagina"] == "/local/titlu-publicat/"
    assert "titlu" not in rand and "Titlu publicat" not in json.dumps(rand, ensure_ascii=False)


def test_takedown_pe_o_sursa_a_sintezei_retrage_sinteza(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    sinteza = {**_articol("https://a.test/x"), "model": "C",
               "sources": [{"url": "https://a.test/x/"}, {"url": "https://b.test/y"}]}
    mod = {**moderation.DEFAULTS, "takedowns": {"https://b.test/y": "victima identificabila"}}
    assert moderation.apply([sinteza], mod) == []


def test_takedown_pe_adresa_izz_opreste_randarea(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    articol = {**_articol("https://example.test/a"), "category": "local", "slug": "x-1"}
    mod = {**moderation.DEFAULTS, "takedowns": {"https://www.izz.ro/local/x-1/": "cerere"}}
    assert moderation.apply([articol], mod) == []
    assert moderation.pagini_retrase(mod) == {"/local/x-1/"}


@pytest.mark.parametrize("url", ["https://izz.ro/local/", "https://izz.ro/local/2/",
                                 "https://izz.ro/necunoscut/x/", "https://alt.ro/local/x/"])
def test_doar_paginile_de_articol_izz_devin_pagini_retrase(url):
    assert moderation.pagina_izz(url) is None


def _jurnal(tmp_path, *randuri):
    jurnal = tmp_path / "j.jsonl"
    jurnal.write_text("\n".join([*(json.dumps(r) for r in randuri), "stricat"]) + "\n", encoding="utf-8")
    return str(jurnal)


def test_paginile_retrase_vin_din_jurnal_doar_pentru_retragerile_active(tmp_path):
    # Retragerea ridicata din moderation.yaml nu mai sterge de pe oglinda: altfel publicarea
    # o urca si `retrase` o sterge, la fiecare rulare.
    jurnal = _jurnal(tmp_path, {"cheie": "https://a.test/y", "pagina": "/sport/y/"},
                     {"cheie": "https://ridicata.test/z", "pagina": "/sport/z/"},
                     {"pagina": "/sport/fara-cheie/"})
    mod = {"takedowns": {"https://www.a.test/y/": "motiv"}}
    assert moderation.pagini_retrase(mod, jurnal) == {"/sport/y/"}
    assert moderation.pagini_retrase({"takedowns": {}}, jurnal) == set()


def test_cheia_sursa_fara_pagina_si_pagina_invalida_sunt_raportate(tmp_path):
    jurnal = _jurnal(tmp_path, {"cheie": "https://a.test/y", "pagina": "/sport/y/"},
                     {"cheie": "https://b.test/v", "pagina": "/rubrica-scoasa/v/"})
    mod = {"takedowns": {"https://a.test/y": "m", "https://b.test/v": "m",
                         "https://iesit.test/w": "m", "https://izz.ro/local/w/": "m"}}
    assert moderation.pagini_retrase(mod, jurnal) == {"/sport/y/", "/local/w/"}
    probleme = moderation.probleme_retragere(mod, jurnal)
    assert len(probleme) == 2   # o problema pe cheie: b.test/v are pagina, dar invalida
    assert any("https://iesit.test/w" in p for p in probleme)
    assert any("https://b.test/v" in p for p in probleme)
    assert any("/rubrica-scoasa/v/" in p for p in probleme)


def test_jurnalul_pastreaza_cheia_care_a_retras_sinteza(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    sinteza = {**_articol("https://a.test/x"), "model": "C", "category": "local", "slug": "s",
               "sources": [{"url": "https://b.test/y"}]}
    moderation.apply([sinteza], {**moderation.DEFAULTS, "takedowns": {"https://b.test/y": "m"}})
    rand = json.loads((tmp_path / "data" / "takedown_log.jsonl").read_text(encoding="utf-8"))
    assert rand["cheie"] == "https://b.test/y" and rand["url"] == "https://a.test/x"


@pytest.mark.parametrize("url", ["https://izz.ro/local/x-1?ref=1", "https://izz.ro/local/x-1/#sus",
                                 "http://www.izz.ro/local/x-1"])
def test_adresa_izz_conteaza_doar_calea(url):
    assert moderation.pagina_izz(url) == "/local/x-1/"


@pytest.mark.parametrize("url", ["https://izz.ro/rubrica-gresita/x/", "https://izz.ro/local/",
                                 "https://izz.ro/local/x/index.html"])
def test_adresa_izz_gresita_in_takedowns_opreste_build_ul(url):
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "takedowns": {url: "motiv"}})


@pytest.mark.parametrize("url", ["https://izz.ro:443/local/x-1/", "HTTPS://IZZ.RO/local/x-1/"])
def test_gazda_izz_se_recunoaste_si_cu_port_sau_majuscule(url):
    assert moderation.pagina_izz(url) == "/local/x-1/"


@pytest.mark.parametrize("url", ["izz.ro/local/x-1/", "sursa.ro/articol", "ftp://sursa.ro/a"])
def test_cheia_fara_schema_http_opreste_build_ul(url):
    with pytest.raises(moderation.ModerationConfigCorrupt):
        moderation._validate({**moderation.DEFAULTS, "takedowns": {url: "motiv"}})


def test_articolul_retras_inainte_de_prima_randare_nu_da_avertisment(tmp_path):
    # Pagina goala = articol nou, fara slug inca: n-a fost publicat, nu e nimic de cerut.
    jurnal = _jurnal(tmp_path, {"cheie": "https://a.test/nou", "pagina": ""})
    assert moderation.probleme_retragere({"takedowns": {"https://a.test/nou": "m"}}, jurnal) == []


def test_jurnalul_nu_dubleaza_retragerile_din_aceeasi_rulare(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    e = {"cand": "t", "url": "https://a.test/x", "cheie": "https://a.test/x", "motiv": "m",
         "pagina": "/local/x/", "model": ""}
    moderation._inregistreaza_takedown([e, {**e, "cand": "t2"}])
    assert len((tmp_path / "data" / "takedown_log.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_retragerea_pe_adresa_izz_tine_si_dupa_mutarea_pe_alta_rubrica(tmp_path, monkeypatch):
    # Rubrica se poate schimba cat articolul e in stare (`state._resync_pinned`); dupa prima
    # potrivire, jurnalul tine linkul sursei si retragerea merge pe el.
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    mod = {**moderation.DEFAULTS, "takedowns": {"https://izz.ro/local/x-1/": "cerere"}}
    articol = {**_articol("https://sursa.test/a"), "category": "local", "slug": "x-1"}
    assert moderation.apply([articol], mod) == []
    mutat = {**articol, "category": "regional"}
    assert moderation.apply([mutat], mod) == []
    assert moderation.pagini_retrase(mod) == {"/local/x-1/", "/regional/x-1/"}


def test_retragerea_izz_tine_si_cand_sinteza_isi_schimba_sursa_principala(tmp_path, monkeypatch):
    monkeypatch.setattr(moderation.config, "ROOT", str(tmp_path))
    mod = {**moderation.DEFAULTS, "takedowns": {"https://izz.ro/local/s/": "cerere"}}
    sinteza = {**_articol("https://a.test/1"), "model": "C", "category": "local", "slug": "s",
               "sources": [{"url": "https://a.test/1"}, {"url": "https://b.test/2"}]}
    assert moderation.apply([sinteza], mod) == []
    reclusterizata = {**sinteza, "url": "https://b.test/2", "category": "regional"}
    assert moderation.apply([reclusterizata], mod) == []
