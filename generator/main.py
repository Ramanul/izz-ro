"""Orchestrare pipeline: fetch -> state -> cluster -> AI (B/C) -> moderation -> [render].

  python -m generator.main            # rulare completa (salveaza starea, randeaza)
  python -m generator.main --dry-run  # afiseaza rezultatul, NU salveaza, NU randeaza
"""
import argparse
import hashlib
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from . import fetch, state, cluster, moderation, config, guard, eventdata, redirectari
from . import dialectic, diacritice, jurnal_triage, memorie, publication, raport_copiere, fetch_deep
from .providers import gemini as gemini_prov
from .process import (get_provider, process_single, process_clusters_batch, process_batch,
                      process_official, repara_diacritice, reset_stats_b, stats_b,
                      MOTIVE_REINCERCABILE,
                      OFFICIAL_PREFIXES)
from .util import domain_of, fara_titluri_data
from .claude_orchestrator import ClaudeCodeValidator


def _utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def _tie(url: str) -> str:
    """Departajare la scor egal. Fara ea, `sort` fiind stabil, egalitatile ar cadea inapoi
    pe ordinea de intrare — adica exact ordinea din config.SOURCES pe care o inlocuim aici.
    Nu e o ipoteza teoretica: sursele cu data fara ora (`_parse_w3c_date` pe sitemap news,
    `_parse_ro_date`) primesc toate miezul noptii UTC, deci egalitatile sunt sistematice
    exact acolo. Amprenta URL-ului e stabila intre rulari si necorelata cu sursa."""
    return hashlib.md5((url or "").encode("utf-8")).hexdigest()


def _cluster_rank(group: list) -> tuple:
    """Cheia de prioritate a unui cluster fata de bugetul AI: (domenii distincte, cel mai
    proaspat membru, departajare). Doua surse independente care relateaza acelasi lucru
    sunt un semnal de eveniment real, nu de sablon — de aia coroborarea vine inaintea
    prospetimii. `published` e ISO 8601 UTC pentru toate caile de ingestie (fetch.py),
    deci se compara ca sir fara conversie."""
    domains = {domain_of(a.get("original_link", "")) for a in group}
    newest = max((a.get("published") or "") for a in group)
    return (len(domains), newest, _tie(min(a.get("url", "") for a in group)))


def itemele_fara_substanta(items: list) -> list:
    """Itemele care nu ajung niciodata la AI fiindca n-au ce sintetiza.

    Predicat UNIC, deliberat: il foloseste si `process_new` (care le scoate din drum) si
    raportul de la finalul rularii (care nu are voie sa le numere ca „amanate"). Doua copii
    ale conditiei ar fi doua adevaruri care se desincronizeaza la prima schimbare de prag.
    """
    return [i for i in items
            if i.get("src_extra") is not None
            and i["src_extra"] < config.MIN_SUBSTANTA_CUVINTE]


def cadere_ai(provider) -> bool:
    """Rularea a fost lipsita de AI in mod SISTEMIC? Predicat separat, ca sa poata fi testat.

    Doua forme, amandoua sistemice. Distinct de „n-a fost nimic nou" (`calls == 0`) si de un 429
    tranzitoriu partial (`failures < calls`). Vezi providers/base.py.

    (a) `provider is None` — providerul LIPSESTE cu totul. `get_provider()` intoarce None cand
        niciun provider nu e `available()`: cheie stearsa, expirata sau invalida (in CI Ollama
        nu ruleaza, deci cascada se reduce la cloud). **Pana la 2026-08-20 conditia incepea cu
        `bool(provider)`, deci forma asta nu aprindea nimic** — rularea reusea, comitea si
        publica, fara niciun semnal rosu. Esecul mai grav era singurul nedetectat.
        Consecinta nu era doar „titluri de sursa in loc de sinteze": pe reprezentantii DEJA
        PUBLICATI, `process.py` pastreaza titlul si sinteza scrise de model (textul original e
        sters de `state._scrub_processed`), deci se republica text de AI. Vezi
        `specs/audit-izz-20260820/11-conformitate-editoriala.md`, [C1] si [C3].
    (b) providerul exista, s-au incercat apeluri si TOATE au esuat (model retras -> 404,
        cheie/quota moarta).
    """
    if provider is None:
        return True
    return provider.calls > 0 and provider.failures >= provider.calls


def cauza_amanarii(ai_calls: int, ai_budget: int, upgrade_reserve: int) -> str:
    """Eticheta cauzei, DEDUSA din cifre — raportul nu mai are voie s-o afirme.

    Plafonul comparat e `ai_budget - upgrade_reserve`, NU `ai_budget`: `process_new` primeste
    doar diferenta (`budget - reserve` la apel), deci cand rezerva e > 0 apelurile nu pot
    atinge niciodata totalul. O comparatie cu totalul ar raporta „buget NEepuizat" exact cand
    bugetul pentru iteme noi chiar s-a terminat — aceeasi eticheta falsa, in cealalta directie.

    Prins la reverificare, nu la scriere: pe cele 6 build-uri citite pe 2026-08-16 rezerva era
    0, deci greseala nu se vedea in date. Functie separata, nu conditie inline intr-un `print`,
    tocmai ca sa poata fi testata — lectia contorului de alaturi, invatata a doua oara.
    """
    plafon = ai_budget - upgrade_reserve
    if ai_calls >= plafon:
        return "buget AI epuizat"
    return f"buget NEepuizat ({ai_calls}/{plafon}) — alta cauza"


# Unde a ajuns fiecare item nou în `process_new` (url-uri), ca amânările să se poată despărți
# pe cauze. Pe rulările din 22–23.10, „altă cauză" a fost 87–112 de iteme, iar o probă locală
# reală (24.10) a arătat 0 pierderi în loturile B și 29 de amânări tot „din altă cauză" —
# deci cifra trebuie defalcată, nu ghicită.
_COMPOZITIE: dict = {}


def motive_amanare(new_items: list, handled: set) -> dict:
    """Itemele amânate (aceeași mulțime ca `numara_amanate`), pe locul în care au rămas:
    `sinteza_amanata` (membru al unui cluster C fără sinteză în rularea asta), `b_neiesit`
    (lot B neajuns la buget sau pierdut în lot — vezi `model_b`), `oficial_sarit`,
    `nerepartizat` (n-ar trebui să existe; dacă apare, e un drum necunoscut)."""
    respinse = {i["url"] for i in itemele_fara_substanta(new_items)}
    out: dict = {}
    for i in new_items:
        u = i["url"]
        if u in handled or u in respinse:
            continue
        if u in _COMPOZITIE.get("sinteza", ()):
            k = "sinteza_amanata"
        elif u in _COMPOZITIE.get("b", ()):
            k = "b_neiesit"
        elif u in _COMPOZITIE.get("oficial", ()):
            k = "oficial_sarit"
        else:
            k = "nerepartizat"
        out[k] = out.get(k, 0) + 1
    return out


def numara_amanate(new_items: list, handled: set) -> int:
    """Cate iteme noi chiar se INTORC la rularea urmatoare.

    Functie separata ca sa poata fi testata direct: cat timp contorul statea inline in `run()`,
    orice test al lui trebuia sa-i reimplementeze formula, deci verifica o copie contra unei
    copii si trecea si cu contorul stricat (masurat prin mutatie, 2026-08-16).

    Itemele fara substanta NU intra la socoteala: sunt respinse inainte de clustering si de
    buget, deci nu se amana — revin la fiecare rulare si sunt respinse din nou.
    """
    respinse = {i["url"] for i in itemele_fara_substanta(new_items)}
    return sum(1 for i in new_items if i["url"] not in handled and i["url"] not in respinse)


def process_new(new_items: list, provider, budget: int, existing: list | None = None,
                dry_run: bool = False) -> tuple[list, set, int]:
    """Returneaza (articole_procesate, url_uri_inglobate_in_cluster_C, apeluri_AI_folosite).

    `budget` = numarul de APELURI AI (free-tier are limita). Model B se proceseaza in
    LOTURI de config.BATCH_SIZE (1 apel/lot) -> de ~BATCH_SIZE ori mai putine requesturi.
    Clusterele C (1 apel fiecare) au prioritate. Ce nu intra in buget e reluat la rularea urmatoare.

    Clustering CROSS-RUN: itemele noi se grupeaza IMPREUNA cu stirile B recente din
    state (`existing`) -- doua surse care relateaza acelasi eveniment la ~20-30 min
    distanta cad in rulari diferite si altfel ar aparea ca stiri duplicate separate.
    Doar clusterele atinse de items NOI consuma AI; stirea B absorbita e inlocuita de
    sinteza C (prin `folded` + inlocuirea pe URL in run()).

    Sursele oficiale (pl_/cj_/pr_) sunt procesate determinist, fara AI budget.
    """
    used = 0
    official = [i for i in new_items if str(i.get("source", "")).startswith(OFFICIAL_PREFIXES)]
    new_items = [i for i in new_items if i not in official]

    # Itemele fara substanta nu ajung la AI. Se opresc AICI, inainte de clustering si inainte de
    # buget, din doua motive: (1) nu exista nimic de sintetizat, deci apelul ar produce o
    # parafraza a titlului — vezi `specs/sinteza-fara-substanta.md`; (2) bugetul e ~10 apeluri pe
    # rulare si era ars pe ele. Sursele oficiale sunt deja scoase mai sus si nu sunt atinse.
    # `src_extra` lipseste doar pe iteme construite in teste vechi; acolo nu presupunem nimic.
    fara_substanta = itemele_fara_substanta(new_items)
    if fara_substanta:
        surse = sorted({str(i.get("source")) for i in fara_substanta})
        print(f">> Fara substanta (sub {config.MIN_SUBSTANTA_CUVINTE} cuvinte peste titlu), "
              f"NEtrimise la AI: {len(fara_substanta)} iteme din {len(surse)} surse: "
              f"{', '.join(surse)}")
        new_items = [i for i in new_items if i not in fara_substanta]
    new_urls = {i["url"] for i in new_items}
    # Candidatii cross-run sunt TOATE stirile recente din stare, nu doar cele model B.
    # Filtrul `model == "B"` de aici insemna ca o sinteza deja publicata nu putea absorbi o
    # stire noua despre acelasi eveniment: se forma un cluster nou si se publica A DOUA sinteza
    # langa prima. Masurat pe arhiva de 7443 articole (2026-08-05): din 623 de perechi duplicate
    # (aceeasi rubrica, <=6h, Jaccard>=0.5), 328 — 53% — contin o sinteza C, si TOATE trec
    # pragul `_strict_match`, deci s-ar fi unit daca ar fi fost eligibile. Decizia IZZ-0151:
    # sinteza se ACTUALIZEAZA, la acelasi slug. Pragul de potrivire NU se atinge; se schimba
    # doar cine e eligibil, deci profilul de over-merge ramane cel deja calibrat.
    recent_publicate = [a for a in (existing or []) if a.get("url") not in new_urls]

    groups = cluster.cluster(new_items)
    groups = cluster.attach_recent(groups, recent_publicate)
    clustered = {a["url"] for g in groups for a in g}
    processed, folded = [], set()

    syn = [g for g in groups if len(g) > 1 and cluster.is_synthesis_candidate(g)
           and any(a["url"] in new_urls for a in g)]
    singles = [it for g in groups if g not in syn for it in g if it["url"] in new_urls]
    singles += [it for it in new_items if it["url"] not in clustered]

    # ORDINEA in care se consuma bugetul. Implicit era ordinea din config.SOURCES
    # (fetch.py o pastreaza deliberat), dar bugetul se satureaza la fiecare rulare —
    # ~250 de iteme noi pentru ~10 apeluri — deci pozitia in config decidea ce se
    # publica: sursele din capul listei mereu, cele de la coada niciodata. Doua
    # criterii neutre, calculabile fara AI: coroborarea (domenii distincte) si
    # prospetimea. Vezi specs/ai-budget-ordering.md.
    _COMPOZITIE.clear()
    _COMPOZITIE.update(sinteza={a["url"] for g in syn for a in g if a["url"] in new_urls},
                       b={a["url"] for a in singles},
                       oficial={a["url"] for a in official})
    syn.sort(key=_cluster_rank, reverse=True)
    # Regruparea post-AI (cluster.regrupeaza_publicate): articole deja publicate despre acelasi
    # eveniment, pe care gruparea pre-AI le-a ratat. DUPA clusterele noi, ca stirile noi sa-si
    # pastreze prioritatea la buget, si plafonate.
    regrupate = cluster.regrupeaza_publicate([a for a in recent_publicate if a["url"] not in clustered])
    regrupate.sort(key=_cluster_rank, reverse=True)
    gasite = len(regrupate)
    regrupate = regrupate[:cluster.REGRUPARE_MAX_PE_RULARE]
    if regrupate:
        print(f">> Regrupare post-AI: {len(regrupate)} din {gasite} grupuri din articole deja publicate "
              f"({sum(len(g) for g in regrupate)} articole)")
    syn += regrupate
    singles.sort(key=lambda a: (a.get("published") or "", _tie(a.get("url", ""))), reverse=True)

    # E0 — materia primă pe clusterele selectate (plan-paradigma-izz.md §3): text integral
    # cu validator anti-paywall/consent, 3,5 s/URL prin `fetch._deschide`, SHA-256 + ancore
    # în data/deep_meta.json (prune la TTL). Fundal, fără UI, fără apeluri AI: propozițiile
    # S1.1 le consumă sinteza dialectică (E2), driftul pe ancore îl consumă E1.
    # IZZ_FETCH_DEEP=0 oprește etapa (testele îl setează din conftest — proces_new e chemat
    # direct de suite, iar un cârlig care ar face rețea și ar scrie stare în teste ar strica
    # izolarea suitei; în producție și la --dry-run rămâne implicit PORNIT).
    if os.environ.get("IZZ_FETCH_DEEP", "1") != "0":
        fetch_deep.fetch_deep(syn, persist=not dry_run)
    dialectic.reset_stats()
    reset_stats_b()

    # clusterele C intai, in LOTURI (1 apel per CLUSTER_BATCH_SIZE clustere, nu per cluster).
    # MASURAT 2026-08-16: cate un apel per cluster epuiza bugetul la 17-18 clustere/rulare,
    # lasand 0 apeluri pentru model B -- amanate a crescut monoton 0->84->152->220 in 8 ore.
    # Vezi config.CLUSTER_BATCH_SIZE si process.py:process_clusters_batch.
    # textul BRUT al sursei per URL, pentru garda de diacritice. La rep-ul C, textul sursei
    # e al grupului (rep-ul insusi poate sa vina dintr-un articol deja procesat, caruia i s-au
    # sters `original_title`/`description` la salvare) — se strange aici, cat timp grupul e viu.
    surse_brute: dict[str, str] = {}

    cbs = config.CLUSTER_BATCH_SIZE if provider else (len(syn) or 1)
    # Loturi fără clustere vecine (același subiect, sub-unit la clustering): în același lot,
    # modelul citează propozițiile unuia în celălalt, iar E2 le respinge ca străine.
    def _accepta(g, rep):
        processed.append(rep)
        surse_brute[rep.get("url") or ""] = diacritice.text_grup(g)
        if not rep.get("skip"):
            # adresele celor absorbiti raman pe reprezentant; randarea le redirecteaza
            rep["redirect_de_la"] = redirectari.cai_absorbite(g)
            folded.update(a["url"] for a in g if a["url"] != rep["url"])

    de_reluat: list = []                       # (grup, motiv, titlu respins) — vezi mai jos
    incercate: set = set()                     # id(grup) pentru care s-a facut efectiv un apel
    apel_cazut: set = set()                    # id(grup) al carui apel a picat tehnic (429, timeout)
    for chunk in dialectic.loturi(syn, cbs):
        if used >= budget:
            break  # restul clusterelor -> reluate la rularea urmatoare
        motive: list = []
        reps = process_clusters_batch(chunk, provider, motive=motive)
        used += 1
        incercate.update(id(g) for g in chunk)
        for g, rep, motiv in zip(chunk, reps, motive or [None] * len(chunk)):
            if rep is None:
                if motiv and motiv[0] == "apel_esuat":
                    apel_cazut.add(id(g))
                # esec/nemapat -> cluster amanat; membrii raman nefolded si se reiau data viitoare
                if provider is not None and motiv and motiv[0] in MOTIVE_REINCERCABILE:
                    de_reluat.append((g, motiv[0], motiv[1]))
                continue
            _accepta(g, rep)

    # model B in LOTURI (1 apel per BATCH_SIZE articole)
    bs = config.BATCH_SIZE if provider else (len(singles) or 1)
    for i in range(0, len(singles), bs):
        if used >= budget:
            break  # restul loturilor -> reluate la rularea urmatoare
        processed.extend(process_batch(singles[i:i + bs], provider))
        used += 1

    # A doua incercare, in ACEEASI rulare, pentru clusterele amanate din cauza raspunsului
    # modelului (obiect lipsa din lot, titlu transcris sau deformat) — doar din bugetul ramas
    # dupa B, deci nu ia nimic din ce s-ar fi publicat sigur, si cu UN apel lasat deoparte
    # pentru reparatia de diacritice de mai jos (§7). Masurat pe rularea CI din 24.10.2026:
    # 14 din 43 de clustere amanate, din care 11 pentru motivele astea (titlu copiat 6,
    # nemapat 5); un cluster amanat revine identic peste ~4 h, iar modelul, la temperatura
    # 0,2, tinde sa scrie acelasi titlu — de aceea titlul respins intra in prompt, numit.
    if de_reluat:
        dupa_grup = {id(g): (m, t) for g, m, t in de_reluat}
        recuperate: list = []
        with dialectic.a_doua_incercare():
            for chunk in dialectic.loturi([g for g, _, _ in de_reluat], cbs):
                if used >= budget - 1:
                    break
                respinse = {i: dupa_grup[id(g)] for i, g in enumerate(chunk)
                            if dupa_grup[id(g)][1]}
                motive2: list = []
                reps = process_clusters_batch(chunk, provider, respinse=respinse,
                                              motive=motive2)
                used += 1
                dialectic.numara("reincercate", len(chunk))
                for g, rep, m2 in zip(chunk, reps, motive2 or [None] * len(chunk)):
                    if rep is not None:
                        recuperate.append(dupa_grup[id(g)][0])
                        _accepta(g, rep)
                    elif m2 and m2[1] and (m2[1].casefold()
                                           == (dupa_grup[id(g)][1] or "").casefold()):
                        # modelul a ignorat nota: același titlu, scris din nou
                        dialectic.numara("reincercare_titlu_identic")
        # in afara contextului: se scade din amanarea PRIMEI incercari, care nu mai pleaca
        # la rularea urmatoare (sub context, cheia ar fi primit prefixul `reincercare_`)
        for motiv in recuperate:
            dialectic.numara(f"amanate_{motiv}", -1)
        if recuperate:
            dialectic.numara("recuperate_la_reincercare", len(recuperate))

    # Un grup regrupat care a primit apel si n-a devenit sinteza nu se reia la nesfarsit: membrii
    # (articole deja in stare) poarta semnatura esecului pana cand grupul se schimba (Argon).
    for g in regrupate:
        if (provider is not None and id(g) in incercate and id(g) not in apel_cazut
                and not any(a["url"] in folded for a in g)):
            cluster.marcheaza_esec_regrupare(g)
            dialectic.numara("regrupare_esuata")

    # Diacriticele pierdute la reformulare: se MASOARA pe fiecare rulare si se repara cu UN
    # singur apel-lot suplimentar, consumat din buget (de aceea `used += 1`). Anunturile
    # oficiale nu trec prin AI, deci nu au ce pierde. Ce nu se repara ramane publicat, dar
    # numarat — un provider care pierde diacriticele in masa nu are voie sa goleasca site-ul.
    perechi_diacritice = []
    for a in processed:
        if a.get("processed_by") == "official":
            continue
        sursa = surse_brute.get(a.get("url") or "") or diacritice.text_sursa(a)
        if sursa and (a.get("title") or ""):
            diacritice.noteaza_verificate(1)
            if diacritice.articolul_a_pierdut_diacriticele(sursa, a):
                perechi_diacritice.append((a, sursa))
    diacritice.noteaza_semnalate(len(perechi_diacritice))
    if perechi_diacritice and used < budget:
        reparate = repara_diacritice(perechi_diacritice, provider)
        used += 1
        diacritice.noteaza_reparate(reparate)

    if official:
        processed.extend(process_official(official))

    return processed, folded, used


def upgradable(articles: list) -> list:
    """Articolele pe care `upgrade_fallbacks` chiar le-ar reprocesa, in ordinea lor.

    Predicat SINGUR, folosit si de `upgrade_fallbacks` si de `ai_reserve`. Scris o data
    dinadins: rezerva de buget e utila doar daca numara exact ce va consuma upgrade-ul.
    Doua copii ale conditiei ar putea sa se departeze fara ca nimic sa para stricat —
    rezerva ar tine deoparte apeluri pentru o coada care nu exista, exact defectul reparat
    aici, doar ca mai greu de vazut."""
    return [a for a in articles
            if a.get("model") == "B" and a.get("original_title") and (
                a.get("processed_by") == "fallback"
                or a.get("prompt_version") != config.PROMPT_VERSION)]


FARA_BUGET = 10 ** 9


def buget_apeluri_ai(provider) -> int:
    """Cate apeluri AI are voie sa cheltuiasca rularea asta.

    INAINTE: `MAX_AI_CALLS_PER_RUN` era o cifra globala, deci cei trei provideri gratuiti ai
    unei cascade (Gemini + Groq + Cerebras) imparteau ACEEASI 40 de apeluri. Adaugarea unui
    provider nou adauga rezilienta — cand primul da 429, al doilea preia — dar nu si
    capacitate. Bugetul e saturat la fiecare rulare (`specs/ai-budget-ordering.md`: „ce
    ajunge la coada e infometat"), deci rezilienta fara capacitate nu rezolva problema.

    ACUM: cu `AI_CALLS_PER_PROVIDER` setat, bugetul e cota pe provider × numarul de cote
    disponibile (`provider.numar_provideri()`). Fiecare provider free are plafon propriu —
    Gemini RPD/TPM, Cerebras 1M tokeni/zi, Groq rate-limit (`ai_gateway/registry.yaml`),
    niciunul nu factureaza depasirea, deci insumarea lor e gratuita prin constructie.

    Fara `AI_CALLS_PER_PROVIDER` comportamentul e IDENTIC cu cel vechi (o cifra globala),
    ca activarea sa fie explicita si reversibila din mediu, nu din cod.

    Fara provider (nicio cheie, nici Ollama) bugetul ramane nelimitat ca inainte: apelurile
    cad oricum pe fallback-ul determinist, care nu costa nimic si nu are cota.
    """
    if provider is None:
        return FARA_BUGET
    per_provider = os.getenv("AI_CALLS_PER_PROVIDER", "").strip()
    if not per_provider:
        return int(os.getenv("MAX_AI_CALLS_PER_RUN", "12"))
    return int(per_provider) * max(1, provider.numar_provideri())


def ai_reserve(existing: list, budget: int) -> int:
    """Cate apeluri se tin deoparte din buget pentru `upgrade_fallbacks`.

    MASURAT 2026-08-03, pe trei rulari `build.yml` consecutive: `MAX_AI_CALLS_PER_RUN=18`
    si `UPGRADE_RESERVE=8` dadeau lui `process_new` doar 10 apeluri, iar rezerva de 8 nu se
    cheltuia NICIODATA (`ai_calls 10` in toate trei) — pentru ca starea nu contine niciun
    articol eligibil: 0 fallback-uri, 0 pe versiune veche de prompt, iar cele 233 de articole
    oficiale n-au `original_title`, deci nu califica prin constructie. In acelasi timp
    rularile amanau 20 / 27 / 127 de iteme noi din lipsa de buget. 44% din buget tinut pentru
    o coada goala.

    Rezerva NU e gresita prin design: un bump de `PROMPT_VERSION` face ~1100 de articole
    eligibile deodata, si atunci exact ea impiedica infometarea upgrade-urilor de catre
    fluxul continuu de stiri noi. Era gresita neconditionat. Acum e plafonata de cati sunt.

    Se numara pe `existing`, adica starea DINAINTE de procesare. Un articol care cade pe
    fallback chiar in rularea asta nu e numarat — dar daca a cazut, providerul tocmai a
    esuat, deci upgrade-ul lui ar esua si el; se ridica la rularea urmatoare, cand e in stare."""
    want = int(os.getenv("UPGRADE_RESERVE", "3"))
    return max(0, min(want, budget, len(upgradable(existing))))


def upgrade_fallbacks(articles: list, provider, remaining: int) -> int:
    """Reprocesează cu AI articolele B invechite, in limita bugetului ramas:
    - cele ramase pe fallback (quota), SI
    - cele procesate cu o versiune veche a regulilor (prompt_version != curent).
    Le modifica pe loc. Returneaza upgrade-urile reusite. (C nu se reproceseaza — nu avem grupul.)
    Pe primul esec AI (quota/eroare) se opreste runda, ca sa nu lovim un API indisponibil.
    """
    if not provider or remaining <= 0:
        return 0
    used = 0
    for a in upgradable(articles):
        if used >= remaining:
            break
        if process_single(a, provider) is None:
            break  # AI indisponibil -> oprim upgrade-ul; fallback-urile raman pentru data viitoare
        used += 1
    return used


def _claude_validate(stats: dict, processed_new: list) -> dict | None:
    """Optionally validate a batch with the locally authenticated Claude Code CLI.

    Default is ``off`` so existing CI and legacy runs remain unchanged.  ``report`` records
    the verdict without blocking publication; ``required`` blocks save/render unless Claude
    Code returns an explicit approval.  The manifest contains only workflow metadata and a
    bounded article sample, never environment variables or provider secrets.
    """
    mode = os.getenv("CLAUDE_CODE_VALIDATE", "off").strip().lower()
    if mode in {"", "0", "false", "off", "no"}:
        return None
    if mode not in {"report", "required"}:
        raise ValueError("CLAUDE_CODE_VALIDATE trebuie să fie off, report sau required")
    manifest = {
        "stats": stats,
        "processed_sample": [
            {
                "url": a.get("url"),
                "source": a.get("source"),
                "source_name": a.get("source_name"),
                "original_title": a.get("original_title"),
                "title": a.get("title"),
                "teaser": (a.get("teaser") or "")[:600],
                "synthesis": (a.get("synthesis") or "")[:800],
                "category": a.get("category"),
                "model": a.get("model"),
            }
            for a in processed_new[:12]
        ],
        "policy": {"read_only": True, "no_secrets": True, "publication_guard": True},
    }
    result = ClaudeCodeValidator().validate_batch(manifest)
    verdict = {
        "status": result.status,
        "verdict": result.verdict,
        "issues": list(result.issues),
        "next_action": result.next_action,
        "evidence": list(result.evidence),
    }
    stats["claude_validation"] = verdict
    print(f">> Claude Code validator: {result.status}/{result.verdict}")
    if result.issues:
        print(f"   Probleme raportate: {len(result.issues)}")
        for issue in result.issues:
            print(f"      - {issue}")
    if result.evidence:
        print("   Dovezi:")
        for evidence in result.evidence:
            print(f"      - {evidence}")
    if mode == "required" and not result.accepted:
        raise RuntimeError(
            "Claude Code nu a aprobat batchul; publicarea a fost blocată: "
            + (result.next_action or result.status)
        )
    return verdict


def render_only() -> dict:
    """Doar randeaza starea deja salvata (data/articles.json) -> output/.

    Folosit de Cloudflare Pages: build rapid, fara fetch/AI/quota. Munca grea
    (fetch + AI + commit state) o face GitHub Actions; commit-ul declanseaza acest render.
    """
    _utf8_stdout()
    from . import render
    articles = state.load()
    mod = moderation.load()
    visible = moderation.apply(articles, mod)
    render.build(visible, mod)
    print(f">> Render-only: {len(visible)} articole din state -> output/")
    return {"rendered": len(visible)}


def run(dry_run: bool = False) -> dict:
    _utf8_stdout()
    raw, dead = fetch.fetch_all()
    existing = state.load()
    # Frecventa titlurilor intregului corpus, pentru garda `cuvant_deformat_sursa`
    # (raport-only, cazul „Transtrictica"): fara ea, forma rara nu se poate deosebi de
    # transliterarile legitime si verificarea ar coplesi jurnalul advisory.
    raport_copiere.configureaza_frecventa(existing)
    known = {a.get("url") for a in existing}
    # Dedup si INTRE itemele proaspete, nu doar fata de stare. Doua feeduri ale aceluiasi site
    # se suprapun — `digi24` (RSS general) le contine si pe cele din `extern`
    # (`digi24.ro/rss/stiri/externe`) — iar o comparatie facuta doar cu `known` lasa ambele
    # exemplare sa treaca: fiecare primeste un apel AI, un titlu propriu si un slug propriu,
    # deci aceeasi stire ajunge de doua ori pe site. Masurat pe starea din 2026-08-07
    # (2766 articole): 57 de perechi, 56 cu slug-uri diferite, adica doua pagini.
    #
    # `state.merge()` promite dedup pe URL si e pe dict, deci imuna prin constructie — dar nu e
    # chemata nicaieri in productie (singurul apelant e tests/test_state.py). De aceea testul
    # ei trecea in timp ce calea reala nu deduplica; a se citi ca avertisment, nu ca alternativa.
    #
    # Castiga PRIMUL, deci ordinea din `config.SOURCES` decide care exemplar supravietuieste:
    # `fetch_all` pastreaza ordinea aia dinadins (vezi invariantul 1 din docstring-ul ei).
    # Regula e controlabila de proprietar mutand sursa in config, nu un accident de dictionar.
    new_items, vazute, exemplare_duplicate = [], set(), 0
    for i in raw:
        url = i["url"]
        if url in known:
            continue                      # deja in stare — garda veche, neatinsa
        if url in vazute:
            exemplare_duplicate += 1      # al doilea feed care aduce aceeasi stire
            continue
        vazute.add(url)
        new_items.append(i)
    # Official feeds carry months-old entries, so most "new" items are already past the TTL
    # when read. Without this they burn AI budget and are deleted by the trailing expire()
    # in the SAME run — and worse, process_cluster picks the OLDEST member as representative,
    # so a stale item can absorb a FRESH article and take it down with it when it expires.
    # Same expire() as below, so the two cutoffs cannot drift. Undated items stay: _parse_iso
    # falls back to now(). Measurements are in the PR #108 description, not here — they age.
    fresh_items = state.expire(new_items)
    stale_skipped = len(new_items) - len(fresh_items)
    new_items = fresh_items

    # Ce s-a aruncat la INGESTIE, inainte ca pipeline-ul sa vada itemele. Restul raportului
    # numara ce se pierde DUPA fetch; asta era singura etapa fara cifra, si e invizibila prin
    # constructie — un item sarit nu apare pe site, nu apare in `articles.json`, nu apare in
    # log. Sect. 7 PRESCRIE saritul („SARE itemul"), deci contorul nu schimba comportamentul:
    # il face numarabil. Cifra pe „garda de continut ostil" e cea care merita urmarita in timp.
    pierderi = fetch.pierderi_ingestie()
    if pierderi:
        total = sum(pierderi.values())
        print(f">> Sarite la ingestie: {total} intrari brute")
        for motiv, n in sorted(pierderi.items(), key=lambda kv: -kv[1]):
            print(f"     {n:>5}  {motiv}")

    provider = get_provider()
    provider_name = provider.name if provider else "fallback (fara cheie/SDK AI)"
    diacritice.goleste()          # contoarele gardei: per rulare, nu per proces

    budget = buget_apeluri_ai(provider)
    # rezerva apeluri garantate pentru upgrade-ul fallback-urilor vechi, ca sa nu fie
    # infometate cand exista mereu articole noi (umplerea initiala) -- dar DOAR cat exista
    # de upgradat. Vezi `ai_reserve`: neplafonata, tinea 8 din 18 apeluri pentru o coada goala.
    pending_upgrades = len(upgradable(existing)) if provider else 0
    reserve = ai_reserve(existing, budget) if provider else 0
    processed_new, folded, used = process_new(new_items, provider, budget - reserve,
                                              existing=existing, dry_run=dry_run)
    # Garda de diacritice scrie o linie DOAR cand a gasit ceva (altfel ar fi zgomot in log).
    linie_diacritice = diacritice.raport()
    if linie_diacritice:
        print(linie_diacritice)
    # Cate iteme noi n-au primit AI in rularea asta. Nu se salveaza in state, deci revin
    # „noi” la rularea urmatoare — masura reala a presiunii pe buget, invizibila pana acum:
    # raportul spunea cate articole au IESIT, niciodata cate au fost lasate afara.
    handled = {a.get("url") for a in processed_new} | folded
    # `deferred` numara doar ce se poate INTOARCE. Itemele fara substanta sunt respinse
    # DEFINITIV, inainte de clustering si inainte de buget, deci nu se „amana": revin la
    # fiecare rulare si sunt respinse din nou, la nesfarsit.
    #
    # Masurat pe 6 build-uri reale (2026-08-16, `gh run view --log`): in cele doua rulari in
    # care bugetul NU s-a epuizat (11/18 si 15/18 apeluri folosite), `deferred` era EXACT
    # numarul de iteme fara substanta — 27 din 27, 28 din 28. Zero presiune reala pe buget,
    # raportata ca „buget AI epuizat". Pe rularile in care bugetul chiar s-a terminat,
    # presiunea reala era 107-29=78 si 254-30=224. Cifra veche amesteca doua marimi opuse,
    # iar decizia „merita batching pentru Model C?" se ia tocmai pe ea.
    respinse_substanta = {i["url"] for i in itemele_fara_substanta(new_items)}
    amanare = motive_amanare(new_items, handled)
    if not dry_run:
        jurnal_triage.inregistreaza(pierderi, respinse_substanta, stale_skipped,
                                    sinteze={**dialectic.stats(),
                                             **{f"b_{k}": v for k, v in stats_b().items()},
                                             **{f"oprire_{k}": v for k, v
                                                in gemini_prov.MOTIVE_OPRIRE.items()},
                                             **{f"amanare_{k}": v for k, v
                                                in amanare.items()}})
    deferred = numara_amanate(new_items, handled)
    processed_new = [a for a in processed_new if not a.get("skip")]
    # PLAN UNIFICAT #1: prag de blocare/DEFER. Itemele cu incalcari deterministe de
    # grounding (citate inventate, cifre straine, propozitii copiate, titluri transcrise)
    # NU se publica in rularea asta, dar nu blocheaza intregul release: se amana si revin
    # ca iteme noi la rularea urmatoare, la fel ca amanarile pe 429. Raportul gate pastreaza
    # doar dovada pentru ce se publica; gate-ul de dupa commit ramane fail-closed ca plasa.
    # Coperte din datele evenimentului (felia meteo, 2026-09-05): DOAR articolele care au
    # trecut gate-ul de grounding, fail-safe per articol — fara date, coperta ramane cea de azi.
    n_event = eventdata.attach(processed_new)
    if n_event:
        print(f">> Coperte din date: {n_event} prognoze atasate articolelor noi")
    # inlocuire pe URL: un rep C poate purta URL-ul unei stiri B existente pe care a absorbit-o
    rep_urls = {a.get("url") for a in processed_new}
    combined = [a for a in existing
                if a.get("url") not in folded and a.get("url") not in rep_urls] + processed_new

    # §7: titlu care e DOAR o data calendaristica nu se publica (ex. CJ Giurgiu 27.08.2026).
    # Aplicat pe starea INTREAGA, nu doar pe itemele noi — altfel cele deja publicate ar
    # ramane pe site pana la expirarea TTL-ului.
    combined, titluri_data = fara_titluri_data(combined)
    if titluri_data:
        print(f"Sarite ca avand drept titlu doar o data calendaristica: {len(titluri_data)}")

    # Instantanee pentru ce urmeaza a fi upgrade-uit pe loc: daca sinteza noua iese
    # blocata de grounding, restauram versiunea veche (deja publica si conforma).
    instantanee_upgrades = {(a.get("original_link") or a.get("url") or ""): dict(a)
                            for a in upgradable(combined)}
    upgraded = upgrade_fallbacks(combined, provider, budget - used)
    combined = state.expire(combined)
    # PLAN UNIFICAT #1: defer-ul ruleaza DUPA TOTA procesarea AI (inclusiv upgrade-urile),
    # fiindca fiecare pas AI scrie randuri in dovada gate. Asezat mai devreme, rândurile
    # scrise de upgrade-uri apreau dupã curatãre si gate bloca tot release-ul (prins
    # 2026-09-06: articolul Ghimbav, upgrade-uit si re-blocat la fiecare rulare).
    gate_cale = os.environ.get("IZZ_RAPORT_COPIERE_GATE", "").strip()
    if gate_cale:
        blocate = raport_copiere.url_uri_blocate(gate_cale)
        if blocate:
            noi = {a.get("url") for a in processed_new} | {a.get("original_link") for a in processed_new}
            combined, amanate_g, nerezolvate_g = raport_copiere.aplica_defer(
                combined, blocate, instantanee_upgrades, noi)
            scoase = raport_copiere.pastreaza_doar_curate(gate_cale)
            if amanate_g:
                print(f">> grounding defer: {amanate_g} sinteze cu incalcari deterministe NU se "
                      f"publica in rularea asta ({scoase} randuri scoase din dovada gate).")
            if nerezolvate_g:
                print(f">> grounding ATENTIE: {len(nerezolvate_g)} id-uri blocate fara versiune "
                      "veche de restaurat si fara statut de nou — raman in loc, verificat manual:")
                for x in nerezolvate_g[:5]:
                    print(f"     - {x}")

    mod = moderation.load()
    visible = moderation.apply(combined, mod)

    ai_down = cadere_ai(provider)

    stats = {
        "fetched": len(raw),
        "dead_sources": dead,
        "new": len(new_items),
        "stale_skipped": stale_skipped,
        # Cate exemplare in plus ale unei stiri deja vazute IN ACEEASI rulare au fost sarite.
        # Numarat separat de `stale_skipped` fiindca spune altceva: nu „feedul e vechi", ci
        # „doua surse din config aduc acelasi lucru" — semnal pentru portofoliul de surse.
        "exemplare_duplicate": exemplare_duplicate,
        "deferred": deferred,
        "deferred_cauze": amanare,
        "respinse_substanta": len(respinse_substanta),
        "model_B": sum(1 for a in processed_new if a.get("model") == "B"),
        "model_C": sum(1 for a in processed_new if a.get("model") == "C"),
        # Cate sinteze deja publicate s-au ACTUALIZAT in loc sa apara a doua oara (IZZ-0151).
        # `updated` e pus de `process_cluster` doar cand rep-ul e un membru deja publicat, iar
        # in `processed_new` nu intra decat ce s-a procesat ACUM — deci nu numara actualizari vechi.
        "sinteze_actualizate": sum(1 for a in processed_new if a.get("updated")),
        "total_known": len(combined),
        "visible_after_moderation": len(visible),
        "provider": provider_name,
        "upgraded_fallbacks": upgraded,
        "hold_important": mod.get("hold_important", False),
        "ai_down": ai_down,
        "ai_calls": provider.calls if provider else 0,
        "ai_budget": budget if provider else 0,
        # Cat s-a tinut deoparte pentru upgrade-uri si cati candidati existau. Fara ele,
        # „ai_calls 10" dintr-un log nu se poate citi fara sa incrucisezi doua variabile de
        # mediu cu starea — a costat o sesiune intreaga sa se observe ca rezerva era moarta.
        "upgrade_reserve": reserve,
        "upgradable": pending_upgrades,
        "ai_last_error": provider.last_error if provider else None,
        # Caderile providerului PRINCIPAL, cand cascada le-a acoperit. `ai_down` si
        # `ai_last_error` raman goale in cazul asta — corect, fiindca articolele chiar s-au
        # procesat — deci fara randul asta o cadere Gemini de zile intregi nu lasa nicio
        # urma in build.json. Gol cand nu exista cascada sau n-a cazut nimic (`IZZ-0282`).
        "ai_caderi_acoperite": (provider.caderi_pe_provider()
                                if hasattr(provider, "caderi_pe_provider") else {}),
        # E0 fetch_deep (plan-paradigma-izz.md §3): contorii materiei prime pe clusterele
        # selectate — FULL_TEXT vs RSS_FALLBACK plus marcajele SILENT_EDIT_DIRTY (E1).
        "deep": fetch_deep.stats(),
        # E2 (plan-paradigma-izz.md §3, §5): stările sintezelor dialectice și motivele
        # respingerii afirmațiilor — aici se calibrează SILENCE_REJECTION_THRESHOLD.
        "dialectic": dialectic.stats(),
        # de ce iese sau nu un articol B dintr-un lot (process.process_batch)
        "model_b": stats_b(),
        # finishReason-ul fiecărui răspuns Gemini (STOP = normal)
        "ai_oprire": dict(gemini_prov.MOTIVE_OPRIRE),
    }
    caderi = stats.get("ai_caderi_acoperite") or {}
    if caderi:
        detaliu = ", ".join(f"{nume}x{n}" for nume, n in sorted(caderi.items()))
        print(f">> Cascada a acoperit caderi ale providerului principal: {detaliu}")
    if upgraded:
        print(f">> Upgrade fallback -> AI: {upgraded} articole vechi reprocesate")

    # Poarta opțională Claude Code rulează înainte de save/render; în modul required,
    # orice verdict diferit de approve oprește publicarea și păstrează ultima stare bună.
    _claude_validate(stats, processed_new)
    _print_report(stats, processed_new, dry_run)

    if not dry_run:
        try:
            from . import render
        except ImportError:
            render = None
        if render is not None:
            # INAINTE de save, dinadins: slug-ul e permalink-ul public si trebuie sa intre in
            # stare, ca sa nu se recalculeze din titlu la fiecare randare. Titlul se schimba
            # dupa publicare (upgrade de PROMPT_VERSION, sinteza care absoarbe o stire noua —
            # IZZ-0151); slug-ul nu are voie. Vezi render.assign_slugs.
            # Pe tot corpusul salvat, nu doar pe vizibile: un articol tinut de moderare
            # isi pastreaza slugul cand revine, si nu il recalculeaza din titlu.
            render.assign_slugs(combined)
        state.save(combined)
        # E4: deciziile încheiate, confirmate de ≥2 origini, intră în memoria subiectelor
        # (12 luni, separată de fereastra TTL); corecțiile și retragerile o curăță.
        corrections = publication.load()
        mem = memorie.actualizeaza([a for a in processed_new if a.get("model") == "C"], mod, corrections=corrections)
        if mem["adaugate"] or mem["scoase"]:
            print(f">> memoria subiectelor: +{mem['adaugate']} / -{mem['scoase']} (total {mem['total']})")
        if render is not None:
            render.build(visible, mod)
            print(">> Randare completa in output/")
        else:
            print(">> render.py inca neimplementat (Faza 3) — sar peste randare.")
    return stats


def _print_report(stats: dict, processed_new: list, dry_run: bool):
    mode = "DRY-RUN (nu salvez)" if dry_run else "RULARE COMPLETA"
    print(f"\n=== IZZ.ro pipeline — {mode} ===")
    print(f"Provider AI: {stats['provider']}")
    print(f"Articole citite: {stats['fetched']} | noi: {stats['new']} | "
          f"B: {stats['model_B']} | C: {stats['model_C']}")
    if stats.get("sinteze_actualizate"):
        print(f"Sinteze actualizate la acelasi permalink (in loc de duplicat): "
              f"{stats['sinteze_actualizate']}")
    if stats.get("stale_skipped"):
        print(f"Sarite ca deja expirate la citire: {stats['stale_skipped']} "
              f"(peste TTL de {config.ARTICLE_TTL_DAYS} zile — ar fi fost sterse in aceeasi rulare)")
    if stats.get("exemplare_duplicate"):
        print(f"Exemplare duplicate sarite: {stats['exemplare_duplicate']} "
              "(aceeasi stire adusa de doua surse in aceeasi rulare)")
    if stats.get("ai_budget"):
        print(f"Buget AI: {stats['ai_budget']} apeluri | pentru iteme noi: "
              f"{stats['ai_budget'] - stats['upgrade_reserve']} | rezervat upgrade: "
              f"{stats['upgrade_reserve']} din {stats['upgradable']} eligibile | "
              f"folosite: {stats['ai_calls']}")
    if stats.get("deferred"):
        cauza = cauza_amanarii(stats["ai_calls"], stats.get("ai_budget", 0),
                               stats.get("upgrade_reserve", 0))
        print(f"Amanate ({cauza}): {stats['deferred']} din {stats['new']} "
              f"— revin la rularea urmatoare, apeluri folosite: {stats['ai_calls']}")
        if stats.get("deferred_cauze"):
            print("   pe locul in care au ramas: " + ", ".join(
                f"{k} {v}" for k, v in sorted(stats["deferred_cauze"].items())))
    oprire = {k: v for k, v in (stats.get("ai_oprire") or {}).items() if k != "STOP"}
    if oprire:
        print("Raspunsuri AI oprite altfel decat normal: "
              + ", ".join(f"{k} {v}" for k, v in sorted(oprire.items())))
    # Sintezele C pe stări, amânări și reîncercare — în log, nu doar în jurnalul de triaj, ca
    # o rulare CI (sau un dry-run) să arate direct cât a recuperat a doua încercare.
    sin = {k: v for k, v in (stats.get("dialectic") or {}).items()
           if v and k.startswith(("stare_", "amanate_", "reincercare_", "reincercate",
                                  "recuperate_"))}
    if sin:
        print("Sinteze C: " + ", ".join(f"{k} {v}" for k, v in sorted(sin.items())))
    pierderi_b = {k: v for k, v in (stats.get("model_b") or {}).items() if k != "publicate"}
    if pierderi_b:
        print("Model B, ce n-a iesit din loturi: "
              + ", ".join(f"{k} {v}" for k, v in sorted(pierderi_b.items())))
    if stats.get("respinse_substanta"):
        print(f"Respinse DEFINITIV (fara substanta): {stats['respinse_substanta']} "
              "— nu revin, sunt respinse din nou la fiecare rulare; nu se numara ca amanate")
    print(f"Total cunoscute (dupa expirare): {stats['total_known']} | "
          f"vizibile dupa moderare: {stats['visible_after_moderation']}")
    if stats["hold_important"]:
        print("hold_important=true -> sintezele C sunt RETINUTE de moderation.apply pana le "
              "aprobi in lista `approved` din moderation.yaml (lista celor retinute, mai sus).")
    if stats.get("ai_down"):
        print("\n" + "=" * 64)
        print(f"!! AI DOWN — toate cele {stats.get('ai_calls', 0)} apeluri AI au esuat. "
              "NIMIC nou publicat.")
        print(f"   Ultima eroare: {stats.get('ai_last_error')}")
        print("   Cauze probabile: model retras (404), cheie invalida sau quota epuizata.")
        print("   Verifica GEMINI_MODEL / GEMINI_API_KEY. Site-ul ramane pe ultima stare buna.")
        print("=" * 64)
    if stats["dead_sources"]:
        print("\n!! Surse RSS care NU au raspuns (de verificat URL-ul in config.py):")
        for d in stats["dead_sources"]:
            print(f"   - {d}")
    print("\n--- Mostra articole noi procesate ---")
    for a in processed_new[:12]:
        body = a.get("teaser") if a.get("model") == "B" else a.get("synthesis")
        wc = len((body or "").split())
        print(f"[{a.get('model')}] ({a.get('source_name')}) {a.get('title')}")
        print(f"      {body}  [{wc} cuvinte]")
        if a.get("model") == "C":
            print(f"      surse: {', '.join(s['name'] for s in a.get('sources', []))}")


def main():
    parser = argparse.ArgumentParser(description="IZZ.ro static site generator")
    parser.add_argument("--dry-run", action="store_true",
                        help="ruleaza pipeline-ul fara a salva starea sau a randa")
    parser.add_argument("--render-only", action="store_true",
                        help="doar randeaza starea salvata (pentru Cloudflare: fara fetch/AI)")
    args = parser.parse_args()

    # Dead man's switch pentru garda de continut (LECTII L5). O garda stricata nu se plange
    # singura: ar lasa pur si simplu warez-ul sa treaca, exact ca pe 8-9 aug 2026. Autotestul
    # ruleaza corpusul REAL de atac la fiecare pornire si arunca daca garda nu mai prinde,
    # inainte de orice fetch sau randare. Exceptia iese cu cod non-zero -> pasul de CI devine
    # rosu, commit-ul e sarit, Cloudflare NU redeployeaza (aceeasi proprietate ca mai jos).
    print(f">> garda de continut: autotest OK ({guard.autotest()} cazuri)")

    if args.render_only:
        render_only()
    else:
        stats = run(dry_run=args.dry_run)
        # Cadere AI sistemica -> exit non-zero: in CI (build.yml) pasul pipeline nu e
        # continue-on-error, deci jobul devine ROSU (owner notificat) si pasul de commit
        # e sarit -> Cloudflare NU redeployeaza, site-ul ramane pe ultima stare buna.
        if stats and stats.get("ai_down"):
            sys.exit(1)


if __name__ == "__main__":
    main()
