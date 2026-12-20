#!/usr/bin/env python3
"""Manifestul de retenție (Felia (a), tranșa 2): trepte, prag 90 de zile UTC, slug opac.

Decizia Fable (consult Arena 4/4: argon, sonnet, muse, grok; consens conf 0.84):

  - slug nou = HMAC(secret, id_intern), generat la BUILD și salvat în manifest, fără
    legătură cu slug-ul vechi. NU la randare: URL-urile trebuie să fie stabile între
    builduri, iar un slug aleator la randare ar sparge cache-ul și linkurile.
  - prag = 90 de zile calculat din `publicat_la` (UTC), idempotent prin `tier_aplicat_la`:
    a doua rulare nu mai aplică nimic pentru o decizie deja aplicată.
  - fiecare decizie persistă timestamp UTC + coduri interne de motiv.
  - treptele vin din `anonimizare.classify_gravity`, peste SEMNALE_MAJORE (neschimbat);
    fără semnale text noi în tranșa 2.
  - `gone.json` = pagina veche -> pagina nouă, pentru treapta `mediu`. Workerul
    (`infra/worker.js` -> `worker-404-mirror.js`) îl citește ca să răspundă 410; GitHub
    Pages nu poate emite 410 singur.

CE NU FACE: nu atinge randarea, nu publică, nu șterge pagini. Scrie doar manifestul și
gone.json. Orphan-push-ul și 410 sunt o decizie separată, activabilă după confirmarea
juristului (decizia Fable: „confirmare juristului pentru politica de tier-uri").

Rulare:
    python tools/manifest_retentie.py --build             # scrie manifestul + gone.json
    python tools/manifest_retentie.py --build --dry-run   # doar raportează
    python tools/manifest_retentie.py --marcat            # setează tier_aplicat_la la prag
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from generator import anonimizare  # noqa: E402

PRAG_ZILE = 90
LUNGIME_SLUG = 16
SECRET_ENV = "RETENTIE_HMAC_SECRET"
# Valoarea de rezervă e documentată, nu ascunsă: rotirea ei schimbă slug-urile opace,
# deci e o decizie conștientă, nu o întâmplare.
SECRET_IMPLICIT = "izz-ro-retentie-v1"

CALE_MANIFEST = os.path.join(ROOT, "data", "retentie-manifest.json")
CALE_GONE = os.path.join(ROOT, "data", "gone.json")
CALE_ARTICOLE = os.path.join(ROOT, "data", "articles.json")

SCHEMA = 1


def secret() -> str:
    return os.environ.get(SECRET_ENV) or SECRET_IMPLICIT


def id_intern(a: dict) -> str:
    """Identificator stabil al articolului, independent de slug-ul lui izz.ro.

    `url` e adresa sursei externe (nu slug-ul nostru), deci rămâne aceeași la
    rescrierea unui slug. Titlul și data fixează identitatea în cazul în care
    sursa reutilizează un link.
    """
    baza = "\x1f".join(str(a.get(k) or "") for k in ("url", "published", "title"))
    return hashlib.sha256(baza.encode("utf-8")).hexdigest()[:16]


def slug_opac(valoare_secret: str, id_int: str, lungime: int = LUNGIME_SLUG) -> str:
    """Slug nou determinist: HMAC-SHA256(secret, id_intern), hex trunchiat.

    Ieșirea e ASCII `[a-z0-9]`, deci trece validarea editorială a căilor
    (`[a-z0-9-]+`) fără pliere de diacritice și fără legătură cu slug-ul vechi.
    """
    digest = hmac.new(valoare_secret.encode("utf-8"), id_int.encode("ascii"),
                      hashlib.sha256).hexdigest()
    return digest[:lungime]


def publicat_la(a: dict) -> datetime | None:
    """Data publicării în UTC; None dacă lipsește sau nu se parsează."""
    raw = (a.get("published") or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def la_prag(decizie: dict, acum: datetime) -> bool:
    """A trecut pragul de 90 de zile de la publicare, măsurat în UTC?"""
    raw = decizie.get("publicat_la")
    if not raw:
        return False
    try:
        pub = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if pub.tzinfo is None:
        pub = pub.replace(tzinfo=timezone.utc)
    return acum - pub.astimezone(timezone.utc) >= timedelta(days=PRAG_ZILE)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clasifica(a: dict, idx: dict | None = None) -> str:
    """Treapta de retenție, cu rafinarea pe persoane private când există indexul.

    Un articol fără semnal major și fără context penal, dar cu persoane private,
    nu poate rămâne public la nesfârșit: cade pe „mediu" (fail-safe, nu pe „public").
    """
    tier = anonimizare.classify_gravity(a)
    if tier == anonimizare.GRAVITATE_PUBLIC and idx is not None:
        if anonimizare.persoane_private(a, idx):
            return anonimizare.GRAVITATE_MEDIU
    return tier


def _pagina(a: dict, slug: str) -> str | None:
    categorie = a.get("category")
    if not categorie or not slug:
        return None
    return f"/{categorie}/{slug}/"


def incarca_manifest(cale: str = CALE_MANIFEST) -> dict:
    if not os.path.exists(cale):
        return {"schema": SCHEMA, "generat_la": None, "prag_zile": PRAG_ZILE, "decizii": {}}
    with open(cale, encoding="utf-8") as fh:
        date = json.load(fh)
    date.setdefault("decizii", {})
    return date


def scrie_manifest(manifest: dict, cale: str = CALE_MANIFEST) -> None:
    """JSON compact: manifestul are zeci de mii de intrări, iar indentarea l-ar dubla."""
    os.makedirs(os.path.dirname(cale), exist_ok=True)
    with open(cale, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        fh.write("\n")


def construieste(articles: list, idx: dict | None = None, acum: datetime | None = None,
                 valoare_secret: str | None = None, manifest_vechi: dict | None = None,
                 doar_actionabile: bool = False) -> dict:
    """Manifestul complet, păstrând deciziile deja luate (idempotent).

    O decizie odată scrisă nu se rescrie: `decis_la`, `tier`, `slug_nou` rămân
    aceleași, ca un build ulterior să nu schimbe un URL deja publicat.

    `doar_actionabile` sare peste treapta `public`: nu are niciodată o acțiune, iar
    cele ~14.000 de intrări ar umfla fișierul degeaba. Auditul complet se recalculează
    oricând din `data/articles.json`.
    """
    acum = acum or datetime.now(timezone.utc)
    valoare_secret = valoare_secret or secret()
    vechi = (manifest_vechi or {}).get("decizii", {})
    decizii: dict = {}
    for a in articles or []:
        id_int = id_intern(a)
        if id_int in vechi:
            decizii[id_int] = dict(vechi[id_int])
            continue
        tier = clasifica(a, idx)
        if doar_actionabile and tier == anonimizare.GRAVITATE_PUBLIC:
            continue
        motiv = anonimizare.motive_gravitate(a)
        if tier == anonimizare.GRAVITATE_MEDIU and "CONTEXT_PENAL" not in "".join(motiv):
            motiv = [*motiv, "PERSOANA_PRIVATA"]
        pub = publicat_la(a)
        slug_vechi = a.get("slug")
        rec = {
            "id_intern": id_int,
            "tier": tier,
            "motiv_coduri": motiv,
            "publicat_la": _iso(pub) if pub else None,
            "decis_la": _iso(acum),
            "tier_aplicat_la": None,
            "slug_vechi": slug_vechi,
            "pagina_veche": _pagina(a, slug_vechi),
            "slug_nou": None,
            "pagina_nou": None,
        }
        if tier == anonimizare.GRAVITATE_MEDIU:
            slug_nou = slug_opac(valoare_secret, id_int)
            rec["slug_nou"] = slug_nou
            rec["pagina_nou"] = _pagina(a, slug_nou)
        decizii[id_int] = rec
    return {
        "schema": SCHEMA,
        "generat_la": _iso(acum),
        "prag_zile": PRAG_ZILE,
        "decizii": decizii,
    }


def marcheaza_aplicat(manifest: dict, acum: datetime, doar_la_prag: bool = True) -> list[str]:
    """Setează `tier_aplicat_la` pentru deciziile atinse de prag; întoarce id-urile.

    Idempotent: o decizie deja marcată nu se atinge și nu apare în listă.
    """
    atinse: list[str] = []
    for id_int, rec in sorted(manifest.get("decizii", {}).items()):
        if rec.get("tier_aplicat_la"):
            continue
        if doar_la_prag and not la_prag(rec, acum):
            continue
        rec["tier_aplicat_la"] = _iso(acum)
        atinse.append(id_int)
    if atinse:
        manifest["generat_la"] = _iso(acum)
    return atinse


def construieste_gone(manifest: dict) -> dict:
    """`gone.json`: pagina veche -> pagina nouă, doar pentru treapta `mediu`.

    Treapta `grav` nu are slug nou (pagina dispare prin orphan-push), iar `public`
    nu se mișcă. Doar `mediu` păstrează pagina sub un URL nou, cu vechiul URL mort.
    """
    gone: dict[str, str] = {}
    for rec in manifest.get("decizii", {}).values():
        if rec.get("tier") != anonimizare.GRAVITATE_MEDIU:
            continue
        veche, noua = rec.get("pagina_veche"), rec.get("pagina_nou")
        if veche and noua:
            gone[veche] = noua
    return gone


def scrie_gone(manifest: dict, cale: str = CALE_GONE) -> dict:
    gone = construieste_gone(manifest)
    os.makedirs(os.path.dirname(cale), exist_ok=True)
    with open(cale, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(gone, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        fh.write("\n")
    return gone


def incarca_articole(cale: str = CALE_ARTICOLE) -> list:
    if not os.path.exists(cale):
        return []
    with open(cale, encoding="utf-8") as fh:
        date = json.load(fh)
    return date["articles"] if isinstance(date, dict) and "articles" in date else date


def main() -> int:
    ap = argparse.ArgumentParser(description="Manifestul de retenție (tranșa 2).")
    ap.add_argument("--build", action="store_true", help="reconstruiește manifestul din articles.json")
    ap.add_argument("--marcat", action="store_true", help="setează tier_aplicat_la la pragul de 90 zile")
    ap.add_argument("--dry-run", action="store_true", help="raportează fără să scrie")
    arg = ap.parse_args()

    acum = datetime.now(timezone.utc)
    manifest = incarca_manifest()

    if arg.build:
        articole = incarca_articole()
        if not articole:
            print("::error::data/articles.json lipsă sau gol")
            return 1
        idx = anonimizare.index_persoane(articole)
        manifest = construieste(articole, idx, acum=acum, manifest_vechi=manifest,
                                doar_actionabile=True)
        numar = {t: sum(1 for r in manifest["decizii"].values() if r["tier"] == t)
                 for t in anonimizare.GRAVITATI}
        print(f">> build: {len(manifest['decizii'])} decizii "
              f"(grav={numar['grav']}, mediu={numar['mediu']}, public={numar['public']})")
        if not arg.dry_run:
            scrie_manifest(manifest)
            gone = scrie_gone(manifest)
            print(f">> gone.json: {len(gone)} pagini cu URL vechi -> nou")

    if arg.marcat:
        atinse = marcheaza_aplicat(manifest, acum)
        print(f">> marcat: {len(atinse)} decizii au atins pragul de {PRAG_ZILE} zile")
        if atinse and not arg.dry_run:
            scrie_manifest(manifest)

    if not (arg.build or arg.marcat):
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
