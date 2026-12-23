"""Rândurile „Întrebări despre această știre", calculate la build, fără AI.

Un rând apare numai dacă datele noastre îi pot răspunde: o întrebare sugerată fără răspuns
e o promisiune falsă. De aceea nu există șabloane generice și lista poate ieși goală.

Ce NU punem, deliberat: „Ce confirmă mai multe publicații?" / „Unde diferă relatările?".
Pagina de sinteză le are deja ca titluri de secțiune, imediat deasupra; un rând care repetă
ce s-a citit cu două secunde înainte e zgomot, iar fiecare KB în plus pe articol scoate
pagini vechi de pe oglindă (plafonul de 1.000 MB, atins pe 2026-12-23).
Decizia și consultările: specs/intreaba-stirile.md.
"""
from slugify import slugify

MAX_SUBIECTE = 3
# Peste pragul ăsta un nume e prea general ca să fie o întrebare („Ce s-a mai scris despre
# România?" = 2.233 de știri din 44.547, măsurat 2026-12-23).
PONDERE_MAX = 0.02
PODEA_FRECVENTA = 30


def _in_titlu(slug: str, titlu: str) -> bool:
    return f"-{slug}-" in f"-{slugify(titlu)}-"


def subiecte(a: dict, ents: dict, total: int) -> list[dict]:
    """Subiectele cu pagină proprie, cele mai specifice primele: întâi cele din titlu, apoi
    cele mai rare. Ordinea e totală (slug la egalitate), ca două randări să dea același HTML."""
    plafon = max(PODEA_FRECVENTA, total * PONDERE_MAX)
    titlu = a.get("display_title") or a.get("title") or ""
    alese = {}
    for nume in a.get("entities") or []:
        slug = slugify(nume)[:60]
        d = ents.get(slug)
        if not d or slug in alese:
            continue
        altele = len({x["url"] for x in d["articles"]} - {a.get("url")})
        if altele < 2 or altele > plafon:
            continue
        alese[slug] = {"slug": slug, "nume": nume, "altele": altele}
    ordine = sorted(alese.values(),
                    key=lambda s: (not _in_titlu(s["slug"], titlu), s["altele"], s["slug"]))
    return ordine[:MAX_SUBIECTE]


def provenienta(a: dict) -> dict | None:
    """„De unde vine această știre?" — numai la sinteze. La rezumatul dintr-o sursă, rândul
    de stare de sus și caseta Sursă spun deja tot ce știm."""
    dz = a.get("dialectic") if a.get("model") == "C" else None
    if not dz:
        return None
    return {"publicatii": len(a.get("sources") or []) or 1,
            "comune": len(dz.get("common") or []),
            "singure": len(dz.get("single") or []),
            "stare": dz.get("state"),
            "origini": dz.get("origini") or 1,
            "prima": a.get("first_source") or ""}


def randuri(a: dict, ents: dict, total: int, greu: bool) -> dict:
    """La subiect greu (moarte, violență) rămâne doar proveniența: fără bară și fără
    subiecte, fiindcă o invitație la căutat oameni pe o tragedie e nepotrivită."""
    fara_nume = greu or bool(a.get("_anonimizat_privat"))
    return {"bara": not greu,
            "subiecte": [] if fara_nume else subiecte(a, ents, total),
            "provenienta": provenienta(a)}
