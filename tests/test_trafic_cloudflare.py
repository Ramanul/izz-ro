"""Partile pure ale sondei de trafic — cele care se pot verifica fara retea si fara token."""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("trafic_cloudflare", ROOT / "tools" / "trafic_cloudflare.py")
tc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tc)


def test_fereastra_e_in_utc_si_acopera_exact_zilele_cerute():
    assert tc.fereastra(7, date(2026, 8, 30)) == ("2026-08-23T00:00:00Z", "2026-08-30T00:00:00Z")


def test_erorile_api_ului_ajung_intregi_la_suprafata():
    """Mesajul exact ESTE rezultatul cand tokenul n-are scope. Daca il inghitim, n-am masurat."""
    assert tc.erori({"errors": [{"code": 10000, "message": "Authentication error"}]}) \
        == ["10000: Authentication error"]


def test_lipsa_erorilor_nu_inventeaza_una():
    assert tc.erori({"data": {}}) == [] and tc.erori({}) == []


def test_rezuma_extrage_cererile_pe_zi_si_script():
    raspuns = {"data": {"viewer": {"accounts": [{"workersInvocationsAdaptive": [
        {"dimensions": {"date": "2026-08-29", "scriptName": "izz-ro"},
         "sum": {"requests": 1234, "errors": 5}}]}]}}}
    assert tc.rezuma(raspuns) == [("2026-08-29 izz-ro", 1234, 5)]


def test_rezuma_arata_starea_cand_API_ul_o_trimite():
    """`status` decide daca ~1.400 de „erori" pe zi sunt excepcii reale sau clienti deconectati."""
    raspuns = {"data": {"viewer": {"accounts": [{"workersInvocationsAdaptive": [
        {"dimensions": {"date": "2026-08-29", "scriptName": "izz-failover",
                        "status": "clientDisconnected"},
         "sum": {"requests": 1400, "errors": 1400}}]}]}}}
    assert tc.rezuma(raspuns) == [("2026-08-29 izz-failover  [clientDisconnected]", 1400, 1400)]


def test_rezuma_nu_crapa_pe_raspuns_incomplet():
    """Un raspuns partial nu are voie sa arunce: sonda ar parea 'picata' cand de fapt merge."""
    for raspuns in ({}, {"data": None}, {"data": {"viewer": {"accounts": []}}},
                    {"data": {"viewer": {"accounts": [{}]}}}):
        assert tc.rezuma(raspuns) == []


def test_endpointul_e_verificat_inainte_de_apel(monkeypatch):
    """Testul negativ al gardei de endpoint: daca cineva parametrizeaza `API` cu altceva,
    apelul pica AICI, nu in productie. Semgrep semnala exact riscul asta (`file://` prin
    urllib); garda il face imposibil in loc sa-l suprime."""
    import pytest
    monkeypatch.setattr(tc, "API", "file:///etc/passwd")
    with pytest.raises(ValueError, match="endpoint neasteptat"):
        tc.interogheaza("token-fals", "cont-fals")


def test_garda_lasa_endpointul_real_sa_treaca(monkeypatch):
    """Si perechea pozitiva: garda nu blocheaza URL-ul legitim. Apelul de retea e inlocuit,
    deci testul ramane fara retea."""
    monkeypatch.setattr(tc.urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("nu ajunge aici")))
    try:
        tc.interogheaza("token-fals", "cont-fals")
    except AssertionError as exc:
        assert "nu ajunge aici" in str(exc)   # a trecut de garda, a ajuns la apel
    except ValueError:
        raise AssertionError("garda a respins endpointul real") from None


def test_ai_gateway_respinge_cont_invalid_fara_ecou():
    out = tc.interogheaza_ai_gateway("tok", "../secret/x\n")
    assert out == {"errors": [{"code": "account-id", "message": "id de cont invalid"}]}
    assert "secret" not in str(out)


def test_ai_gateway_prinde_eroare_retea_si_token_cu_newline(monkeypatch, capsys):
    import urllib.error

    def raise_url(*_a, **_k):
        raise urllib.error.URLError("dns")

    monkeypatch.setattr(tc.urllib.request, "urlopen", raise_url)
    assert tc.interogheaza_ai_gateway("tok", "acc_1") == {
        "errors": [{"code": "network", "message": "URLError"}]
    }

    def raise_val(*_a, **_k):
        raise ValueError("Invalid header value b'Bearer SECRET-TOK-LEAK\\n'")

    monkeypatch.setattr(tc.urllib.request, "urlopen", raise_val)
    tc._sectiune_ai_gateway("SECRET-TOK-LEAK\n", "acc_1")
    out = capsys.readouterr().out
    assert "SECRET-TOK-LEAK" not in out
    assert "ValueError" in out


def test_ai_gateway_neutralizeaza_workflow_command_din_httperror(monkeypatch, capsys):
    import io
    import json
    import urllib.error

    def raise_http(req, timeout=30):
        body = json.dumps({"errors": [{"code": 10000, "message": "::error::Authentication\nerror"}]}).encode()
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(body))

    monkeypatch.setattr(tc.urllib.request, "urlopen", raise_http)
    tc._sectiune_ai_gateway("tok", "acc_1")
    out = capsys.readouterr().out
    assert "::" not in out
    assert "10000: errorAuthentication error" in out


def test_rezuma_ai_gateway_tolerant_si_pozitiv():
    assert tc.rezuma_ai_gateway({"result": "corrupt"}) == {"total": 0, "gateways": []}
    ok = tc.rezuma_ai_gateway({
        "success": True,
        "result_info": {"total_count": 2},
        "result": [
            {"id": "izz-gw", "authentication": True, "collect_logs": False, "secret_key": "never"},
            {"id": "bad/id", "authentication": "x"},
        ],
    })
    assert ok == {
        "total": 2,
        "gateways": [
            {"id": "izz-gw", "authentication": True, "collect_logs": False},
            {"id": "?", "authentication": None, "collect_logs": None},
        ],
    }


def test_sectiune_ai_gateway_gestioneaza_success_false_fara_erori(monkeypatch, capsys):
    monkeypatch.setattr(tc, "interogheaza_ai_gateway", lambda *_a: {"success": False, "errors": []})
    tc._sectiune_ai_gateway("tok", "acc_1")
    out = capsys.readouterr().out
    assert "success=false" in out
