"""Paginile cu clicuri si sintezele multi-sursa nu se taie din arhiva (deci nu ajung 404)."""
from __future__ import annotations

from tools import curata_oglinda as co

O_SURSA = b'<div class="sources-box"><h2>Sursa</h2><ul><li><a href="https://a.ro">A</a></li></ul></div><ul><li>meniu</li><li>meniu</li></ul>'
DOUA = b'<div class="sources-box"><h2>Surse</h2><ul>\n <li><a href="https://a.ro">A</a></li>\n <li><a href="https://b.ro">B</a></li>\n </ul></div>'


def test_sinteza_multi_sursa_e_pastrata():
    assert co.e_pastrata("politic/x/index.html", DOUA, set()) is True
    assert co.e_pastrata("politic/x/index.html", O_SURSA, set()) is False


def test_pagina_din_lista_e_pastrata():
    lista = {"local/anunt-eforie"}
    assert co.e_pastrata("local/anunt-eforie/index.html", O_SURSA, lista) is True
    assert co.e_pastrata("local/altul/index.html", O_SURSA, lista) is False


def test_lista_accepta_adrese_si_cai(tmp_path):
    f = tmp_path / "pastrate.txt"
    f.write_text("# comentariu\nhttps://izz.ro/local/a/?utm_source=x#y\n/sport/b/index.html\n\n", encoding="utf-8")
    assert co.citeste_lista(str(f)) == {"local/a", "sport/b"}
    assert co.citeste_lista(str(tmp_path / "lipsa.txt")) == set()


def test_lista_din_repo_exista():
    assert co.LISTA_PASTRATE.endswith("pagini_pastrate.txt")
    assert co.citeste_lista(co.LISTA_PASTRATE) is not None
