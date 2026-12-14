"""Vocea site-ului: recunoaște subiectele grele și violența ca metaforă în titluri.

Felia 1 din `specs/vocea-site-ului-felia1.md`. Cod DETERMINIST, zero apeluri AI.

- `subiect_greu()` — True când titlul vorbește LITERAL despre moarte sau violență
  asupra oamenilor. Alege precizia, nu acoperirea: un semn pus pe sport sau economie strică
  credibilitatea etichetei. Două straturi:
    1. lexic de precizie înaltă, valabil în orice rubrică;
    2. lexic contextual (victimă, masacru, crimă), numai în rubricile unde cuvintele au sens fizic.
- `violenta_in_titlu()` — metafore și intensificatori („a spulberat", „devastator"). Folosit ca
  CONTOR în QA/log, nu ca filtru: o știre validă nu se aruncă pentru un cuvânt din titlu.

Textul se normalizează (litere mici, fără diacritice, ș/ş și ț/ţ identice) și se potrivește pe
frontiere de cuvânt, ca „violet", „amortizor" sau „mort de râs" să nu declanșeze nimic.
"""
from __future__ import annotations

import re
import unicodedata

# Rubricile în care cuvintele de strat 2 au de obicei sens figurat („masacru pe bursă",
# „victimă a inflației", „crima perfectă" într-o recenzie). Numele vin din `data/articles.json`.
RUBRICI_FARA_STRAT_2 = frozenset({
    "sport", "economic", "tech", "cultura", "lifestyle", "ai", "discounturi",
})


def normalizeaza(text: str) -> str:
    """Litere mici, fără diacritice; ș/ş și ț/ţ devin s și t."""
    descompus = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in descompus if not unicodedata.combining(c)).lower()


def _rx(*expresii: str) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(expresii) + r")\b")


# Strat 1 — precizie înaltă. „mort" simplu lipsește intenționat („mort de râs", „punct mort",
# „natură moartă"); rămân formele care spun deja că e vorba de oameni.
_STRAT_1 = _rx(
    r"a murit", r"au murit", r"a decedat", r"au decedat", r"decedat\w*", r"decese", r"deces",
    r"morti", r"gasit mort", r"gasita moarta", r"gasiti morti", r"gasite moarte",
    r"omor\w*", r"omucid\w*", r"ucis\w*", r"ucid\w*", r"ucigas\w*", r"asasin\w*",
    r"sinucid\w*", r"suicid\w*", r"femicid\w*", r"cadavr\w*", r"spanzurat\w*",
    r"carbonizat\w*", r"impuscat\w*", r"injunghiat\w*", r"injunghier\w*", r"impuscatur\w*",
    r"viol", r"violul", r"violului", r"violuri", r"violator\w*",
    r"agresiun\w*\s+sexual\w*", r"abuz\w*\s+sexual\w*",
    # Strat V (violență asupra persoanei, nu doar moarte): închide golul de
    # lexic semnalat la auditul vizual (violență asupra unui copil fără niciun
    # cuvânt de moarte în titlu). Doar forme literale, tot pe precizie.
    r"a fost violat\w*", r"agresat\w* sexual", r"abuzat\w* sexual",
    r"pornograf\w*\s+infantil\w*", r"violent\w*\s+domestic\w*", r"violent\w*\s+in\s+familie",
    r"maltratat\w*", r"torturat\w*", r"batut cu bestialitate",
    r"si-a batut\s+(?:copilul|fiul|fiica|sotia|mama|tatal)", r"copil\w*\s+batut",
    r"trafic\w*\s+de\s+(?:minori|persoane)", r"exploatar\w*\s+sexual\w*",
)

# Strat 2 — contextual; nu se aplică în RUBRICI_FARA_STRAT_2.
_STRAT_2 = _rx(
    r"victima", r"victime", r"victimele", r"victimei", r"victimelor", r"masacr\w*", r"crima", r"crime", r"crimei",
    r"atac armat", r"atacuri armate",
)

# Metafore și intensificatori de violență în titlurile scrise de site.
_METAFORE = _rx(
    r"spulber\w*", r"zdrobit\w*", r"anihilat\w*", r"macelarit\w*", r"pulverizat\w*",
    r"devastator\w*", r"socant\w*", r"cutremurator\w*", r"zguduitor\w*",
)


# „fără victime", „nicio victimă", „nu s-au înregistrat morți": negația scoate cuvântul înainte
# de potrivire (măsurat 28.11.2026: 17 articole marcate greșit din cauza ei).
_NEGATIE = re.compile(
    r"\b(?:fara|nicio|nici o|nu au existat|nu exista|nu sunt|nu s-au inregistrat|nu s-au semnalat)"
    r"\s+(?:\w+\s+)?(?:victim\w*|morti|raniti|decese|deces)\b"
)


def subiect_greu(titlu: str, rubrica: str = "") -> bool:
    """True dacă TITLUL vorbește literal despre moarte sau violență asupra oamenilor.

    Doar titlul, nu rezumatul: pe corpusul din 28.11.2026, 327 din 803 marcaje veneau numai din
    rezumat și erau în mare parte false („victima unei escrocherii", registru de decese, moștenire).
    """
    text = _NEGATIE.sub(" ", normalizeaza(titlu or ""))
    if _STRAT_1.search(text):
        return True
    if normalizeaza(rubrica) in RUBRICI_FARA_STRAT_2:
        return False
    return bool(_STRAT_2.search(text))


# Lexic STRICT pentru corp/rezumat (D1 Fable, 14.12.2026). Spre deosebire de
# titlu, rezumatul nu primește stratul 2 contextual („victimă", „deces" nominal,
# „crimă" izolat): măsurat 28.11.2026, trimiterea pe corp cu lexicul de titlu
# producea 327/803 marcaje false. Aici intră doar forme care spun literal
# moartea sau violența asupra persoanei. Rest cunoscut: comemorările istorice
# („100 de ani de când a murit…") sunt marcate — nota e blândă și le tolerează.
_LEXIC_STRICT_M = _rx(
    r"a murit", r"au murit", r"a decedat", r"au decedat",
    r"si-a pierdut viata", r"si-au pierdut viata",
    r"gasit mort", r"gasita moarta", r"gasiti morti", r"gasite moarte",
    r"\d+\s+(?:de\s+)?morti", r"ucis\w*", r"omor\w*", r"asasin\w*",
    r"injunghiat\w*", r"impuscat mortal", r"cadavr\w*", r"trupul neinsufletit",
    r"carbonizat\w*", r"accident mortal", r"ranit mortal",
    r"s-a sinucis", r"sinucid\w*", r"suicid\w*", r"s-a spanzurat", r"gasit spanzurat",
)
_LEXIC_STRICT_V = _rx(
    r"viol", r"violul", r"violului", r"violuri", r"violator\w*", r"a fost violat\w*",
    r"agresiun\w*\s+sexual\w*", r"agresat\w* sexual", r"abuz\w* sexual\w*",
    r"pornograf\w*\s+infantil\w*", r"violent\w*\s+domestic\w*", r"violent\w*\s+in\s+familie",
    r"maltratat\w*", r"torturat\w*", r"batut cu bestialitate",
    r"si-a batut\s+(?:copilul|fiul|fiica|sotia|mama|tatal)", r"copil\w*\s+batut",
    r"trafic\w*\s+de\s+(?:minori|persoane)", r"exploatar\w*\s+sexual\w*",
)

# „nimeni nu a murit", „nu a decedat": negația verbală nu e acoperită de
# `_NEGATIE` (care ține de substantive: „fără victime", „nu s-au înregistrat
# morți"). Se scoate înainte de potrivirea strictă pe corp.
_NEGATIE_VERBALA = re.compile(r"\b(?:nimeni\s+)?nu\s+(?:a|au)\s+(?:murit|decedat)\b")


def subiect_greu_pagina(titlu: str, rezumat: str = "", rubrica: str = "") -> bool:
    """True dacă pagina merită tratamentul de subiect greu: titlul (lexicul de
    azi) sau, separat, rezumatul cu lexic strict (D1 hibrid).

    Insigna de pe card rămâne doar pe titlu (`subiect_greu`); această funcție
    decide nota de pe articol, coperta OG, fotografia de lead, butoanele de
    distribuire și lista de ajutor. Calculată la randare, nu stocată în stare.
    """
    if subiect_greu(titlu, rubrica):
        return True
    text = _NEGATIE_VERBALA.sub(" ", _NEGATIE.sub(" ", normalizeaza(rezumat or "")))
    return bool(_LEXIC_STRICT_M.search(text) or _LEXIC_STRICT_V.search(text))


def subiect_greu_pagina_articol(a: dict) -> bool:
    """`subiect_greu_pagina` pe obiectul articol (titlul afișat, corpul după
    model, categoria). Un singur loc pentru formula pe câmpuri, ca filtrele
    Jinja, coperta OG și inscrierea portretelor să nu poată deriva."""
    return subiect_greu_pagina(
        a.get("display_title") or a.get("title") or "",
        a.get("synthesis") if a.get("model") == "C" else a.get("teaser"),
        a.get("category") or "")


def violenta_in_titlu(titlu: str) -> list[str]:
    """Metaforele/intensificatorii găsiți în titlu (formele normalizate), în ordinea apariției."""
    return _METAFORE.findall(normalizeaza(titlu))
