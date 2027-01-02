"""Randare SSG cu Jinja2 (autoescape ON) -> output/. Permalink-uri, sitemap, robots, feed, JSON-LD."""
import logging
import math
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from html import escape as html_escape
from pathlib import Path
# `saxutils.escape` NU parseaza nimic: primeste un str si intoarce un str cu &<> inlocuite.
# Regula semgrep marcheaza modulul `xml.sax`, nu apelul, iar `defusedxml` nici macar nu ofera
# un inlocuitor pentru functia asta. ID-ul e scris COMPLET intentionat: forma scurta
# (`use-defused-xml`) nu se potriveste si suprimarea trece tacut pe langa constatare —
# verificat prin rulare, dupa ce prima incercare a lasat-o in continuare rosie.
# nosemgrep: python.lang.security.use-defused-xml.use-defused-xml
from xml.sax.saxutils import escape as xml_escape

from jinja2 import Environment, FileSystemLoader, select_autoescape
from slugify import slugify

from . import (ajutor, anonimizare, config, covers, dossiers, editorial, fetch_deep, geo, guard,
               htmlart, intrebari, memorie, pagefind_index, publication, redirectari, source_publishers, ton)
from .select import (_dedup, _dedup_sources, _diversify, _entity_index,
                     _pick_hero, _quality_gate, anunt_oficial_fara_corp, dupa_acoperire, filtru_cautare_rapida,
                     publicitar_la_sursa, titlu_afisare, editorial_selection_comparison)
# Re-export DELIBERAT, nu import mort: `tests/test_render_editorial.py` le cheama ca
# `render._slug_stems` / `render.sources_coherent` (9 apeluri), iar `tools/qa_check.py:18`
# importa `sources_coherent` din `generator.render`, nu din `generator.select` — si scriptul
# ala ruleaza in pipeline (`build.yml:106`). Un `ruff --fix` aici pica productia, nu doar
# suita. Instructiune separata pentru ca o exceptie de lint pusa pe prima linie a unui import
# in paranteze NU acopera numele de pe continuari — verificat, nu presupus.
from .select import _slug_stems, sources_coherent  # noqa: F401
from .util import domain_of, strip_diacritics, url_https
from .home_fresh import home_fresh

ROOT = config.ROOT
TPL_DIR = os.path.join(ROOT, "templates")
STATIC_DIR = os.path.join(ROOT, "static")
OUT_DIR = os.path.join(ROOT, "output")
MEDIA_DIR = os.path.join(ROOT, "media")   # imagini HTML/Chromium comise (tools/gen_images.py)
PAGE_SIZE = 20        # articole pe pagina de categorie
PAGE_WINDOW = 2       # cate numere se arata de o parte si de alta a paginii curente
PORTRAITS_JSON = os.path.join(ROOT, "data", "portraits.json")
LEADPHOTOS_JSON = os.path.join(ROOT, "data", "leadphotos.json")

# Coperțile apar pe carduri, în hero și în previzualizări sociale, unde creditul complet
# nu poate fi garantat. Prin urmare, acestea acceptă doar active fără obligație de atribuire.
# Regex-ul este intenționat strict: orice licență necunoscută ori CC BY/CC BY-SA cade pe
# coperta internă, nu pe fotografia terță.
_CREDIT_FREE_LICENSE = re.compile(r"^(cc0|cc[ -]?zero|public domain|pd([ -]|$))", re.I)

# Pagina de articol ARE legendă completă (`figcaption.art-credit`), deci acolo o fotografie cu
# atribuire obligatorie este permisă — exact ce spune `content/legal/images.md`. Allowlist-ul
# este POZITIV, nu „tot ce nu e credit-free": `Copyrighted`, un șir gol sau o licență
# necunoscută trebuie să rămână respinse, nu să cadă în nivelul cu credit.
_CREDIT_REQUIRED_LICENSE = re.compile(r"^cc[ -]?by(?:[ -]sa)?[ -](\d)\.(\d)(?:[ -](\w+))?", re.I)


def _is_credit_free_license(license_name: str | None) -> bool:
    return bool(_CREDIT_FREE_LICENSE.match((license_name or "").strip()))


def _is_credit_required_license(license_name: str | None) -> bool:
    """CC BY / CC BY-SA (inclusiv `CC BY-SA 3.0 ro`) — publicabile DOAR lângă credit complet."""
    return bool(_CREDIT_REQUIRED_LICENSE.match((license_name or "").strip()))


def _license_url(license_name: str | None) -> str | None:
    """URI-ul licenței CC, cerut de CC BY 4.0 par.3(a)(1)(C) langa orice credit obligatoriu."""
    m = _CREDIT_REQUIRED_LICENSE.match((license_name or "").strip())
    if not m:
        return None
    sa = "-sa" if re.search(r"[ -]sa[ -]", " " + (license_name or "").strip().lower() + " ") else ""
    major, minor, variant = m.group(1), m.group(2), m.group(3)
    url = f"https://creativecommons.org/licenses/by{sa}/{major}.{minor}/"
    return f"{url}{variant.lower()}/" if variant else url


def _leadphoto_has_files(rec: dict) -> bool:
    required = ("cover", "art", "webp", "license", "page", "name")
    # `page` ajunge in href-ul legendei (Semgrep var-in-href pe #493): doar https absolut
    return (bool(rec) and not rec.get("miss") and all(rec.get(key) for key in required)
            and url_https(rec.get("page")) is not None)


def _leadphoto_is_publication_safe(rec: dict) -> bool:
    """Validează o intrare din cache înainte ca fotografia să ajungă pe card/hero/og:image.

    `leadphotos.json` este un cache istoric; validarea aici protejează și intrările create
    înainte de regula actuală.
    """
    return _leadphoto_has_files(rec) and _is_credit_free_license(rec.get("license"))


def _leadphoto_is_article_only(rec: dict) -> bool:
    """Fotografie admisă exclusiv pe pagina de articol, sub credit — niciodată card/hero/og."""
    return _leadphoto_has_files(rec) and _is_credit_required_license(rec.get("license"))


def _load_leadphotos() -> dict:
    """Fotografii LEAD per articol, pe două niveluri după ce cere licența.

    · fără `credit_required` — Public domain / CC0: pot ilustra orice suprafață (card, hero,
      `og:image`, pagina de articol), fiindcă nu obligă la atribuire.
    · cu `credit_required` — CC BY / CC BY-SA: numai pagina de articol, unde
      `figcaption.art-credit` afișează autor, sursă și licență.

    Imaginile neeligibile (licență necunoscută, `Copyrighted`, câmpuri lipsă) sunt ignorate la
    randare, inclusiv cele din cache-ul vechi; articolul revine automat la coperta grafică
    internă. Lipsa fișierului ori a unei intrări conforme nu blochează build-ul.
    """
    try:
        import json as _json
        cache = _json.load(open(LEADPHOTOS_JSON, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for key, rec in cache.items():
        if _leadphoto_is_publication_safe(rec):
            out[key] = {**rec, "credit_required": False, "license_url": None}
        elif _leadphoto_is_article_only(rec):
            # CC BY 4.0 par.3(a)(1)(C) cere URI-ul licentei langa credit, nu doar numele ei.
            out[key] = {**rec, "credit_required": True, "license_url": _license_url(rec.get("license"))}
    # Nu copiem întregul cache istoric în output: un fișier cu licență neeligibilă nu trebuie
    # să rămână public accesibil doar fiindcă nu mai este referit de HTML. Nivelul cu credit
    # obligatoriu nu se publică nici aici, la `/leads/…`: ajunge în output doar sub pagina
    # articolului, singurul loc unde poartă legenda cerută de licență.
    for rec in out.values():
        if rec["credit_required"]:
            continue
        for field in ("cover", "art", "webp"):
            rel = rec[field]
            _use_media(os.path.join(MEDIA_DIR, rel), os.path.join(OUT_DIR, rel))
    return out


def _load_portraits() -> dict:
    """Portretele Wikimedia comise de tools/fetch_portraits.py.

    NU mai copiaza directorul intreg in output (vezi `_portret` pentru cine copiaza):
    copytree-ul aducea la fiecare randare toate cele 1.789 de portrete comise, dintre care
    MASURAT doar 661 ajungeau referite in HTML (scan pe cele 11.114 pagini, 2026-10-03).
    Restul de 1.128 = 6,3% din plafonul de 20.000 de fisiere al Workers Free, platite pentru
    nimic — si plafonul ala e exact ce tine `ARTICLE_TTL_DAYS` jos.
    """
    try:
        import json as _json
        cache = _json.load(open(PORTRAITS_JSON, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in cache.items() if not v.get("miss")}


def _portret(portraits: dict, name: str) -> dict | None:
    """Portretul lui `name` (nume normalizat) + copia fisierului in output, LA CERERE.

    Copia se face aici, nu la incarcare, ca output-ul sa contina doar portretele pe care o
    pagina chiar le arata.

    FARA cache de proces: testele fac `monkeypatch.setattr(render, "OUT_DIR", tmp_path)`
    (`tests/test_buget_fisiere.py`, `test_release_metadata.py`), deci un set module-level ar
    face a doua randare din acelasi proces sa sara copia intr-un OUT_DIR gol — output
    nedeterminism in functie de ordinea testelor. Verificarea destinatiei e fara stare si
    costa un `exists`.

    Fisierul sursa lipseste sau e sub pragul de validitate -> None, iar pagina ramane fara
    portret in loc sa arate un `<img>` care da 404 (regula 'No mangled output').
    """
    rec = portraits.get(_norm_name(name))
    if not rec:
        return None
    if rec.get("page") and not url_https(rec["page"]):
        return None   # creditul ar duce intr-un href nesigur; fara credit valid, fara poza
    rel = rec.get("img") or ""
    if not rel:
        return None
    inc = htmlart.incadrare_portrete().get(rel) or {}
    if inc.get("respins"):
        # poza de grup sau fata de cativa pixeli: sub numele unui om, ar arata pe altcineva
        # sau pe nimeni (tools/incadrare_portrete.py)
        return None
    dst = os.path.join(OUT_DIR, rel)
    if os.path.exists(dst) or _use_media(os.path.join(MEDIA_DIR, rel), dst):
        return {**rec, "poz": inc.get("poz")} if inc.get("poz") else rec
    return None


def _foto_arhiva(a: dict, portraits: dict, ents: dict) -> dict | None:
    """Fotografia de ARHIVA a persoanei din titlu, pentru pagina de articol, sau None.

    Pagina de articol nu mai deseneaza decorul generat (auditul vizual din 2026-10-17, sect. 6.2:
    blocul de 340-383px repeta categoria si data si impinge textul cu un ecran in jos). In locul
    lui, cand titlul numeste un om cu portret liber, apare portretul — compact, etichetat „Foto
    de arhivă", cu credit complet: poza NU e de la eveniment si nu are voie sa para.

    Licenta: Public domain / CC0 sau CC BY / CC BY-SA cu versiune — aceleasi doua niveluri ca la
    fotografiile lead. Aici creditul complet e mereu langa poza, deci ambele sunt permise
    (`content/legal/images.md`). Orice alta licenta -> None.
    """
    # D5: la subiect greu pagina nu arata fotografia de arhiva (templates/
    # article.html o suprima) — nici nu o copiem in output (bijectie portrete).
    if ton.subiect_greu_pagina_articol(a) or a.get("_anonimizat_privat"):
        return None
    ales = htmlart.subiect_titlu(a, portraits)
    if not ales:
        return None
    key, rec = ales
    lic = (rec.get("license") or "").strip()
    if not (_is_credit_free_license(lic) or _is_credit_required_license(lic)):
        return None
    p = _portret(portraits, key)
    if not p or not p.get("page"):
        return None
    # pagina de subiect e cheiata pe entitatea AI din articol („Zelenski"), nu pe numele Wikidata
    ent = next((e for e in a.get("entities") or [] if _norm_name(e) == key), key)
    s = slugify(ent)[:60]
    return {**p, "key": key, "license_url": _license_url(lic),
            "slug": s if s in ents else None}


def _norm_name(s: str) -> str:
    from .util import strip_diacritics
    return re.sub(r"\s+", " ", strip_diacritics((s or "").strip().lower()))


def _use_media(src: str, dst: str) -> bool:
    """Copiaza imaginea comisa (HTML/Chromium) daca exista si e valida. False -> fallback Pillow."""
    try:
        if os.path.exists(src) and os.path.getsize(src) > 3000:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            return True
    except OSError:
        pass
    return False


def _content_ver(path: str) -> str:
    """Amprenta scurta a CONTINUTULUI imaginii, pentru ?v= in URL (cache-busting).
    Hash de continut, nu mtime: mtime se schimba la fiecare copyfile/render, ceea
    ce ar invalida cache-ul la fiecare deploy desi imaginea e identica."""
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.md5(fh.read()).hexdigest()[:8]
    except OSError:
        return "0"


_ASSET_VER = None


def _asset_ver() -> dict:
    """?v=<hash-continut> pentru activele /static/ versionabile (CSS/JS). Ele stau pe
    URL-uri stabile servite cu `max-age=2592000, immutable` -- deci o schimbare de cod
    (ex. o culoare in styles.css) NU ajunge la vizitatorii cu cache pana la 30 de zile.
    Hash de continut in query: URL-ul se schimba exact cand fisierul se schimba, deci
    fix-ul ajunge la primul page-load de dupa deploy, fara hard-refresh."""
    global _ASSET_VER
    if _ASSET_VER is None:
        _ASSET_VER = {name: _content_ver(os.path.join(STATIC_DIR, name))
                      for name in ("styles.css", "judet.js", "search.js", "theme.js", "fonts.css",
                                   "calc-salariu.js", "site.webmanifest", "pwa.js", "push.js",
                                   "editorial-updates.js", "ranit.js", "copiaza-adresa.js",
                                   "intreaba.js", "pasaje.js")}
    return _ASSET_VER


_RO_MONTHS = ["", "ianuarie", "februarie", "martie", "aprilie", "mai", "iunie",
              "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"]
_RO_DAYS = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"]


def _href_extern(url) -> str:
    """Ultima barieră pentru un `href` cu date venite din afară: întoarce URL-ul doar dacă
    `guard.url_ostil` îl acceptă (http/https, fără caractere de control, fără credențiale,
    fără gazdă internă), altfel `#`.

    De ce la locul folosirii, deși `moderation.apply` ascunde deja articolele cu URL ostil:
    nu orice `href` trece prin ea — memoria subiectelor (rânduri scrise în rulări vechi,
    înainte ca garda să se fi înăsprit), catalogul de surse, creditele de imagine. Escaparea
    Jinja2 nu oprește `javascript:`: e HTML valid. Constatarea Semgrep `var-in-href` de pe
    #512 a cerut-o; `tests/test_href_extern.py` cere filtrul pe orice `href` din șabloane
    care nu începe cu `{{ base }}`."""
    u = url.strip() if isinstance(url, str) else ""
    if not u:
        return "#"
    motiv = guard.url_ostil(u)
    if motiv:
        logging.warning("href extern respins la randare (%s): %.80r", motiv, u)
        return "#"
    return u


def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TPL_DIR),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True, lstrip_blocks=True,
    )
    # „20 de subiecte”, dar „19 subiecte” și „101 subiecte”: de la 20 în sus româna cere „de”, mai puțin
    # când ultimele două cifre sunt 01–19. Fără filtru, antetul scria „969 subiecte · 169 surse”.
    env.filters["de_ro"] = _de_ro
    # eticheta afisata a unei categorii (slug URL neschimbat); fallback = capitalizat
    env.filters["cat_label"] = lambda slug: config.CATEGORY_LABELS.get(slug, (slug or "").capitalize())
    # Semnul „Subiect greu” (Felia 1): calculat la randare din titlu, nestocat, deterministic.
    env.filters["subiect_greu"] = lambda a: ton.subiect_greu(
        a.get("display_title") or a.get("title") or "", a.get("category") or "")
    # D1 (hibrid Fable): pagina întreagă — titlul SAU rezumatul cu lexic strict.
    # Decide nota, fotografia, distribuirea și ajutorul; insigna de pe card
    # rămâne pe `subiect_greu` (doar titlu).
    env.filters["subiect_greu_pagina"] = ton.subiect_greu_pagina_articol
    # Felia 3: intrările de ajutor (doar `activ` + verificate, vezi generator/ajutor.py).
    env.filters["ajutor_pentru"] = lambda a: ajutor.intrari_pentru(a)
    # Codul de judet din date e „CONSTANTA”, „TIMIS”; banda de context din articol are nevoie
    # de forma cu diacritice („Constanța”), din aceeasi sursa ca etichetele de pe coperti.
    env.filters["judet_label"] = geo.eticheta_judet
    env.filters["href_extern"] = _href_extern
    return env


try:
    from zoneinfo import ZoneInfo
    _TZ_RO = ZoneInfo("Europe/Bucharest")
except Exception:  # fara tzdata (ex. Windows fara pachet) -> aproximare EEST
    from datetime import timedelta
    _TZ_RO = timezone(timedelta(hours=3))


def _human_date(iso: str) -> str:
    """Ora afisata cititorului = ora Romaniei (published e stocat in UTC).
    Fara conversie, o stire de la 01:30 noaptea aparea '22:30, ieri'."""
    try:
        dt = datetime.fromisoformat(iso)
    except (ValueError, TypeError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(_TZ_RO)
    return f"{dt.day} {_RO_MONTHS[dt.month]} {dt.year}, {dt:%H:%M}"


def _today_ro() -> str:
    """Masthead de ziar: „Vineri, 5 septembrie 2026". Ora Romaniei, ca _human_date —
    determinista fata de fusul masinii care randeaza (local sau GitHub Actions)."""
    dt = datetime.now(_TZ_RO)
    return f"{_RO_DAYS[dt.weekday()]}, {dt.day} {_RO_MONTHS[dt.month]} {dt.year}"


# Cuvinte de legătură — clase închise (prepoziții, conjuncții, copule, pronume, articole
# nehotărâte) fără nicio valoare de căutare. Lista e DELIBERAT subțire: substantivele,
# adjectivele și verbele de conținut nu se ating, iar cuvintele care pot FI conținut sunt
# exclise explicit — „peste" (pește), „mai" (luna mai), literele care sunt cifre romane
# („Liga I" / „Liga II" → `i`, `ii`). Diacriticele le ia `slugify` înainte, deci formele
# de mai jos sunt ASCII.
# Acoperă exact ce măsura raportul de SEO de pe 7 nov 2026 pe child pages:
# `/…/…-in-valoare-de-500-de-miliarde-de/`, `/…/…-riscul-de-valuri-de-frig-in/`.
_SLUG_JOARDE = frozenset({
    "a", "ai", "am", "ar", "as", "au", "ca", "care", "ce", "cu", "de", "decat",
    "deasupra", "din", "ea", "ei", "el", "ele", "este", "fara", "fata", "fi", "fost",
    "impotriva", "in", "inaintea", "langa", "la", "le", "lor", "lui", "o", "pe",
    "pentru", "prin", "printr", "sa", "se", "si", "sub", "un", "una", "unei",
    "unor", "unui",
})


def _e_prescurtare(piese: list, i: int) -> bool:
    """Tokenul de pe poziția `i` face parte dintr-o abreviere: are un vecin de-o singură
    literă („S.A.\" → `s-a`, „CFR S.A.\" → `cfr-s-a`).

    Fără garda asta, curățarea macină abrevierile: „Aquaserv S.A.\" ajungea `aquaserv-s`,
    fiindcă `a` e în listă ca articol nehotărât. Măsurat pe starea de pe 7 nov 2026: 21 de
    titluri cu „S.A.\" / „S.R.L.\", toate comunicate oficiale de utilități și hotărâri. Un
    vecin de-o singură literă nu apare întâmplător lângă o prepoziție — apare când titlul
    scrie o inițială, deci e semnătura unei abrevieri, nu un zgomot de sintaxă.

    Cifrele NU sunt vecini eligibili: „nr. 4 din" nu e abreviere, iar coada de ordinal
    („liga a 3-a") se taie mai departe — invariantul principal e că niciun slug nu se
    termină într-un cuvânt de legătură, iar o inițială alăturată unei cifre nu o încalcă.
    """
    def o_litera(t):
        return len(t) == 1 and t.isalpha()

    din_stanga = i > 0 and o_litera(piese[i - 1])
    din_dreapta = i + 1 < len(piese) and o_litera(piese[i + 1])
    return din_stanga or din_dreapta


def _curata_slug(s: str) -> str:
    """Slug fără cuvinte de legătură. Dacă zgomotul e tot slug-ul, îl lasă intact.

    Un slug de zece token-uri din care patru sunt prepoziții ocupă spațiu în SERP și în
    bugetul de 80 de caractere fără să susțină nicio căutare, deci curățarea vine ÎNAINTE de
    trunchiere: ce rămâne din buget se umple cu cuvinte care contează.

    Măsurat pe starea comisă de pe 7 nov 2026, pe aceleași 7.324 de titluri, formula veche
    vs. cea nouă: medie 67,7 → 62,0 caractere, iar 1.378 din cele 2.486 de titluri care
    treceau de limita de 80 încap acum fără trunchiere. Coliziuni noi pe categorie: 0 — 103
    în ambele formule, toate rezolvate deja de sufixul „-2" care exista pentru dedup.

    Efect colateral numit, nu ascuns: un „și" vecin cu o inițială rămâne în slug
    („Liga I și Liga II" → `liga-i-si-liga-ii`), pentru că garda de abreviere se uită la
    vecini. A lăsa un cuvânt în plus nu pierde informație; a tăia unul greșit, da.
    """
    piese = [t for t in s.split("-") if t]
    curat = "-".join(t for i, t in enumerate(piese)
                     if t not in _SLUG_JOARDE or _e_prescurtare(piese, i))
    return curat or s


def _fara_coada_joarda(s: str, minim: int) -> str:
    """Taie de la coada unui slug token-urile de legătură rămase după o tăietură.

    Se oprește din retragere când restul ar scădea sub `minim`: un slug care se termină
    într-o prepoziție e mai bun decât un slug de două cuvinte. Se oprește și pe o abreviere
    (`...-s-a`) — aceeași regulă, aceeași funcție, ca să nu existe două definiri ale
    „zgomotului de la coadă\" care să divergă.
    """
    while True:
        piese = s.split("-")
        coada = piese[-1]
        if coada not in _SLUG_JOARDE or len(s) - len(coada) - 1 < minim:
            return s
        if _e_prescurtare(piese, len(piese) - 1):
            return s
        s = "-".join(piese[:-1])


def _taie_slug(s: str, limita: int = 80, minim: int = 40) -> str:
    """Taie la limita de cuvant, nu la mijloc: `...pentru-masuri-de-econom` citea ca output
    de masina. Masurat pe arhiva de 7001 articole: 1254 (17.9%) erau taiate la mijloc.

    `minim` e garda pentru cazul patologic — un titlu cu un cuvant foarte lung exact peste
    limita ar fi retezat la nimic daca am da mereu inapoi pana la ultima cratima. Sub prag,
    taietura brutala ramane preferabila unui slug de doua cuvinte.

    A doua garda e pentru coadă: o tăietură lăsată pe o prepoziție (`...-frig-in`,
    `...-titular-la`) se citea ca o propoziție neterminată — 897 din 7.324 de slug-uri
    stocate (12,2%) se terminau exact așa pe starea de pe 7 nov 2026, cele mai multe
    fiind titluri deja trunchiate la sursă. Pe ce produce formula nouă: 0.
    """
    if len(s) <= limita:
        return _fara_coada_joarda(s, minim)
    taiat = s[:limita]
    i = taiat.rfind("-")
    return _fara_coada_joarda(taiat[:i] if i >= minim else taiat, minim)


def _slug_de_baza(titlu: str) -> str:
    """Titlul → baza slug-ului public: transliterat, fără zgomot, tăiat la cuvânt."""
    slugat = slugify(titlu or "stire")
    return _taie_slug(_curata_slug(slugat)) if slugat else "stire"


def assign_slugs(articles: list) -> None:
    """Slug unic per categorie din titlu — atribuit O SINGURA DATA, la prima publicare.

    Slug-ul e permalink-ul public, iar titlul se poate schimba DUPA publicare: un bump de
    `PROMPT_VERSION` reprocesează articolele B, iar o sinteză C care absoarbe o știre nouă
    își rescrie titlul (decizie IZZ-0151). Cat timp slug-ul se recalcula din titlu la fiecare
    randare, fiecare astfel de rescriere muta URL-ul unei pagini deja indexate. De aceea
    articolul care ARE deja `slug` il pastreaza neatins, iar `main.run` atribuie inainte de
    `state.save` ca slug-ul sa intre in stare si sa supravietuiasca intre rulari.

    Doua treceri: slug-urile deja publicate isi rezerva locul intai, ca un titlu nou identic
    sa primeasca sufixul numeric, nu invers. A treia trecere repara coruptiile istorice: doua
    articole care poarta ACELASI slug in stare (masurat 2026-10-03: 16 grupuri / 36 randuri in
    fereastra de 20 zile) se scriau unul peste altul la aceeasi cale — primul din lista isi
    pastreaza permalinkul, restul primesc sufix numeric.
    """
    luate: set = set()
    dublate: list[dict] = []
    for a in articles:
        if a.get("slug"):
            cheie = (a.get("category", "general"), a["slug"])
            if cheie in luate:
                dublate.append(a)
            else:
                luate.add(cheie)
    for a in articles:
        if a.get("slug"):
            continue
        base = _slug_de_baza(a.get("title") or a.get("original_title") or "stire")
        # Un slug pur numeric ar ocupa /<cat>/2/, adica exact calea unei pagini de paginare —
        # iar articolele se scriu DUPA paginile de listare, deci ar suprascrie-o tacut si
        # linkul „2" din navigatie ar deschide un articol. Azi 0 din 1733 de titluri produc
        # asa ceva, dar coliziunea e o proprietate a cailor, nu a corpusului de azi.
        if base.isdigit():
            base = f"stirea-{base}"
        cat = a.get("category", "general")
        slug, n = base, 1
        while (cat, slug) in luate:
            n += 1
            slug = f"{base}-{n}"
        luate.add((cat, slug))
        a["slug"] = slug
    for a in dublate:
        cat = a.get("category", "general")
        slug, n = a["slug"], 1
        while (cat, slug) in luate:
            n += 1
            slug = f"{a['slug']}-{n}"
        luate.add((cat, slug))
        a["slug"] = slug


_PAGES_WRITTEN: set = set()


def _articole_publicabile(n: int, budget: int | None = None,
                          reserve: int | None = None) -> int:
    """Cate din cele `n` articole incap in bugetul de fisiere al gazdei.

    SUPAPA DE SIGURANTA, nu politica editoriala: fereastra normala e data de
    `ARTICLE_TTL_DAYS`, dimensionat (specs/cloudflare-free-2026-09.md) ca sa lase ~15%
    marja. Functia asta apara doar cazul in care ingestul sare peste ce a fost masurat --
    o zi de 1.500 de articole in loc de 590. Fara ea, Cloudflare refuza deploy-ul TACUT:
    jobul de continut trece verde, iar esecul apare 25 de minute mai tarziu in
    `release-probe`, ca "izz.ro serveste <sha vechi>" (incidentul din 2026-08-21, site
    inghetat 21 de ore).

    Costul per articol e o pagina; primele `OG_COVER_MAX_ARTICLES` platesc si o coperta
    og. Apelantul taie de la coada listei sortate descrescator dupa data, deci pierderea
    cade pe arhiva, niciodata pe ce e pe homepage.
    """
    budget = config.OUTPUT_FILE_BUDGET if budget is None else budget
    reserve = config.OUTPUT_NON_ARTICLE_RESERVE if reserve is None else reserve
    liber = max(0, budget - reserve)
    og = max(0, config.OG_COVER_MAX_ARTICLES)
    if n + min(og, n) <= liber:
        return n
    # Peste buget: cate articole `k` satisfac `k + min(og, k) <= liber`. Daca `k` ramane
    # peste fereastra de coperti, fiecare coperta e platita o singura data (`liber - og`);
    # altfel fiecare articol plateste doua fisiere, deci `liber // 2`.
    if liber - og >= og:
        return max(0, liber - og)
    return max(0, liber // 2)


_DEFAULT_ARTICOLE_PUBLICABILE = _articole_publicabile


def _call_articole_publicabile(n: int, budget: int | None = None,
                               reserve: int | None = None) -> int:
    kw = {}
    if budget is not None:
        kw["budget"] = budget
    if reserve is not None:
        kw["reserve"] = reserve
    return _articole_publicabile(n, **kw)


def _taie_pe_cioburi(by_date: list, budget: int | None = None,
                     reserve: int | None = None) -> list:
    """Aplica supapa de siguranta pe fiecare Worker/ciob live separat (specs/multi-worker-free-2026-11.md §3/§10).

    Cand niciun ciob nu e live (`config.SHARDS_LIVE` gol) sau cand un test suprascrie direct
    `_articole_publicabile`, se reduce la `_articole_publicabile(len(by_date))`. Cand cioburile
    sunt live, fiecare ciob are propriul plafon de 20.000 si buget de 17.000, deci supapa taie
    doar din ciobul care ar depasi bugetul, de la cel mai vechi articol al acelui ciob.
    """
    from . import shard
    shards = shard.live_plan()
    if not shards or _articole_publicabile is not _DEFAULT_ARTICOLE_PUBLICABILE:
        incap = _call_articole_publicabile(len(by_date), budget=budget, reserve=reserve)
        return by_date[:incap]
    pe_ciob: dict[str, list] = {}
    for idx, a in enumerate(by_date):
        rel = f"{a.get('category', 'general')}/{a.get('slug') or 'stire'}/index.html"
        c = shard.assign(rel, shards)
        pe_ciob.setdefault(c, []).append((idx, a))
    pastrate_idx: set[int] = set()
    for c, perechi in pe_ciob.items():
        lim = _call_articole_publicabile(len(perechi), budget=budget, reserve=reserve)
        for idx, _ in perechi[:lim]:
            pastrate_idx.add(idx)
    return [a for idx, a in enumerate(by_date) if idx in pastrate_idx]


def _fara_date_viitoare(articles: list) -> list:
    """Scoate din lista publicata articolele cu `published` in viitor (marja 48 h).

    `_clamp_future` din fetch protejeaza doar itemele NOI la ingest; `state.merge()` nu reia
    niciodata un URL deja stocat, deci un record intrat candva cu data de EVENIMENT parsata
    din titlu (Voiteg/Retim: „colectare deseuri 01.01.2027", adaugat pe site-ul primariei la
    24 sep 2026) ar fi trait in feed, sitemap, pe pagini si pe 404 pana dupa aceea data.
    Functia asta e ultimul punct prin care trece tot ce se publica: articolul NU se sterge
    din stare, doar nu se publica pana cand data lui devine adevarata.
    """
    limita = datetime.now(timezone.utc) + timedelta(hours=48)
    pastrate, sarite = [], []
    for a in articles:
        try:
            dt = datetime.fromisoformat(a.get("published") or "")
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            dt = None
        if dt is not None and dt > limita:
            sarite.append(a)
        else:
            pastrate.append(a)
    if sarite:
        logging.error("!! %d articole cu 'published' in viitor NU se publica (ex: %s — %r): "
                      "data de eveniment nu e data de publicare; repar sursa si recordul.",
                      len(sarite), sarite[0].get("source"),
                      (sarite[0].get("title") or "")[:60])
    return pastrate


def _coperti_de_categorie() -> dict:
    """og:image de rezerva, unul per categorie, in `output/og/<categorie>.jpg`.

    Articolele din afara ferestrei de coperti proprii (`OG_COVER_MAX_ARTICLES`) nu raman
    fara previzualizare sociala: primesc coperta categoriei lor, desenata cu acelasi motor
    si aceeasi paleta. Cincisprezece fisiere in loc de unul per articol -- pe planul gratuit
    (20.000 de fisiere) o coperta per articol ar fi consumat singura peste jumatate.

    Aceeasi ordine ca la copertile de articol: intai desenul Chromium comis de
    `tools/gen_images.py` in `media/og/`, apoi fallback-ul Pillow. Chromium nu exista in
    build-ul Cloudflare, deci fara fisierul comis coperta iese in stilul mai vechi al lui
    `covers.py` -- corect, dar nu in aceeasi limba vizuala ca restul site-ului.

    Dictionar gol cand nu se poate scrie nimic; apelantul cade atunci pe `static/og-image.png`.
    """
    out: dict = {}
    for cat in config.CATEGORIES:
        dst = os.path.join(OUT_DIR, "og", f"{cat}.jpg")
        eticheta = config.CATEGORY_LABELS.get(cat, cat.capitalize())
        # Fara `published`: `_data_copertei` intoarce None si coperta nu poarta o data care
        # s-ar potrivi cu build-ul, nu cu articolul distribuit.
        if (_use_media(os.path.join(MEDIA_DIR, "og", f"{cat}.jpg"), dst)
                or covers.generate({"title": eticheta, "category": cat}, dst)):
            out[cat] = f"{config.SITE['url']}/og/{cat}.jpg?v={_content_ver(dst)}"
    return out


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    # Evidenta paginilor chiar emise in rularea ASTA, pentru sitemap (_editorial_paths).
    # `output/` nu se curata intre randari, deci ce e pe disc nu e acelasi lucru cu ce a
    # publicat rularea curenta -- un director ramas de la o alta ramura ar intra in sitemap
    # ca pagina vie. Aici nu poate: daca nu s-a scris acum, nu exista.
    if os.path.basename(path) == "index.html":
        rel = os.path.relpath(path, OUT_DIR).replace(os.sep, "/")
        _PAGES_WRITTEN.add("/" + rel[:-len("index.html")].lstrip("/"))


# --- JSON-LD: UN singur document per pagina, cu `@graph` --------------------------------
# Inainte, fiecare `<script type="application/ld+json">` era un document independent, cu
# `@context` propriu si fara niciun `@id`. Consecinta pe o pagina de articol: Organization
# aparea de trei ori (nodul din base.html, `author`, `publisher`) ca trei entitati fara
# legatura intre ele, iar nimic nu spunea ca articolul si pagina sunt acelasi lucru.
# Cu `@graph`, entitatea se declara O DATA si se refera prin `{"@id": ...}`.


def _abs_id(path: str, role: str) -> str:
    """`@id` absolut si STABIL: URL-ul canonic al paginii + un fragment care spune ce rol are
    nodul. Derivat din URL, NICIODATA dintr-un indice de pozitie — un `@id` care se schimba de
    la o randare la alta descrie o entitate noua de fiecare data, adica exact ce evitam aici."""
    return f"{config.SITE['url']}{path}#{role}"


def _logo_jsonld() -> dict:
    return {"@type": "ImageObject", "@id": _abs_id("/", "logo"),
            "url": config.SITE["url"] + "/static/logo.png",
            "width": 512, "height": 512}


def _org_jsonld() -> dict:
    """Nodul Organization — dublu tipat: e o organizatie SI o redactie (NewsMediaOrganization).

    Cele trei politici de mai jos sunt semnalele pe care Google le cere de la un editor de stiri
    si pe care un site care declara deschis „textul e generat automat" are nevoie sa le dea mai
    mult decat unul care nu declara nimic: CINE raspunde de ce se publica, UNDE se contesta o
    eroare si CUM se trimite o sesizare. Toate trei trimit catre pagini care existau deja —
    nu s-a adaugat continut nou, doar legatura dintre el si entitate.
    Vezi notes/analiza-audit-extern-2026-10-04.md (punctul P0.3).
    """
    return {
        "@type": ["Organization", "NewsMediaOrganization"], "@id": _abs_id("/", "organization"),
        "name": config.SITE["name"], "url": config.SITE["url"],
        "logo": _logo_jsonld(),
        "email": config.SITE["contact"],
        "description": config.SITE["tagline"],
        # Regulile dupa care se produce si se corecteaza continutul.
        "publishingPrinciples": config.SITE["url"] + "/legal/method/",
        "correctionsPolicy": config.SITE["url"] + "/legal/corrections/",
        "actionableFeedbackPolicy": config.SITE["url"] + "/legal/contact/",
    }


def _website_jsonld() -> dict:
    """Nodul WebSite — de acolo isi ia Google numele de site afisat in rezultate.
    FARA `potentialAction`/`SearchAction`: sitelinks search box a fost depreciat si scos din
    rezultate pe 21 noiembrie 2024, deci marcajul ala nu mai are consumator (WS-0019 respins,
    cu sursa). Nodul in sine a ramas suportat — a disparut doar actiunea."""
    return {
        "@type": "WebSite", "@id": _abs_id("/", "website"),
        "url": config.SITE["url"] + "/",
        "name": config.SITE["name"],
        "description": config.SITE["tagline"],
        "inLanguage": config.SITE["lang"],
        "publisher": {"@id": _abs_id("/", "organization")},
    }


def _graph_jsonld(canonical_path: str, nodes: list, page: dict | None = None) -> dict:
    """Documentul JSON-LD al unei pagini: un singur `@context`, un singur `@graph`.

    `nodes` = nodurile specifice paginii (NewsArticle, BreadcrumbList, ItemList).
    `page`  = proprietati in plus pe nodul WebPage (`name`, un `@type` mai specific).

    Legaturile WebPage -> `breadcrumb` / `mainEntity` se deduc AICI din tipul nodurilor, nu se
    scriu la fiecare apel: un apel care le-ar uita ar produce noduri orfane in graf, si nimic
    nu s-ar plange. `setdefault` ca sa nu calce peste ce a cerut explicit apelantul."""
    wp = {
        "@type": "WebPage", "@id": _abs_id(canonical_path, "webpage"),
        "url": config.SITE["url"] + canonical_path,
        "isPartOf": {"@id": _abs_id("/", "website")},
        "inLanguage": config.SITE["lang"],
    }
    wp.update(page or {})
    for n in nodes:
        if n.get("@type") == "BreadcrumbList":
            wp.setdefault("breadcrumb", {"@id": n["@id"]})
        elif n.get("@type") in ("NewsArticle", "ItemList"):
            wp.setdefault("mainEntity", {"@id": n["@id"]})
    return {"@context": "https://schema.org",
            "@graph": [_org_jsonld(), _website_jsonld(), wp, *nodes]}



# --- Harta publică: /harta/ și pagini statice pe județ ------------------------------------

def _harta_rute_judetene() -> list[tuple[str, str, str]]:
    """(cod, slug URL, etichetă) pentru fiecare județ publicat în datasetul hărții."""
    path = os.path.join(STATIC_DIR, "harta-stiri", "data", "map.json")
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    counties = (payload.get("map") or {}).get("judete") or {}
    routes: list[tuple[str, str, str]] = []
    used: dict[str, str] = {}
    for code in sorted(counties):
        label = geo.eticheta_judet(code)
        slug = slugify(label).strip("-").lower()
        if not slug:
            raise ValueError(f"slug gol pentru județul {code!r}")
        if slug in used:
            raise ValueError(f"slug de județ duplicat: {slug!r} pentru {used[slug]!r} și {code!r}")
        used[slug] = code
        routes.append((code, slug, label))
    if len(routes) != len(counties):
        raise ValueError("nu s-a putut genera câte o rută pentru fiecare județ din map.json")
    return routes


def _harta_jsonld(canonical_path: str, title: str, description: str, county: str | None) -> str:
    canonical = config.SITE["url"] + canonical_path
    page_id = canonical + "#webpage"
    dataset_id = canonical + "#dataset"
    place_id = canonical + "#place"
    place = ({"@type": "AdministrativeArea", "@id": place_id, "name": county,
              "containedInPlace": {"@type": "Country", "name": "România"}}
             if county else {"@type": "Country", "@id": place_id, "name": "România"})
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            _org_jsonld(),
            _website_jsonld(),
            {"@type": "WebPage", "@id": page_id, "url": canonical, "name": title,
             "description": description, "inLanguage": config.SITE["lang"],
             "isPartOf": {"@id": _abs_id("/", "website")},
             "about": {"@id": place_id}, "mainEntity": {"@id": dataset_id}},
            {"@type": "Dataset", "@id": dataset_id,
             "name": "Harta știrilor" + (f" — {county}" if county else " — România"),
             "description": description, "url": canonical, "inLanguage": config.SITE["lang"],
             "spatialCoverage": {"@id": place_id},
             "creator": {"@id": _abs_id("/", "organization")}},
            place,
        ],
    }
    return json.dumps(graph, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _harta_insert_head(text: str, html: str) -> str:
    if "</head>" not in text:
        raise ValueError("shell-ul hărții nu are </head>")
    return text.replace("</head>", html + "\n</head>", 1)



def _stiri_pentru_judet(articles: list, code: str, limita: int = 8) -> list:
    """Aceleasi judete ca pe harta mica: local/judetean, judetul sursei."""
    gasite = []
    for a in articles:
        if a.get("category") not in ("judetean", "local"):
            continue
        if (a.get("editorial_county") or geo.judet_sursa(a.get("source"))) != code:
            continue
        if not a.get("slug"):
            continue
        gasite.append(a)
        if len(gasite) >= limita:
            break
    return gasite


def _html_lista_stiri(stiri: list) -> str:
    if not stiri:
        return '<li class="empty">Nicio știre localizată în fereastra curentă.</li>'
    parti = []
    for a in stiri:
        href = html_escape(f"/{a['category']}/{a['slug']}/", quote=True)
        titlu = html_escape(a.get("display_title") or a.get("title") or "")
        sursa = html_escape(a.get("source_name") or "")
        data = html_escape(a.get("published_human") or "")
        meta = " · ".join(p for p in (sursa, data) if p)
        parti.append(
            f'<li><a href="{href}">{titlu}</a>'
            + (f" <span>{meta}</span>" if meta else "")
            + "</li>")
    return "\n".join(parti)


def _render_harta_shell(source: str, canonical_path: str, county_code: str | None = None,
                        county_label: str | None = None, stiri_html: str | None = None) -> str:
    """Personalizează shell-ul hărții pentru ruta publică; datele rămân un singur dataset."""
    county_label = county_label or (geo.eticheta_judet(county_code) if county_code else "")
    title = (f"Știri din {county_label} — Harta știrilor IZZ.ro"
             if county_code else "Harta știrilor — IZZ.ro")
    description = (
        f"Știri locale și județene localizate în {county_label}, pe harta IZZ.ro. "
        "Numărul arată evenimentele afișate, nu o statistică oficială a incidentelor."
        if county_code else
        "Harta știrilor localizate din România: evenimente și relatările lor pe județe, orașe și "
        "comune. Numărul nu e o statistică oficială a incidentelor."
    )
    canonical = config.SITE["url"] + canonical_path
    text = source

    def replace_once(pattern: str, replacement: str, label: str) -> None:
        nonlocal text
        text, count = re.subn(pattern, lambda _m: replacement, text, count=1, flags=re.S)
        if count != 1:
            raise ValueError(f"shell-ul hărții nu are un singur {label} (găsite {count})")

    replace_once(r"<title>.*?</title>", f"<title>{html_escape(title)}</title>", "title")
    replace_once(r'<meta name="description" content="[^"]*">',
                 f'<meta name="description" content="{html_escape(description, quote=True)}">',
                 "meta description")
    if '<link rel="canonical"' in text:
        replace_once(r'<link rel="canonical" href="[^"]*">',
                     f'<link rel="canonical" href="{html_escape(canonical, quote=True)}">', "canonical")
    else:
        text = _harta_insert_head(text, f'  <link rel="canonical" href="{html_escape(canonical, quote=True)}">')
    if '<meta property="og:title"' in text:
        replace_once(r'<meta property="og:title" content="[^"]*">',
                     f'<meta property="og:title" content="{html_escape(title, quote=True)}">', "og:title")
    else:
        text = _harta_insert_head(text, f'  <meta property="og:title" content="{html_escape(title, quote=True)}">')
    if '<meta property="og:description"' in text:
        replace_once(r'<meta property="og:description" content="[^"]*">',
                     f'<meta property="og:description" content="{html_escape(description, quote=True)}">',
                     "og:description")
    else:
        text = _harta_insert_head(text, f'  <meta property="og:description" content="{html_escape(description, quote=True)}">')
    if '<meta property="og:url"' in text:
        replace_once(r'<meta property="og:url" content="[^"]*">',
                     f'<meta property="og:url" content="{html_escape(canonical, quote=True)}">', "og:url")
    else:
        text = _harta_insert_head(text, f'  <meta property="og:url" content="{html_escape(canonical, quote=True)}">')
    county_meta = html_escape(county_code or "", quote=True)
    if '<meta name="harta-county"' in text:
        replace_once(r'<meta name="harta-county" content="[^"]*">',
                     f'<meta name="harta-county" content="{county_meta}">', "codul județului")
    else:
        text = _harta_insert_head(text, f'  <meta name="harta-county" content="{county_meta}">')

    if county_code:
        replace_once(r"<h1>Harta știrilor</h1>",
                     f"<h1>Știri din {html_escape(county_label)}</h1>", "h1 de județ")
        replace_once(r'aria-label="Harta României cu știri pe județe"',
                     f'aria-label="Harta știrilor din {html_escape(county_label, quote=True)}"',
                     "eticheta hărții")
        replace_once(r'<p class="map-task">.*?</p>',
                     f'<p class="map-task">Explorează știrile localizate din {html_escape(county_label)}. '
                     'Harta pornește filtrată pe județ; poți reveni oricând la România.</p>',
                     "instrucțiunea de județ")
    if stiri_html is not None:
        replace_once(r'<li class="loading">Se încarcă…</li>', stiri_html, "lista de știri")
    # ?v=<hash> pe JS/CSS-ul hartii, ca la restul activelor (`_asset_ver`): nevesionate,
    # service workerul le servea stale-while-revalidate, deci HTML-ul nou al hartii pleca
    # la primul load cu JS-ul de dinainte de deploy (citit in static/sw.js, 2026-10-16).
    for nume in ("harta-stiri.js", "harta-stiri.css"):
        ver = _content_ver(os.path.join(STATIC_DIR, "harta-stiri", nume))
        if ver:
            replace_once(rf'"/static/harta-stiri/{re.escape(nume)}"',
                         f'"/static/harta-stiri/{nume}?v={ver}"', f"referința la {nume}")
    jsonld = _harta_jsonld(canonical_path, title, description, county_label or None)
    text = _harta_insert_head(text, '  <script id="harta-jsonld" type="application/ld+json">' + jsonld + '</script>')
    return text


def _write_harta_pages(articles: list | None = None) -> None:
    """Emite `/harta/` și `/harta/<judet>/`; asseturile rămân sub `/static/harta-stiri/`."""
    articles = articles or []
    source_path = os.path.join(STATIC_DIR, "harta-stiri", "index.html")
    with open(source_path, encoding="utf-8") as fh:
        source = fh.read()
    _write(os.path.join(OUT_DIR, "static", "harta-stiri", "index.html"),
           _render_harta_shell(source, "/harta/"))
    _write(os.path.join(OUT_DIR, "harta", "index.html"),
           _render_harta_shell(source, "/harta/"))
    for code, slug, label in _harta_rute_judetene():
        lista = _html_lista_stiri(_stiri_pentru_judet(articles, code))
        _write(os.path.join(OUT_DIR, "harta", slug, "index.html"),
               _render_harta_shell(source, f"/harta/{slug}/", code, label, lista))

def _article_jsonld(a: dict) -> dict:
    body = a.get("synthesis") if a.get("model") == "C" else a.get("teaser")
    path = f"/{a['category']}/{a['slug']}/"
    return {
        "@type": "NewsArticle", "@id": _abs_id(path, "article"),
        "headline": a.get("title", ""),
        "description": body or "",
        "image": [config.SITE["url"] + "/static/og-image.png"],
        "datePublished": a.get("published", ""),
        # o sinteza care a absorbit o stire noua isi pastreaza slug-ul si `published`, dar are
        # alt continut (IZZ-0151) -> `updated` e singurul semnal onest pentru motoarele de cautare
        "dateModified": a.get("updated") or a.get("published", ""),
        "url": config.SITE["url"] + path,
        "mainEntityOfPage": {"@id": _abs_id(path, "webpage")},
        "inLanguage": config.SITE["lang"],
        # referinte, nu copii: Organization e declarata o singura data, in acelasi graf
        "author": {"@id": _abs_id("/", "organization")},
        "publisher": {"@id": _abs_id("/", "organization")},
        "isBasedOn": [s["url"] for s in a.get("sources", [])] or a.get("original_link", ""),
    }


_FONTS_CSS = None


def _fonts_css() -> str:
    """Continutul fonts.css, inline-uit in <head>: taie un hop blocant din lantul
    document -> css -> font (FCP mai bun pe retea reala). Fisierul e minuscul."""
    global _FONTS_CSS
    if _FONTS_CSS is None:
        p = os.path.join(STATIC_DIR, "fonts.css")
        try:
            _FONTS_CSS = re.sub(r"\s+", " ", open(p, encoding="utf-8").read()).strip()
        except OSError:
            _FONTS_CSS = ""
    return _FONTS_CSS


class _UnicPePagina:
    """Registru PE PAGINA: acelasi portret apare o singura data pe o lista de stiri.

    Masurat pe randarea locala, 2026-10-17: pe homepage acelasi chip se repeta pe zeci de
    carduri (Trump e in titlul a 116 articole din fereastra). Primul card il pastreaza, restul
    cad pe compozitia fara chip. O instanta noua la fiecare `_base_ctx`, deci fiecare pagina
    porneste de la zero — starea nu trece de la o pagina la alta.
    """

    def __init__(self) -> None:
        self._vazute: set[str] = set()

    def __call__(self, img: str) -> bool:
        if not img or img in self._vazute:
            return False
        self._vazute.add(img)
        return True


def _base_ctx(canonical_path: str, jsonld_nodes: list | None = None,
              jsonld_page: dict | None = None, **extra) -> dict:
    ctx = {
        "portret_nou": _UnicPePagina(),
        "site": config.SITE,
        "base": os.getenv("SITE_BASE", "").rstrip("/"),
        "categories": config.CATEGORIES,
        # UTC explicit: pipeline-ul randeaza pe runnere GitHub, care sunt oricum pe UTC, deci
        # asta nu schimba anul din subsol in productie — face doar ca o randare locala
        # (UTC+3) sa dea acelasi octet ca CI-ul, in loc sa depinda de ceasul masinii.
        "year": datetime.now(timezone.utc).year,
        "today": _today_ro(),
        "canonical": config.SITE["url"] + canonical_path,
        # UN singur bloc `application/ld+json` per pagina, emis din base.html
        "jsonld": _graph_jsonld(canonical_path, jsonld_nodes or [], jsonld_page),
        "fonts_css": _fonts_css(),
        "asset_ver": _asset_ver(),
        "active_cat": None,
    }
    ctx.update(extra)
    return ctx


def _cat_page_path(cat: str, n: int) -> str:
    """Calea unei pagini de categorie; pagina 1 sta pe /cat/, nu pe /cat/1/."""
    return f"/{cat}/" if n <= 1 else f"/{cat}/{n}/"


def _pagination(cat: str, page_num: int, total_pages: int) -> dict | None:
    """Navigatia dintre paginile unei categorii. None cand nu e nimic de navigat.

    Sablonul afisa 1-2-3 fix, pe pagina 1 si numai acolo. Doua consecinte masurate pe
    randarea din 2026-08-03: la categoriile cu exact 2 pagini linkul spre /3/ era mort
    (general, politic, tech), iar din cele 79 de pagini randate 44 nu erau linkate de
    nicaieri — nici din sitemap, care nu contine paginare deloc. `zonal` randa 20 de
    pagini si oprea navigatia la 3.

    Fereastra de mai jos tine numarul de linkuri mic si garanteaza in acelasi timp ca
    fiecare pagina e la un pas de vecinele ei: prima, ultima, si +/-PAGE_WINDOW in jurul
    celei curente, deci orice pagina se atinge prin parcurgere.
    """
    if total_pages <= 1:
        return None
    shown = {1, total_pages, page_num}
    shown |= {n for n in range(page_num - PAGE_WINDOW, page_num + PAGE_WINDOW + 1)
              if 1 <= n <= total_pages}
    pages: list = []
    prev_n = 0
    for n in sorted(shown):
        if prev_n and n != prev_n + 1:
            pages.append(None)                    # salt in numerotare; sablonul pune „…"
        pages.append({"n": n, "path": None if n == page_num else _cat_page_path(cat, n)})
        prev_n = n
    return {
        "current": page_num,
        "total": total_pages,
        "pages": pages,   # NU „items": in Jinja, dict.items e metoda, nu cheia
        "prev": _cat_page_path(cat, page_num - 1) if page_num > 1 else None,
        "next": _cat_page_path(cat, page_num + 1) if page_num < total_pages else None,
    }


def _source_text_observations(urls: set, metadata: dict) -> dict:
    """First-source URL coverage and comparable reads, never an inferred reliability rate."""
    result = {"articles_total": len(urls), "articles_revisited": 0,
              "comparisons": 0, "changed": 0, "stable": 0,
              "first_at": None, "last_at": None}
    for url in sorted(urls):
        counts = fetch_deep.text_observation_counts(metadata.get(url) or {})
        if not counts or not counts["comparisons"]:
            continue
        result["articles_revisited"] += 1
        result["comparisons"] += counts["comparisons"]
        result["changed"] += counts["changed"]
        result["first_at"] = min(result["first_at"] or counts["first_at"], counts["first_at"])
        result["last_at"] = max(result["last_at"] or counts["last_at"], counts["last_at"])
    result["stable"] = result["comparisons"] - result["changed"]
    for key in ("first_at", "last_at"):
        result[key + "_human"] = (
            datetime.fromisoformat(result[key]).strftime("%Y-%m-%d %H:%M") if result[key] else None
        )
    return result


def _source_catalog(by_date: list, deep_meta: dict | None = None,
                    publishers: dict | None = None) -> tuple[list, int, int]:
    """Catalogul /surse/: TOATE sursele din config.SOURCES, nu doar cele cu statistici de
    originalitate. O sursa (ex. o primarie) care publica un anunt unic nu intra niciodata
    intr-un cluster multi-sursa, deci n-ar aparea NICIODATA daca am lista doar din sintezele
    C -- exact bug-ul raportat (29 din 189 pe /surse/, lipseau toate primariile). Grupare pe
    categoria deja existenta in config (axa unica, "one axis one home"); in fiecare grup,
    sursele cu statistici raman intr-un tabel (nemodificat), restul intr-o lista simpla de
    linkuri fara coloane goale/zerouri care ar sugera fals performanta slaba.
    Returneaza (catalog, total_surse, surse_cu_statistici)."""
    publishers = source_publishers.load() if publishers is None else publishers
    # scor de originalitate: cine initiaza vs. cine preia (din sintezele C cu first_source)
    # Cuplat cu „modificate ulterior" (E1): viteza fără stabilitate nu e un merit — o redacție
    # care publică prima și își schimbă apoi faptele tăcut nu are voie să apară doar „rapidă".
    counts: dict = {}
    first_urls: dict = {}
    for a in by_date:
        if a.get("model") != "C" or not a.get("first_source"):
            continue
        tacute = set(a.get("modificari_tacute") or [])
        for s in a.get("sources") or []:
            d = counts.setdefault(s["name"], {"first": 0, "total": 0, "tacute": 0})
            d["total"] += 1
            if s["name"] == a["first_source"]:
                d["first"] += 1
                if s.get("url"):
                    first_urls.setdefault(s["name"], set()).add(s["url"])
            if s["name"] in tacute:
                d["tacute"] += 1
    src_stats = {n: {"first": d["first"], "total": d["total"], "rate": round(d["first"] / d["total"] * 100),
                     "tacute": d["tacute"],
                     "text_observations": _source_text_observations(
                         first_urls.get(n, set()), deep_meta or {},
                     )}
                 for n, d in counts.items() if d["total"] >= 2}

    catalog = []
    for cat in config.CATEGORIES:
        entries = sorted(((k, v) for k, v in config.SOURCES.items() if v["category"] == cat),
                         key=lambda kv: _norm_name(kv[1]["name"]))
        if not entries:
            continue
        with_stats, without_stats = [], []
        pe_judet: dict = {}
        for key, v in entries:
            dom = source_publishers.canonical_domain(v["url"])
            site_url = f"https://{dom}/"
            pub_info = publishers.get(dom)
            if v["name"] in src_stats:
                rec, camp = {"name": v["name"], "url": site_url, **src_stats[v["name"]]}, "with_stats"
            else:
                rec, camp = {"name": v["name"], "url": site_url}, "without_stats"
            if pub_info:
                rec["publisher_info"] = pub_info
            # Sursele institutionale isi codeaza judetul in cheie (`pl_<judet>_...`, `cj_<judet>`)
            # -> intra in arborele regiune/judet. Ziarele nu il codeaza si raman in lista plata.
            judet = geo.judet_din_cheie(key)
            if judet:
                pe_judet.setdefault(judet, {"with_stats": [], "without_stats": []})[camp].append(rec)
            else:
                (with_stats if camp == "with_stats" else without_stats).append(rec)
        catalog.append({
            "key": cat, "label": config.CATEGORY_LABELS.get(cat, cat.capitalize()),
            "count": len(entries), "with_stats": with_stats, "without_stats": without_stats,
            "regions": _grupeaza_pe_regiuni(pe_judet),
        })
    # Același județ în două grupuri (ex. ziare de județ și primării) dădea două `id="jud-cluj"`
    # pe aceeași pagină — HTML invalid (pa11y F77, 8 erori măsurate pe main, 23.10.2026) și o
    # ancoră care nu știi unde duce. Prima apariție păstrează ancora (harta trimite acolo).
    vazute: set = set()
    for group in catalog:
        for region in group.get("regions", []):
            for county in region["counties"]:
                if county["anchor"] in vazute:
                    county["anchor"] = f"{county['anchor']}-{group['key']}"
                vazute.add(county["anchor"])
    return catalog, len(config.SOURCES), len(src_stats)


def _de_ro(n) -> str:
    """Prepoziția dintre număr și substantiv: „de ” sau nimic. Valorile nenumerice nu primesc nimic."""
    try:
        n = abs(int(n))
    except (TypeError, ValueError):
        return ""
    return "" if n < 20 or 1 <= n % 100 <= 19 else "de "


def _numerele_zilei(articles: list) -> dict | None:
    """„Numerele zilei" pentru masthead, din starea reala a pipeline-ului (nu din afara):
    cate stiri au aparut in ultimele 24h, din cate surse distincte, in cate judete
    (judetul sursei pentru categoriile local/judetean — aceeasi atribuire ca pe harta).

    None cand fereastra e goala: strip-ul nu se emite deloc, nu arata zerori falsi.
    """
    limita = datetime.now(timezone.utc) - timedelta(hours=24)
    fereastra = []
    for a in articles:
        try:
            dt = datetime.fromisoformat(a.get("published") or "")
        except (ValueError, TypeError):
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt >= limita:
            fereastra.append(a)
    if not fereastra:
        return None
    surse = {a.get("source_name") or a.get("source") or "" for a in fereastra} - {""}
    # Contorul de subtracție (E3): câte relatări ale surselor stau în spatele subiectelor
    # publicate. O sinteză C absoarbe toate relatările membre; un rezumat B e o relatare.
    relatari = sum(max(1, len([m for m in (a.get("members") or []) if isinstance(m, dict)]))
                   if a.get("model") == "C" else 1 for a in fereastra)
    pe_judet: dict = {}
    for a in fereastra:
        if a.get("category") in ("judetean", "local"):
            j = geo.judet_sursa(a.get("source"))
            if j:
                pe_judet[j] = pe_judet.get(j, 0) + 1
    return {"stiri": len(fereastra), "surse": len(surse), "relatari": relatari,
            "judete": len(pe_judet), "pe_judet": pe_judet}


_HARTA_CACHE: dict | None = None


def _harta_judete(catalog: list) -> dict | None:
    """Conturul SVG al judetelor + ancora catre sectiunea fiecaruia de pe /surse/.

    Bara pusa de owner cand harta a fost amanata (`specs/istoric-executie.md`): SVG STATIC,
    linkuri TEXT inauntru, ZERO JS, fara layout shift, pa11y sa ramana 0. De-aia harta e
    inline (nicio cerere in plus), fiecare judet cu surse e un `<a>` cu `<title>` — deci are
    nume accesibil si functioneaza fara JavaScript — iar judetele FARA surse raman desenate,
    dar inerte: o tara intreaga, fara linkuri moarte.

    Returneaza None daca fisierul de contur lipseste; pagina se randeaza atunci fara harta,
    nu crapa. Datele vin din `tools/build_harta.py` (Natural Earth, domeniu public).
    """
    global _HARTA_CACHE
    if _HARTA_CACHE is None:
        try:
            with open(os.path.join(config.ROOT, "data", "harta_judete.json"),
                      encoding="utf-8") as fh:
                _HARTA_CACHE = json.load(fh)
        except (OSError, ValueError):
            _HARTA_CACHE = {}
    if not _HARTA_CACHE.get("judete"):
        return None

    # Ancorele exista doar pentru judetele care chiar au o sectiune in pagina. Un judet apare
    # in mai multe grupuri (ziare de judet, primarii): harta duce la PRIMA sectiune si numara
    # sursele din toate — inainte ducea la ultima si numara doar grupul ei.
    ancore: dict = {}
    for group in catalog:
        for region in group.get("regions", []):
            for county in region["counties"]:
                if county.get("judet"):
                    j = county["judet"]
                    if j not in ancore:
                        ancore[j] = {"anchor": county["anchor"], "count": 0}
                    ancore[j]["count"] += county.get("count") or 0

    forme = []
    for judet, d in _HARTA_CACHE["judete"].items():
        county = ancore.get(judet)
        forme.append({
            "judet": judet,
            "label": geo.eticheta_judet(judet),
            "d": d,
            "anchor": county["anchor"] if county else None,
            "count": county["count"] if county else 0,
        })
    return {"viewbox": _HARTA_CACHE.get("viewbox", "0 0 1000 704"),
            "forme": forme,
            "cu_surse": sum(1 for f in forme if f["anchor"])}


def _grupeaza_pe_regiuni(pe_judet: dict) -> list:
    """{judet: {with_stats, without_stats}} -> arbore regiune istorica > judet, pentru /surse/.

    Sapte regiuni (decizia ownerului 2026-08-02), in ordinea din `geo`; judetele alfabetic
    dupa eticheta afisata. Judetele fara regiune cunoscuta ar disparea tacut, asa ca merg
    intr-o grupa proprie la final -- o sursa nu se pierde niciodata din catalog.
    """
    pe_regiune: dict = {}
    for judet, buckets in pe_judet.items():
        regiune = geo.regiune_afisare(judet) or "ALTELE"
        pe_regiune.setdefault(regiune, []).append({
            "label": geo.eticheta_judet(judet),
            "judet": judet,
            "anchor": "jud-" + slugify(judet),
            "count": len(buckets["with_stats"]) + len(buckets["without_stats"]),
            **buckets,
        })

    ordine = list(geo.ORDINE_REGIUNI_AFISARE) + ["ALTELE"]
    out = []
    for regiune in ordine:
        judete = pe_regiune.get(regiune)
        if not judete:
            continue
        judete.sort(key=lambda j: _norm_name(j["label"]))
        out.append({
            "label": geo.ETICHETE_REGIUNI.get(regiune, "Alte județe"),
            "count": sum(j["count"] for j in judete),
            "counties": judete,
        })
    return out


def _copy_static() -> None:
    """Copiază `static/` în `output/static/`, MAI PUȚIN `sw.js`.

    Excluderea nu e igienă: un service worker nu vede decât propriul director și
    subdirectoarele lui, deci o copie la `/static/sw.js` ar fi un al doilea fișier cu
    același conținut pe care nimeni nu-l înregistrează — un fișier în plus dintr-un plafon
    de 20.000 și o capcană pentru cineva care-l găsește și-l înregistrează.
    """
    shutil.copytree(STATIC_DIR, os.path.join(OUT_DIR, "static"),
                    ignore=shutil.ignore_patterns("sw.js"))


def _write_static_arhiva() -> None:
    """`arhiva.css` si `arhiva.js`: stilul si tema paginii usoare din oglinda (vezi base.html).

    Pagina aceea nu poate purta `?v=`: ar trebui rescrisa la fiecare schimbare de stil. Are deci
    fisierele ei, cu viata scurta in cache (`_write_headers`), scrise de ambele randari, fiindca
    workerul serveste pagina din arhiva de pe izz.ro."""
    for nume, bucati in (("arhiva.css", ("fonts.css", "styles.css")), ("arhiva.js", ("theme.js",))):
        text = "\n".join(Path(STATIC_DIR, b).read_text(encoding="utf-8") for b in bucati)
        _write(os.path.join(OUT_DIR, "static", nume), text)


def build(articles: list, mod: dict | None = None) -> None:
    env = _env()
    before = len(articles)
    # Filtrul inaintea dedup-ului: un articol nepublicabil nu are voie sa ascunda unul bun.
    articles = [a for a in articles if _quality_gate(a)]
    skipped = before - len(articles)
    if skipped:
        logging.info("quality_gate: excluded %d/%d articles (no usable body or missing source)", skipped, before)
    ascunse: list = []
    articles = _dedup(articles, ascunse)
    for a in articles:
        _dedup_sources(a)
        # Anunt oficial fara corp -> forma „titlu + link". Teaserul se goleste AICI, o data,
        # in loc sa stie fiecare sablon ce e un placeholder: cele 69 de anunturi deja in state
        # poarta literal "Detalii pe sursa.", deci un simplu `{% if a.teaser %}` in sablon
        # l-ar tipari. Marcajul `anunt_fara_corp` e ce citesc sabloanele.
        a["anunt_fara_corp"] = anunt_oficial_fara_corp(a)
        # Calculat O DATA, aici, si citit de doua suprafete care trebuie sa spuna acelasi
        # lucru: filtrul Pagefind din `article.html` (cautarea server-side a indexului) si
        # mapa de rezultate din `_write_search_index`. Doua apeluri separate ar putea sa se
        # desparta la prima schimbare de regula in `select.filtru_cautare_rapida`.
        a["tip_anunt"] = filtru_cautare_rapida(a)
        a["display_title"] = titlu_afisare(a)
        if a["anunt_fara_corp"]:
            a["teaser"] = ""
        # Marcaj AI Act art. 50(4), obligatoriu de la 2026-08-02: textul publicat pentru
        # informarea publicului si generat de AI trebuie dezvaluit. Exceptia (verificare
        # umana SI raspundere editoriala) cere ambele conditii; pipeline-ul publica fara ca
        # un om sa citeasca fiecare titlu, deci nu se aplica. Vezi REGULI-SINTEZA.md §4.
        #
        # Doua fluxuri NU ating modelul si deci NU se marcheaza — un marcaj fals ar sugera
        # ca stirea e fabricata, exact eroarea inversa:
        #   "official" -> titlul emis de institutie, publicat exact (process.py:301)
        #   "fallback" -> providerul lipseste, se copiaza original_title (process.py:378)
        # Articolele vechi fara `processed_by` se marcheaza: toate au trecut prin model B/C,
        # iar golul de conformitate e eroarea mai scumpa dintre cele doua.
        a["ai_generat"] = a.get("processed_by") not in ("official", "fallback")
        # Transparența sursei promoționale (audit extern 2026-10-03): articolul original
        # poate fi advertorial la sursă — eticheta se afișează în pagină, nu eliminăm
        # articolul. Computat o dată aici, citit de article.html.
        a["publicitar_la_sursa"] = publicitar_la_sursa(a)
    assign_slugs(articles)
    # Validate the catalog before deleting any previously generated output.
    annotations = editorial.load_annotations()
    provenance = editorial.load_provenance()
    editorial_errors = editorial.validate_annotations(annotations, articles, provenance)
    if editorial_errors:
        raise editorial.EditorialError("\n".join(editorial_errors))
    corrections = publication.load()
    articles = publication.apply(articles, corrections)
    dossier_catalog = dossiers.load_dossiers()
    # Reject malformed relations/catalogs while the previous good output still exists.
    # Publication.apply has already removed withdrawals and applied presentation corrections.
    dossiers.prepare_dossiers(dossier_catalog, articles, annotations)
    editorial_revisions = publication.revisions(corrections)
    env.globals["editorial_version"] = editorial_revisions["version"]
    env.globals["pagini_usoare"] = config.ARTICLE_LIGHT_PAGES
    tombstones = sum(len(row["public_paths"]) for row in corrections.values())
    if tombstones > config.OUTPUT_NON_ARTICLE_RESERVE:
        raise editorial.EditorialError("withdrawal archive exceeds reserved file budget; retention decision required")
    for a in articles:
        if a.get("correction"):
            if not _quality_gate(a):
                raise editorial.EditorialError("corrected presentation fails publication quality gate")
            a["anunt_fara_corp"] = anunt_oficial_fara_corp(a)
            a["tip_anunt"] = filtru_cautare_rapida(a)
            a["display_title"] = titlu_afisare(a)
    # data formatata e artefact de AFISARE, nu identitate: se recalculeaza la fiecare randare
    # si nu are ce cauta in stare (`assign_slugs` ruleaza acum si inainte de `state.save`).
    for a in articles:
        a["published_human"] = _human_date(a.get("published", ""))
        # `updated` exista numai cand un cluster deja publicat a absorbit informatie noua.
        # Pastram lipsa lui distincta de data publicarii: un cititor trebuie sa poata vedea
        # daca textul a fost revizuit, fara sa pretindem o verificare care nu a avut loc.
        a["updated_human"] = _human_date(a.get("updated", ""))

    # reset output (golim CONTINUTUL, nu radacina — ca un server local care tine
    # folderul deschis sa nu blocheze build-ul pe Windows), apoi copiem static
    os.makedirs(OUT_DIR, exist_ok=True)
    for entry in os.listdir(OUT_DIR):
        p = os.path.join(OUT_DIR, entry)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    _copy_static()
    _write_static_arhiva()
    # Registrul portretelor cerute de arta inline se goleste la inceputul randarii, nu la
    # sfarsit: a doua randare din acelasi proces (teste, `--render-only` dupa pipeline)
    # trebuie sa copieze doar ce cere ea.
    htmlart.reset_portrete_cerute()
    _write_sw()

    # Run build_entities in-process (validate YAML -> entities.json)
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from build_entities import load_all, write_json
        ents = load_all()
        if ents:
            write_json(ents)
    except (Exception, SystemExit) as e:
        logging.warning("build_entities a esuat (non-fatal): %s", e)

    # Sortare pe sir; vezi nota din state.save si tests/test_published_is_utc.py.
    by_date = sorted(articles, key=lambda a: a.get("published") or "", reverse=True)

    # Garda date-viitoare, inainte de orice alt consum al listei (pagini, subiecte,
    # paginare, sitemap, feed): un `published` din viitor nu se publica.
    by_date = _fara_date_viitoare(by_date)

    # Supapa de siguranta a plafonului gazdei. Taie ACUM, inainte de orice scriere, ca
    # paginile de subiect, paginarea, sitemapurile si feedul sa vada exact ce se publica.
    pastrate = (_taie_pe_cioburi(by_date, reserve=config.OUTPUT_NON_ARTICLE_RESERVE + tombstones)
                if tombstones else _taie_pe_cioburi(by_date))
    if len(pastrate) < len(by_date):
        logging.error("!! ingestul depaseste bugetul de fisiere: public %d din %d articole "
                      "(buget %d per Worker, rezerva %d). Fereastra efectiva scade sub ARTICLE_TTL_DAYS=%d "
                      "-- coboara TTL-ul sau remasoara rezerva cu tools/count_output.py.",
                      len(pastrate), len(by_date), config.OUTPUT_FILE_BUDGET,
                      config.OUTPUT_NON_ARTICLE_RESERVE, config.ARTICLE_TTL_DAYS)
        by_date = pastrate

    _ataseaza_legaturi(by_date)
    editorial_now = datetime.now(timezone.utc)
    by_date = [editorial.apply_view(a, annotations, provenance, editorial_now) for a in by_date]
    dossier_pages, relation_index, subject_dossiers, dossier_report = dossiers.prepare_dossiers(
        dossier_catalog, by_date, annotations, editorial_now)
    for a in by_date:
        a["editorial_relations"] = relation_index.get(editorial.annotation_key(a), [])
    # Felia (a) retentie, trasa 1: anonimizare determinista la randare pentru
    # persoane private in context penal (decizia juristului seq 7291/7466).
    # Indexul pe lista completa (nu doar fereastra publicata), ca pragul de
    # frecventa >=5 articole pe >=90 zile sa fie masurabil.
    _idx_persoane = anonimizare.index_persoane(articles)
    by_date = [anonimizare.pregateste_articol(a, _idx_persoane) for a in by_date]
    publication_manifest = publication.manifest(by_date, corrections)
    _write(os.path.join(OUT_DIR, "editorial-publication.json"),
           json.dumps(publication_manifest, ensure_ascii=False, sort_keys=True))
    _write(os.path.join(OUT_DIR, "editorial-revisions.json"),
           json.dumps(editorial_revisions, sort_keys=True))
    # Generate the delivered map from the exact active publication copies, including
    # corrections, future-date and file-budget exclusions. Never reuse a stale map asset.
    from tools import build_harta_data
    build_harta_data.main(articles=by_date,
                         out=os.path.join(OUT_DIR, "static/harta-stiri/data/map.json"),
                         publication_digest=publication_manifest["digest"])
    active_paths = {editorial.public_path(a) for a in by_date}
    active_keys = {editorial.annotation_key(a): editorial.public_path(a) for a in by_date}
    for row in corrections.values():
        for path in row["public_paths"]:
            if path not in active_paths:
                _write(os.path.join(OUT_DIR, path.strip("/"), "index.html"),
                       env.get_template("withdrawn.html").render(
                           **_base_ctx(path), correction=publication.public_notice(row),
                           active_path=active_keys.get(row["key"])))
    editorial_report = editorial.catalog_report(annotations, by_date, provenance, editorial_now)
    editorial_report["dossiers"] = dossier_report
    _write(os.path.join(OUT_DIR, "editorial-report.json"),
           json.dumps(editorial_report, ensure_ascii=False, sort_keys=True, indent=2))

    # Dupa taierea ferestrei: lista de judet trebuie sa fie exact ce se publica.
    _write_harta_pages(by_date)

    # coperti: share (og, cu titlu) + arta fara text pentru site -- generate O DATA,
    # INAINTE de orice randare, ca hero-ul si paginile de articol sa le poata folosi.
    # URL-urile poarta ?v=<hash-continut>: imaginile stau pe cai stabile cu TTL 24h,
    # iar cand o coperta se schimba (fallback Pillow -> desen Chromium la urmatorul
    # build) browserele ar servi pictograma veche din cache pana la o zi; versiunea
    # in query schimba URL-ul doar cand se schimba imaginea, deci cache-ul ramane
    # eficient dar nu mai poate fi vreodata stale.
    leadphotos = _load_leadphotos() if config.ARTICLE_IMAGE_FILES else {}
    portraits = _load_portraits()   # fotografii reale P18 (auto-gazduite) cheie=nume normalizat

    # BUGET DE FISIERE. Pana pe 2026-08-22 randarea scria cate imagini avea de scris si
    # atat. Cand output-ul a trecut plafonul de fisiere al Cloudflare Pages, deploy-ul a
    # inceput sa fie refuzat TACUT -- jobul de continut trecea verde si abia `release-probe`
    # pica 25 de minute mai tarziu, cu "izz.ro serveste 63bcc9bd0965, care nu include
    # 51fe7790c026". Site-ul a stat inghetat 21 de ore pe un release vechi.
    #
    # Ordinea prioritatilor, de sus in jos:
    #   1. pagina fiecarui articol -- niciodata sacrificata. O pagina lipsa e un 404 pe un
    #      URL pe care Google il are deja indexat: exact regresia reparata de #199.
    #   2. arta 960x504 afisata pe pagina si pe card (+ derivata .webp comisa, cand exista)
    #   3. coperta 1200x630 cu titlul desenat -- folosita DOAR ca og:image si in
    #      sitemap-images, deci conteaza doar cat timp articolul chiar se distribuie
    #
    # De ce doua pase si nu una: `art.webp` vine din `media/` si exista doar la ~63% din
    # articole (masurat 2026-08-22: 3.250 din 5.799), deci costul real per articol nu se
    # poate sti inainte de scriere. Pasa 1 da arta tuturor si NUMARA ce a scris efectiv;
    # pasa 2 imparte ce a ramas, de la cel mai nou spre cel mai vechi. Asa taierea cade
    # mereu pe arhiva, iar plafonul e respectat exact, nu estimat.
    # ARTA IN PAGINA, NU IN FISIERE (2026-09-09 -- specs/cloudflare-free-2026-09.md).
    #
    # Pana aici fiecare articol primea `art.jpg` + `art.webp` (+ `art-card.webp` pe homepage)
    # si, cat tinea bugetul, `cover.jpg`: pana la patru fisiere si tot atatea cereri HTTP ca
    # sa transporte tipografie si geometrie desenate din seed-ul articolului. Pe Workers PAID
    # incapeau; pe Workers FREE (20.000 de fisiere per versiune) imaginile consumau singure
    # 65% din plafon si limitau arhiva la ~9 zile.
    #
    # Compozitiile nu sunt fotografii: `generator/htmlart.py` le compune din fond plat,
    # eticheta majuscula, filete aurii si cifra zilei -- zero figurativ, prin decizie de
    # design (2026-08-05). Le deseneaza browserul, vectorial, din `templates/_art.html`.
    # Raman FISIERE doar lucrurile care chiar sunt imagini:
    #   1. fotografia reala de lead (Wikidata/Commons) -- pe pagina, si pe card cand licenta
    #      nu cere credit;
    #   2. imaginea din DATE (`event_chart`: harta epicentrului, graficul meteo);
    #   3. `cover.jpg` -- og:image-ul, doar pentru primele `OG_COVER_MAX_ARTICLES` articole,
    #      fiindca previzualizarea sociala conteaza cat timp stirea chiar se distribuie.
    # Restul articolelor primesc og:image-ul CATEGORIEI (15 fisiere, scrise o data per build).
    n = len(by_date)
    n_cover = min(config.OG_COVER_MAX_ARTICLES, n) if config.ARTICLE_IMAGE_FILES else 0
    spent = 0

    def _spend(ok: bool) -> bool:
        """Contorizeaza un fisier de imagine chiar scris. Returneaza `ok` neschimbat."""
        nonlocal spent
        if ok:
            spent += 1
        return ok

    def _scrie_coperta(a: dict, cdir: str, aid: str, lp) -> None:
        """Coperta 1200x630 folosita ca og:image pentru `a`."""
        cover_dst = os.path.join(cdir, "cover.jpg")
        # IZZ-0249: o poza cu credit obligatoriu (CC BY/CC BY-SA) NU poate deveni og:image --
        # acolo nu exista loc pentru legenda ceruta de licenta. Garda e aici, nu doar la
        # apelant, ca sursa unica de adevar sa fie functia care chiar scrie fisierul.
        # Subiect greu (Felia 1): coperta publica e intotdeauna tipografica, fara
        # fotografie reala -- previzualizarea sociala nu arata o victima.
        greu = ton.subiect_greu_pagina_articol(a)
        ok = (not greu and bool(lp) and not lp.get("credit_required")
              and _spend(_use_media(os.path.join(MEDIA_DIR, lp["cover"]), cover_dst)))
        if not ok:
            ok = _spend((not greu and not a.get("correction") and _use_media(os.path.join(MEDIA_DIR, f"{aid}.c.jpg"), cover_dst))
                        or covers.generate(a, cover_dst))
        if ok:
            a["cover_url"] = (f"{config.SITE['url']}/{a['category']}/{a['slug']}/cover.jpg"
                              f"?v={_content_ver(cover_dst)}")
            # Marcaj, nu deducere din URL: `sitemap-images.xml` are voie sa listeze doar
            # imaginile PROPRII articolului. Coperta de categorie e aceeasi pentru mii de
            # pagini, iar Google citeste asta ca imagine duplicata, nu ca ilustratie.
            a["cover_propriu"] = True
            if lp and not a.get("lead_credit"):
                a["lead_credit"] = lp

    # Alocare deterministă a stilurilor cu unicitate garantată pe primele 12 carduri din feed
    htmlart.aloca_stiluri_lista(by_date, limit=12)

    for idx, a in enumerate(by_date):
        # Asigură că toate articolele au stil calculat
        if not a.get("art_style"):
            a["art_style"] = htmlart.stil_inline(a)
        cdir = os.path.join(OUT_DIR, a["category"], a["slug"])
        aid = htmlart.art_id(a)
        art_dst = os.path.join(cdir, "art.jpg")
        webp_dst = os.path.join(cdir, "art.webp")
        lp = None if (a.get("correction") or a.get("_anonimizat_privat")) else leadphotos.get(aid)
        if lp and lp.get("credit_required"):
            # CC BY / CC BY-SA: fisier si variabile SEPARATE de art.jpg/art_path, ca poza sa
            # nu poata ajunge pe card, hero sau og:image nici din greseala -- cardurile citesc
            # doar `art_path` si `art_style`, deci scurgerea e imposibila prin constructie.
            photo_dst = os.path.join(cdir, "photo.jpg")
            if _spend(_use_media(os.path.join(MEDIA_DIR, lp["art"]), photo_dst)):
                a["photo_path"] = f"/{a['category']}/{a['slug']}/photo.jpg?v={_content_ver(photo_dst)}"
                photo_webp_dst = os.path.join(cdir, "photo.webp")
                if (lp.get("webp")
                        and _spend(_use_media(os.path.join(MEDIA_DIR, lp["webp"]), photo_webp_dst))):
                    a["photo_webp"] = (f"/{a['category']}/{a['slug']}/photo.webp"
                                       f"?v={_content_ver(photo_webp_dst)}")
                a["lead_credit"] = lp   # legenda obligatorie -- fara ea poza n-are voie sa apara
                # 2026-10-21: cardul si hero pot folosi ACEeasi fotografie, fiindca sablonul
                # afiseaza creditul complet sub imagine. `cover_url` ramane separat, deci
                # og:image nu primeste niciodata o poza CC BY/SA.
                a["art_path"] = a["photo_path"]
                a["art_webp"] = a.get("photo_webp")
                a["art_credit"] = lp
        elif lp and _spend(_use_media(os.path.join(MEDIA_DIR, lp["art"]), art_dst)):
            # Fotografie reala de lead, fara obligatie de credit: inlocuieste arta generata
            # pe card, pe hero si pe og:image.
            a["lead_credit"] = lp       # afisat DOAR pe pagina de articol (curtoazie)
            a["art_path"] = f"/{a['category']}/{a['slug']}/art.jpg?v={_content_ver(art_dst)}"
            if (lp.get("webp")
                    and _spend(_use_media(os.path.join(MEDIA_DIR, lp["webp"]), webp_dst))):
                a["art_webp"] = f"/{a['category']}/{a['slug']}/art.webp?v={_content_ver(webp_dst)}"
            # Creditul se afiseaza mereu cand exista metadate (inclusiv PD/CC0):
            # pagina de articol il arata oricum; cardul nu ascunde provenienta.
            a["art_credit"] = lp
        elif config.ARTICLE_IMAGE_FILES and a.get("event_chart") and not a.get("correction"):
            # Imagine DIN DATE (harta epicentrului, graficul meteo): nu e decor derivat din
            # seed, e continut, deci nu se poate desena din `art_style`. Ramane fisier cat
            # timp exista randarea Chromium comisa; altfel articolul cade pe arta inline.
            if _spend(_use_media(os.path.join(MEDIA_DIR, f"{aid}.jpg"), art_dst)):
                a["art_path"] = f"/{a['category']}/{a['slug']}/art.jpg?v={_content_ver(art_dst)}"
                if _spend(_use_media(os.path.join(MEDIA_DIR, f"{aid}.webp"), webp_dst)):
                    a["art_webp"] = f"/{a['category']}/{a['slug']}/art.webp?v={_content_ver(webp_dst)}"
        if idx < n_cover:
            _scrie_coperta(a, cdir, aid, lp)

    # og:image pentru arhiva: coperta CATEGORIEI, scrisa o data per build. Fara ea, un articol
    # de acum doua saptamani distribuit pe Facebook ar aparea fara imagine deloc, iar
    # `sitemap-images.xml` s-ar goli.
    og_cat = _coperti_de_categorie()
    fara_coperta = 0
    for a in by_date:
        if a.get("cover_url"):
            continue
        a["cover_url"] = (og_cat.get(a.get("category"))
                          or f"{config.SITE['url']}/static/og-image.png")
        fara_coperta += 1

    # print, nu logging.info: radacina sta pe WARNING, deci INFO nu se vede in rulare.
    print(f">> imagini: {spent} fisiere pentru {n} articole ({n_cover} coperti proprii, "
          f"{fara_coperta} pe coperta de categorie); arta se deseneaza in pagina")

    selection_report = editorial_selection_comparison(by_date, editorial_now)
    selection_enabled = os.environ.get("IZZ_EDITORIAL_SELECTION_ENABLED", "1") != "0"
    selection_report["mode"] = "pilot" if selection_enabled else "shadow"
    selected_by_path = {editorial.public_path(a): a for a in by_date}
    fresh_articles = [a for a in by_date if home_fresh(a)]
    fresh_paths = {editorial.public_path(a) for a in fresh_articles}
    editorial_selection = [dict(row, article=selected_by_path[row["path"]])
                           for row in selection_report["selected"]
                           if row["path"] in fresh_paths] if selection_enabled else []
    _write(os.path.join(OUT_DIR, "editorial-selection-comparison.json"),
           json.dumps(selection_report, ensure_ascii=False, sort_keys=True))
    hero = _pick_hero(fresh_articles)
    hero_urls = {a["url"] for a in hero}

    by_category = {}
    for cat in config.CATEGORIES:
        # Homepage-ul ramane un tablou de bord: limita configurabila pastreaza orientarea
        # rapida, iar arhiva completa ramane pe pagina categoriei.
        in_fereastra = [a for a in by_date if a.get("category") == cat]
        if len(in_fereastra) < config.HOME_MIN_SECTIUNE:
            continue
        items = [a for a in in_fereastra
                 if a["url"] not in hero_urls and home_fresh(a)]
        cat_items = _diversify(items)[:config.HOME_CARDS_PER_CATEGORY]
        htmlart.aloca_stiluri_lista(cat_items, limit=12)
        by_category[cat] = cat_items

    # Doar cele mai active rubrici pe prima pagina (config.HOME_SECTIUNI), in ordinea
    # editoriala din config.CATEGORIES. Restul ramân in bara de categorii, pe /sectiuni/ si
    # pe pagina proprie — limita e despre greutatea si linistea primei pagini, nu despre acoperire.
    if len(by_category) > config.HOME_SECTIUNI:
        pastrate = {cat for cat, _ in sorted(by_category.items(),
                                             key=lambda kv: len(kv[1]), reverse=True)[:config.HOME_SECTIUNI]}
        by_category = {cat: items for cat, items in by_category.items() if cat in pastrate}

    # homepage
    item_list = {
        "@type": "ItemList", "@id": _abs_id("/", "itemlist"),
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1,
             "url": f"{config.SITE['url']}/{a['category']}/{a['slug']}/"}
            for i, a in enumerate(by_date[:20])
        ],
    }
    zi = _numerele_zilei(by_date)
    _write(os.path.join(OUT_DIR, "index.html"),
           env.get_template("index.html").render(**_base_ctx(
               "/", nav_section="stiri", articles=by_date, hero=hero, by_category=by_category,
               jsonld_nodes=[item_list], newsletter_html=_newsletter_html(), zi=zi,
               briefing=_briefing_de_azi(by_date)[:7], editorial_selection=editorial_selection,
               latest_article=(_ultimul_articol(by_date) or {}).get("published", ""),
               latest_article_human=(_ultimul_articol(by_date) or {}).get("published_human", ""),
               ttl_days=config.ARTICLE_TTL_DAYS,
               judete=[{"code": c, "slug": s, "label": l}
                       for c, s, l in _harta_rute_judetene()])))

    publishers = source_publishers.load()
    source_meta = fetch_deep._meta_load(fetch_deep.META_PATH)
    src_catalog, total_sources, stats_sources = _source_catalog(
        by_date, fetch_deep._prune(source_meta) if isinstance(source_meta, dict) else {},
        publishers=publishers,
    )
    _write(os.path.join(OUT_DIR, "surse", "index.html"),
           env.get_template("surse.html").render(**_base_ctx(
               "/surse/", catalog=src_catalog, total_sources=total_sources,
               stats_sources=stats_sources, ttl_days=config.ARTICLE_TTL_DAYS,
               harta=_harta_judete(src_catalog))))

    # graful cunoasterii v1: pagini de subiect per entitate (+ feed de urmarire >=3)
    ents = _entity_index(by_date)
    # graf-lite: entitatile care apar IMPREUNA (co-ocurenta pe articole) -> "Conexiuni"
    art_slugs: dict = {}
    for s, d in ents.items():
        for a in d["articles"]:
            art_slugs.setdefault(a["url"], set()).add(s)
    # pondere IDF/entitate pentru relevanta: o entitate rara conteaza mai mult decat una
    # frecventa. Departajeaza candidatii "articole conectate" dupa raritatea entitatilor comune.
    _n_docs = max(len(by_date), 1)
    idf = {s: math.log(_n_docs / len(d["articles"])) for s, d in ents.items()}
    subject_tpl = env.get_template("subject.html")
    for s, d in ents.items():
        # Feedul de subiect e o suprafata de urmarire, nu una de indexare: are sens doar
        # unde chiar apare stire noua. Pragul a urcat 3 -> `SUBJECT_FEED_MIN_ARTICLES` la
        # intoarcerea pe Workers Free -- 2.118 feeduri erau 11% din plafonul de 20.000, iar
        # majoritatea acopereau entitati cu trei aparitii intr-o luna.
        has_feed = len(d["articles"]) >= config.SUBJECT_FEED_MIN_ARTICLES
        co: dict = {}
        for a in d["articles"]:
            for other in art_slugs.get(a["url"], ()):
                if other != s:
                    co[other] = co.get(other, 0) + 1
        # Departajare la egalitate de co-ocurente. Fara ea, ordinea venea din iterarea lui
        # `art_slugs[...]`, care e un `set` de siruri — ordinea lui depinde de PYTHONHASHSEED,
        # randomizat la fiecare proces. `sorted` fiind stabil, egalitatile pastrau acea ordine
        # aleatoare, iar `[:6]` schimba atunci COMPONENTA listei, nu doar ordinea: doi cititori
        # pe doua build-uri vedeau alte „Conexiuni". Masurat 2026-09-04, doua randari ale
        # ACELUIASI commit pe aceleasi date: 945 din 4.307 pagini de subiect diferite.
        #
        # Criteriul e IDF-ul, nu alfabetul: la egalitate de co-ocurente o entitate RARA spune
        # mai mult decat una ubicua — exact principiul pe care `idf` il aplica deja mai jos la
        # „Articole conectate". Alfabetul ar fi fost la fel de determinist, dar ar fi favorizat
        # sistematic numele care incep cu `a`; aleatoriul era nepartinitor si instabil, deci
        # niciunul din cele doua nu e raspunsul. Slug-ul ramane ULTIMA cheie, ca ordinea sa fie
        # totala: doua entitati cu acelasi numar de articole au si acelasi IDF.
        connections = [(o, ents[o]["name"], n) for o, n in
                       sorted(co.items(),
                              key=lambda kv: (-kv[1], -idf.get(kv[0], 0.0), kv[0]))[:6]]
        _write(os.path.join(OUT_DIR, "subiect", s, "index.html"),
               subject_tpl.render(**_base_ctx(f"/subiect/{s}/", name=d["name"], slug=s,
                                              articles=sorted(d["articles"],
                                                              key=lambda a: a.get("published") or "",
                                                              reverse=True),
                                              connections=connections,
                                              subject_dossiers=subject_dossiers.get(s, []),
                                              portrait=_portret(portraits, d["name"]),
                                              has_feed=has_feed)))
        if has_feed:
            _write(os.path.join(OUT_DIR, "subiect", s, "feed.xml"),
                   _feed_xml(d["articles"], f"{d['name']} — {config.SITE['name']}",
                             f"{config.SITE['url']}/subiect/{s}/",
                             f"Știri despre {d['name']} pe {config.SITE['name']}",
                             feed_url=f"{config.SITE['url']}/subiect/{s}/feed.xml"))

    # pagini de categorie + permalink articole
    article_tpl = env.get_template("article.html")
    cat_tpl = env.get_template("category.html")
    for cat in config.CATEGORIES:
        items = [a for a in by_date if a.get("category") == cat]
        total_pages = max(1, math.ceil(len(items) / PAGE_SIZE))
        # si categoriile inca goale (in insamantare) primesc pagina 1 — altfel nav-ul ar duce la 404
        for page in range(0, max(len(items), 1), PAGE_SIZE):
            page_items = _diversify(items[page:page + PAGE_SIZE])
            htmlart.aloca_stiluri_lista(page_items, limit=12)
            page_num = page // PAGE_SIZE + 1
            page_dir = os.path.join(OUT_DIR, cat) if page_num == 1 else os.path.join(OUT_DIR, cat, str(page_num))
            _write(os.path.join(page_dir, "index.html"),
                   cat_tpl.render(**_base_ctx(
                       _cat_page_path(cat, page_num),
                       category=cat, articles=page_items, active_cat=cat,
                       pagination=_pagination(cat, page_num, total_pages),
                       # Paginile 2+ se indexeaza (index, follow, canonical catre sine): sunt
                       # hub-urile prin care articolele iesite de pe pagina 1 raman descoperibile.
                       # Cu `noindex, follow` Google ajunge sa le trateze ca nofollow (decizie
                       # proprietar 2026-11-12).
                       noindex=False)))
        if items:
            eticheta = config.CATEGORY_LABELS.get(cat, cat)
            _write(os.path.join(OUT_DIR, cat, "feed.xml"),
                   _feed_xml(items, f"{eticheta} — {config.SITE['name']}",
                             f"{config.SITE['url']}/{cat}/",
                             f"Știri din {eticheta} pe {config.SITE['name']}",
                             feed_url=f"{config.SITE['url']}/{cat}/feed.xml"))
        for a in items:
            topics = [(slugify(e)[:60], e) for e in (a.get("entities") or [])
                      if slugify(e)[:60] in ents]
            arhiva = None if (a.get("photo_path") or a.get("art_path")) \
                else _foto_arhiva(a, portraits, ents)
            people = []
            # D5: sectiunea „In imagini" e suprimata la subiect greu in sablon;
            # portretele ei nici nu se copiaza (bijectie portrete vs fisiere).
            greu_a = ton.subiect_greu_pagina_articol(a)
            for e in (() if (greu_a or a.get("_anonimizat_privat")) else (a.get("entities") or [])):
                if arhiva and _norm_name(e) == arhiva["key"]:
                    continue   # e deja fotografia de sus a paginii; o a doua copie e zgomot
                # „In imagini" arata oamenii din stire, nu omonimii lor: entitatea AI
                # „Jair Bolsonaro" pe o stire despre Flavio Bolsonaro iese de aici
                # (htmlart.persoana_potrivita). Spre deosebire de coperta, aici ajunge
                # ca persoana sa fie in corp, nu neaparat in titlu.
                rec = portraits.get(_norm_name(e)) or {}
                if not (htmlart.persoana_potrivita(a, e, in_titlu=False)
                        or htmlart.persoana_potrivita(a, rec.get("name") or "", in_titlu=False)):
                    continue
                p = _portret(portraits, e)
                if p:
                    s = slugify(e)[:60]
                    # CC BY 4.0 par.3(a)(1)(C): langa credit sta si LINKUL licentei, nu doar numele
                    people.append({**p, "slug": s if s in ents else None,
                                   "license_url": _license_url(p.get("license"))})
                if len(people) >= 2:
                    break
            # articole conectate: minim RELATED_MIN_SHARED entitati comune (o singura
            # entitate comuna — de regula o tara larga ca "Franța" — nu e relevanta reala,
            # doar zgomot). Rang dupa numar de entitati comune, apoi raritatea lor (IDF),
            # apoi recenta. Sub prag => lista goala, sablonul ascunde sectiunea.
            mine = art_slugs.get(a["url"], set())
            related = []
            if mine:
                seen_urls = {a["url"]}
                scored = []
                for s2 in mine:
                    for other in ents[s2]["articles"]:
                        if other["url"] in seen_urls:
                            continue
                        seen_urls.add(other["url"])
                        common = mine & art_slugs.get(other["url"], set())
                        if len(common) < config.RELATED_MIN_SHARED:
                            continue
                        # `sorted(common)`, nu `common`: adunarea in virgula mobila NU e
                        # asociativa, iar `common` e un `set` — aceiasi termeni, insumati in
                        # alta ordine, dau alt ULP. Masurat 2026-09-04 pe exact cele doua
                        # articole ramase nedeterministe dupa fixul cheilor de sortare:
                        # 23.80437088061844 vs 23.804370880618443 (si 18.935162280163738 vs
                        # 18.93516228016374). Un bit ajunge: `scored.sort` inverseaza doi
                        # candidati si `[:3]` taie altul. 2 din 26 de candidati per articol.
                        weight = sum(idf.get(s, 0.0) for s in sorted(common))
                        scored.append((len(common), weight,
                                       other.get("published") or "", other["url"], other))
                # URL-ul ca a patra cheie, din aceeasi cauza ca la `connections`: `mine` e
                # un `set`, iar la egalitate pe toate cele trei chei ordinea ramanea cea de
                # iterare a lui. Egalitatea completa e rara, deci efectul era mic si tocmai
                # de-aia a stat nedetectat: 8 pagini de articol din 8.350, intre doua randari
                # ale aceluiasi commit (masurat 2026-09-04).
                scored.sort(key=lambda t: (t[0], t[1], t[2], t[3]), reverse=True)
                related = [t[4] for t in scored[:3]]
            og_image = a.get("cover_url")
            jsonld = _article_jsonld(a)
            if og_image:
                jsonld["image"] = [og_image]
            breadcrumb_jsonld = {
                "@type": "BreadcrumbList",
                "@id": _abs_id(f"/{cat}/{a['slug']}/", "breadcrumb"),
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": config.SITE["name"],
                     "item": config.SITE["url"] + "/"},
                    {"@type": "ListItem", "position": 2,
                     "name": config.CATEGORY_LABELS.get(cat, cat.capitalize()),
                     "item": f"{config.SITE['url']}/{cat}/"},
                    {"@type": "ListItem", "position": 3, "name": a.get("title", "")},
                ]
            }
            grupuri_comune = source_publishers.shared_groups(a.get("sources") or [], publishers)
            _write(os.path.join(OUT_DIR, cat, a['slug'], "index.html"),
                   article_tpl.render(**_base_ctx(
                       f"/{cat}/{a['slug']}/", a=a, active_cat=cat, topics=topics,
                       people=people, arhiva=arhiva, related=related, og_image=og_image,
                       grupuri_comune=grupuri_comune,
                       intrebari=intrebari.randuri(a, ents, len(by_date), greu_a),
                       zile_arhiva=config.ARTICLE_TTL_DAYS,
                       jsonld_nodes=[jsonld, breadcrumb_jsonld],
                       jsonld_page={"name": a.get("title", "")})))

    for page in dossier_pages:
        _write(os.path.join(OUT_DIR, "dosar", page["slug"], "index.html"),
               env.get_template("dossier.html").render(**_base_ctx(
                   page["path"], dossier=page, noindex=not page["indexable"])))
        if not page["indexable"]:
            _PAGES_WRITTEN.discard(page["path"])
    _render_legal(env, corrections)
    _render_sections(env)
    _render_ghiduri(env, by_date)
    # Pagina 404 nu e o categorie goala, e capatul unui link mort — si cel mai frecvent motiv
    # NU e o adresa gresita, ci un articol EXPIRAT. `config.ARTICLE_TTL_DAYS` (vezi config), iar
    # `state.expire()` scoate articolul din stare, deci pagina lui nu se mai randeaza:
    # orice permalink partajat iese din fereastra de ARTICLE_TTL_DAYS (90). Oglinda gh-pages
    # e plasa, nu o a doua arhiva construita aici. (Era o saptamana pana la #197, ridicat
    # la 30 fiindca Google raportase 193 de pagini indexate care dadeau 404, apoi coborat
    # la 12 din cauza plafonului de fisiere.) Masurat pe live 8/8, cu control pozitiv
    # (articol viu -> 200) si negativ (articol expirat -> 404) — vezi
    # handoff/arhiva/2026-08-06-handoff-integral.md.
    #
    # Pana acum pagina asta afisa „Nicio stire in aceasta categorie deocamdata", fiindca
    # primea `articles=[]` si cadea pe starea goala a sablonului de categorie. Adica raspundea
    # la alta intrebare decat cea pusa de vizitator.
    #
    # Asta NU repara expirarea, si expirarea e marginita de plafonul gazdei: pe Workers Free
    # o versiune are 20.000 de fisiere. Mutarea artei in pagina (2026-09-09) a scazut costul
    # de la ~3,2 la ~1,1 fisiere per articol, ceea ce a urcat fereastra de la ~9 zile la trei
    # saptamani — dar nu o face nelimitata. Aici se repara doar capatul: spune ce s-a
    # intamplat si da vizitatorului stirile de acum, in loc sa-l lase intr-o fundatura.
    _write(os.path.join(OUT_DIR, "404.html"),
           env.get_template("category.html").render(**_base_ctx(
               "/404.html", category="Pagina negăsită",
               intro="Adresa nu există sau articolul a expirat. Între timp, ce e nou:",
               articles=by_date[:12], noindex=True, canonical="")))
    # Pagina de offline a aplicatiei instalate: o precache-uieste service workerul si o
    # serveste cand nu e net si nici articolul cerut nu e in cache. Nu intra in sitemap
    # (`_SITEMAP_SECTIONS` n-o acopera) si nici in navigatie: e un raspuns de eroare, nu o
    # pagina pe care cineva vrea sa ajunga din Google.
    _write(os.path.join(OUT_DIR, "offline", "index.html"),
           env.get_template("offline.html").render(**_base_ctx("/offline/")))
    _render_azi(env, by_date)
    _render_sub_prag(env)
    # Adresele publicate ramase fara articol: dupa pagini, ca sa nu calce peste niciuna.
    plan = redirectari.planifica(by_date, ascunse)
    logging.info("redirectari: %d pagini de mutare", redirectari.scrie(OUT_DIR, plan))
    _write_sitemap(by_date)
    _write_robots()
    _write_llms()
    _write_security_txt()
    # dovada de domeniu pentru IndexNow: motorul citeste cheia de la radacina
    _write(os.path.join(OUT_DIR, f"{config.INDEXNOW_KEY}.txt"), config.INDEXNOW_KEY + "\n")
    _write_headers()
    _write_redirects()
    _write_feed(by_date)
    _write_corrections_feed(corrections)
    _write_search(env, by_date)
    # Portretele cerute de arta inline (`_art.html` deseneaza <img class="art-portret">).
    # Aici, nu mai devreme: `stil_inline` ruleaza pentru fiecare articol in bucla de mai sus,
    # deci abia acum registrul e complet. Copiem la final si NU printr-un copytree la
    # inceput — vezi `htmlart._portrete_libere` pentru masuratoarea care a impins schimbarea.
    for rel in sorted(htmlart.portrete_cerute()):
        _use_media(os.path.join(MEDIA_DIR, rel), os.path.join(OUT_DIR, rel))
    # Cautarea: indexul se construieste DUPA ce tot HTML-ul e pe disc (Pagefind indexeaza ce
    # gaseste in output/) si INAINTE de numaratoarea de fisiere, fiindca bundle-ul face parte
    # din bugetul gazdei. Mapa de rezultate are nevoie de id-urile din index, deci vine dupa.
    # Vine dupa copierea portretelor, nu inaintea ei: Pagefind citeste doar HTML, deci
    # ordinea nu schimba ce intra in index, dar amandoua preced numaratoarea.
    cautare = pagefind_index.ruleaza(OUT_DIR)
    dossier_search = [{"category": "dosar", "slug": page["slug"], "title": page["title"],
                       "published_human": page["reviewed_at"][:10]} for page in dossier_pages if page["indexable"]]
    cautare["mapate"] = _write_search_index(by_date + dossier_search, cautare.get("harta"))
    # `harta` e material de lucru (10k perechi url->id), nu diagnostic: nu intra in build.json.
    cautare.pop("harta", None)
    # ULTIMUL: numara ce s-a scris efectiv, deci trebuie sa vina dupa toate scrierile.
    _write_build_metadata(len(by_date), cautare,
                          latest_article=(_ultimul_articol(by_date) or {}).get("published"))


def _ultimul_articol(by_date: list) -> dict | None:
    """Cel mai nou articol care nu e datat in viitor (`fetch._clamp_future` lasa o marja de 48 h)."""
    acum = datetime.now(timezone.utc)
    for a in by_date:
        try:
            moment = datetime.fromisoformat((a.get("published") or "").replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        if moment <= acum:
            return a
    return None


def _write_build_metadata(article_count: int, cautare: dict | None = None,
                          latest_article: str | None = None) -> None:
    """Emite amprenta necache-uită a release-ului pentru verificarea post-deploy.

    Fiecare gazdă expune SHA-ul și ramura sub ALT nume: Workers Builds injectează
    `WORKERS_CI_COMMIT_SHA` / `WORKERS_CI_BRANCH`, Pages injectează `CF_PAGES_*`, iar
    GitHub Actions `GITHUB_SHA` pentru randarea din pipeline. Ambele familii Cloudflare
    sunt citite, nu doar cea curentă: la migrarea Pages -> Workers, o listă cu una
    singură ar lăsa `commit` pe "local" la fiecare build de producție, iar
    `tools/verify_release.py` ar compara la nesfârșit SHA-ul așteptat cu literalul
    "local" — sondă verde-pe-nimic, exact eșecul tăcut din 2026-08-21.
    Local, manifestul rămâne explicit ca neidentificat, în loc să pretindă un commit
    care nu există.
    """
    # `BUILD_*` PRIMUL: e singurul override EXPLICIT din lant, restul sunt valori deduse din
    # mediul gazdei. Pana pe 2026-09-12 statea ultimul, dupa `GITHUB_SHA`, care e mereu setat in
    # Actions — deci nu putea suprascrie niciodata nimic acolo, adica exact unde ar fi folosit.
    # Cazul concret: jobul `mirror` face checkout pe content-sha dar ruleaza cu `GITHUB_SHA` =
    # commitul care a declansat rularea, un STRAMOS; manifestul oglinzii raporta deci un commit
    # mai vechi decat continutul pe care tocmai il publicase. Vezi `tools/verify_release.py`.
    commit = (os.getenv("BUILD_COMMIT_SHA") or os.getenv("WORKERS_CI_COMMIT_SHA")
              or os.getenv("CF_PAGES_COMMIT_SHA") or os.getenv("GITHUB_SHA") or "local")
    branch = (os.getenv("BUILD_BRANCH") or os.getenv("WORKERS_CI_BRANCH")
              or os.getenv("CF_PAGES_BRANCH") or os.getenv("GITHUB_REF_NAME") or "local")
    # Numarul REAL de fisiere, nu cel prezis. Bugetul din `render` imparte imaginile pe
    # baza unei rezerve estimate; asta e masuratoarea care spune daca estimarea mai tine.
    # Ajunge in build.json ca sa fie citibila pe live, nu doar in logul rularii.
    file_count = sum(len(fs) for _, _, fs in os.walk(OUT_DIR)) + 1   # +1: build.json insusi
    payload = {
        "commit": commit,
        "branch": branch,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "article_count": article_count,
        # Data conținutului, nu a ceasului de build: un deploy reușit peste o stare
        # înghețată nu trebuie să pară proaspăt doar pentru că `generated_at` e nou.
        "latest_article": latest_article,
        "file_count": file_count,
    }
    if cautare:
        # Starea cautarii, citibila pe live (/build.json), nu doar in logul rularii. Daca
        # indexul inceteaza sa se mai construiasca in Cloudflare Builds — binar lipsa,
        # versiune schimbata — randarea continua si site-ul ramane sus, deci semnul ca
        # /cauta/ a cazut pe varianta simplificata trebuie sa existe undeva verificabil.
        payload["search"] = {cheie: cautare.get(cheie) for cheie in
                             ("ok", "pagini", "mapate", "fisiere", "sterse", "motiv")}
    # Cheile JSON raman stabile pentru ca probele externe sa nu depinda de ordinea dict-ului Python.
    _write(os.path.join(OUT_DIR, "build.json"), json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")

    from . import shard
    live_shards = shard.live_plan()
    if live_shards:
        pe_ciob: dict[str, int] = {}
        for root_dir, _, fs in os.walk(OUT_DIR):
            for fn in fs:
                rel = os.path.relpath(os.path.join(root_dir, fn), OUT_DIR).replace(os.sep, "/")
                c = shard.assign(rel, live_shards)
                pe_ciob[c] = pe_ciob.get(c, 0) + 1
        checked_count = max(pe_ciob.values()) if pe_ciob else file_count
    else:
        checked_count = file_count

    if checked_count > config.OUTPUT_FILE_CEILING:
        # Zgomotos, nu doar logat. Un `logging.error` lasa randarea sa iasa cu cod 0: jobul de
        # continut ramane verde, Cloudflare refuza deploy-ul supradimensionat fara sa raporteze
        # inapoi, si esecul reapare abia in `release-probe`, 25 de minute mai tarziu. Acela e
        # incidentul din 2026-08-21, si un rand de log in plus nu l-ar fi oprit. Exceptia se
        # ridica DUPA scrierea lui build.json, ca diagnosticul sa supravietuiasca esecului.
        raise RuntimeError(
            f"output/ are {checked_count} fisiere pe un Worker (total {file_count}), peste plafonul gazdei "
            f"({config.OUTPUT_FILE_CEILING}): Cloudflare ar refuza deploy-ul TACUT. "
            f"Remasoara cu tools/count_output.py si corecteaza OUTPUT_NON_ARTICLE_RESERVE, "
            f"sau coboara ARTICLE_TTL_DAYS.")
    if checked_count > config.OUTPUT_FILE_BUDGET:
        # Intre buget si plafon: inca se deployeaza, dar rezerva a derivat. Avertisment, nu
        # moarte -- o marja stramta nu trebuie sa doboare publicarea cand deploy-ul ar trece.
        logging.error("!! output-ul are %d fisiere pe cel mai mare Worker (total %d), peste bugetul de %d (plafon %d). Rezerva "
                      "pentru fisierele din afara articolelor (%d) e prea mica -- remasoara cu "
                      "tools/count_output.py si corecteaza OUTPUT_NON_ARTICLE_RESERVE.",
                      checked_count, file_count, config.OUTPUT_FILE_BUDGET, config.OUTPUT_FILE_CEILING,
                      config.OUTPUT_NON_ARTICLE_RESERVE)
    else:
        print(f">> output: {file_count} fisiere total, max/Worker {checked_count} "
              f"(buget {config.OUTPUT_FILE_BUDGET}, marja {config.OUTPUT_FILE_BUDGET - checked_count})")


def _fraza_in_text(fraza: str, text: str) -> bool:
    """Potrivire pe cuvinte, cu cel mult două cuvinte între ele.

    „alocația de stat" trebuie să prindă ghidul al cărui nume începe cu
    „Alocația … stat", fără să cerem fraza lipită.
    """
    if fraza in text:
        return True
    cuvinte = fraza.split()
    if len(cuvinte) < 2:
        return False
    parti = [re.escape(c) for c in cuvinte]
    model = r"\b" + r"(?:\W+\w+){0,2}\W+".join(parti) + r"\b"
    return re.search(model, text) is not None


def _index_ghiduri() -> list[tuple[str, str, str]]:
    """Fraze din numele ghidurilor, ca o știre să poată trimite la pagina permanentă."""
    try:
        import yaml
    except ImportError:
        return []
    folder = os.path.join(ROOT, "data", "entities")
    if not os.path.isdir(folder):
        return []
    index = []
    vazute: set[tuple[str, str]] = set()
    for nume_fisier in sorted(os.listdir(folder)):
        if not nume_fisier.endswith(".yaml"):
            continue
        with open(os.path.join(folder, nume_fisier), encoding="utf-8") as fh:
            ent = yaml.safe_load(fh) or {}
        eid = str(ent.get("id") or nume_fisier[:-5])
        nume = str(ent.get("nume") or eid)
        cuvinte = [w for w in re.findall(r"[a-z0-9]+", strip_diacritics(nume).lower())
                   if len(w) > 3]
        candidati = []
        if len(cuvinte) >= 2:
            candidati.append(" ".join(cuvinte[:2]))
        id_cuv = [w for w in eid.split("-") if len(w) > 3]
        if len(id_cuv) >= 2:
            candidati.append(" ".join(id_cuv[:2]))
        for fraza in candidati:
            cheie = (fraza, eid)
            if len(fraza) >= 8 and cheie not in vazute:
                vazute.add(cheie)
                index.append((fraza, eid, nume))
    return index


def _ghid_pentru(articol: dict, index: list[tuple[str, str, str]]) -> dict | None:
    text = strip_diacritics(" ".join([
        articol.get("title") or "",
        articol.get("display_title") or "",
        articol.get("teaser") or "",
        articol.get("synthesis") or "",
    ])).lower()
    for fraza, eid, nume in index:
        if _fraza_in_text(fraza, text):
            return {"id": eid, "nume": nume}
    return None


def _timeline(articol: dict) -> list | None:
    """Doar pe modelul C, și doar cu cel puțin trei domenii. Altfel lista ar minți."""
    if articol.get("model") != "C":
        return None
    membri = [m for m in (articol.get("members") or []) if isinstance(m, dict) and m.get("url")]
    domenii = {domain_of(m.get("url") or "") for m in membri}
    domenii.discard("")
    if len(domenii) < 3:
        return None
    return sorted(membri, key=lambda m: m.get("published") or "")


# Radiografia surselor (E1/E3, specs/plan-paradigma-izz.md): cum a intrat fiecare publicație
# în sinteză, în cuvinte civice — fără verdict de calitate. Formulările „detalii suplimentare"
# și „text comun (posibil comunicat)" sunt corecția Argon R4: „fapte proprii" ar fi sunat a
# certificare de adevăr, iar „text aproape identic" a acuzație de plagiat, când ambele
# redacții au preluat legal același comunicat.
_ROL_SURSA = {
    "ROOT": "prima relatare observată",
    "INDEPENDENT_CONTRIBUTOR": "detalii suplimentare",
    "ECHO": "aceleași fapte, alte cuvinte",
    "CLONE": "text comun cu altă publicație (posibil comunicat)",
    "DERIVED": "preia explicit de la altă publicație",
}


_MEMORIE_CACHE: list | None = None


def _registru_memorie() -> list:
    """Registrul E4, citit o dată per proces de randare."""
    global _MEMORIE_CACHE
    if _MEMORIE_CACHE is None:
        _MEMORIE_CACHE = memorie.incarca()
    return _MEMORIE_CACHE


def _roluri_surse(articol: dict) -> dict | None:
    """{nume publicație: rol în cuvinte} pentru sursele unei sinteze C cu roluri E1."""
    roluri = articol.get("epistemic_roles") or {}
    if articol.get("model") != "C" or not roluri:
        return None
    out = {}
    for s in articol.get("sources") or []:
        if not isinstance(s, dict):
            continue
        rol = roluri.get(domain_of(s.get("url") or ""))
        if rol in _ROL_SURSA and s.get("name"):
            out[s["name"]] = _ROL_SURSA[rol]
    return out or None


def _ataseaza_legaturi(articole: list) -> None:
    """Județul sursei, ghidul permanent și timeline-ul, doar pentru randare."""
    index = _index_ghiduri()
    for a in articole:
        if not isinstance(a, dict):
            continue
        # Pastila Context arata judetul EVENIMENTULUI, nu al sursei: pentru o
        # stire internationala reluata de presa locala, judetul sursei (ex. Dolj
        # pentru o explozie in Serbia) e o eticheta falsa de loc.
        a["judet"] = a.get("editorial_county") or ""
        a["ghid"] = _ghid_pentru(a, index)
        # Source headlines may repeat the very statement that was corrected.
        a["timeline"] = None if a.get("correction") or a.get("moderation_note") else _timeline(a)
        a["surse_roluri"] = _roluri_surse(a)
        a["din_memorie"] = memorie.din_memorie(a, _registru_memorie(), config.ARTICLE_TTL_DAYS) \
            if a.get("model") == "C" else []


def _nr_surse(articol: dict) -> int:
    surse = articol.get("sources") or []
    if articol.get("model") == "C" and surse:
        return len([s for s in surse if isinstance(s, dict) and (s.get("url") or s.get("name"))])
    return 1


def _briefing_de_azi(articole: list) -> list:
    """Titlurile zilei, în ora Bucureștiului, în ordinea acoperirii (`select.dupa_acoperire`).

    Fără text nou: doar ce e deja publicat."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Bucharest")
    except Exception:
        tz = timezone(timedelta(hours=2))
    azi = datetime.now(tz).date().isoformat()
    alese = []
    for a in articole:
        publicat = a.get("published") or ""
        try:
            moment = datetime.fromisoformat(publicat.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        if moment.astimezone(tz).date().isoformat() != azi:
            continue
        alese.append(a)
    return dupa_acoperire(alese, arhiva=articole)


AZI_MAX = 40


def _render_azi(env: Environment, articole: list) -> None:
    """Pagina /azi/: briefingul promis, fără cont Brevo și fără un rezumat inventat."""
    items = []
    toate = [a for a in _briefing_de_azi(articole) if a.get("slug") and a.get("category")]
    for a in toate[:AZI_MAX]:
        items.append({
            "title": a.get("display_title") or a.get("title") or "",
            "category": a.get("category"),
            "slug": a.get("slug"),
            "n_surse": _nr_surse(a),
            "surse": ([s.get("name") for s in (a.get("sources") or [])
                       if isinstance(s, dict) and s.get("name")][:2]
                      if a.get("model") == "C" and a.get("sources")
                      else ([a.get("source_name")] if a.get("source_name") else [])),
            "published": a.get("published") or "",
        })
    _write(os.path.join(OUT_DIR, "azi", "index.html"),
           env.get_template("azi.html").render(**_base_ctx(
               "/azi/", nav_section="stiri", items=items, total=len(toate),
               jsonld_page={"name": "Ce s-a întâmplat azi"})))


# Etichetele civice ale motivelor de ingestie (cheile vin din `fetch` / `guard`, fără diacritice).
_MOTIVE_INGESTIE = {
    "garda de continut ostil": "Conținut ostil: spam, pagini compromise, jocuri de noroc",
    "item incomplet (fara link sau titlu)": "Relatare incompletă: fără link sau fără titlu",
}


def _sub_prag(triage: dict | None, moderare: dict | None) -> list:
    """Grupurile registrului /sub-prag/, din ultima rulare consemnată și din ultima aplicare a
    moderării. Doar contoare; rândurile cu zero nu se arată (nu sunt informație)."""
    grupuri = []
    if triage:
        randuri = [{"eticheta": "Fără conținut dincolo de titlu (sub 5 cuvinte noi)",
                    "n": int(triage.get("fara_substanta") or 0)}]
        for k, v in sorted((triage.get("ingestie") or {}).items()):
            randuri.append({"eticheta": _MOTIVE_INGESTIE.get(k, k[:1].upper() + k[1:]), "n": int(v)})
        grupuri.append({"titlu": "Oprite la citirea fluxurilor",
                        "nota": f"Ultima rulare: {str(triage.get('cand') or '')[:16].replace('T', ' ')} UTC. "
                                "O relatare fără conținut revine în flux și e oprită din nou la fiecare rulare.",
                        "randuri": [r for r in randuri if r["n"]]})
        sin = triage.get("sinteze") or {}
        if sin:
            # Amânările pe cauză: „modelul n-a răspuns" (obiect lipsă, apel căzut) nu e „n-a trecut
            # verificarea" — o pagină de transparență nu are voie să le confunde (25.10.2026: singura
            # amânare a rulării era un obiect lipsă, afișat ca verificare picată).
            _fara_raspuns = ("amanate_nemapat", "amanate_apel_esuat", "amanate_hibrid",
                             "amanate_netradus")
            amanate_model = sum(int(sin.get(k) or 0) for k in _fara_raspuns)
            amanate = sum(int(v) for k, v in sin.items()
                          if k.startswith("amanate") and k not in _fara_raspuns)
            randuri = [
                {"eticheta": "Publicate: fapte confirmate de cel puțin două origini", "n": int(sin.get("stare_SYNTHESIS_VALID") or 0)},
                {"eticheta": "Publicate: o singură origine", "n": int(sin.get("stare_SINGLE_ORIGIN") or 0)},
                {"eticheta": "Publicate: relatări care se exclud, fiecare atribuită", "n": int(sin.get("stare_ASSUMED_SILENCE") or 0)},
                {"eticheta": "Amânate: n-au trecut verificarea contra surselor (se reiau la rularea următoare)", "n": amanate},
                {"eticheta": "Amânate: modelul n-a dat un răspuns folosibil (se reiau la rularea următoare)", "n": amanate_model},
                {"eticheta": "Afirmații scoase: cifră absentă din propozițiile citate", "n": int(sin.get("respinse_cifra") or 0)},
                {"eticheta": "Afirmații scoase: citare inexistentă sau din alt eveniment", "n": int(sin.get("respinse_citare") or 0)},
                {"eticheta": "Afirmații scoase: text copiat din sursă", "n": int(sin.get("respinse_copiat") or 0)},
            ]
            grupuri.append({"titlu": "Sintezele din mai multe surse, la ultima rulare",
                            "nota": "Fiecare afirmație a unei sinteze trebuie să trimită la propozițiile din "
                                    "care provine; ce nu trece verificarea nu se publică.",
                            "randuri": [r for r in randuri if r["n"]]})
    if moderare:
        randuri = [
            {"eticheta": "Duplicate ale unui eveniment deja publicat", "n": int(moderare.get("dedup") or 0)},
            {"eticheta": "Ascunse de garda de conținut (spam, alfabete amestecate)", "n": int(moderare.get("garda") or 0)},
            {"eticheta": "Retrase la cerere temeinică", "n": int(moderare.get("retrase") or 0)},
            {"eticheta": "Reținute pentru aprobare umană", "n": int(moderare.get("retinute") or 0)},
        ]
        grupuri.append({"titlu": f"La publicare, în fereastra de {config.ARTICLE_TTL_DAYS} zile",
                        "nota": "Duplicatele nu se pierd: relatările despre același eveniment rămân "
                                "în sinteza lui, cu sursele lor.",
                        "randuri": [r for r in randuri if r["n"]]})
    return [g for g in grupuri if g["randuri"]]


def _render_sub_prag(env: Environment) -> None:
    from . import jurnal_triage, moderation
    grupuri = _sub_prag(jurnal_triage.ultimul_rand(), dict(moderation.ULTIMA_APLICARE) or None)
    _write(os.path.join(OUT_DIR, "sub-prag", "index.html"),
           env.get_template("sub_prag.html").render(**_base_ctx(
               "/sub-prag/", nav_section="stiri", grupuri=grupuri,
               jsonld_page={"name": "Ce nu ajunge pe site"})))


def _newsletter_html() -> str:
    """Embed-ul Brevo din content/newsletter.html. Daca fisierul lipseste, sectiunea
    NU se randeaza deloc ("" e falsy in template) -- instructiunile de configurare
    sunt pentru owner (vezi README), nu pentru cititorii site-ului public."""
    path = os.path.join(ROOT, "content", "newsletter.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    return ""


def _md_to_html(text: str) -> str:
    """Markdown -> HTML pentru text din date (sectiunile ghidurilor). Fara `markdown`
    instalat, cade pe o impartire in paragrafe: mai bine text citibil decat o exceptie
    la build pentru o dependenta optionala.

    INVARIANT: intrarea e scrisa de OM, in `data/entities/*.yaml`, si iesirea se randeaza
    cu `| safe`. `python-markdown` NU e un sanitizer — lasa HTML-ul brut din sursa sa treaca
    intact. Cat timp textul vine dintr-un fisier comis in repo, asta e acelasi model ca
    `/legal/*`. Daca vreodata `sectiuni` ajunge sa fie populat de un pas automat sau de AI
    (restul pipeline-ului e plin de asa ceva), invariantul cade si aici trebuie sanitizare
    inainte de `| safe` — nu exista alta poarta intre datele alea si cititor."""
    try:
        import markdown as md
    except ImportError:
        return "<p>" + (text or "").replace("\n\n", "</p><p>") + "</p>"
    return md.markdown(text or "", extensions=["extra"])


def _render_md_dir(env: Environment, src_dir: str, url_prefix: str,
                   replacements: dict[str, str] | None = None) -> None:
    """Randeaza Markdown; injected HTML must already be autoescaped by Jinja."""
    if not os.path.isdir(src_dir):
        return
    try:
        import markdown as md
    except ImportError:
        md = None
    tpl = env.get_template("legal.html") if os.path.exists(os.path.join(TPL_DIR, "legal.html")) else None
    if not tpl:
        return
    for fn in os.listdir(src_dir):
        if not fn.endswith(".md"):
            continue
        name = fn[:-3]
        with open(os.path.join(src_dir, fn), "r", encoding="utf-8") as fh:
            raw = fh.read()
        title = raw.lstrip("# ").splitlines()[0].strip() if raw.startswith("#") else name
        html = md.markdown(raw, extensions=["extra"]) if md else "<pre>" + raw + "</pre>"
        for marker, fragment in (replacements or {}).items():
            html = html.replace(marker, fragment)
        out = os.path.join(OUT_DIR, *url_prefix.strip("/").split("/"), name, "index.html") \
            if url_prefix.strip("/") else os.path.join(OUT_DIR, name, "index.html")
        _write(out, tpl.render(**_base_ctx(f"{url_prefix}/{name}/".replace("//", "/"),
                                           page_title=title, body_html=html, page_heading=title,
                                           is_ranit=(url_prefix == "/legal" and name == "ranit"))))


def _render_sections(env: Environment) -> None:
    """Randează destinația explicită a linkului „Mai multe secțiuni”."""
    tpl = env.get_template("sectiuni.html")
    _write(os.path.join(OUT_DIR, "sectiuni", "index.html"),
           tpl.render(**_base_ctx("/sectiuni/", nav_section="stiri")))


def _render_ghiduri(env: Environment, articles: list) -> None:
    """Fazele 1-2: Ghiduri din entități YAML + instrumente + calendar.
    Datele stau în data/entities/*.yaml — o singură sursă de adevăr.
    build_entities.py: validează YAML → emite output/data/entities.json."""
    import json as _json
    from datetime import datetime as _dt

    entities_json = os.path.join(OUT_DIR, "data", "entities.json")
    if not os.path.exists(entities_json):
        return
    with open(entities_json, "r", encoding="utf-8") as fh:
        edata = _json.load(fh)
    entities = edata.get("entity_kwargs", {})
    categorii = edata.get("categorii_ghid", {})
    if not entities:
        return

    def _fmt_int(v):
        if isinstance(v, (int, float)):
            return f"{v:,}".replace(",", ".")
        return v
    def _domain(url):
        return re.sub(r"^https?://(?:www\.)?", "", (url or "")).rstrip("/")
    env.filters["format_int"] = _fmt_int
    env.filters["domain_from_url"] = _domain

    ghid_tpl = env.get_template("ghid.html")
    ghiduri_tpl = env.get_template("ghiduri.html")

    entities_by_cat = {}
    for eid, ent in entities.items():
        cat = ent.get("categorie_ghid", "")
        entities_by_cat.setdefault(cat, []).append({"id": eid, **ent})
    # Informatiile confirmate apar primele in fiecare categorie. Ghidurile neconfirmate
    # raman accesibile si marcate, dar nu concureaza vizual cu cele verificate.
    for ents in entities_by_cat.values():
        ents.sort(key=lambda ent: (not ent.get("verificat", False), ent.get("nume", "").casefold()))

    for eid, ent in entities.items():
        cat_stiri = ent.get("categorie_stiri", "")
        related = [a for a in articles if a.get("category") == cat_stiri][:5]
        # „Știri despre acest subiect" mintea: lista e ultimele articole din categoria
        # ghidului, nu despre subiect (audit extern 2026-10-03). Eticheta spune ce sunt.
        eticheta_stiri = ("Cele mai noi din "
                          + config.CATEGORY_LABELS.get(cat_stiri, cat_stiri.capitalize()))
        # FAQPage e un SUBTIP de WebPage: pagina de ghid *este* FAQ-ul. Deci intrebarile stau
        # pe nodul paginii, nu pe un al doilea nod care ar pretinde acelasi URL cu alt `@id`.
        # Fara intrebari nu se declara FAQPage deloc — un FAQPage cu `mainEntity` gol e o
        # promisiune de rich result pe care pagina n-o poate onora.
        faq = [{"@type": "Question", "name": item["q"],
                "acceptedAnswer": {"@type": "Answer", "text": item["a"]}}
               for item in (ent.get("faq") or [])]
        jsonld_page = {"name": ent.get("nume", eid)}
        if faq:
            jsonld_page["@type"] = ["WebPage", "FAQPage"]
            jsonld_page["mainEntity"] = faq
        breadcrumb_jsonld = {
            "@type": "BreadcrumbList",
            "@id": _abs_id(f"/ghiduri/{eid}/", "breadcrumb"),
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": config.SITE["name"], "item": config.SITE["url"] + "/"},
                {"@type": "ListItem", "position": 2, "name": "Ghiduri", "item": config.SITE["url"] + "/ghiduri/"},
                {"@type": "ListItem", "position": 3, "name": ent.get("nume", eid)},
            ]
        }
        calculator_html = ""
        if ent.get("relatii", {}).get("calculator"):
            calculator_html = _render_calc_salariu(env, ent)
        # Ghidurile procedurale (acte, permis, programe) n-au o cifra-titlu, ci proza pe
        # sectiuni. Markdown-ul se randeaza aici, nu in template: Jinja n-are filtru de
        # markdown, iar `| safe` pe text neconvertit ar afisa `**bold**` literal.
        sectiuni = [{"titlu": s.get("titlu", ""), "continut_html": _md_to_html(s.get("continut", ""))}
                    for s in (ent.get("sectiuni") or [])]
        _write(os.path.join(OUT_DIR, "ghiduri", eid, "index.html"),
               ghid_tpl.render(**_base_ctx(
                   f"/ghiduri/{eid}/", ent=ent, categorii=categorii,
                   related_news=related,
                   related_news_eticheta=eticheta_stiri,
                   jsonld_nodes=[breadcrumb_jsonld], jsonld_page=jsonld_page,
                   calculator_html=calculator_html, sectiuni=sectiuni, active_cat=None)))

    # Cate ghiduri au inca valori neconfirmate: pagina isi ajusteaza promisiunea dupa asta,
    # ca sa nu scrie „verificate" cand nu sunt.
    n_neverificate = sum(1 for ent in entities.values() if not ent.get("verificat"))
    _write(os.path.join(OUT_DIR, "ghiduri", "index.html"),
           ghiduri_tpl.render(**_base_ctx(
               "/ghiduri/", nav_section="ghiduri", categorii=categorii,
               entities_by_cat=entities_by_cat, n_neverificate=n_neverificate,
               n_ghiduri=len(entities))))

    # Instrumente
    tools = [
        {"url": "/instrumente/calculator-salariu/",
         "title": "Calculator salariu net", "desc": "Calculează salariul net în funcție de brut. Datele se actualizează automat."},
    ]
    instr_tpl = env.get_template("instrumente.html")
    _write(os.path.join(OUT_DIR, "instrumente", "index.html"),
           instr_tpl.render(**_base_ctx("/instrumente/", nav_section="instrumente", tools=tools)))
    calc_tpl = env.get_template("calculator.html")
    # Salariul minim ajunge in pagina la randare, nu printr-un fetch() la runtime: situl se
    # regenereaza la 2h, deci valoarea e la fel de proaspata, iar pagina nu mai depinde de
    # cod inline (blocat de CSP) ca sa afiseze ceva.
    _write(os.path.join(OUT_DIR, "instrumente", "calculator-salariu", "index.html"),
           calc_tpl.render(**_base_ctx("/instrumente/calculator-salariu/",
                                       salariu_minim=_salariu_minim(entities.get("salariul-minim")))))

    # Calendar din termenele entităților
    termene = []
    for eid, ent in entities.items():
        for t in (ent.get("termene") or []):
            try:
                ts = _dt.fromisoformat(t["data"]).timestamp()
            except (ValueError, TypeError):
                ts = 0
            termene.append({
                "data": t.get("data", ""), "eveniment": t.get("eveniment", ""),
                "timestamp": ts, "ent_id": eid, "ent_nume": ent.get("nume", ""),
            })
    _RO_MONTHS_LONG = ["", "ianuarie", "februarie", "martie", "aprilie", "mai", "iunie",
                       "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"]
    def _human_month(ym: str) -> str:
        try:
            y, m = ym.split("-")
            return f"{_RO_MONTHS_LONG[int(m)]} {y}"
        except (ValueError, IndexError):
            return ym
    env.filters["human_month"] = _human_month
    cal_tpl = env.get_template("calendar.html")
    _write(os.path.join(OUT_DIR, "calendar", "index.html"),
           cal_tpl.render(**_base_ctx(
               "/calendar/", nav_section="calendar", termene=termene,
               # `.timestamp()` da acelasi numar in ambele forme — un naiv e citit ca ora
               # locala, si `_dt.now()` chiar e locala. Diferenta apare doar in ora ambigua
               # de la trecerea la ora de iarna, cand naivul poate iesi cu 3600 s alaturi si
               # ar muta un termen intre „urmatoarele" si „trecute". Ambele capete ale
               # comparatiei din `calendar.html` sunt secunde absolute, deci schimbarea aici
               # nu le desincronizeaza de `ts` de mai sus.
               now_timestamp=_dt.now(timezone.utc).timestamp())))


# Rezerva pentru cazul in care entitatea lipseste sau n-are `brut`. HG 146/2026, in vigoare de la
# 1 iul 2026. Se schimba odata cu data/entities/salariul-minim.yaml — un test leaga cele doua
# valori, pentru ca o divergenta aici nu strica nimic vizibil: calculatorul continua sa afiseze
# un net, doar ca gresit.
_SALARIU_MINIM_FALLBACK = 4325


def _salariu_minim(ent: dict | None) -> int:
    """Brutul minim al unei entitati, cu o singura valoare de rezerva in tot codul.
    Tolereaza `valoare_curenta: null` in date -- acolo `.get("valoare_curenta", {})` intoarce
    None, iar un `.get` inlantuit ar pica build-ul cu AttributeError."""
    val = (ent or {}).get("valoare_curenta") or {}
    brut = val.get("brut")
    return brut if isinstance(brut, (int, float)) else _SALARIU_MINIM_FALLBACK


def _render_calc_salariu(env: Environment, ent: dict) -> str:
    """Markup-ul calculatorului, dintr-un template -- NU dintr-un f-string cu JS in el.
    Varianta veche emitea <script> inline si oninput=/onclick=, pe care CSP-ul
    (`script-src 'self'`, _write_headers) le blocheaza tacut: pe live calculatorul afisa
    campul si butoanele si nu calcula nimic. Codul e acum in static/calc-salariu.js."""
    return env.get_template("_calc_salariu.html").render(
        salariu_minim=_salariu_minim(ent), calc_heading="Calculator salariu net")


def _corrections_journal_html(env: Environment, corrections: dict) -> str:
    """Render the approved catalog through Jinja autoescape, including withdrawals."""
    rows = []
    for _, row in sorted(corrections.items(), key=lambda item: (
            item[1]["review"]["reviewed_at"], item[0]), reverse=True):
        notice = publication.public_notice(row)
        notice["path"] = row["public_paths"][0]
        notice["title"] = row["presentation"].get("title") or "Material retras"
        rows.append(notice)
    return env.get_template("_corrections_journal.html").render(rows=rows, base="")


def _render_legal(env: Environment, corrections: dict | None = None) -> None:
    corrections = publication.load() if corrections is None else corrections
    journal = _corrections_journal_html(env, corrections)
    _render_md_dir(env, os.path.join(ROOT, "content", "legal"), "/legal",
                   {"<!-- IZZ_CORRECTIONS_JOURNAL -->": journal})
    # pagini generale (ex. content/pages/despre.md -> /despre/)
    _render_md_dir(env, os.path.join(ROOT, "content", "pages"), "")


# Sectiunile editoriale care intra in sitemap. NU tot ce se randeaza: `subiect/` are ~300 de
# pagini de agregare subtiri (decizie de proprietar daca merita indexate), `cauta/` e o unealta,
# iar `static/`, `data/`, `leads/`, `portraits/` nu sunt pagini.
_SITEMAP_SECTIONS = ("ghiduri", "instrumente", "calendar", "surse", "legal", "sectiuni", "harta", "dosar")


def _content_page_slugs() -> set:
    """Paginile de sine statatoare (ex. /despre/), citite din SURSA lor: content/pages/*.md."""
    src = os.path.join(ROOT, "content", "pages")
    if not os.path.isdir(src):
        return set()
    return {fn[:-3] for fn in os.listdir(src) if fn.endswith(".md")}


def _editorial_paths() -> list:
    """Paginile editoriale publicate de rularea curenta, ca `/ghiduri/permis-auto/`.

    Pana la 2026-08-02 sitemap-ul continea DOAR `/`, categoriile si articolele: fiecare ghid,
    instrumentul, calendarul, catalogul de surse si paginile legale lipseau cu totul, desi sunt
    vii si linkate din navigatie.

    Sursa e `_PAGES_WRITTEN` — ce a scris rularea asta — NU un scan al lui `output/`. Prima
    varianta scana discul si avea o gaura demonstrata: `output/` nu se curata intre randari,
    deci un director ramas de la alta ramura (`/utile/`, calea moarta din 17 iulie) intra in
    sitemap ca pagina vie, desi nimic n-o mai randeaza. Ce nu s-a scris acum nu exista.
    Un ghid nou intra automat, fara sa fie nevoie de o editare aici — asta ramane.

    Fara `lastmod`: un „modificat azi" la fiecare rulare de doua ore ar fi neadevarat pentru
    o pagina legala neatinsa de luni de zile. Mai bine niciun semnal decat unul fals."""
    pages = _content_page_slugs()
    paths = set()
    for p in _PAGES_WRITTEN:
        segments = p.strip("/").split("/") if p.strip("/") else []
        if not segments:
            continue  # radacina, deja in sitemap cu lastmod
        if segments[0] in _SITEMAP_SECTIONS:
            paths.add(p)
        elif len(segments) == 1 and segments[0] in pages:
            paths.add(p)
    return sorted(paths)


# Sitemap Google News. Limita de doua zile NU e o alegere editoriala: protocolul cere ca
# fisierul sa contina doar articole din ultimele doua zile, iar Google ignora restul. Un
# sitemap plin de intrari ignorate nu e neutru, e un semnal prost. Plafonul de 1000 e tot
# al protocolului. Masurat 2026-08-03 pe `data/articles.json`: 517 articole in fereastra,
# din 1736 pastrate — deci plafonul nu musca azi, dar ramane ca sa nu emitem un fisier
# invalid intr-o zi cu volum dublu.
#
# 46, nu 48, si asta e masurat, nu prudenta: fisierul se scrie o data pe rulare, iar
# `build.yml` ruleaza la doua ore (`13 */2`, §17). O intrare la exact 48h in momentul
# generarii sta pe live inca un ciclu intreg, deci **imbatraneste** dincolo de limita si
# devine invalida fara ca nimic sa fie regenerat. Verificat pe preview-ul lui #122: la
# generare toate cele 430 erau in fereastra, la o recitire 20 de minute mai tarziu — nu.
# Marja = un interval de cron. Ridici fereastra doar daca ridici si cadenta.
_NEWS_CRON_MARGIN_H = 2
_NEWS_WINDOW_H = 48 - _NEWS_CRON_MARGIN_H
_NEWS_MAX_URLS = 1000
_NEWS_NS = "http://www.google.com/schemas/sitemap-news/0.9"

# Ce sitemap-uri a emis chiar rularea ASTA. `robots.txt` le anunta pe astea, nu o lista
# scrisa de mana: `sitemap-images.xml` se scrie doar daca exista imagini, iar robots il
# anunta neconditionat din iulie — adica trimite crawlerul intr-un 404 pe orice rulare
# fara coperti. Acelasi mecanism ca `_PAGES_WRITTEN`: ce nu s-a scris acum nu exista.
_SITEMAPS_WRITTEN: list = []


def _news_articles(articles: list, now: datetime) -> list:
    """Articolele din ultimele `_NEWS_WINDOW_H` ore, cele mai noi primele.

    `published` e ISO UTC pentru toata baza (invariant masurat si aparat de
    `tests/test_published_is_utc.py`), dar filtrarea se face pe `datetime`, nu pe sir:
    o intrare cu offset local ar fi doar clasificata gresit cu cateva ore aici, nu ar
    strica ordinea globala — deci parsarea e ieftina si nu ascunde nimic."""
    cutoff = now - timedelta(hours=_NEWS_WINDOW_H)
    recent = []
    for a in articles:
        raw = a.get("published") or ""
        try:
            ts = datetime.fromisoformat(raw)
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts >= cutoff:
            recent.append((ts, a))
    recent.sort(key=lambda pair: pair[0], reverse=True)
    return [a for _, a in recent[:_NEWS_MAX_URLS]]


def _write_news_sitemap(articles: list, now: datetime) -> None:
    """sitemap-news.xml — fisier separat, ca `sitemap-images.xml`.

    Nu se adauga namespace-ul `news:` in `sitemap.xml`: acela are ~1300 de URL-uri, din
    care ghiduri, pagini legale si articole de acum o saptamana. Protocolul cere exact
    inversul — doar stiri, doar din ultimele 48h."""
    url = config.SITE["url"]
    recent = _news_articles(articles, now)
    if not recent:
        return
    items = "\n".join(
        "  <url><loc>" + xml_escape(f"{url}/{a['category']}/{a['slug']}/") + "</loc>\n"
        "    <news:news>\n"
        "      <news:publication>\n"
        f"        <news:name>{xml_escape(config.SITE['name'])}</news:name>\n"
        f"        <news:language>{xml_escape(config.SITE['lang'])}</news:language>\n"
        "      </news:publication>\n"
        f"      <news:publication_date>{xml_escape(a.get('published', ''))}</news:publication_date>\n"
        f"      <news:title>{xml_escape(a.get('title') or a.get('original_title', ''))}</news:title>\n"
        "    </news:news>\n  </url>"
        for a in recent)
    _write(os.path.join(OUT_DIR, "sitemap-news.xml"),
           '<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
           f'xmlns:news="{_NEWS_NS}">\n'
           f"{items}\n</urlset>\n")
    _SITEMAPS_WRITTEN.append("sitemap-news.xml")


def _priority_articles(articles: list) -> list:
    """Returneaza doar articolele cu semnal editorial mai puternic pentru sitemapul prioritar.

    Sitemapul principal ramane inventarul complet de URL-uri canonice. Acest fisier separat nu
    blocheaza si nu elimina niciun articol; face explicita o selectie restransa, formata din
    sinteze multi-sursa cu corp propriu, astfel incat aceasta familie sa poata fi urmarita si
    trimisa separat in Search Console. O simpla aparitie in sitemap nu garanteaza indexarea.
    """
    selected = []
    for a in articles:
        sources = a.get("sources") or []
        if (a.get("model") == "C" and len(sources) >= 2
                and (a.get("synthesis") or "").strip()):
            selected.append(a)
    return selected


def _write_priority_sitemap(articles: list) -> None:
    """Scrie sitemap-priority.xml pentru continutul editorial multi-sursa si pagini stabile.

    Este un sitemap suplimentar, nu un inlocuitor al sitemapului principal: toate URL-urile
    din el raman si in inventarul general. Scopul este observabilitatea si semnalarea clara a
    paginilor pentru care IZZ.ro are cea mai mare contributie editoriala proprie.
    """
    url = config.SITE["url"]
    locs = [
        (f"{url}/{a['category']}/{a['slug']}/", _zi_modificare(a))
        for a in _priority_articles(articles)
    ]
    locs += [(url + p, "") for p in _editorial_paths()]
    if not locs:
        return
    items = "\n".join(
        f"  <url><loc>{xml_escape(l)}</loc>" + (f"<lastmod>{lm}</lastmod>" if lm else "") + "</url>"
        for l, lm in locs)
    _write(os.path.join(OUT_DIR, "sitemap-priority.xml"),
           '<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           f"{items}\n</urlset>\n")
    _SITEMAPS_WRITTEN.append("sitemap-priority.xml")


def _zi_modificare(a: dict) -> str:
    """Ziua pe care o vad si sitemapul, si JSON-LD: actualizarea, altfel publicarea."""
    return (a.get("updated") or a.get("published") or "")[:10]


def _write_sitemap(articles: list, now: datetime = None) -> None:
    # `now` injectabil: fereastra de stiri se masoara fata de el, iar un test cu date
    # fixe si ceas real ar trece azi si ar pica peste doua zile, fara nicio schimbare de cod.
    url = config.SITE["url"]
    now = now or datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    _SITEMAPS_WRITTEN.clear()
    cat_lastmod = {}
    for a in articles:
        c = a.get("category", "")
        d = _zi_modificare(a)
        if c and d and d > cat_lastmod.get(c, ""):
            cat_lastmod[c] = d
    locs = [(f"{url}/", today)]
    locs += [(f"{url}/{c}/", cat_lastmod.get(c, today)) for c in config.CATEGORIES]
    locs += [(f"{url}/{a['category']}/{a['slug']}/", _zi_modificare(a)) for a in articles]
    locs += [(url + p, "") for p in _editorial_paths()]
    if "/azi/" in _PAGES_WRITTEN:
        locs.append((f"{url}/azi/", today))
    items = "\n".join(
        f"  <url><loc>{xml_escape(l)}</loc>" + (f"<lastmod>{lm}</lastmod>" if lm else "") + "</url>"
        for l, lm in locs)
    _write(os.path.join(OUT_DIR, "sitemap.xml"),
           '<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           f"{items}\n</urlset>\n")
    _SITEMAPS_WRITTEN.append("sitemap.xml")
    _write_priority_sitemap(articles)
    _write_news_sitemap(articles, now)
    # Image sitemap
    img_locs = []
    for a in articles:
        if a.get("cover_url") and a.get("cover_propriu"):
            img_locs.append((f"{url}/{a['category']}/{a['slug']}/",
                              a.get("cover_url"),
                              a.get("title") or a.get("original_title", "")))
    if img_locs:
        img_items = "\n".join(
            "  <url><loc>" + xml_escape(l) + "</loc>\n"
            "    <image:image>\n      <image:loc>" + xml_escape(il) + "</image:loc>\n"
            "      <image:title>" + xml_escape(it) + "</image:title>\n"
            "    </image:image>\n  </url>"
            for l, il, it in img_locs[:1000])
        _write(os.path.join(OUT_DIR, "sitemap-images.xml"),
               '<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
               'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
               f"{img_items}\n</urlset>\n")
        _SITEMAPS_WRITTEN.append("sitemap-images.xml")


def _write_search(env: Environment, articles: list) -> None:
    """Pagina /cauta/.

    Limita afisata e retentia editoriala, nu o promisiune vaga de „arhiva completa", si e
    randata in HTML ca sa ramana sincronizata cu datele pe care le poate interoga clientul.
    Mapa de rezultate (`search-index.json`) NU se scrie aici: ea are nevoie de id-urile
    Pagefind, care exista abia dupa ce indexul a fost construit — vezi `_write_search_index`.
    """
    _write(os.path.join(OUT_DIR, "cauta", "index.html"),
           env.get_template("search.html").render(**_base_ctx(
               "/cauta/", search_count=len(articles),
               search_days=config.ARTICLE_TTL_DAYS)))


# Mapa de rezultate, impartita pe felii: la 34.883 de stiri, fisierul unic avea 2,3 MB
# comprimat si 7,5 MB de citit pe telefon la prima cautare (masurat 2026-12-23), desi se afiseaza
# 50 de titluri o data. O felie are ~6 KB. Numarul e contract cu `FELII` din static/search.js.
CAUTARE_FELII = 512


def _felie_cautare(id_pagina: str) -> int:
    """Felia unui id Pagefind; aceeasi socoteala ca `numarFelie` din static/search.js."""
    h = 0
    for c in id_pagina:
        h = (h * 31 + ord(c)) % CAUTARE_FELII
    return h


def _write_search_index(articles: list, harta: dict | None = None) -> int:
    """Mapa de rezultate a cautarii: `search-index.json`.

    CE E SI DE CE EXISTA. Pagefind gaseste paginile si le ierarhizeaza, dar `search()`
    intoarce doar id-ul intern al paginii (`ro_1a2b3c4`); titlul, categoria si data stau in
    fragment, iar fragmentele sunt sterse la build (`pagefind_index.curata_bundle`) fiindca
    unul per pagina ar duce output-ul la 23.941 de fisiere, cu 19,7% peste plafonul de
    20.000 al Workers Free (masurat 2026-10-03; vezi specs/cautare-pagefind.md). Mapa asta inlocuieste fragmentul: un singur fisier, citit o data si tinut
    in cache, din care clientul compune rezultatul fara nicio cerere in plus.

    FORMA, compacta deliberat (masurat pe randarea din 2026-10-03, 9.451 de articole:
    2,04 MB brut / 683 KB comprimat — brut mai mica decat vechea forma cu chei repetate in
    fiecare obiect, 2,20 MB / 638 KB, adica +45 KB comprimat platite pe id-urile Pagefind,
    care sunt amprente si nu se comprima):

        {"v": 2, "a": [["/local/slug/", "Titlu", "local", "1 octombrie 2026, 14:06",
                        "concursuri", "ro_1a2b3c4"], ...]}
                   u      t       c        d                   f             id

    `id` e `null` pentru articolele care n-au intrat in index (indexul n-a putut fi
    construit, sau pagina n-a fost scrisa). Clientul le sare la rezultatele Pagefind, dar
    le poate folosi in cautarea simplificata — care e exact drumul de cadere cand lipseste
    `_pagefind/`. Ordinea campurilor e contract cu `static/search.js`; se schimba impreuna
    cu `v`.

    Fisierul intreg ramane doar pentru cautarea simplificata. Drumul obisnuit citeste
    `search-map/<felie>.json`: {"ro_1a2b3c4": [u, t, c, d, f], ...}, numai feliile titlurilor
    care se afiseaza.
    """
    import json as _json
    harta = harta or {}
    intrari = []
    felii: list[dict] = [{} for _ in range(CAUTARE_FELII)] if harta else []
    indexate = 0
    for a in articles:
        cale = f"/{a['category']}/{a['slug']}/"
        id_pagina = harta.get(cale)
        if id_pagina:
            indexate += 1
        intrari.append([cale, a.get("display_title") or a.get("title", ""),
                        a.get("category", ""), a.get("published_human", ""),
                        a.get("tip_anunt", ""), id_pagina])
        if id_pagina:
            felii[_felie_cautare(id_pagina)][id_pagina] = intrari[-1][:5]
    for numar, felie in enumerate(felii):
        _write(os.path.join(OUT_DIR, "search-map", f"{numar}.json"),
               _json.dumps(felie, ensure_ascii=False, separators=(",", ":")))
    _write(os.path.join(OUT_DIR, "search-index.json"),
           _json.dumps({"v": 2, "a": intrari}, ensure_ascii=False, separators=(",", ":")))
    return indexate


def _write_robots() -> None:
    """Anunta DOAR sitemap-urile scrise de rularea curenta (`_SITEMAPS_WRITTEN`)."""
    lines = "".join(f"Sitemap: {config.SITE['url']}/{name}\n" for name in _SITEMAPS_WRITTEN)
    _write(os.path.join(OUT_DIR, "robots.txt"), f"User-agent: *\nAllow: /\n{lines}")


def _write_llms() -> None:
    """/llms.txt — site-ul explicat motoarelor de limbaj, după https://llmstxt.org.

    De ce există. Promisiunea produsului e deja „aceleași date pentru oameni și pentru
    roboți”: HTML randat pe server, JSON-LD `@graph`, feeduri, sitemap-uri. `llms.txt` e
    ultimul pas al aceleiași idei — o singură pagină de index, în formatul pe care un agent
    îl citește fără să ghicească structura. Cerut în auditul de SEO de pe 7 nov 2026 (pct. 7),
    cu atât mai mult cu cât există o rubrică `/ai/`.

    Ce NU face. Nu promite că vreun crawler anume îl consumă: la preluarea ideii
    (`specs/recon-github-stiri-2026-08-05.md` §23) rezerva era consemnată pe față —
    beneficiul e speculativ, costul e mic. Asta e tot ce se poate declara despre el, și
    singurul motiv pentru care se scrie.

    Forma e fixă: `# titlu`, `> rezumat`, paragraf de detaliu, apoi secțiuni `## nume` cu
    linii `- [etichetă](url): descriere`. Toate datele vin din `config`, deci în fișier nu
    intră nimic venit din afară.
    """
    u = config.SITE["url"]
    etichete = {cat: config.CATEGORY_LABELS.get(cat, cat.capitalize())
                for cat in config.CATEGORIES}

    def sectiune(titlu, linii):
        return f"## {titlu}\n" + "\n".join(linii)

    categorii = [f"- [{etichete[cat]}]({u}/{cat}/): știri din categoria {etichete[cat]}, "
                 f"titlu, rezumat și lista publicațiilor care au relatat subiectul."
                 for cat in config.CATEGORIES]
    utilitare = [
        f"- [Ce s-a întâmplat azi]({u}/azi/): listă cronologică pe ziua curentă, doar titluri "
        f"și numărul de surse.",
        f"- [Harta știrilor]({u}/harta/): distribuția pe județe a știrilor locale, pe zile.",
        f"- [Ghiduri]({u}/ghiduri/): pagini evergreen despre drepturi și termene (pensii, "
        f"alocații, buletin, ANAF).",
        f"- [Calendar]({u}/calendar/): termene publice care urmează.",
        f"- [Surse monitorizate]({u}/surse/): catalogul feedurilor din care se citește, cu "
        f"originea fiecărei știri.",
        f"- [Ce nu a trecut filtrul]({u}/sub-prag/): itemele respinse de garda de calitate, "
        f"cu motivul.",
        f"- [Căutare]({u}/cauta/): indexul intern pe tot corpusul aflat în fereastră.",
    ]
    # exact ce a emis rularea asta, nu o listă presupusă — același motiv pentru care
    # `robots.txt` citește `_SITEMAPS_WRITTEN`.
    descoperire = [f"- [Flux principal RSS]({u}/feed.xml)",
                   f"- [Fluxul corecțiilor RSS]({u}/corectii/feed.xml)"]
    descoperire += [f"- [{nume}]({u}/{nume})" for nume in _SITEMAPS_WRITTEN]
    descoperire.append(f"- [robots.txt]({u}/robots.txt)")
    transparenta = [
        f"- [Principii editoriale]({u}/principii/)",
        f"- [Cum se face o sinteză]({u}/legal/method/)",
        f"- [Corecții publice]({u}/legal/corrections/)",
        f"- [Politica de retragere]({u}/legal/takedown/)",
        f"- [Contact]({u}/legal/contact/)",
    ]
    detaliu = (
        f"{config.SITE['name']} urmărește {len(config.SOURCES)} de feeduri publice — naționale, "
        "județene și ale unor instituții locale — și publică pentru fiecare eveniment o singură "
        "pagină: titlu, rezumat, lista publicațiilor care l-au relatat și link spre textul "
        "original. Construcția e automată și deterministă: sintezele multi-sursă sunt generate "
        "cu un model AI, marcate „generat automat” pe pagină, trec printr-o gardă de calitate "
        "(titluri trunchiate, dubluri, știri fără substanță, spam) și pot fi retrase public, cu "
        f"motivul consemnat. O știre rămâne în fereastră {config.ARTICLE_TTL_DAYS} zile, apoi "
        "iese din index; linkurile către sursele originale rămân valabile."
    )
    text = (
        f"# {config.SITE['name']}\n\n"
        f"> {config.SITE['tagline']}. Agregator românesc de știri: surse publice citite, "
        "deduplicate și rezumate, cu publicația originală vizibilă la fiecare subiect.\n\n"
        f"{detaliu}\n\n"
        "Textele aparțin publicațiilor citate. Citează IZZ.ro ca agregator, nu ca autor "
        "original, și preia linkul sursei alăturate pentru fiecare faptă.\n\n"
        + "\n\n".join((sectiune("Secțiuni", categorii),
                       sectiune("Utilitare", utilitare),
                       sectiune("Feeds și descoperire", descoperire),
                       sectiune("Transparență", transparenta)))
        + "\n"
    )
    _write(os.path.join(OUT_DIR, "llms.txt"), text)


def _write_security_txt() -> None:
    """Publica un canal de raportare a vulnerabilitatilor la calea RFC 9116.

    Fisierul este deliberat separat de pagina HTML `/legal/security/`: cercetatorii si
    uneltele automate cauta formatul text la `/.well-known/security.txt`, iar cititorii
    pot intelege politica in pagina legala randata din Markdown.
    """
    expires = (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
    _write(os.path.join(OUT_DIR, ".well-known", "security.txt"),
           "Contact: mailto:contact@izz.ro?subject=Raport%20securitate%20IZZ.ro\n"
           f"Policy: {config.SITE['url']}/legal/security/\n"
           "Preferred-Languages: ro, en\n"
           f"Canonical: {config.SITE['url']}/.well-known/security.txt\n"
           f"Expires: {expires}\n")


_SW_SRC = os.path.join(STATIC_DIR, "sw.js")


def _write_sw() -> None:
    """Publică service workerul la RĂDĂCINA output-ului (`/sw.js`).

    De ce la rădăcină: un service worker controlează doar propriul director și
    subdirectoarele lui. Servit de la `/static/sw.js`, ar vedea doar `/static/` — nicio
    pagină, niciun articol — deci „citire offline" ar însemna „css offline".

    De ce FĂRĂ `?v=`: browserul compară octet cu octet fișierul SW la fiecare navigare, iar
    răspunsul e servit cu `max-age=0, must-revalidate` (regula din `_write_headers`), deci o
    schimbare ajunge la următoarea vizită. Un `?v=` în URL-ul de înregistrare ar înregistra
    un service worker NOU la fiecare build, fiecare cu cache-urile lui — exact inversul
    economiei pe care o cere un site cu 12.000 de pagini.
    """
    try:
        with open(_SW_SRC, encoding="utf-8") as fh:
            continut = fh.read()
    except OSError:
        logging.warning("static/sw.js lipseste: aplicatia nu se va putea instala si nici citi offline")
        return
    _write(os.path.join(OUT_DIR, "sw.js"), continut)


def _write_headers() -> None:
    """Cache-Control + headere de securitate pe Cloudflare Pages (fisierul _headers).
    Activele imutabile tin mult; imaginile o zi; HTML-ul NU se cache-uieste agresiv
    (stiri proaspete). Pattern-urile de cale TREBUIE sa inceapa cu '/' -- altfel
    Pages le ignora si imaginile cad pe TTL-ul implicit de 4h."""
    # Nicio gazda de masurare in CSP (2026-10-23, specs/plan-paradigma-izz.md §5 D6): site-ul
    # nu ruleaza cod de statistica in browserul cititorului. Google, Clarity si beaconul
    # Cloudflare Web Analytics au iesit DELIBERAT: daca cineva porneste injectarea automata a
    # beaconului din dashboard, browserul il blocheaza si consola o semnaleaza -- o prelucrare
    # noua de date se decide in cod, prin PR, nu dintr-un comutator. NU le adauga inapoi
    # "ca sa nu mai dea eroare".
    # Cloudflare Bot Fight Mode injecteaza pe live un bootstrap inline `__CF$cv$params`.
    # Nu folosim `unsafe-inline`: hash-urile de mai jos sunt variantele observate ale
    # acelui bootstrap, permise explicit si nimic altceva. Daca Cloudflare il schimba
    # din nou, Lighthouse va semnala incidentul, ceea ce e preferabil deschiderii
    # globale a CSP-ului.
    csp = ("default-src 'self'; "
           "script-src 'self' 'sha256-DzqzfYrgtaakHyuPGKa5knFv5IoTaJszzL9Fca3521M=' "
           "'sha256-LXd89R0ZNPfUJLyGqvxXmhTIA1mSPILGag0zh9noF7U=' "
           # varianta 3, observata live 2026-10-06 (semnalata de errors-in-console)
           "'sha256-u+Sixs2Pv/bm51HGgEAqEWUEVmE93Ud0CG0uijDq2GI=' "
           # varianta 4, observata live 2026-10-06 dupa-amiaza — A DOUA rotatie in aceeasi
           # zi (fata de 2 variante stabile din august). Cadența în acceleratie: daca
           # continua, administrarea pe hashuri devine bandă rulantă și decizia
           # devine a ownerului (Bot Fight Mode off din dashboard vs zgomot de consolă).
           "'sha256-tH1iUavg7BOliAkIYWZz8c/fP4WG2ND/YJ0+dwfNTXI='; "
           "style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data: https://tiles.openfreemap.org; "
           "font-src 'self'; "
           "connect-src 'self' https://tiles.openfreemap.org; "
           "worker-src 'self' blob:; "
           "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; "
           "upgrade-insecure-requests")
    # Pagina „M-a ranit" (/legal/ranit/) e SINGURA care incarca cod de la o gazda externa:
    # widgetul Cloudflare Turnstile (anti-roboti, nu masurare). Regula `/*` de mai jos se
    # APLICA SI AICI, iar antetele cu acelasi nume se UNESC (vezi `! Cache-Control` mai jos):
    # fara `! Content-Security-Policy`, browserul ar aplica ambele politici si ar bloca
    # Turnstile. Gazda se adauga doar pe aceasta cale, nu in CSP-ul global.
    gazda_turnstile = "https://challenges.cloudflare.com"
    csp_ranit = (csp
                 .replace("script-src 'self'", f"script-src 'self' {gazda_turnstile}", 1)
                 .replace("connect-src 'self'", f"connect-src 'self' {gazda_turnstile}", 1)
                 .replace("worker-src", f"frame-src {gazda_turnstile}; worker-src", 1))
    for _dir in ("script-src", "connect-src", "frame-src"):
        _val = csp_ranit.split(f"{_dir} ", 1)[1].split(";", 1)[0]
        assert gazda_turnstile in _val, f"csp_ranit lipseste {gazda_turnstile} in {_dir}"
    # /cauta/ ruleaza Pagefind: compilarea modulului WASM cere 'wasm-unsafe-eval'
    # in script-src, altfel cautarea cade tacut pe modul simplificat (doar titluri).
    # Exceptia sta doar pe calea /cauta/ si pe scriptul workerului Pagefind (mai jos).
    csp_cauta = csp.replace("script-src 'self'", "script-src 'self' 'wasm-unsafe-eval'", 1)
    assert "'wasm-unsafe-eval'" in csp_cauta.split("script-src ", 1)[1].split(";", 1)[0]
    _write(os.path.join(OUT_DIR, "_headers"),
           "/*\n"
           f"  Content-Security-Policy: {csp}\n"
           "  Strict-Transport-Security: max-age=31536000; includeSubDomains\n"
           "  X-Content-Type-Options: nosniff\n"
           "  X-Frame-Options: DENY\n"
           "  Referrer-Policy: strict-origin-when-cross-origin\n"
           "  Permissions-Policy: camera=(), microphone=(), geolocation=(), interest-cohort=()\n"
           "/legal/ranit/*\n  ! Content-Security-Policy\n"
           f"  Content-Security-Policy: {csp_ranit}\n"
           "/cauta/*\n  ! Content-Security-Policy\n"
           f"  Content-Security-Policy: {csp_cauta}\n"
           "/static/*\n  Cache-Control: public, max-age=2592000, immutable\n"
           # Fara versiune in adresa, deci fara `immutable` (vezi `_write_static_arhiva`).
           "/static/arhiva.*\n  ! Cache-Control\n  Cache-Control: public, max-age=86400\n"
           # Service workerul e singurul fisier pe care browserul il reciteste SINGUR, la
           # fiecare navigare, ca sa vada daca s-a schimbat. Servit cu cache lung, un SW
           # reparat nu ar ajunge la nimeni zile intregi; cu `max-age=0` ajunge la prima
           # vizita de dupa deploy. (Workerul pune acelasi antet cand e chemat el primul —
           # regula de aici e pentru calea pe care raspunde stratul de active.)
           # `# sw.js` NU e versionat in URL: vezi `_write_sw`.
           "/sw.js\n  Cache-Control: public, max-age=0, must-revalidate\n"
           # harta-stiri lives under /static/ but is a live page + dataset, not a
           # versioned asset -- without this override a CSS/JS/dataset fix stays
           # invisible to any browser that already cached the page for 30 days.
           # Cloudflare Pages JOINS same-named headers from multiple matching rules
           # (Cache-Control ends up "immutable, must-revalidate" -- self-contradicting)
           # instead of the more specific rule replacing the general one; "!" is the
           # documented way to unset the inherited value before setting the real one.
           "/static/harta-stiri/*\n  ! Cache-Control\n  Cache-Control: public, max-age=300, must-revalidate\n"
           "/static/harta-stiri/data/*\n  ! Cache-Control\n  Cache-Control: public, max-age=0, must-revalidate\n"
           "/editorial-publication.json\n  Cache-Control: public, max-age=0, must-revalidate\n"
           "/editorial-revisions.json\n  Cache-Control: public, max-age=0, must-revalidate\n"
           # Indexul de cautare (Pagefind). Fisierul de intrare si `pagefind.js` poarta
           # versiunea si numele bucatilor de index; amandoua se schimba la fiecare build,
           # iar bucatile vechi NU mai exista pe noua versiune. Un browser care tine in cache
           # un entry vechi ar cere fisiere `.pf_index` care dau 404, deci cautarea s-ar
           # strica exact dupa un deploy. `max-age=0, must-revalidate` = revalidare ieftina
           # (304) in loc de continut vechi. Restul bundle-ului e nume-amprentat, dar 300 s
           # e suficient si nu risca nimic.
           "/_pagefind/*\n  Cache-Control: public, max-age=300, must-revalidate\n"
           "/_pagefind/pagefind-entry.json\n  ! Cache-Control\n"
           "  Cache-Control: public, max-age=0, must-revalidate\n"
           "/_pagefind/pagefind.js\n  ! Cache-Control\n"
           "  Cache-Control: public, max-age=0, must-revalidate\n"
           # Pagefind compileaza WASM-ul intr-un Web Worker, iar un worker NU mosteneste CSP-ul
           # paginii: il ia din antetele propriului script. Cu exceptia doar pe /cauta/*,
           # fiecare cautare cadea cu CompileError (masurat live 2026-12-23).
           "/_pagefind/pagefind-worker.js\n  ! Content-Security-Policy\n"
           f"  Content-Security-Policy: {csp_cauta}\n"
           "/search-index.json\n  ! Cache-Control\n"
           "  Cache-Control: public, max-age=0, must-revalidate\n"
           # Id-ul Pagefind e amprenta paginii: o felie de la publicarea dinainte nu cunoaste
           # paginile noi, deci se revalideaza (304 cand nu s-a schimbat). Literele tastate la
           # rand n-o mai cer oricum: scriptul o tine in memorie.
           "/search-map/*\n  Cache-Control: public, max-age=0, must-revalidate\n"
           "/favicon.svg\n  Cache-Control: public, max-age=2592000\n"
           "/*.jpg\n  Cache-Control: public, max-age=2592000\n"
           "/*.png\n  Cache-Control: public, max-age=2592000\n"
           "/*.webp\n  Cache-Control: public, max-age=2592000\n"
           "/feed.xml\n  Cache-Control: public, max-age=0, must-revalidate\n"
           "/*/feed.xml\n  Cache-Control: public, max-age=0, must-revalidate\n"
           "/*/*/feed.xml\n  Cache-Control: public, max-age=0, must-revalidate\n"
           "/build.json\n  Cache-Control: public, max-age=0, must-revalidate\n")


def _write_redirects() -> None:
    """Cloudflare Pages redirects (fisierul _redirects).

    Categoria `zonal` a fost redenumita `judetean` (decizie owner, 2026-08-12), inclusiv
    in slug-ul din URL -- exceptie de la regula din CATEGORY_LABELS ("slug-ul nu se schimba
    niciodata"). Fara linia de mai jos, cele 295 de articole deja publicate si indexate sub
    `/zonal/<slug>/` ar da 404 permanent, iar orice link vechi distribuit (Google, retele
    sociale) s-ar rupe. Wildcard, nu o linie per articol: acopera si pagina de categorie
    (`/zonal/`, `/zonal/2/`) si orice viitor request catre calea veche, nu doar ce exista azi."""
    redirects = (
        "/harta-stiri /harta/ 301\n"
        "/harta-stiri/ /harta/ 301\n"
        "/zonal/* /judetean/:splat 301\n"
        "/corectii /legal/corrections/ 301\n"
        "/corectii/ /legal/corrections/ 301\n"
        "/legal/corrections/feed.xml /corectii/feed.xml 301\n"
    )
    redirects += _redirects_migrare()
    _write(os.path.join(OUT_DIR, "_redirects"), redirects)


_MIGRARE_TSV = os.path.join(ROOT, "data", "redirects_migrare.tsv")


def _redirects_migrare() -> str:
    """Redirecturi 301 per ARTICOL, pentru mutarile de rubrica facute retroactiv.

    Wildcardul de mai sus merge cand se muta o categorie intreaga (`zonal` -> `judetean`).
    Nu merge la rubrica `ai` (owner 2026-08-21): articolele vin din `tech`, `economic`,
    `extern`, `sanatate`, `lifestyle` — surse diferite, aceeasi destinatie. Deci perechile
    se scriu una cate una de `tools/migrate_categorie_ai.py` si se citesc de aici la build.

    Permalinkul contine categoria (`/{category}/{slug}/`), deci fara liniile astea fiecare
    articol mutat ar da 404 pe URL-ul deja indexat.

    Fisierul lipsa nu e o eroare: pe o clona fara migrari nu exista nimic de redirectat."""
    try:
        with open(_MIGRARE_TSV, encoding="utf-8") as f:
            linii = [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return ""
    out, invalide = [], []
    for ln in linii:
        parti = ln.split("\t")
        if len(parti) == 2 and parti[0].startswith("/") and parti[1].startswith("/"):
            out.append(f"{parti[0]} {parti[1]} 301")
        else:
            invalide.append(ln)
    if invalide:
        # Esecul tacut e exact bug-ul pe care fisierul asta exista sa-l previna: un rand sarit
        # inseamna un articol fara 301, deci un URL deja indexat care da 404 permanent. Un
        # TSV corupt (editare manuala, merge prost rezolvat) trebuie sa se VADA in log-ul de build.
        print(f"[redirects_migrare] {len(invalide)} linii ignorate, format invalid: "
              f"{invalide[:3]}", file=sys.stderr)
    return ("\n".join(out) + "\n") if out else ""


def _rfc2822(value: str, url: str = "") -> str:
    """ISO 8601 -> data RFC 2822 ceruta de RSS 2.0, sau "" daca nu se poate parsa.

    `email.utils.format_datetime`, nu `strftime("%a, %d %b ...")`: `%a`/`%b` se traduc dupa
    LC_TIME. Azi iese engleza fiindca nimeni nu cheama `setlocale` si Python porneste pe
    locale-ul "C" (verificat: `locale.getlocale(LC_TIME)` -> `(None, None)`), deci
    `lastBuildDate` NU e stricat acum. Dar corectitudinea lui depinde de o absenta — un
    singur `setlocale` adaugat oriunde in proces ar emite "Joi, 06 Aug" in tot feedul, tacut.
    Helper-ul din stdlib e independent de locale prin constructie.

    Esecul se LOGHEAZA, nu se inghite: `published` e ISO valid pentru toate caile de ingestie
    (fetch.py cade pe `now()` cand nu poate parsa), deci un "" de aici inseamna stare stricata
    sau o cale de intrare noua care nu normalizeaza data. Fara linia asta, itemul ar iesi in
    feed fara data si nimic n-ar arata unde s-a pierdut — feedul ar parea valid.
    """
    try:
        dt = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        logging.warning("feed: `published` neparsabil (%r) pe %s — item fara pubDate",
                        value, url or "?")
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return format_datetime(dt.astimezone(timezone.utc))


def _feed_xml(articles: list, title: str, link: str, description: str,
              feed_url: str | None = None) -> str:
    url = config.SITE["url"]
    now = format_datetime(datetime.now(timezone.utc))
    entries = []
    for a in articles[:50]:
        body = a.get("synthesis") if a.get("model") == "C" else a.get("teaser")
        alink = f"{url}/{a['category']}/{a['slug']}/"
        # Fara `pubDate` un cititor RSS nu poate nici data, nici ordona intrarile — le arata
        # in ordinea din fisier si fara vechime, ceea ce pentru un flux de stiri il face
        # inutilizabil. Se OMITE cand data nu se poate parsa (si se logheaza acolo): o data
        # inventata ar urca un articol vechi in capul oricarui cititor care sorteaza pe ea.
        pub = _rfc2822(a.get("published") or "", alink)
        surse = a.get("sources") or []
        if a.get("model") == "C" and surse:
            nume = ", ".join(s.get("name") or "" for s in surse[:6] if s.get("name"))
            sursa_url = surse[0].get("url") or ""
        else:
            nume = a.get("source_name") or ""
            sursa_url = a.get("original_link") or ""
        extra = ""
        if a.get("category"):
            extra += f"      <category>{xml_escape(a['category'])}</category>\n"
        if nume:
            url_attr = f' url="{xml_escape(sursa_url)}"' if sursa_url else ""
            extra += f"      <source{url_attr}>{xml_escape(nume)}</source>\n"
        if a.get("cover_propriu") and a.get("cover_url"):
            extra += (f'      <media:content url="{xml_escape(a["cover_url"])}" '
                      'medium="image" type="image/jpeg"/>\n')
        entries.append(
            "    <item>\n"
            f"      <title>{xml_escape(a.get('title',''))}</title>\n"
            f"      <link>{xml_escape(alink)}</link>\n"
            f"      <guid>{xml_escape(alink)}</guid>\n"
            + (f"      <pubDate>{xml_escape(pub)}</pubDate>\n" if pub else "")
            + extra
            + f"      <description>{xml_escape(('Rezumat generat automat de IZZ.ro. ' if a.get('model') in ('B', 'C') else '') + (body or ''))}</description>\n"
            "    </item>")
    # `atom:link rel="self"` = adresa canonica a FEEDULUI (nu a paginii din `<link>`). O cer
    # validatoarele RSS si o folosesc agregatoarele ca sa recunoasca acelasi flux mutat sau
    # oglindit — iar noi chiar servim site-ul de pe doua origini (Cloudflare Pages + mirror
    # GitHub Pages, build.yml), deci ambiguitatea e reala, nu teoretica.
    self_link = (f'  <atom:link href="{xml_escape(feed_url)}" rel="self" '
                 'type="application/rss+xml"/>\n') if feed_url else ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"'
            ' xmlns:media="http://search.yahoo.com/mrss/"><channel>\n'
            f"  <title>{xml_escape(title)}</title>\n"
            f"  <link>{xml_escape(link)}</link>\n"
            + self_link
            + f"  <description>{xml_escape(description)}</description>\n"
            f"  <language>{config.SITE['lang']}</language>\n"
            f"  <lastBuildDate>{now}</lastBuildDate>\n"
            + "\n".join(entries) +
            "\n</channel></rss>\n")


def _write_feed(articles: list) -> None:
    _write(os.path.join(OUT_DIR, "feed.xml"),
           _feed_xml(articles, config.SITE["name"], config.SITE["url"], config.SITE["tagline"],
                     feed_url=f"{config.SITE['url']}/feed.xml"))


def _write_corrections_feed(corrections: dict) -> None:
    _write(os.path.join(OUT_DIR, "corectii", "feed.xml"),
           publication.corrections_feed(corrections, config.SITE["url"]))
