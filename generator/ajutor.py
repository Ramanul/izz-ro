"""Felia 3: lista de ajutor afișată lângă nota de subiect greu.

Potrivire DETERMINISTĂ (zero AI) pe titlul normalizat, doar când pagina e
marcată `subiect_greu_pagina` (D1). Conținutul trăiește în `content/ajutor.yaml`
și se randează DOAR pentru intrări `stare: activ` cu `verificat_la` mai nou de
`valabilitate_zile` și cu `url_oficial` completat — un număr neverificat pe
sursa oficială nu ajunge niciodată la cititori. Decizia de structură și
candidații: consultarea Fable din 14.12.2026 (D3); verificarea pe surse
oficiale rămâne pasul de activare, separat.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from generator import ton

_PATH = Path(__file__).resolve().parent.parent / "content" / "ajutor.yaml"
_CACHE: dict | None = None

# Ordinea de prioritate a categoriilor (D3): prima potrivită decide nota.
ORDINE_CATEGORII = [
    "suicid", "copil_in_pericol", "violenta_domestica", "violenta_sexuala",
    "trafic_persoane", "copil_disparut", "dependente", "sanatate_mintala",
    "varstnic", "victime_infractions", "dezastru", "munte",
]

# 112 apare ca a doua intrare (după linia dedicată) doar la aceste categorii.
CU_112 = {"suicid", "copil_in_pericol", "violenta_domestica", "copil_disparut"}


def _incarca() -> dict:
    global _CACHE
    if _CACHE is None:
        try:
            _CACHE = yaml.safe_load(_PATH.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            _CACHE = {}
    return _CACHE


def _re(phrase: str) -> re.Pattern:
    # Flexiune romaneasca la final de cuvant: forma definita/genensiva trebuie
    # sa se potriveasca pe cuvantul de baza (sinucidere -> sinuciderea,
    # depresie -> depresia/depresiei). Fara asta, titlurile reale cu forme
    # definite scapau nedetectate (verificat live, 15.12.2026).
    p = ton.normalizeaza(phrase)
    suffix = r"(?:ea|e|a|ei|ele|elor|i|ul|ului)?"
    if len(p) >= 4 and p[-1] in "ea":
        return re.compile(r"\b" + re.escape(p[:-1]) + suffix + r"\b")
    return re.compile(r"\b" + re.escape(p) + suffix + r"\b")


def _contine(text_normalizat: str, fraze) -> bool:
    return any(_re(f).search(text_normalizat) for f in fraze or [])


def _activ_proaspata(intrare: dict, acum: date, valabilitate: int) -> bool:
    # Politica (15.12.2026): fara temei intr-un act normativ, intrarea nu se
    # randeaza nici daca e marcata activ — fallback-ul 112 acopera categoria.
    if (intrare.get("stare") != "activ" or not intrare.get("url_oficial")
            or not intrare.get("act_normativ")):
        return False
    verificat = intrare.get("verificat_la")
    if not verificat:
        return False
    try:
        zi = date.fromisoformat(str(verificat)[:10])
    except ValueError:
        return False
    return 0 <= (acum - zi).days <= valabilitate


def categorii_potrivite(titlu: str, rubrica: str = "") -> list[str]:
    """Categoriile declanșate de titlu, în ordinea de prioritate D3."""
    text = ton.normalizeaza(titlu or "")
    configurari = (_incarca().get("categorii") or {})
    potrivite = []
    for cat in ORDINE_CATEGORII:
        cfg = configurari.get(cat) or {}
        if cat == "copil_in_pericol":
            # Două condiții (D3): cuvânt despre copil + termen din stratul V.
            copil = _contine(text, cfg.get("cuvinte_copil"))
            violenta = ton.subiect_greu(titlu or "", rubrica)
            ok = copil and violenta
        else:
            ok = _contine(text, cfg.get("cuvinte_titlu"))
        if ok and not _contine(text, cfg.get("exclude")):
            potrivite.append(cat)
    return potrivite


def intrari_pentru(articol: dict, acum: date | None = None) -> list[dict]:
    """Maximum 2 intrări de ajutor pentru un articol; [] la orice nepotrivire."""
    if not isinstance(articol, dict):
        return []
    titlu = articol.get("display_title") or articol.get("title") or ""
    corp = articol.get("synthesis") if articol.get("model") == "C" else articol.get("teaser")
    rubrica = articol.get("category") or ""
    if not ton.subiect_greu_pagina(titlu, corp, rubrica):
        return []
    potrivite = categorii_potrivite(titlu, rubrica)
    if not potrivite:
        return []

    date_cfg = _incarca()
    valabilitate = int((date_cfg.get("politica") or {}).get("valabilitate_zile", 190))
    acum = acum or datetime.now(timezone.utc).date()
    valide = [e for e in (date_cfg.get("intrari") or [])
              if _activ_proaspata(e, acum, valabilitate)]

    candidati = sorted(
        (e for e in valide
         if e.get("id") != "urgenta-112"
         and any(c in potrivite for c in (e.get("categorii") or []))),
        key=lambda e: e.get("prioritate", 99),
    )
    rezultat = candidati[:2]
    e112 = next((e for e in valide if e.get("id") == "urgenta-112"), None)
    if potrivite[0] in CU_112 and len(rezultat) < 2 and e112:
        rezultat = rezultat + [e112]
    elif not rezultat and e112:
        # Fallback universal (decizia proprietarului, 15.12.2026): categoria e
        # potrivita, dar niciun candidat activ cu temei normativ — 112 ramane
        # singur (ajutor la urgenta, indrumare in rest).
        rezultat = [e112]

    iesire = []
    for e in rezultat:
        copia = dict(e)
        copia["telefon_digits"] = re.sub(r"\D", "", str(e.get("telefon") or ""))
        iesire.append(copia)
    return iesire
