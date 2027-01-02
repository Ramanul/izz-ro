"""Felia (a) retenție, tranșa 1: clasificare public/privat + anonimizare
deterministă la randare (decizia juristului, seq 7291/7466).

Principii (revizia juristului, seq 7466):
- Implicit PRIVAT. PUBLIC numai prin rol public numit (listă închisă) sau prin
  frecvență ≥5 articole distincte întinse pe ≥90 de zile, fără niciun semnal
  sensibil în niciun articol calificant. Orice semnal sensibil => privat.
- Fail-safe: incertitudinea cade pe privat. Cheia de entitate include județul
  ca context minimal (omonimia nu contaminează); fără context, intră separat.
- Anonimizarea e post-procesare la randare (nu prompt): aceleași suprafețe
  publice (titlu, rezumat, meta, feed, index) primesc textul anonimizat pentru
  că mutația se face pe copia articolului înainte de orice șablon. Originalul
  din stare rămâne neatins. Reziduuri declarate: variantele de nume în afara
  formei complete (doar numele de familie, diminutive, co-referințe) nu sunt
  înlocuite în tranșa 1; persoane neextrase ca entități de upstream nu sunt
  anonimizate (acoperirea = acoperirea extractorului); aceeași cheie
  (nume, județ) contopește omonimi din același județ — direcția de eroare e
  spre privat, acceptată. Slug-ul e anonimizat din tranșa 1 (revizia seq 7560).

Tranșa 2 nu schimbă randarea: adaugă doar `classify_gravity` (treapta de retenție,
peste SEMNALE_MAJORE, fără semnale noi). Pragul de 90 de zile, slug-ul opac generat
la build și manifestul stau în `tools/manifest_retentie.py`; nimic din ele nu rulează
la randare, ca URL-urile să rămână stabile între builduri.
"""
from __future__ import annotations

import re
from datetime import date

from . import ton

# Roluri publice numite (listă închisă; extinderea ei e decizie consemnată, nu ghicire).
ROLURI_PUBLICE = (
    "primar", "viceprimar", "parlamentar", "senator", "deputat", "prefect",
    "ministru", "prim-ministru", "presedinte", "magistrat", "procuror",
    "politist", "consilier judetean", "consilier local", "guvernator",
)

# Semnale care impun privat indiferent de prag (tulpini, pe text normalizat).
SEMNALE_SENSIBILE = (
    "minor", "elev", "eleva", "copil", "victima", "suspect", "inculpat",
    "acuzat", "arest", "retinut", "condamnat", "urmarit penal", "clasat",
    "achitat", "martor protejat", "afectiune medicala",
)

# Semnale de context penal (articolul e despre infracțiune/suspecți).
SEMNALE_PENALE = (
    "arest", "retinut", "inculpat", "suspect", "urmarit penal", "condamnat",
    "infractiune", "dosar penal", "acuzat", "anchetat", "talharie", "furt",
    "violenta", "agresiune", "omor", "ucis", "viol",
)

_PRAG_ARTICOLE = 5
_PRAG_ZILE = 90


def _text_node(a: dict) -> str:
    corp = a.get("synthesis") if a.get("model") == "C" else a.get("teaser")
    return ton.normalizeaza(" ".join([
        a.get("display_title") or a.get("title") or "", corp or "",
    ]))


def _contine_stem(text_normalizat: str, stemuri) -> bool:
    return any(s in text_normalizat for s in stemuri)


def _zi(a: dict):
    raw = (a.get("published") or "")[:10]
    try:
        return date.fromisoformat(raw)
    except (ValueError, TypeError):
        return None


def _cheie(nume: str, a: dict) -> tuple[str, str]:
    return (ton.normalizeaza(nume), ton.normalizeaza(a.get("judet") or ""))


def index_persoane(articles: list) -> dict:
    """Cheie (nume normalizat, județ) -> evidență pentru clasificare.

    Construitanța se calculează pe lista completă de articole (nu doar pe
    fereastra publicată), ca întinderea ≥90 de zile să fie măsurabilă.
    """
    idx: dict = {}
    for a in articles or []:
        text = _text_node(a)
        sensibil = _contine_stem(text, SEMNALE_SENSIBILE)
        penal = _contine_stem(text, SEMNALE_PENALE)
        zi = _zi(a)
        for nume in a.get("entities") or []:
            if not isinstance(nume, str) or len(nume.split()) < 2:
                continue
            cheie = _cheie(nume, a)
            e = idx.setdefault(cheie, {
                "nume": nume, "articole": 0, "zile": [],
                "sensibil_in_relief": False, "penal_in_relief": False,
            })
            e["articole"] += 1
            if zi:
                e["zile"].append(zi)
            e["sensibil_in_relief"] = e["sensibil_in_relief"] or sensibil
            e["penal_in_relief"] = e["penal_in_relief"] or penal
    return idx


# Semnale majore: taie orice cale spre public (revizia juristului (i)/(iii)):
# minori, violență sexuală/domestică — victima sexuală nu e numită nici când
# persoana e publică în alt context.
SEMNALE_MAJORE = (
    "minor", "elev", "copil", "agresiune sexuala", "abuz sexual",
    "violenta domestica", "violenta in familie",
)

# Treptele de retenție (Felia (a), tranșa 2; decizia Fable din consultul Arena 4/4,
# consens conf 0.84). Numele sunt coduri interne, nu text pentru cititor.
#
#   grav    semnal major (SEMNALE_MAJORE): la pragul de 90 de zile pagina iese de pe
#           oglindă printr-un commit fără părinte (orphan-push, doar pe oglindă)
#   mediu   context penal fără semnal major: la prag, URL-ul vechi răspunde 410, iar
#           pagina trăiește mai departe sub un slug opac generat la build
#   public  fără semnal major și fără context penal: rămâne public, cu numele cărții
#           acolo unde articolul vorbește despre ele (varianta A)
GRAVITATE_GRAV = "grav"
GRAVITATE_MEDIU = "mediu"
GRAVITATE_PUBLIC = "public"
GRAVITATI = (GRAVITATE_GRAV, GRAVITATE_MEDIU, GRAVITATE_PUBLIC)


def classify_gravity(a: dict) -> str:
    """Treapta de retenție a unui articol, după conținutul lui (tranșa 2).

    Monotonă și fail-safe: un semnal major dă „grav" și nu poate fi ridicat de niciun
    alt context — nici de rol public, nici de context penal. Exact inversul ar fi o
    scăpare: „minor" + „reținut" trebuie să rămână „grav", nu să devină „mediu".

    Nu adaugă semnale text noi față de tranșa 1 (decizia Fable: „SEMNALE_MAJORE
    neschimbat; fără semnale text noi în T2"). Folosește doar SEMNALE_MAJORE și
    SEMNALE_PENALE, deja existente.

    Nu decide singură soarta persoanelor: clasificarea public/privat rămâne în
    `_este_publica`. Aici e doar treapta de retenție a paginii.
    """
    text = _text_node(a)
    if _contine_stem(text, SEMNALE_MAJORE):
        return GRAVITATE_GRAV
    if _contine_stem(text, SEMNALE_PENALE):
        return GRAVITATE_MEDIU
    return GRAVITATE_PUBLIC


def motive_gravitate(a: dict) -> list[str]:
    """Codurile interne de motiv pentru manifest (UTC, persistate), nu text public.

    Decizia Fable: „persistă timestampul UTC al deciziei și codurile interne de motiv".
    Un cod e un fapt verificabil (ce semnal a declanșat treapta), nu o explicație.
    """
    text = _text_node(a)
    coduri = [f"SEMNAL_MAJOR:{s}" for s in SEMNALE_MAJORE if s in text]
    if not coduri:
        coduri = [f"CONTEXT_PENAL:{s}" for s in SEMNALE_PENALE if s in text]
    if not coduri:
        coduri = ["FARA_SEMNAL"]
    return coduri


def _este_publica(cheie: tuple[str, str], idx: dict, a: dict) -> bool:
    # Revizia juristului (seq 7560, pct. 1): si ramura de rol cere ZERO semnal
    # sensibil in articolul curent — „primar retinut" ramane privat, nu public.
    if _contine_stem(_text_node(a), SEMNALE_SENSIBILE + SEMNALE_MAJORE):
        return False
    titlu_norm = ton.normalizeaza(a.get("display_title") or a.get("title") or "")
    if any(rol in titlu_norm for rol in ROLURI_PUBLICE):
        return True
    e = idx.get(cheie)
    if not e or e["sensibil_in_relief"]:
        return False
    zile = sorted(e["zile"])
    if e["articole"] >= _PRAG_ARTICOLE and zile:
        return (zile[-1] - zile[0]).days >= _PRAG_ZILE
    return False


def _initiale(nume: str) -> str:
    parti = [p for p in re.split(r"[\s\-]+", nume.strip()) if p]
    return ". ".join(p[0].upper() for p in parti) + "."


def _model_nume(nume: str) -> str:
    """Model regex pentru numele complet, tolerant la diacritice lipsă."""
    variante = {"a": "[aăâ]", "i": "[iî]", "s": "[sșş]", "t": "[tțţ]"}
    baza = {"ă": "a", "â": "a", "î": "i", "ș": "s", "ş": "s", "ț": "t", "ţ": "t"}
    bucati = []
    for token in nume.strip().split():
        bucati.append("".join(
            variante.get(baza.get(c.lower(), c.lower()), re.escape(c)) for c in token))
    return r"\b" + r"\s+".join(bucati) + r"\b"


def anonimizeaza_text(text: str, nume: str) -> str:
    if not text or not nume:
        return text or ""
    initialele = _initiale(nume)
    return re.sub(_model_nume(nume), initialele.replace(".", "."), text, flags=re.IGNORECASE)


def persoane_private(a: dict, idx: dict) -> list[str]:
    """Numele de persoane din articol care NU sunt publice (canonic: entități)."""
    private = []
    for nume in a.get("entities") or []:
        if not isinstance(nume, str) or len(nume.split()) < 2:
            continue
        if not _este_publica(_cheie(nume, a), idx, a):
            private.append(nume)
    return private


def context_penal(a: dict) -> bool:
    return _contine_stem(_text_node(a), SEMNALE_PENALE)


def pregateste_articol(a: dict, idx: dict) -> dict:
    """Copie anonimizată pentru articole penale cu persoane private.

    În afara contextului penal sau fără persoane private, întoarce articolul
    nemodificat (aceeași referință). Originalul din stare nu se atinge niciodată.
    """
    if not context_penal(a):
        return a
    nume = persoane_private(a, idx)
    if not nume:
        return a
    copie = dict(a)
    for camp in ("title", "display_title", "teaser", "synthesis"):
        valoare = copie.get(camp)
        if isinstance(valoare, str) and valoare:
            for n in sorted(nume, key=len, reverse=True):
                valoare = anonimizeaza_text(valoare, n)
            copie[camp] = valoare
    if copie.get("entities"):
        harta = {n.casefold(): _initiale(n) for n in nume}
        copie["entities"] = [harta.get(str(e).casefold(), e) for e in copie["entities"]]
    # Slug-ul e suprafata publica cu nume (drumul URL-ului, sitemap, feed):
    # inlocuim secventa de tokenuri a numelui cu initialele ei (tranșa 1;
    # tier-urile de slug la 90 zile sunt tranșa 2, revizia juristului (v)).
    slug = copie.get("slug")
    if isinstance(slug, str) and slug:
        tokeni = slug.split("-")
        for n in sorted(nume, key=len, reverse=True):
            sir_nume = ton.normalizeaza(n).split()
            # Initialele in slug sunt ASCII (validarea editoriala cere
            # [a-z0-9-]): „Ș" brut in slug pica public_path — pliem prin ton.
            sir_initiale = [ton.normalizeaza(p)[:1] for p in re.split(r"[\s\-]+", n.strip()) if ton.normalizeaza(p)]
            for i in range(len(tokeni) - len(sir_nume) + 1):
                if tokeni[i:i + len(sir_nume)] == sir_nume:
                    tokeni[i:i + len(sir_nume)] = sir_initiale
                    break
        candidat = "-".join(t for t in tokeni if t)
        if re.fullmatch(r"[a-z0-9-]+", candidat) and "--" not in candidat:
            copie["slug"] = candidat
        # Altfel slug-ul original ramane (reziduu declarat, nu crash la randare).
    copie["_anonimizat_privat"] = True
    return copie
