"""Anunturile oficiale fara continut: un fragment copiat din pagina institutiei.

4.100 din 7.933 aveau sub 12 cuvinte, 1.804 exact „Detalii pe sursa." (masurat 2027-01-01).
Fara AI si fara text compus: se copiaza cel mult doua fraze din pagina, cu prioritate cele
care contin o data sau un interval. Daca pagina nu da nimic sigur, anuntul ramane cum era.
Actele si comunicarile oficiale nu sunt protejate de dreptul de autor (L8/1996, art. 9);
legatura spre original ramane in `sources-box`.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from . import config, fetch, fetch_deep, guard
from .util import title_tokens, truncate_words

MIN_CUVINTE_TEASER = 12
_MIN_CUVINTE_FRAZA = 8
_MAX_CUVINTE_FRAZA = 60
# Primariile raspund greu; completarea ruleaza in paralel, deci asteptarea nu intarzie publicarea.
_TIMEOUT_S = 10
_LUNI = ("ianuarie|februarie|martie|aprilie|mai|iunie|iulie|august|septembrie|"
         "octombrie|noiembrie|decembrie")
_DATA = re.compile(rf"\b\d{{1,2}}[./-]\d{{1,2}}[./-]20\d\d\b|\b\d{{1,2}}\s+(?:{_LUNI})\b|\bora\s+\d", re.I)
# Fraze care tin de sablonul site-ului, nu de anunt.
_SABLON = re.compile(
    r"cookie|javascript|drepturile rezervate|copyright|fi[sș]iere? ata[sș]at|desc[aă]rca|download|"
    r"categoria articolului|bine a[tț]i venit|bun venit|abonare|aboneaz[aă]|distribuie\b|prelucrarea datelor|"
    r"c[aă]utare|meniu|click aici|vezi (?:mai mult|detalii)", re.I)
_RUPTURA = re.compile(r"(?<=[.!?])\s+(?=[A-ZĂÂÎȘȚ„\"])|\n+")
# Prescurtarile dese din acte: punctul lor nu inchide fraza.
_PRESCURTARE = re.compile(r"\b(nr|art|str|jud|com|sat|bl|sc|ap|alin|lit|dl|dna|dr|ing|mun|or)\.\s+", re.I)


def _meniu(fraza: str) -> bool:
    """Un sir de intrari de meniu: prea lung sau cu majoritatea cuvintelor incepute cu majuscula."""
    cuvinte = [c for c in fraza.split() if len(c) > 3]
    if len(fraza.split()) > _MAX_CUVINTE_FRAZA:
        return True
    return (not fraza.isupper() and bool(cuvinte)
            and sum(c[0].isupper() and not c.isupper() for c in cuvinte) > 0.6 * len(cuvinte))


def extrage(corp: str, titlu: str) -> str:
    """Cel mult doua fraze din `corp`, in ordinea din pagina. "" daca nimic nu se califica."""
    text = _PRESCURTARE.sub(lambda m: m.group(1) + ".\u00a0", corp or "")
    titlu_norm = " ".join((titlu or "").lower().split())
    fraze = []
    for brut in re.split(_RUPTURA.pattern.replace(r"\s+", r"[ \t\r\n]+"), text):
        fraza = " ".join(brut.replace("\u00a0", " ").split())
        if len(fraza.split()) < _MIN_CUVINTE_FRAZA or _SABLON.search(fraza) or _meniu(fraza):
            continue
        if fraza.lower().rstrip(".!?") == titlu_norm.rstrip(".!?") or fraza[-1] not in ".!?:;":
            continue
        fraze.append(fraza)
    if not fraze:
        return ""
    cu_data = [i for i, f in enumerate(fraze) if _DATA.search(f)]
    alese = sorted(dict.fromkeys(cu_data[:2] + [0]).keys())[:2] if cu_data else [0]
    ales = " ".join(fraze[i] for i in alese).rstrip(":;")
    # Fara data, fragmentul trebuie sa vorbeasca despre ce spune titlul: altfel e textul de
    # prezentare al primariei, care apare pe multe pagini.
    comune = {t for t in title_tokens(titlu)} & title_tokens(ales)
    if not _DATA.search(ales) and len(comune) < 2:
        return ""
    return truncate_words(ales, config.TEASER_MAX_WORDS)


def _corp(url: str, titlu: str) -> str:
    """Textul paginii, sau "" (eroare, interstitial, pagina care nu e despre titlu)."""
    if guard.url_ostil(url) or url.lower().split("?")[0].endswith((".pdf", ".doc", ".docx", ".jpg")):
        return ""
    try:
        cerere = fetch.urllib.request.Request(url, headers={"User-Agent": fetch.USER_AGENT,
                                                            "Accept": "text/html"})
        with fetch._deschide(cerere, timeout=_TIMEOUT_S) as raspuns:
            brut = fetch._read_limitat(raspuns)
        if fetch._is_challenge(brut):
            return ""
        corp = fetch_deep._extract_body_sync(brut, url)
    except Exception:                            # o primarie stricata nu pica rularea
        return ""
    valid, motiv = fetch_deep.validate_extracted_body(corp, titlu)
    # Un anunt poate fi scurt: lungimea minima de articol nu se aplica, celelalte garzi da.
    return corp if valid or str(motiv).startswith("SHORT_BODY") else ""


def _de_completat(a: dict) -> bool:
    return (a.get("processed_by") == "official" and not a.get("anunt_incercat")
            and len((a.get("teaser") or "").split()) < MIN_CUVINTE_TEASER)


def completeaza(articole: list, limita: int, descarca=_corp) -> int:
    """Completeaza pe loc cel mult `limita` anunturi, cele mai noi intai. Intoarce cate."""
    alese = sorted((a for a in articole if _de_completat(a)),
                   key=lambda a: a.get("published") or "", reverse=True)[:max(limita, 0)]
    if not alese:
        return 0

    def unul(a: dict) -> str:
        titlu = a.get("title") or ""
        return extrage(descarca(a.get("original_link") or a.get("url") or "", titlu), titlu)

    with ThreadPoolExecutor(max_workers=8) as grup:
        texte = list(grup.map(unul, alese))
    # Acelasi fragment la doua anunturi diferite ale aceleiasi surse e sablon de site, nu anunt.
    vazute: dict = {}
    for a, text in zip(alese, texte):
        vazute.setdefault((a.get("source"), text), set()).add(a.get("title"))
    completate = 0
    for a, text in zip(alese, texte):
        a["anunt_incercat"] = True
        if len(text.split()) >= _MIN_CUVINTE_FRAZA and len(vazute[(a.get("source"), text)]) == 1:
            a["teaser"] = text
            completate += 1
    return completate
