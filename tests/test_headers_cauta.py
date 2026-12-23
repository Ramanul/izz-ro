"""CSP pe /cauta/ (Pagefind WASM) + cache-ul imaginilor versionate."""
import pathlib
import re

from generator import render


def _headers(tmp_path, monkeypatch) -> str:
    monkeypatch.setattr(render, "OUT_DIR", str(tmp_path))
    render._write_headers()
    return (tmp_path / "_headers").read_text(encoding="utf-8")


def test_wasm_unsafe_eval_doar_pe_cauta(tmp_path, monkeypatch):
    hdr = _headers(tmp_path, monkeypatch)
    global_csp = re.search(r"/\*\n  Content-Security-Policy: (.+)", hdr).group(1)
    assert "wasm-unsafe-eval" not in global_csp
    bloc = hdr.split("/cauta/*", 1)[1]
    csp = re.search(r"Content-Security-Policy: (.+)", bloc).group(1)
    script_src = csp.split("script-src ", 1)[1].split(";", 1)[0]
    assert "'wasm-unsafe-eval'" in script_src


def test_workerul_pagefind_are_voie_wasm(tmp_path, monkeypatch):
    """Un Web Worker isi ia CSP-ul din antetele scriptului lui, nu din pagina care il porneste.

    Fara regula asta exceptia de pe /cauta/ nu ajunge unde se compileaza WASM-ul: cautarea a
    fost moarta pe live, tacut, desi testul de mai sus era verde (masurat 2026-12-23)."""
    bloc = _headers(tmp_path, monkeypatch).split("/_pagefind/pagefind-worker.js\n", 1)[1]
    regula = re.match(r"(?:  .+\n)+", bloc).group(0)
    assert regula.startswith("  ! Content-Security-Policy\n"), "altfel cele doua politici se cumuleaza"
    assert "script-src 'self' 'wasm-unsafe-eval'" in regula


def test_motorul_cazut_se_anunta():
    """`catch`-ul cautarii trece pe modul simplificat, care se anunta singur in pagina."""
    js = (pathlib.Path(__file__).resolve().parents[1] / "static/search.js").read_text(encoding="utf-8")
    prins = js[js.index("}).catch(function () {\n        if (idCerere"):]
    assert prins.index("pagefind = null") < prins.index("cautaInTitluri(termeni)")


def test_imaginile_versionate_tin_30_de_zile(tmp_path, monkeypatch):
    hdr = _headers(tmp_path, monkeypatch)
    assert "/*.jpg\n  Cache-Control: public, max-age=2592000" in hdr
    assert "/*.webp\n  Cache-Control: public, max-age=2592000" in hdr
