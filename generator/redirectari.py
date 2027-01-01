"""Pagini de mutare pentru adrese deja publicate care nu mai au articol propriu.

Doua cai duc acolo: dublura ascunsa la randare (`select._dedup`) si articolul absorbit intr-o
sinteza (scos din stare). Fara ele adresa indexata raspunde 404. Gazda serveste doar fisiere,
iar `_redirects` are plafon de reguli, deci redirectarea e o pagina cu `refresh` instant si
`canonical`, pe care Google o trateaza ca mutare permanenta.
"""
from __future__ import annotations

import html
import os
import re

from . import config

_CALE = re.compile(r"[\w-]+/[\w-]+")


def cale(a: dict) -> str:
    """`categorie/slug`, sau sir gol pentru un articol care n-a avut niciodata adresa."""
    slug = a.get("slug")
    return f"{a.get('category') or 'general'}/{slug}" if slug else ""


def cai_absorbite(grup: list) -> list:
    """Adresele membrilor unui grup si cele mostenite de la absorbtiile anterioare."""
    cai = set()
    for a in grup:
        cai.update(a.get("redirect_de_la") or [])
        cai.add(cale(a))
    cai.discard("")
    return sorted(cai)


def pagina(destinatie: str, publicat: str) -> str:
    """`publicat` ramane in pagina ca oglinda sa o poata imbatrani ca pe orice articol."""
    url = html.escape(destinatie, quote=True)
    imagine = html.escape(f"{config.SITE['url']}/static/og-image.png", quote=True)
    return (
        '<!doctype html><html lang="ro"><head><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0; url={url}">'
        f'<link rel="canonical" href="{url}">'
        f'<meta property="og:image" content="{imagine}">'
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
        f'<meta property="article:published_time" content="{html.escape(publicat, quote=True)}">'
        "<title>Articol mutat</title></head>"
        f'<body data-pagefind-ignore><main><h1>Articol mutat</h1><p><a href="{url}">Articolul s-a mutat aici.</a></p></main></body></html>\n'
    )


def planifica(publicate: list, ascunse: list) -> dict:
    """{cale veche: (adresa noua, data)}. `ascunse` = perechi (articol ascuns, cel pastrat).

    O cale ocupata de un articol publicat nu se suprascrie niciodata, iar o tinta care nu se
    publica nu primeste redirectare.
    """
    ocupate = {cale(a) for a in publicate}
    dupa_url = {a.get("url"): a for a in publicate if a.get("url")}
    plan: dict = {}

    def adauga(veche: str, tinta: dict, publicat: str) -> None:
        noua = cale(tinta)
        if veche and noua and veche not in ocupate and ".." not in veche:
            plan.setdefault(veche, (f"{config.SITE['url']}/{noua}/", publicat))

    for a in publicate:
        for veche in a.get("redirect_de_la") or []:
            adauga(veche, a, a.get("published") or "")
    for ascuns, pastrat in ascunse:
        tinta = dupa_url.get(pastrat.get("url"))
        if tinta is None:
            continue
        for veche in [cale(ascuns), *(ascuns.get("redirect_de_la") or [])]:
            adauga(veche, tinta, ascuns.get("published") or "")
    return plan


def scrie(out_dir: str, plan: dict) -> int:
    scrise = 0
    for veche, (destinatie, publicat) in plan.items():
        tinta = os.path.join(out_dir, *veche.split("/"), "index.html")
        # doar `categorie/slug`, si niciodata peste un fisier deja randat
        if not _CALE.fullmatch(veche) or os.path.exists(tinta):
            continue
        os.makedirs(os.path.dirname(tinta), exist_ok=True)
        with open(tinta, "w", encoding="utf-8") as f:
            f.write(pagina(destinatie, publicat))
        scrise += 1
    return scrise
