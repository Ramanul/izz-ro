"""CSP pe /cauta/ (Pagefind WASM) + cache-ul imaginilor versionate."""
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


def test_imaginile_versionate_tin_30_de_zile(tmp_path, monkeypatch):
    hdr = _headers(tmp_path, monkeypatch)
    assert "/*.jpg\n  Cache-Control: public, max-age=2592000" in hdr
    assert "/*.webp\n  Cache-Control: public, max-age=2592000" in hdr
