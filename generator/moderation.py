"""Om in bucla: aplica moderation.yaml peste lista de articole.

Fisierul de control-plane este obligatoriu. Lipsa, YAML invalid sau schema invalida
opreste pipeline-ul inainte de publicare, pentru ca o eroare de configurare critica
nu trebuie confundata cu „configurare goala".
"""
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit

import yaml

from . import config, guard, cluster, publication
from .select import e_anunt_oficial
from .util import normalize_url, title_tokens

MOD_PATH = os.path.join(config.ROOT, "moderation.yaml")
REQUIRE_HUMAN_GATE_ENV = "IZZ_REQUIRE_HUMAN_GATE"

DEFAULTS = {
    "blocklist_urls": [],
    "blocklist_keywords": [],
    "suppress_sources": [],
    "corrections": {},
    "takedowns": {},
    "featured": [],
    "hold_important": False,
    "approved": [],
}


class ModerationConfigCorrupt(RuntimeError):
    """Control-plane moderation lipsa/corupta; publicarea nu este permisa."""


def _effective(data: dict) -> dict:
    """Completeaza doar valorile YAML omise (null) cu defaultul tipat.

    O cheie prezenta fara valoare in YAML inseamna null si este echivalenta, in acest
    control-plane, cu „lista/map goala". Tipurile gresite raman erori; nu facem coercitie.
    """
    return {
        key: (DEFAULTS[key] if data.get(key) is None else data[key])
        for key in DEFAULTS
    } | {key: value for key, value in data.items() if key not in DEFAULTS}


def _validate(mod: dict) -> dict:
    if not isinstance(mod, dict):
        raise ModerationConfigCorrupt(
            f"{MOD_PATH} trebuie sa contina un obiect YAML, nu {type(mod).__name__}."
        )
    unknown = set(mod) - set(DEFAULTS)
    if unknown:
        raise ModerationConfigCorrupt(
            f"{MOD_PATH} contine chei necunoscute: {', '.join(sorted(unknown))}."
        )
    mod = _effective(mod)
    for key in ("blocklist_urls", "blocklist_keywords", "suppress_sources", "featured", "approved"):
        value = mod[key]
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            raise ModerationConfigCorrupt(
                f"{MOD_PATH}:{key} trebuie sa fie lista de siruri ne-goale."
            )
    corrections = mod["corrections"]
    if not isinstance(corrections, dict):
        raise ModerationConfigCorrupt(f"{MOD_PATH}:corrections trebuie sa fie obiect/map.")
    for url, change in corrections.items():
        if not isinstance(url, str) or not url.strip() or not isinstance(change, dict):
            raise ModerationConfigCorrupt(
                f"{MOD_PATH}: fiecare entry din corrections trebuie sa fie URL -> obiect."
            )
        for field in change:
            valid = (type(change[field]) is bool if field == "show_initial_version" else
                     field in {"title", "teaser", "synthesis", "reason", "motiv"}
                     and isinstance(change[field], str))
            if not valid:
                raise ModerationConfigCorrupt(
                    f"{MOD_PATH}: corrections[{url!r}] are un camp invalid: {field!r}."
                )
    takedowns = mod["takedowns"]
    if not isinstance(takedowns, dict):
        raise ModerationConfigCorrupt(f"{MOD_PATH}:takedowns trebuie sa fie obiect URL -> motiv.")
    for url, motiv in takedowns.items():
        if not isinstance(url, str) or not url.strip():
            raise ModerationConfigCorrupt(f"{MOD_PATH}:takedowns are o cheie URL goala.")
        if not isinstance(motiv, str) or not motiv.strip():
            raise ModerationConfigCorrupt(
                f"{MOD_PATH}:takedowns[{url!r}] cere motiv ne-gol — un takedown fara motiv nu intra in audit trail."
            )
        parti = urlsplit(url.strip())
        if parti.scheme.lower() not in ("http", "https") or not parti.hostname:
            raise ModerationConfigCorrupt(
                f"{MOD_PATH}:takedowns[{url!r}] nu e un link complet (http/https + gazda) — "
                "n-ar potrivi niciun articol, deci refuz publicarea."
            )
        if _pe_izz(url) and not pagina_izz(url):
            raise ModerationConfigCorrupt(
                f"{MOD_PATH}:takedowns[{url!r}] e o adresa izz.ro, dar nu a unei pagini de articol "
                "(https://izz.ro/<rubrica>/<slug>/) — n-ar retrage nimic, deci refuz publicarea."
            )
    if not isinstance(mod["hold_important"], bool):
        raise ModerationConfigCorrupt(f"{MOD_PATH}:hold_important trebuie sa fie boolean.")

    normalized = dict(mod)
    for key in ("blocklist_urls", "blocklist_keywords", "suppress_sources", "featured", "approved"):
        normalized[key] = list(normalized[key])
    normalized["corrections"] = dict(normalized["corrections"])
    return normalized


def _human_gate_required() -> bool:
    """Citeste poarta de productie; orice valoare necunoscuta este fail-closed."""
    raw = os.environ.get(REQUIRE_HUMAN_GATE_ENV)
    if raw is None or not raw.strip():
        return False
    value = raw.strip().lower()
    if value not in {"true", "false"}:
        raise ModerationConfigCorrupt(
            f"{REQUIRE_HUMAN_GATE_ENV} trebuie sa fie exact true/false, nu {raw!r}."
        )
    return value == "true"


def _takedown_log_path() -> str:
    return os.path.join(config.ROOT, "data", "takedown_log.jsonl")


_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")


def _pe_izz(url: str) -> bool:
    # `hostname` ignora portul si e deja lowercase; `www.` il scoate `normalize_url`.
    parti = urlsplit(normalize_url(url))
    return parti.scheme in ("http", "https") and parti.hostname == "izz.ro"


def pagina_izz(url: str) -> str | None:
    """`/<categorie>/<slug>/` cand cheia de retragere e chiar pagina izz.ro, altfel None.

    Retragerea se poate cere si pe adresa izz.ro (articol iesit deja din stare); fara asta,
    cheia n-ar opri randarea si oglinda ar pastra pagina. Conteaza doar calea: query-ul si
    fragmentul se ignora. Slugul din stare e deja cel final (`render.assign_slugs` ruleaza
    inainte de `state.save`), deci pagina din jurnal e adresa publicata.
    """
    if not _pe_izz(url):
        return None
    parti = [p for p in urlsplit(normalize_url(url)).path.split("/") if p]
    if (len(parti) != 2 or parti[0] not in config.CATEGORIES or parti[1].isdigit()
            or not _SLUG.fullmatch(parti[1])):
        return None
    return f"/{parti[0]}/{parti[1]}/"


def _pagina_articol(a: dict) -> str:
    cat, slug = a.get("category") or "", a.get("slug") or ""
    return f"/{cat}/{slug}/" if cat and slug else ""


def _jurnal_activ(mod: dict, cale_jurnal: str | None) -> list[dict]:
    """Liniile din jurnal a caror cheie e INCA in `takedowns`.

    Jurnalul e append-only, deci istoric. O retragere ridicata din `moderation.yaml` nu mai
    trebuie stearsa de pe oglinda: altfel publicarea o urca, `retrase` o sterge, la fiecare rulare.
    """
    active = {normalize_url(u) for u in mod.get("takedowns") or {}}
    cale = cale_jurnal or _takedown_log_path()
    if not active or not os.path.exists(cale):
        return []
    randuri = []
    with open(cale, "r", encoding="utf-8") as fh:
        for line in fh:
            try:
                rand = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rand, dict) and normalize_url(rand.get("cheie") or "") in active:
                randuri.append(rand)
    return randuri


def _pagina_valida(pagina: str) -> bool:
    return pagina_izz(f"https://izz.ro{pagina}") == pagina


def pagini_retrase(mod: dict, cale_jurnal: str | None = None) -> set[str]:
    """Paginile care trebuie sa lipseasca de pe oglinda: cheile izz.ro + jurnalul retragerilor active.

    Oglinda se publica cu `keep_files`, deci o pagina retrasa ramane acolo si Worker-ul
    o serveste la 404 pe primar. `tools/curata_oglinda.py retrase` sterge exact lista asta.
    O pagina din jurnal cu forma invalida (ex. rubrica scoasa din config) nu intra aici, ca
    sa nu blocheze celelalte retrageri; `probleme_retragere` o raporteaza.
    """
    pagini = {p for u in mod.get("takedowns") or {} if (p := pagina_izz(u))}
    pagini |= {r["pagina"] for r in _jurnal_activ(mod, cale_jurnal)
               if r.get("pagina") and _pagina_valida(r["pagina"])}
    return pagini


def probleme_retragere(mod: dict, cale_jurnal: str | None = None) -> list[str]:
    """Ce NU se poate sterge de pe oglinda, spus punctual: CI-ul il tipareste ca avertisment.

    O cheie-sursa fara pagina in jurnal inseamna ca articolul nu mai era in stare cand s-a
    cerut retragerea (sau build-ul n-a rulat inca); remediul e adresa izz.ro ca cheie.
    """
    randuri = _jurnal_activ(mod, cale_jurnal)
    # O cheie prezenta in jurnal doar cu `pagina` goala = articol retras inainte de prima
    # randare: n-a fost niciodata publicat, deci nu e nimic de cerut. Avertismentul e doar
    # pentru cheia care lipseste de tot (articolul iesise din stare).
    in_jurnal = {normalize_url(r["cheie"]) for r in randuri}
    probleme = [f"takedown fara pagina izz.ro in jurnal (nu pot curata oglinda): {u} — "
                "pune si adresa https://izz.ro/<rubrica>/<slug>/ in takedowns"
                for u in mod.get("takedowns") or {}
                if not pagina_izz(u) and normalize_url(u) not in in_jurnal]
    probleme += [f"pagina din jurnal cu forma invalida, sarita: {r['pagina']} (cheia {r['cheie']})"
                 for r in randuri if r.get("pagina") and not _pagina_valida(r["pagina"])]
    return probleme


_CHEIE_JURNAL = ("url", "cheie", "motiv", "pagina")


def _inregistreaza_takedown(evenimente: list[dict]) -> None:
    """Audit trail append-only pentru retrageri, idempotent pe (url, cheie, motiv, pagina).

    Retragerea efectiva (filtrul din `apply`) nu depinde de jurnal: daca scrierea pica,
    build-ul continua cu avertisment tare. Articolul retras ramane in stare (`main.py` salveaza
    `combined`, nu `visible`), deci rularea urmatoare il retrage si il scrie din nou; pana
    atunci curatarea oglinzii asteapta o rulare. Idempotenta e necesara fiindca `apply` ruleaza la
    fiecare build pe tot stocul din stare; fara ea, jurnalul s-ar dubla la fiecare ciclu.
    """
    if not evenimente:
        return
    cale = _takedown_log_path()
    vechi: set[tuple[str, ...]] = set()
    try:
        with open(cale, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    rand = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rand, dict):
                    vechi.add(tuple(rand.get(k) or "" for k in _CHEIE_JURNAL))
    except OSError:
        pass
    noi = []
    for e in evenimente:
        cheie = tuple(e[k] or "" for k in _CHEIE_JURNAL)
        if cheie not in vechi:
            vechi.add(cheie)
            noi.append(e)
    if not noi:
        return
    try:
        os.makedirs(os.path.dirname(cale), exist_ok=True)
        with open(cale, "a", encoding="utf-8") as fh:
            for e in noi:
                fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError as exc:
        print(f"   !! ATENTIE: nu am putut scrie jurnalul de takedown ({exc}); retragerea a avut oricum loc.")


def load() -> dict:
    """Citeste control-plane-ul si esueaza CLOSED la orice problema.

    `moderation.yaml` exista in repo si este parte din contractul de release. Lipsa lui
    nu mai inseamna „nicio filtrare": inseamna stare necunoscuta, deci pipeline-ul se opreste.
    """
    if not os.path.exists(MOD_PATH):
        raise ModerationConfigCorrupt(
            f"Lipseste {MOD_PATH}; refuz publicarea deoarece control-plane-ul de moderare nu poate fi determinat."
        )
    try:
        with open(MOD_PATH, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except (yaml.YAMLError, OSError) as exc:
        raise ModerationConfigCorrupt(
            f"Nu pot citi {MOD_PATH}: {type(exc).__name__}: {exc}. Publicarea este blocata."
        ) from exc
    return _validate(data or {})


def _article_url(a: dict) -> str:
    return a.get("url") or a.get("original_link") or ""


def _article_time(a: dict) -> datetime:
    try:
        value = a.get("published") or ""
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return datetime.now(timezone.utc)


def _event_stems(a: dict) -> set:
    """Semnatura textuala pentru dedup-ul evenimentelor deja procesate."""
    text = a.get("original_title") or a.get("title") or ""
    return {t[:6] for t in title_tokens(text)}


def _entity_stems(a: dict) -> set:
    return {t[:6] for e in (a.get("entities") or []) for t in title_tokens(e)}


def _same_event(a: dict, b: dict) -> bool:
    """Dedup conservator intre doua pagini care descriu acelasi eveniment.

    URL identic = duplicat sigur. Pentru URL-uri diferite cerem aceeasi fereastra de timp,
    cel putin 3 tokeni semnificativi + pragul strict din cluster.py si, daca ambele articole
    au entitati, cel putin o entitate comuna. Nu unim doua articole doar fiindca au acelasi
    loc sau aceleasi cuvinte generice.
    """
    ua = normalize_url(_article_url(a))
    ub = normalize_url(_article_url(b))
    if ua and ub and ua == ub:
        return True

    ta, tb = _event_stems(a), _event_stems(b)
    if not ta or not tb:
        return False
    if abs(_article_time(a) - _article_time(b)) > timedelta(hours=48):
        return False

    inter = len(ta & tb)
    union = len(ta | tb)
    if not cluster._strict_match(inter, union):
        return False

    ea, eb = _entity_stems(a), _entity_stems(b)
    if ea and eb and not (ea & eb):
        return False
    return True


_FEREASTRA_EVENIMENT = timedelta(hours=48)
_EPOCA = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _dedup_visible(articles: list) -> list:
    """Elimina duplicatele la ultimul punct inainte de publicare.

    Candidatii se cauta doar unde pot exista: index pe (radacina, transa de 48 h), citit in
    transa articolului si in cele doua vecine, si fara anunturi oficiale, care nu se unesc
    niciodata pe titlu. Inainte se comparau toate perechile si abia apoi se aruncau astea: la
    44.730 de articole, 59 s din fiecare randare (profil 2026-12-23).
    """
    ordered = sorted(
        articles,
        key=lambda a: (
            a.get("model") == "C",
            len(a.get("sources") or []),
            a.get("published") or "",
        ),
        reverse=True,
    )
    kept: list[dict] = []
    kept_meta: list[tuple[datetime, set, set]] = []
    seen_urls: set[str] = set()
    by_stem: dict[tuple[str, int], list[int]] = {}
    for article in ordered:
        norm_url = normalize_url(_article_url(article))
        if norm_url and norm_url in seen_urls:
            continue
        ta_time = _article_time(article)
        ta = _event_stems(article)
        ea = _entity_stems(article)
        # Anunt oficial de institutie: titlurile de sablon asemanatoare nu inseamna acelasi
        # eveniment (audit extern 2026-10-03, cazul Primăria Moravița). Fereastra de 48h +
        # poarta de entitati nu-l acopera, caci anunturile oficiale nu poarta entitati —
        # dedup-ul pe titlu nu-i aplica, in niciun sens.
        pe_titlu = bool(ta) and not e_anunt_oficial(article)
        if pe_titlu:
            transa = (ta_time - _EPOCA) // _FEREASTRA_EVENIMENT
            counts: Counter = Counter()
            for stem in ta:
                for vecina in (transa - 1, transa, transa + 1):
                    counts.update(by_stem.get((stem, vecina), ()))
            is_dup = False
            na = len(ta)
            for idx, inter in counts.items():
                if inter < 3:
                    continue
                tb_time, tb, eb = kept_meta[idx]
                if abs(ta_time - tb_time) > _FEREASTRA_EVENIMENT:
                    continue
                if not cluster._strict_match(inter, na + len(tb) - inter):
                    continue
                if ea and eb and not (ea & eb):
                    continue
                is_dup = True
                break
            if is_dup:
                continue
        new_idx = len(kept)
        kept.append(article)
        kept_meta.append((ta_time, ta, ea))
        if norm_url:
            seen_urls.add(norm_url)
        if pe_titlu:
            for stem in ta:
                by_stem.setdefault((stem, transa), []).append(new_idx)
    kept.sort(key=lambda a: a.get("published") or "", reverse=True)
    return kept


def apply(articles: list, mod: dict) -> list:
    mod = _validate(mod)
    block_urls = {normalize_url(u) for u in mod["blocklist_urls"]}
    keywords = [k.lower() for k in mod["blocklist_keywords"]]
    suppress = set(mod["suppress_sources"])
    corrections = {normalize_url(u): c for u, c in mod["corrections"].items()}
    featured = {normalize_url(u) for u in mod["featured"]}
    hold = bool(mod.get("hold_important")) or _human_gate_required()
    approved = {normalize_url(u) for u in (mod.get("approved") or [])}
    takedowns = {normalize_url(u): r.strip() for u, r in mod["takedowns"].items()}
    pagini_takedown = {p: normalize_url(u) for u in mod["takedowns"] if (p := pagina_izz(u))}
    # Adresa izz.ro contine rubrica, iar rubrica se poate schimba cat articolul e in stare
    # (`state._resync_pinned`, bump de PROMPT_VERSION). Dupa prima potrivire jurnalul tine
    # linkul sursei; de acolo incolo retragerea pe adresa izz.ro merge pe linkul sursei,
    # deci articolul mutat la `/<alta-rubrica>/<slug>/` ramane retras.
    surse_izz = {normalize_url(r["url"]): normalize_url(r["cheie"])
                 for r in _jurnal_activ(mod, None) if r.get("url") and pagina_izz(r.get("cheie") or "")}

    out = []
    held = []
    retrase = []
    garda_ascunse = 0
    for a in articles:
        # Saved metadata cannot authorize republication after permission is removed.
        a.pop("show_initial_version", None)
        url = a.get("url", "")
        norm_url = normalize_url(url)
        # O sinteza poarta mai multe surse: retragerea oricareia retrage tot subiectul, altfel
        # textul generat din sursa retrasa ramane publicat. Pagina izz.ro e cheie la fel de buna.
        pagina = _pagina_articol(a)
        toate_url = [norm_url, *(normalize_url(s.get("url") or "") for s in (a.get("sources") or []))]
        chei = [*toate_url,
                *([pagini_takedown[pagina]] if pagina in pagini_takedown else []),
                *(surse_izz[u] for u in toate_url if u in surse_izz)]
        potrivita = next((k for k in chei if k and k in takedowns), None)
        if potrivita:
            # Fara titlu: repo-ul e public. Slugul din `pagina` si linkul sursei raman insa
            # publice (slugul vine din titlu) — limita scrisa si in moderation.yaml.
            # `cheie` = intrarea din moderation.yaml care a retras: dupa ea se filtreaza
            # retragerile inca active si se vede care sursa a unei sinteze a declansat-o.
            retrase.append({
                "cand": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "url": url or "",
                "cheie": potrivita,
                "pagina": pagina,
                "motiv": takedowns[potrivita],
                "model": a.get("model") or "",
            })
            continue
        if norm_url in block_urls or a.get("source") in suppress:
            continue
        corp = a.get("teaser") or a.get("synthesis") or a.get("description") or ""
        motiv = (guard.verdict(a.get("title") or "", corp)
                 or guard.url_ostil(a.get("original_link") or "")
                 or next((m for s in (a.get("sources") or [])
                          if (m := guard.url_ostil(s.get("url") or ""))), None)
                 or guard.anomalie(a.get("original_title") or a.get("title") or "",
                                   a.get("source_lang") or "ro")
                 or guard.text_strain(a.get("source") or "", a.get("title") or "", corp))
        if motiv:
            print(f"   !! garda moderare: ascund {(a.get('title') or '')[:60]!r} — {motiv}")
            garda_ascunse += 1
            continue
        title_l = (a.get("title", "") + " " + a.get("original_title", "")).lower()
        if any(kw in title_l for kw in keywords):
            continue
        if norm_url in corrections:
            change = corrections[norm_url]
            if any(field in change for field in ("title", "teaser", "synthesis")):
                a["initial_version"] = publication.initial_snapshot(a)
                for field in ("title", "teaser", "synthesis"):
                    if field in change:
                        a[field] = change[field]
                if "synthesis" in change:
                    a.pop("dialectic", None)
                a["show_initial_version"] = change.get("show_initial_version", False)
                motiv = change.get("motiv") or change.get("reason") or "ajustare manuală confirmată"
                a["moderation_note"] = f"cluster ajustat manual: {motiv}"
        a["featured"] = norm_url in featured
        if hold and a.get("model") == "C" and norm_url not in approved:
            held.append(a)
            continue
        out.append(a)

    if held:
        print(f"   >> human gate: {len(held)} sinteze C RETINUTE, nepublicate. "
              "Aprobarea se face adaugand URL-ul in lista `approved` din moderation.yaml:")
        for a in held:
            print(f"      - {(a.get('title') or '')[:70]!r} | {_article_url(a)}")

    if retrase:
        print(f"   >> takedown: {len(retrase)} articole retrase conform moderation.yaml "
              "(audit trail: data/takedown_log.jsonl):")
        for e in retrase:
            print(f"      - {e['pagina'] or '?'} | {e['url']} | motiv: {e['motiv'][:80]}")
    _inregistreaza_takedown(retrase)

    deduped = _dedup_visible(out)
    removed = len(out) - len(deduped)
    if removed:
        print(f"   >> dedup editorial: elimina {removed} duplicate de eveniment inainte de publicare")
    ULTIMA_APLICARE.clear()
    ULTIMA_APLICARE.update({"garda": garda_ascunse, "dedup": removed, "retrase": len(retrase),
                            "retinute": len(held), "total": len(articles)})
    return deduped


# Contoarele ultimei aplicări, pentru registrul public /sub-prag/ (E3, ecologia atenției):
# CÂTE a oprit fiecare filtru, niciodată CE — fără titluri, fără nume de publicații.
ULTIMA_APLICARE: dict = {}
