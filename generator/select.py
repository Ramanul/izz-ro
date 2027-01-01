"""Logica editoriala PURA: ce se publica, in ce ordine, ce se arunca.

Extras din `render.py` (1001 linii, 52 de revizii, 4 responsabilitati amestecate). Linia de
taiere e „pur vs. cu efecte": aici intra dict/lista si iese bool/lista — fara disk, fara
retea, fara Jinja, fara config. Restul randarii ramane in `render.py`.

De ce contine exact functiile astea: ele decid CE APARE PE SITE (regula „filtru de calitate",
CLAUDE.md §7), deci sunt cele care merita testate izolat. Acoperirea lor e in
`tests/test_render_editorial.py`, scrisa INAINTE de mutare tocmai ca sa dovedeasca faptul
ca mutarea n-a schimbat comportament.

NU s-a mutat `assign_slugs`, desi atribuie sloguri: cheama `_human_date`, deci amesteca
identitatea articolului cu formatarea pentru afisare. Ar trage randarea dupa el aici.
"""
import re
from collections import Counter
from datetime import datetime, timezone

from slugify import slugify

from . import config, guard
from .util import title_tokens, domain_of


def e_anunt_oficial(a: dict) -> bool:
    """Anunț emis de o instituție (feed oficial, procesat de `process_official`).

    Două anunțuri oficiale DISTINCTE au frecvent titluri de șablon aproape identice —
    „Rezultatul selecției dosarelor la concurs..." vine la fel de la aceeași primărie pentru
    două posturi diferite, iar „Ofertă vânzare teren" la fel de la zece primării. Dedup-ul pe
    similitudinea titlurilor le confunda (audit extern 2026-10-03: Primăria Moravița, asistent
    medical comunitar vs. consilier școlar — al doilea disparea de pe site). Instituțiile emit
    anunțuri ca posturi separate, deci nu se unesc niciodată doar pentru că titlurile seamănă;
    duplicatele reale din același feed cad deja pe URL identic (moderation.seen_urls).
    """
    return a.get("processed_by") == "official"


def publicitar_la_sursa(a: dict) -> bool:
    """Material promotional la origine (advertorial), nu stire editoriala.

    Semnalul e URL-ul original: CMS-urile tip Elle/Viva marcheaza sponsored content cu
    segmentul `/advertorial/` in cale (audit extern 2026-10-03, cazul Philip Morris ->
    Elle). Noi nu vindem reclame, dar cititorul trebuie sa vada distinctia: e etichetat
    in pagina, nu eliminat — respingerea ar ascunde exact ce surse fac PR mascat.
    """
    if "/advertorial/" in (a.get("original_link") or ""):
        return True
    return any("/advertorial/" in (s.get("url") or "")
               for s in (a.get("sources") or []))


# Titluri asemanatoare inseamna acelasi eveniment doar aproape in timp. Fara limita, pe fereastra de
# 90 de zile, masurat la 1.01.2027: 10.813 din 51.111 articole ascunse, din care 6.649 la peste 3
# zile de cel care le ascundea (stiri diferite), iar paginile lor publicate deveneau 404.
DEDUP_FEREASTRA_ORE = 72


def _moment(a: dict) -> float | None:
    try:
        t = datetime.fromisoformat(a.get("published") or "")
    except (ValueError, TypeError):
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()


def _departe(t1: float | None, t2: float | None) -> bool:
    """Data lipsa nu dovedeste distanta: ramane comportamentul vechi (pot fi dubluri)."""
    return t1 is not None and t2 is not None and abs(t1 - t2) > DEDUP_FEREASTRA_ORE * 3600


def _dedup(articles: list, ascunse: list | None = None) -> list:
    """Elimina articolele despre acelasi eveniment (titluri foarte asemanatoare, publicate la cel
    mult `DEDUP_FEREASTRA_ORE` unul de altul).

    Pastreaza varianta cea mai bogata: C inaintea B, mai multe surse, mai recent.
    `ascunse`, daca e dat, primeste perechile (articol scos, cel care l-a inlocuit).
    Exceptie: anunturile oficiale (`e_anunt_oficial`) nu se unesc pe titlu — vezi acolo.
    """
    ordered = sorted(articles, key=lambda a: a.get("published") or "", reverse=True)
    ordered.sort(key=lambda a: (0 if a.get("model") == "C" else 1, -len(a.get("sources") or [])))
    kept: list[dict] = []
    kept_len: list[int] = []
    kept_at: list[float | None] = []
    by_tok: dict[str, list[int]] = {}
    for a in ordered:
        tok = title_tokens(a.get("title") or a.get("original_title") or "")
        # Anunt oficial de institutie: asemanarea titlurilor e suflul sablonului, nu acelasi
        # eveniment. Nu se compara cu nimic si nu intra in index, deci raman amandoua.
        pe_titlu = bool(tok) and not e_anunt_oficial(a)
        is_dup = False
        at = _moment(a)
        if pe_titlu:
            counts: Counter = Counter()
            for t in tok:
                counts.update(by_tok.get(t, ()))
            nt = len(tok)
            for idx, inter in counts.items():
                if _departe(at, kept_at[idx]):
                    continue
                if inter >= 4 or inter / (nt + kept_len[idx] - inter) >= 0.55:
                    is_dup = True
                    if ascunse is not None:
                        ascunse.append((a, kept[idx]))
                    break
        if not is_dup:
            new_idx = len(kept)
            kept.append(a)
            kept_len.append(len(tok))
            kept_at.append(at)
            if pe_titlu:
                for t in tok:
                    by_tok.setdefault(t, []).append(new_idx)
    return kept

def _diversify(items: list, max_run: int = 2, max_per_window: int = 3, window_size: int = 10) -> list:
    """Reordonare anti-monotonie cu protectie impotriva dominarii unei singure surse.

    Pastreaza ordinea cronologica cat poate, dar aplica doua limite:
    1. acelasi domeniu nu apare mai mult de `max_run` ori consecutiv;
    2. in fiecare fereastra de `window_size` pozitii, o sursa nu poate ocupa mai mult
       de `max_per_window` pozitii atunci cand exista alte surse disponibile.

    Regula 2 rezolva cazul feedurilor foarte prolifice (de ex. un site sportiv): regula
    veche oprea trei articole consecutive, dar urmatoarele articole din aceeasi sursa puteau
    totusi umple aproape toata pagina deoarece pagina se taia dupa primele 20 de articole.
    Nu elimina articolele si nu inventeaza un deficit de surse: daca toate articolele ramase
    sunt din aceeasi sursa, lista se completeaza normal.
    """
    if max_run < 1:
        raise ValueError("max_run must be >= 1")
    if max_per_window < 1:
        raise ValueError("max_per_window must be >= 1")
    if window_size < 1:
        raise ValueError("window_size must be >= 1")

    def dom(a: dict) -> str:
        return domain_of(a.get("original_link") or "") or a.get("source_name", "")

    pool, out = list(items), []
    while pool:
        window_start = (len(out) // window_size) * window_size
        window = out[window_start:]
        counts = {}
        for a in window:
            counts[dom(a)] = counts.get(dom(a), 0) + 1

        tail = [dom(x) for x in out[-max_run:]]
        idx = 0

        def admissibil(a: dict) -> bool:
            source = dom(a)
            if len(tail) == max_run and len(set(tail)) == 1 and source == tail[0]:
                return False
            return counts.get(source, 0) < max_per_window

        candidate = next((i for i, a in enumerate(pool) if admissibil(a)), None)
        if candidate is not None:
            idx = candidate
        else:
            # Daca toate articolele ramase sunt din surse deja la plafon, nu aruncam nimic;
            # alegem primul articol care sparge seria consecutiva, iar daca nici acela nu exista,
            # completam cronologic. Astfel sursele putine nu genereaza goluri artificiale.
            if len(tail) == max_run and len(set(tail)) == 1:
                idx = next((i for i, a in enumerate(pool) if dom(a) != tail[0]), 0)
        out.append(pool.pop(idx))
    return out

def _entity_index(articles: list) -> dict:
    """Slug -> {name, articles} pentru entitatile cu cel putin `SUBJECT_MIN_ARTICLES`
    aparitii publicate. Grauntele grafului cunoasterii: pagini statice /subiect/<slug>/.

    Pragul a urcat 2 -> 3 pe 2026-09-09. Doua motive independente, si niciunul nu e
    "economie de dragul economiei":
      - editorial: o entitate cu doua aparitii nu e un subiect, e o coincidenta. Pagina
        arata doua carduri si o sectiune "Conexiuni" goala -- thin content, exact ce
        Google penalizeaza la agregatoare.
      - buget: numarat pe starea din 2026-09-09, pragul 2 dadea 3.671 de pagini din care
        2.066 aveau exact doua articole. Pe Workers Free (20.000 de fisiere/versiune)
        alea singure erau 10% din plafon.
    """
    idx: dict = {}
    for a in articles:
        for e in a.get("entities") or []:
            s = slugify(e)[:60]
            if not s:
                continue
            d = idx.setdefault(s, {"name": e, "articles": []})
            d["articles"].append(a)
    return {s: d for s, d in idx.items()
            if len(d["articles"]) >= config.SUBJECT_MIN_ARTICLES}

def dupa_acoperire(articles: list, in_fata: int = 7, pe_categorie: int = 2,
                   arhiva: list | None = None) -> list:
    """Stirile in ordinea acoperirii: intai subiectele despre care au scris mai multe publicatii.

    „Acelasi subiect" = minimum `RELATED_MIN_SHARED` entitati comune, dintre care macar una nu e
    larga; daca toate sunt largi, titlurile trebuie sa aiba si trei cuvinte comune. Larga = apare
    in peste 0,5% din `arhiva` (minimum 50 de stiri): „România" si „Rusia" impreuna nu fac un
    subiect. Pe 2026-12-20, fara regula asta, 15 stiri diferite despre Rusia treceau drept una
    singura si deschideau pagina.

    Din fiecare subiect vine intai o stire: cea cu cele mai multe surse. Celelalte raman la
    coada, nu dispar. In primele `in_fata` locuri (blocul de pe prima pagina)
    o categorie are cel mult `pe_categorie`.

    De ce acoperirea si nu un scor: e singurul semn de importanta pe care il putem numara si
    arata cititorului. Masurat 2026-12-23: cronologic, prima pagina deschidea cu pachetele de
    Revelion ale unui hotel, iar asumarea bugetului pe 2027 nici nu aparea.
    """
    def entitatile(a):
        return {slugify(e)[:60] for e in a.get("entities") or []} - {""}

    entitati = [entitatile(a) for a in articles]
    ale_zilei = set().union(*entitati)
    in_arhiva = Counter(e for a in arhiva or [] for e in entitatile(a) if e in ale_zilei)
    prag = max(50, 0.005 * len(arhiva or []))
    largi = {e for e, n in in_arhiva.items() if n > prag}
    publicatii = [({domain_of(s.get("url") or "") for s in a.get("sources") or [] if isinstance(s, dict)}
                   | {domain_of(a.get("original_link") or "") or a.get("source_name") or ""}) - {""}
                  for a in articles]
    titluri = [title_tokens(a.get("title") or "") for a in articles]
    unde: dict[str, list[int]] = {}
    for i, ents in enumerate(entitati):
        for e in ents:
            unde.setdefault(e, []).append(i)
    rand, vecini = [], []
    for i, a in enumerate(articles):
        comune = Counter(j for e in entitati[i] for j in unde[e])
        acelasi = {j for j, n in comune.items() if j != i and n >= config.RELATED_MIN_SHARED
                   and ((entitati[i] & entitati[j]) - largi or len(titluri[i] & titluri[j]) >= 3)}
        cate = len(publicatii[i].union(*(publicatii[j] for j in acelasi)))
        vecini.append(acelasi)
        altii = sum(1 for j in acelasi if publicatii[j] - publicatii[i])
        rand.append((cate, altii, a.get("published") or "", a.get("url") or "", i))
    rand.sort(reverse=True)
    loc = {r[-1]: n for n, r in enumerate(rand)}

    fata, restul, vazute, pe_cat = [], [], set(), {}
    for *_, i in rand:
        if i in vazute:
            continue
        subiect = (vecini[i] | {i}) - vazute
        vazute |= subiect
        cap = max(subiect, key=lambda j: (len(publicatii[j]), -loc[j]))
        cat = articles[cap].get("category")
        if len(fata) < in_fata and pe_cat.get(cat, 0) < pe_categorie:
            pe_cat[cat] = pe_cat.get(cat, 0) + 1
            fata.append(cap)
        else:
            restul.append(cap)
    puse = {*fata, *restul}
    return [articles[i] for i in fata + restul + [r[-1] for r in rand if r[-1] not in puse]]


def _pick_hero(articles: list) -> list:
    featured = [a for a in articles if a.get("featured")]
    rest = [a for a in articles if not a.get("featured")]
    # prioritate: AI (gemini) inaintea fallback, apoi clustere C, apoi cele mai recente
    rest_sorted = sorted(rest, key=lambda a: a.get("published") or "", reverse=True)
    rest_sorted.sort(key=lambda a: (a.get("processed_by") != "gemini", a.get("model") != "C"))
    return (featured + rest_sorted)[:6]

def _dedup_sources(a: dict) -> None:
    """Surse unice dupa domeniu (evita 'Digi24' + 'Digi24 Extern' duplicate pe acelasi card,
    inclusiv pentru clustere C deja salvate in state inainte de acest fix)."""
    seen, out = set(), []
    for s in a.get("sources") or []:
        d = domain_of(s.get("url", ""))
        if d in seen:
            continue
        seen.add(d)
        out.append(s)
    if out:
        a["sources"] = out

_BODY_PLACEHOLDERS = {"Detalii pe sursa.", "Detalii pe surse.", ""}
_OFFICIAL_DISPLAY_TITLE_MAX = 110
_LATIN_LETTER = r"A-Za-z\u00C0-\u024F\u1E00-\u1EFF"
_HAN_IDEOGRAPH = r"\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\U00020000-\U0002FA1F"
_MIXED_LATIN_HAN = re.compile(
    rf"(?:[{_LATIN_LETTER}]+[{_HAN_IDEOGRAPH}]|[{_HAN_IDEOGRAPH}]+[{_LATIN_LETTER}])"
)


def has_mixed_latin_han(text: str) -> bool:
    """Detecta tokenuri care amesteca litere latine si ideograme Han."""
    return bool(_MIXED_LATIN_HAN.search(text or ""))


def _titlu_scurt(text: str, limit: int = 84) -> str:
    """Taie la cuvânt și normalizează titlurile scrise integral cu majuscule."""
    text = " ".join(text.split()).strip(" ,;:–—-")
    letters = [char for char in text if char.isalpha()]
    if letters and sum(char.isupper() for char in letters) / len(letters) > .8:
        text = text.lower().capitalize()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:–—-")
    return f"{cut}…" if cut else text[:limit - 1].rstrip(" ,;:–—-") + "…"


def _dupa_indicator(title: str, pattern: str) -> str:
    match = re.search(pattern, title, flags=re.I)
    return match.group(1).strip() if match else ""


def titlu_afisare(a: dict) -> str:
    """Întoarce titlul destinat citirii, fără a rescrie titlul sursei din date.

    Anunțurile instituțiilor sunt adesea titluri juridice de sute de caractere. Pentru
    categoriile repetitive — recrutare, promovare, hotărâri, consultări și achiziții —
    se extrage subiectul util pentru cititor. Titlul integral rămâne în date și este
    disponibil ca detaliu secundar pe pagină. Orice alt titlu oficial foarte lung are
    o limită de siguranță la cuvânt, ca să nu rupă ierarhia mobilă.
    """
    title = " ".join((a.get("title") or "").split())
    if a.get("processed_by") != "official" or len(title) <= _OFFICIAL_DISPLAY_TITLE_MAX:
        return title

    source = " ".join((a.get("source_name") or "instituția emitentă").split())
    low = title.casefold()

    if re.search(r"\bconcurs(?:ul)?\b", title, flags=re.I):
        job = re.search(
            r"post(?:\s+vacant)?(?:,\s*contractual\s+de\s+execuție)?"
            r"(?:,\s*cu)?\s+normă\s+(?:întreagă|parțială)\s+de\s+(.+?)"
            r"(?=\s+(?:la|în\s+cadrul)\b|,|$)",
            title,
            flags=re.I,
        )
        if job:
            display = f"Concurs pentru {_titlu_scurt(job.group(1).strip(), 76)} la {source}"
        else:
            display = f"Concurs de recrutare la {source}"
    elif "examenul de promovare" in low or "concursul de promovare" in low:
        display = f"Examen de promovare la {source}"
    elif "proiect de hotărâre" in low or "proiectului de act normativ" in low:
        number = _dupa_indicator(title, r"proiect\s+de\s+hotărâre\s*(?:nr\.?\s*)?([\d]+(?:/[\d]+)?)")
        subject = _dupa_indicator(title, r"\bprivind\s+(.+)") or _dupa_indicator(title, r"\bcu\s+scopul\s+(.+)")
        label = f"Proiect de hotărâre nr. {number}" if number else "Proiect de hotărâre"
        display = f"{label}: {_titlu_scurt(subject, 76)}" if subject else f"{label} la {source}"
    elif re.search(r"\bhotărâr|\bhotarar|\bhcl\b", low):
        number = _dupa_indicator(title, r"(?:hotărârea|hotararea|hotărâre|hotarare)\s*(?:nr\.?\s*)?([\d]+(?:/[\d]+)?)")
        subject = _dupa_indicator(title, r"\bprivind\s+(.+)") or _dupa_indicator(title, r"\bpentru\s+(.+)")
        label = f"Hotărârea nr. {number}" if number else "Hotărâre de consiliu"
        display = f"{label}: {_titlu_scurt(subject, 78)}" if subject else f"{label} la {source}"
    elif any(marker in low for marker in ("achizi", "catalogul electronic", "ofertelor", "seap", "sicap")):
        subject = _dupa_indicator(title, r"\bpentru\s*:\s*(.+)") or _dupa_indicator(title, r"\bprivind\s+(.+)")
        display = f"Achiziție: {_titlu_scurt(subject, 78)}" if subject else f"Achiziție publică la {source}"
    else:
        display = title

    # Ultima barieră este intenționat comună tuturor regulilor. O denumire de instituție
    # foarte lungă sau o expresie nouă nu poate depăși limita de citire pe mobil.
    return _titlu_scurt(display, _OFFICIAL_DISPLAY_TITLE_MAX)


def filtru_cautare_rapida(a: dict) -> str:
    """Întoarce filtrul compact de căutare pentru un anunț oficial sau șirul gol.

    Etichetele sunt deliberat puține și orientate pe intenția de căutare mobilă. Nu
    înlocuiesc categoria editorială, care rămâne disponibilă în selectorul clasic.
    """
    if a.get("processed_by") != "official":
        return ""
    low = " ".join((a.get("title") or "").split()).casefold()
    if "examenul de promovare" in low or "concursul de promovare" in low or \
            re.search(r"\bconcurs(?:ul)?\b", low):
        return "concursuri"
    if "proiect de hotărâre" in low or "proiectului de act normativ" in low or \
            re.search(r"\bhotărâr|\bhotarar|\bhcl\b", low):
        return "hotarari"
    if any(marker in low for marker in ("achizi", "catalogul electronic", "ofertelor", "seap", "sicap")):
        return "achizitii"
    return "oficiale"


def anunt_oficial_fara_corp(a: dict) -> bool:
    """True daca articolul e un anunt oficial (pl_/cj_/pr_) care nu are corp de text.

    Decizie proprietar 2026-08-04 (specs/sinteza-fara-substanta.md): anunturile de primarie se
    publica cu titlul original NEATINS + link, fara teaser inventat. Pana acum se pierdeau tacut:
    `process_official` le punea "Detalii pe sursa.", care e in `_BODY_PLACEHOLDERS`, deci poarta
    le respingea.

    „Fara corp" acopera DOUA forme, pentru ca ambele inseamna acelasi lucru — sursa n-a trimis
    nimic peste titlu: (1) placeholder-ul, cand feed-ul n-are `description`; (2) teaser identic cu
    titlul, cand feed-ul repeta titlul in `description` (masurat 2026-08-04 pe `data/articles.json`:
    69 din prima forma, 10 din a doua, 79 in total, toate `local`, toate cu link).

    Predicat SINGUR, folosit si de poarta si de randare, ca cele doua sa nu se poata departa:
    daca poarta publica un articol pe care randarea nu-l stie fara corp, iese cardul cu gaura.
    """
    if a.get("processed_by") != "official":
        return False
    body = (a.get("teaser") or "").strip()
    return body in _BODY_PLACEHOLDERS or body == (a.get("title") or "").strip()

_TITLU_URL = re.compile(r"^(https?://|www\.)\S*$", re.I)
_TITLU_FISIER = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|jpe?g|png|zip)$", re.I)
# Cuvant = secventa de LITERE, nu ce da `.split()`: „41 mana+fainare+putregai" are 2 bucati
# separate de spatiu, dar 3 cuvinte reale. Masurat: e singurul fals-pozitiv pe care il face
# `.split()` pe corpusul de azi. NU se foloseste `util.title_tokens`, care taie stopwords si
# cuvintele de ≤3 litere — ar respinge „43 Afide la pomi" si „Anunț PUZ" din motive gresite.
_TITLU_CUVANT = re.compile(r"[a-zA-ZăâîșşțţĂÂÎȘŞȚŢ]{2,}")
_TITLU_GENERIC = {
    "anunt", "anunț", "anunturi", "anunțuri", "public", "publica", "publică",
    "publicitate", "publicitar", "publicitara", "publicitară", "comunicat", "comunicare",
    "informare", "publicatie", "publicație", "document", "documente", "fisier", "fișier",
    "atasament", "atașament", "pdf", "doc", "docx", "stire", "știre",
}

def titlu_fara_informatie(title: str) -> bool:
    """True daca titlul singur nu spune cititorului NIMIC despre subiect.

    Se aplica DOAR anunturilor oficiale fara corp (vezi `anunt_oficial_fara_corp`): acolo titlul
    e tot ce se publica, deci un titlu gol de informatie da un card care nu comunica nimic.
    Restul articolelor au corp si nu trec pe aici.

    Cele patru forme, in ordinea in care apar in feeduri (masurat 2026-08-04 pe cele 69 de
    anunturi fara corp de pe `main`; respinge 5, zero fals-pozitive):
      1. URL pus ca titlu;
      2. nume de fisier — extensie, sau ≥2 underscore-uri (`CP_Renta viagera_C2025_29.07.2026`).
         Pragul e ≥2, nu ≥1, tocmai ca `SITUATII FINANCIARE TRIM II_2026` sa ramana publicabil;
      3. titlu format DOAR din cuvinte generice de anunt (`ANUNȚ PUBLIC`, `Publicitate`);
      4. sub 3 cuvinte (`Anunț PUZ`). Pragul de 4 ar arunca gresit `Concurs Functii publice`.

    Respinsa dupa masurare: regula „titlul incepe cu numar de ordine" (`^\\d{1,4}\\s`) — prinde 5
    iteme, din care 4 sunt buletinele fitosanitare de la Urlati (`43 Afide la pomi`), care au
    prefix numeric legitim.

    Limita cunoscuta, neacoperita deliberat: `DEMETER JOZSEF NIMROD – 27.07.2026` trece — nu e URL,
    nu e fisier, nu e generic, are 3 cuvinte. Nicio regula mecanica nu-l prinde fara sa arunce si
    publicatiile de casatorie legitime, care au exact acelasi tipar nume+data.
    """
    t = (title or "").strip()
    if not t:
        return True
    if _TITLU_URL.match(t):
        return True
    if _TITLU_FISIER.search(t) or t.count("_") >= 2:
        return True
    cuvinte = _TITLU_CUVANT.findall(t)
    if len(cuvinte) < 3:
        return True
    return all(c.lower() in _TITLU_GENERIC for c in cuvinte)

def _slug_stems(url: str) -> set:
    """Cuvinte-cheie (stem 6 litere) din ultima bucata a URL-ului = subiectul articolului-sursa."""
    slug = re.sub(r"[?#].*$", "", url or "").rstrip("/").split("/")[-1]
    return {t[:6] for t in title_tokens(slug.replace("-", " ").replace("_", " "))}

def sources_coherent(a: dict) -> bool:
    """False daca o sursa a unui cluster C nu imparte NICIUN cuvant cu restul (mis-clustering).

    O sursa al carei slug nu contine macar doua cuvinte nu poate dovedi NICI coerenta, nici
    incoerenta: e un identificator opac, nu un subiect. Masurat pe arhiva (7443 articole,
    2026-08-05): din 3511 surse de sinteza, 47 (1.3%) dau un singur token si TOATE sunt id-uri
    — bbc.co.uk `c8j2vmzxezro` (30), dw.com `a-77798543` (16), un hotnews numeric. Niciun slug
    cu cuvinte reale nu cade acolo; urmatoarea treapta, 2 tokeni, are 44 de surse normale.
    Cat timp erau judecate, orice sinteza care citeaza BBC sau DW pica garda si NU se publica:
    10 din cele 67 de sinteze respinse pe arhiva erau stiri corroborate real (BBC + Guardian +
    Politico pe atacul asupra Kievului). Ramura `if not t` de dedesubt afirma deja principiul
    — fara dovada nu condamn — dar 0 din 3511 slug-uri sunt complet goale, deci nu se activa
    niciodata. Verificat ca varianta e strict mai permisiva: nicio sinteza acceptata inainte
    nu e respinsa acum.
    """
    srcs = a.get("sources") or []
    if len(srcs) < 2:
        return True
    toks = [_slug_stems(s.get("url", "")) for s in srcs]
    for i, t in enumerate(toks):
        if len(t) < 2:
            continue
        others = set().union(*[toks[j] for j in range(len(toks)) if j != i]) if len(toks) > 1 else set()
        if others and not (t & others):
            return False
    return True

def _quality_gate(a: dict) -> bool:
    """Contract de date: un articol trece gate-ul daca satisface toate conditiile.

    Returneaza True = publicabil. False = exclus din feed (zero output degradat).
    """
    title = (a.get("title") or "").strip()
    if not title:
        return False

    if a.get("model") == "C":
        body = (a.get("synthesis") or "").strip()
    else:
        body = (a.get("teaser") or "").strip()
    if has_mixed_latin_han(f"{title} {body}"):
        return False
    # Anuntul oficial al unei primarii bilingve ramane in limba lui; netradus e doar textul AI.
    if a.get("processed_by") != "official" and guard.doar_maghiara(f"{title} {body}"):
        return False

    # Anuntul oficial fara corp e SINGURA forma publicabila fara body: titlu original + link.
    # Exceptia e strict pe `processed_by == "official"`, adica pe itemele care nu trec prin AI
    # deloc — nu exista text sintetizat care sa poata fi fabricat. Pentru orice alta sursa
    # conditiile de mai jos raman intacte: slabirea lor ar readuce exact bug-ul reparat de #130.
    if not anunt_oficial_fara_corp(a):
        if not body or body in _BODY_PLACEHOLDERS:
            return False
        if body == title:
            return False
    elif titlu_fara_informatie(title):
        # Fara corp SI fara informatie in titlu: n-a mai ramas nimic de comunicat, iar cardul ar
        # spune doar „Anunț oficial". Aici se opreste exceptia de mai sus — publicam titlul
        # original, dar numai cand titlul chiar e o informatie.
        return False

    # sursa minima
    has_source = bool(a.get("sources")) or bool(a.get("original_link"))
    if not has_source:
        return False

    # fallback = titlu/body brut din RSS, fara sinteza AI -> zgomot, NU se publica
    # (indiferent de limba). Item-ul ramane in state si se reia/upgrade-eaza la AI.
    if a.get("processed_by") == "fallback":
        return False

    # Sursa n-a trimis fapte peste titlu -> ce s-a sintetizat e o parafraza a titlului, oricat de
    # fluent ar suna. Verificarile de mai sus se uita toate la FORMA IESIRII si nu pot vedea asta:
    # teaserul E diferit de titlu, E nevid, NU e trunchiat. Asta e singura care se uita la INTRARE.
    # `main.py` opreste itemele astea inainte de AI; garda de aici prinde ce e deja in state.
    # Oficialele (pl_/cj_/pr_) nu trec pe aici cu sinteza AI si au propria cale.
    if (a.get("processed_by") != "official"
            and a.get("src_extra") is not None
            and a["src_extra"] < config.MIN_SUBSTANTA_CUVINTE):
        return False

    # cluster C cu surse incoerente (linkuri spre articole fara legatura) -> nu se publica
    if a.get("model") == "C" and not sources_coherent(a):
        return False

    # titlu brut trunchiat ("...") = output degradat
    if title.endswith("...") or title.endswith("…"):
        return False

    return True


def editorial_selection_comparison(articles, now, area=None, limit=3):
    """Shadow-only pilot over publication copies; never replace the existing hero.

    Editorial views must already have passed editorial.apply_view. This function
    does not approve records, infer importance, or count independent confirmations.
    """
    from datetime import datetime

    if now.tzinfo is None or limit < 1:
        raise ValueError("aware now and positive limit required")
    candidates, excluded = [], []
    for article in articles:
        selection = (article.get("editorial") or {}).get("selection")
        if not selection:
            continue
        path = f"/{article['category']}/{article['slug']}/"
        expires = selection.get("expires_at")
        if expires and datetime.fromisoformat(expires.replace("Z", "+00:00")) <= now:
            excluded.append({"path": path, "reason": "expired"})
            continue
        if area and selection["area"] not in {area, "national"}:
            excluded.append({"path": path, "reason": "outside_area"})
            continue
        candidates.append(article)
    # Stable path resolves equal publication dates independent of input order.
    candidates.sort(key=lambda a: (a["category"], a["slug"]))
    candidates.sort(key=lambda a: a.get("published") or "", reverse=True)
    priorities = {"time_sensitive": 0, "public_impact": 1, "context": 2}
    candidates.sort(key=lambda a: (
        bool(area and a["editorial"]["selection"]["area"] != area),
        not bool(a.get("featured")),
        priorities[a["editorial"]["selection"]["priority"]]))
    selected = _diversify(candidates)[:limit]
    selected_paths = {f"/{a['category']}/{a['slug']}/" for a in selected}
    for article in candidates:
        path = f"/{article['category']}/{article['slug']}/"
        if path not in selected_paths:
            excluded.append({"path": path, "reason": "capacity_or_diversity"})
    def paths(items):
        return [f"/{a['category']}/{a['slug']}/" for a in items]
    return {"schema_version": 1, "mode": "shadow", "area": area,
            "publishable_articles": len(articles), "annotated_candidates": len(candidates),
            "selected": [{"path": f"/{a['category']}/{a['slug']}/",
                          **a["editorial"]["selection"]} for a in selected],
            "excluded": sorted(excluded, key=lambda a: a["path"]),
            "existing_hero": paths(_pick_hero(articles)),
            "existing_diversified": paths(_diversify(articles)[:limit])}
