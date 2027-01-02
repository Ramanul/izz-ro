#!/usr/bin/env python3
"""Curata oglinda GitHub Pages printr-un commit normal: fara checkout, fara force-push.

Comenzi, toate pe simulare pana la `--aplica`:

  imagini  O singura data. Sterge toate imaginile de articol (`cover`, `art`, `photo`) si
           rescrie paginile care inca le cer: scoate fotografia cu creditul ei si muta
           previzualizarea sociala pe coperta categoriei. Refuza sa publice daca ramane o
           singura referinta catre o imagine stearsa.
  plafon   La fiecare rulare a jobului `mirror`, dupa publicare. Masoara oglinda; peste 950 MB
           taie cele mai vechi pagini de articol pana la 850 MB. Paginile raman in istoricul
           git, deci se pot recupera. Refuzul inseamna job rosu, adica e-mail la proprietar.
  retrase  Scoate de pe oglinda paginile din `data/takedown_log.jsonl` + `moderation.yaml`,
           printr-un commit normal. Fara pagini retrase nu publica nimic.
  orphan   TRANSA 2, activare dupa confirmarea juristului. Scoate paginile din treapta
           `grav` ajunse la pragul de 90 de zile (manifestul de retentie) printr-un commit
           FARA parinte, impins cu `--force-with-lease` doar pe ramura oglinzii. Rupe
           ancestry-ul, ca paginile sa nu mai fie accesibile nici prin istoricul public.
           Simulare implicita: fara `--aplica` construieste commitul si raporteaza.

DE CE COMMIT CONSTRUIT, NU CHECKOUT. Oglinda are zeci de mii de fisiere, iar imaginile nu
trebuie descarcate ca sa fie sterse. Clona ramane fara fisiere, se aduc doar paginile HTML in
loturi, iar `git fast-import` scrie commitul direct peste parinte. Fara `--force` nicaieri: un
push respins lasa oglinda neatinsa, iar rularea urmatoare o ia de la capat.

NU STERGE niciodata pagini mai noi de `ZILE_MINIME` si nici mai mult de `MAX_FRACTIE` dintr-o
data: o masuratoare gresita trebuie sa dea refuz, nu o arhiva golita.
"""
from __future__ import annotations

import argparse
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone

RADACINA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADACINA)
from generator import config  # noqa: E402
from tools import masoara_oglinda as masurare  # noqa: E402

URL_CITIRE = f"https://github.com/{masurare.REPO}.git"
URL_SSH = f"git@github.com:{masurare.REPO}.git"

ZILE_MINIME = 21
MAX_FRACTIE = 0.30
LOT_ADUCERE = 4000
# Paginile cu clicuri (export din Search Console), una pe linie: nu se taie niciodata.
LISTA_PASTRATE = os.path.join(RADACINA, "data", "pagini_pastrate.txt")

_CATEGORIE = "|".join(config.CATEGORIES)
_NUME_IMAGINE = r"(?:cover\.jpg|art\.jpg|art\.webp|art-card\.webp|photo\.jpg|photo\.webp)"
# Acelasi tipar de slug pentru ce se sterge si pentru ce se cauta in pagini: daca ar diferi, o
# imagine s-ar putea sterge fara ca verificarea sa-i vada referinta.
_SLUG = r"""[^/"'?\s<>]+"""
IMAGINE = re.compile(rf"(?:{_CATEGORIE})/{_SLUG}/{_NUME_IMAGINE}")
ARTICOL = re.compile(rf"(?:{_CATEGORIE})/(?![0-9]+/)[^/]+/index\.html")
REFERINTA = re.compile(rf"/(?:{_CATEGORIE})/{_SLUG}/{_NUME_IMAGINE}")
FIGURA = re.compile(r'[ \t]*<figure class="article-art-fig">.*?</figure>[ \t]*\n?', re.S)
CARD = re.compile(r'<a class="card-media card-media--fullbleed"[^>]*><picture>.*?</picture></a>'
                  r'(?:\s*<p class="card-credit">.*?</p>)?', re.S)
COPERTA = re.compile(rf"https://izz\.ro/({_CATEGORIE})/{_SLUG}/cover\.jpg(?:\?v=[0-9a-f]+)?")
DATA = re.compile(rb'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})'
                  rb'|article:published_time"\s+content="(\d{4}-\d{2}-\d{2})')
SURSE = re.compile(rb'<div class="sources-box">.*?<ul>(.*?)</ul>', re.S)
CALE_SIGURA = re.compile(r"[\x21\x23-\x7e]+")

# Fara descarcari ascunse: o imagine ceruta din greseala trebuie sa dea eroare, nu 3 GB de trafic.
FARA_DESCARCARI = dict(os.environ, GIT_NO_LAZY_FETCH="1")


class Refuz(Exception):
    """Curatarea se opreste inainte sa publice ceva."""


def rescrie_pagina(html: str) -> str:
    """Pagina fara dependenta de imaginile de articol. Restul textului ramane neatins."""
    def fara_imagine(potrivire: re.Match) -> str:
        return "" if REFERINTA.search(potrivire.group(0)) else potrivire.group(0)

    html = CARD.sub(fara_imagine, FIGURA.sub(fara_imagine, html))
    return COPERTA.sub(lambda m: f"https://izz.ro/og/{m.group(1)}.jpg", html)


def citeste_lista(cale: str) -> set[str]:
    """`categorie/slug` pentru fiecare rand; accepta si adrese intregi. Lipsa fisierului = gol."""
    if not os.path.exists(cale):
        return set()
    with open(cale, encoding="utf-8-sig") as f:
        randuri = (r.strip() for r in f)
        cai = (re.sub(r"^https?://[^/]+|[?#].*$", "", r).removesuffix("index.html")
               for r in randuri if r and not r.startswith("#"))
        return {c.strip("/") for c in cai}


def e_pastrata(cale: str, continut: bytes, lista: set[str]) -> bool:
    """Pagina din lista sau sinteza cu cel putin doua surse: ramane in arhiva."""
    if cale.removesuffix("/index.html") in lista:
        return True
    surse = SURSE.search(continut)
    return bool(surse) and surse.group(1).count(b"<li") >= 2


def data_pagina(continut: bytes) -> str | None:
    potrivire = DATA.search(continut)
    if not potrivire:
        return None
    return (potrivire.group(1) or potrivire.group(2)).decode("ascii")


def alege_de_taiat(pagini: list[tuple[str, str, int]], de_eliberat: int, azi: date) -> tuple[list[str], int]:
    """Cele mai vechi pagini (data, cale, octeti) care elibereaza `de_eliberat` octeti."""
    prag = (azi - timedelta(days=ZILE_MINIME)).isoformat()
    alese: list[str] = []
    eliberat = 0
    for data, cale, marime in sorted(pagini):
        if eliberat >= de_eliberat:
            break
        if data >= prag:
            raise Refuz(f"plafonul ar taia pagini din ultimele {ZILE_MINIME} zile ({cale}, {data})")
        alese.append(cale)
        eliberat += marime
    if eliberat < de_eliberat:
        raise Refuz(f"toate paginile eligibile elibereaza doar {eliberat} din {de_eliberat} octeti")
    if len(alese) > len(pagini) * MAX_FRACTIE:
        raise Refuz(f"taierea ar sterge {len(alese)} din {len(pagini)} pagini, peste {MAX_FRACTIE:.0%}")
    return alese, eliberat


def git(depozit: str, *argumente: str, intrare: bytes | None = None, mediu: dict | None = None) -> bytes:
    return subprocess.run(["git", "-C", depozit, *argumente], input=intrare, capture_output=True,
                          check=True, env=mediu or FARA_DESCARCARI).stdout


def cloneaza(sursa: str, depozit: str) -> str:
    subprocess.run(["git", "clone", "--quiet", "--bare", "--depth", "1", "--single-branch",
                    "--branch", masurare.RAMURA, "--filter=blob:none", sursa, depozit], check=True)
    return git(depozit, "rev-parse", f"refs/heads/{masurare.RAMURA}").decode().strip()


def listeaza(depozit: str, commit: str) -> dict[str, str]:
    """Cale -> sha, din arbore. Nu are nevoie de fisiere descarcate."""
    fisiere = {}
    for rand in git(depozit, "ls-tree", "-r", "-z", commit).decode().split("\0"):
        if rand:
            meta, cale = rand.split("\t", 1)
            fisiere[cale] = meta.split()[2]
    return fisiere


def aduce(depozit: str, sha_uri: list[str]) -> None:
    """Paginile cerute, in loturi. Aceeasi comanda pe care git o foloseste pentru un fisier lipsa."""
    for i in range(0, len(sha_uri), LOT_ADUCERE):
        git(depozit, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags",
            "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin",
            intrare="\n".join(sha_uri[i:i + LOT_ADUCERE]).encode(), mediu=dict(os.environ))


def citeste(depozit: str, pagini: dict[str, str]):
    """(cale, continut) pentru fiecare pagina, printr-un singur proces `cat-file --batch`."""
    proces = subprocess.Popen(["git", "-C", depozit, "cat-file", "--batch"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, env=FARA_DESCARCARI)

    def trimite() -> None:
        for sha in pagini.values():
            proces.stdin.write(f"{sha}\n".encode())
        proces.stdin.close()

    threading.Thread(target=trimite, daemon=True).start()
    try:
        for cale in pagini:
            antet = proces.stdout.readline().decode().split()
            if antet[-1] == "missing":
                raise Refuz(f"pagina {cale} n-a fost adusa, deci verificarea ar fi incompleta")
            continut = proces.stdout.read(int(antet[2]))
            proces.stdout.read(1)
            yield cale, continut
    finally:
        # Altfel, un refuz lasa procesul viu, iar pe Windows directorul temporar nu se mai sterge.
        proces.kill()
        proces.wait()


def comite(depozit: str, parinte: str, sterse: list[str], rescrise: dict[str, bytes], mesaj: str) -> str:
    """Un commit normal peste `parinte`. Atinge doar caile date, restul arborelui ramane."""
    def date_(continut: bytes) -> bytes:
        return b"data %d\n%b\n" % (len(continut), continut)

    for cale in [*sterse, *rescrise]:
        if not CALE_SIGURA.fullmatch(cale):
            raise Refuz(f"cale neasteptata, nu o trimit prin fast-import: {cale!r}")
    ref = "refs/heads/curatare"
    flux = [f"commit {ref}\ncommitter izz-oglinda <actions@users.noreply.github.com> "
            f"{int(time.time())} +0000\n".encode(), date_(mesaj.encode()), f"from {parinte}\n".encode()]
    flux += [f"D {cale}\n".encode() for cale in sterse]
    for cale, continut in rescrise.items():
        flux += [f"M 100644 inline {cale}\n".encode(), date_(continut)]
    flux.append(b"\n")
    git(depozit, "fast-import", "--quiet", intrare=b"".join(flux))
    return git(depozit, "rev-parse", ref).decode().strip()


def impinge(depozit: str, commit: str, tinta: str | None = None) -> None:
    """Push obisnuit. `--no-thin` evita cautarea unor baze de delta printre fisierele nedescarcate."""
    mediu = dict(FARA_DESCARCARI)
    with tempfile.TemporaryDirectory() as tmp:
        cheie = os.environ.get("MIRROR_DEPLOY_KEY")
        if cheie and tinta is None:
            fisier = os.path.join(tmp, "cheie")
            with open(fisier, "w", encoding="ascii", newline="\n") as f:
                f.write(cheie.strip() + "\n")
            os.chmod(fisier, stat.S_IRUSR | stat.S_IWUSR)
            mediu["GIT_SSH_COMMAND"] = (f"ssh -i {fisier} -o IdentitiesOnly=yes "
                                        "-o StrictHostKeyChecking=accept-new")
            tinta = URL_SSH
        git(depozit, "push", "--no-thin", tinta or URL_CITIRE,
            f"{commit}:refs/heads/{masurare.RAMURA}", mediu=mediu)


def curata_imagini(sursa: str, aplica: bool, tinta: str | None = None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        depozit = os.path.join(tmp, "oglinda.git")
        parinte = cloneaza(sursa, depozit)
        fisiere = listeaza(depozit, parinte)
        imagini = sorted(c for c in fisiere if IMAGINE.fullmatch(c))
        pagini = {c: s for c, s in fisiere.items() if c.endswith(".html")}
        aduce(depozit, sorted(set(pagini.values())))

        rescrise: dict[str, bytes] = {}
        ramase: list[tuple[str, str]] = []
        for cale, continut in citeste(depozit, pagini):
            text = continut.decode("utf-8")
            if not REFERINTA.search(text):
                continue
            noua = rescrie_pagina(text)
            ramasa = REFERINTA.search(noua)
            if ramasa:
                ramase.append((cale, ramasa.group(0)))
            rescrise[cale] = noua.encode("utf-8")
        if ramase:
            raise Refuz(f"{len(ramase)} pagini cer imagini si dupa rescriere, prima: {ramase[0]}")
        coperti = {c.split("/", 1)[0] for c in rescrise}
        lipsa = [c for c in coperti & set(config.CATEGORIES) if f"og/{c}.jpg" not in fisiere]
        if lipsa:
            raise Refuz(f"lipsesc copertile de categorie pentru {sorted(lipsa)}")
        if not imagini and not rescrise:
            return {"imagini": 0, "pagini": 0, "commit": None, "sterse": []}

        mesaj = f"curatare: {len(imagini)} imagini de articol sterse, {len(rescrise)} pagini rescrise"
        commit = comite(depozit, parinte, imagini, rescrise, mesaj)
        dupa = listeaza(depozit, commit)
        if set(fisiere) - set(dupa) != set(imagini) or set(dupa) - set(fisiere):
            raise Refuz("commitul construit nu sterge exact imaginile cerute")
        if aplica:
            impinge(depozit, commit, tinta)
        return {"imagini": len(imagini), "pagini": len(rescrise), "commit": commit, "sterse": imagini}


def taie_la_plafon(sursa: str, aplica: bool, marimi: dict[str, int], azi: date,
                   tinta: str | None = None) -> dict:
    de_eliberat = sum(marimi.values()) - masurare.TINTA_MB * masurare.MB
    with tempfile.TemporaryDirectory() as tmp:
        depozit = os.path.join(tmp, "oglinda.git")
        parinte = cloneaza(sursa, depozit)
        articole = {c: s for c, s in listeaza(depozit, parinte).items() if ARTICOL.fullmatch(c)}
        aduce(depozit, sorted(set(articole.values())))
        pagini = []
        lista = citeste_lista(LISTA_PASTRATE)
        for cale, continut in citeste(depozit, articole):
            data = data_pagina(continut)
            if data and not e_pastrata(cale, continut, lista):
                pagini.append((data, cale, marimi.get(cale, len(continut))))
        alese, eliberat = alege_de_taiat(pagini, de_eliberat, azi)
        directoare = [cale.rsplit("/", 1)[0] for cale in alese]
        limita = (azi - timedelta(days=config.ARTICLE_TTL_DAYS)).isoformat()
        taiate = set(alese)
        in_ttl = sum(1 for data, cale, _ in pagini if cale in taiate and data > limita)
        mesaj = f"plafon: {len(alese)} pagini vechi taiate, {eliberat / masurare.MB:.0f} MB eliberati"
        commit = comite(depozit, parinte, directoare, {}, mesaj)
        if aplica:
            impinge(depozit, commit, tinta)
        return {"pagini": len(alese), "eliberat": eliberat, "commit": commit, "sterse": directoare,
                "in_ttl": in_ttl}


PAGINA_RETRASA = re.compile(rf"/(?:{_CATEGORIE})/(?![0-9]+/)[a-z0-9][a-z0-9-]*/")


def verifica_pagini(pagini: set[str]) -> None:
    """Refuza orice cale care nu e strict `/<categorie>/<slug>/` (slug: litere mici, cifre, `-`).

    Lista vine dintr-un fisier editat de mana, iar o greseala ca `/local/` ar sterge o
    categorie intreaga. Se verifica INAINTE de clonare: intrarea gresita nu costa nimic.
    """
    gresite = sorted(p for p in pagini if not PAGINA_RETRASA.fullmatch(p) or ".." in p)
    if gresite:
        raise Refuz(f"pagini retrase cu forma neasteptata, nu sterg nimic: {gresite[:3]}")


def selecteaza_retrase(fisiere: dict[str, str], pagini: set[str]) -> list[str]:
    """Toate fisierele din directorul fiecarei pagini retrase (pagina, coperta, orice altceva).

    Coperta articolului (`cover.jpg`) sta in acelasi director; `og/` are doar cele 15 imagini
    de categorie, deci nu e nimic de scos de acolo.
    """
    verifica_pagini(pagini)
    prefixe = tuple(p.lstrip("/") for p in pagini)
    return sorted(c for c in fisiere if c.startswith(prefixe)) if prefixe else []


def pagini_din(fisiere: list[str]) -> list[str]:
    """`<categorie>/<slug>` pentru fiecare fisier; un subdirector al paginii nu e pagina separata."""
    return sorted({"/".join(c.split("/", 2)[:2]) for c in fisiere})


def retrage(sursa: str, aplica: bool, pagini: set[str], tinta: str | None = None) -> dict:
    """Sterge de pe oglinda paginile retrase, printr-un commit normal. Nimic prezent = nimic publicat."""
    verifica_pagini(pagini)
    if not pagini:
        return {"fisiere": 0, "commit": None, "sterse": []}
    with tempfile.TemporaryDirectory() as tmp:
        depozit = os.path.join(tmp, "oglinda.git")
        parinte = cloneaza(sursa, depozit)
        fisiere = listeaza(depozit, parinte)
        sterse = selecteaza_retrase(fisiere, pagini)
        if not sterse:
            return {"fisiere": 0, "commit": None, "sterse": []}
        directoare = pagini_din(sterse)
        mesaj = f"retrase: {len(directoare)} pagini scoase conform moderation.yaml (takedowns)"
        commit = comite(depozit, parinte, sterse, {}, mesaj)
        dupa = listeaza(depozit, commit)
        if set(fisiere) - set(dupa) != set(sterse) or set(dupa) - set(fisiere):
            raise Refuz("commitul construit nu sterge exact paginile retrase")
        if aplica:
            impinge(depozit, commit, tinta)
        return {"fisiere": len(sterse), "commit": commit, "sterse": directoare}


def listeaza_meta(depozit: str, commit: str) -> dict[str, tuple[str, str]]:
    """Cale -> (mod, sha) din arbore. Modul conteaza: mktree il cere explicit."""
    fisiere = {}
    for rand in git(depozit, "ls-tree", "-r", "-z", commit).decode().split("\0"):
        if rand:
            meta, cale = rand.split("\t", 1)
            mod, tip, sha = meta.split()
            if tip == "blob":
                fisiere[cale] = (mod, sha)
    return fisiere


def _scrie_arbore(depozit: str, fisiere: dict[str, tuple[str, str]], prefix: str = "") -> str:
    """Arbore git construit din (cale -> (mod, sha)), fără să ceară blobs.

    `mktree --missing` scrie obiectul arbore chiar dacă blobs-urile nu sunt descărcate
    local: clona e parțială (`--filter=blob:none`), iar conținutul există deja pe remote.
    """
    noduri: dict = {}
    for cale, meta in fisiere.items():
        rest = cale[len(prefix):]
        if "/" in rest:
            cap, _, _ = rest.partition("/")
            noduri.setdefault(cap, {})[cale] = meta
        else:
            noduri[rest] = meta
    linii = []
    for nume, val in noduri.items():
        if isinstance(val, dict):
            sub = _scrie_arbore(depozit, val, f"{prefix}{nume}/")
            linii.append((f"{nume}/", f"040000 tree {sub}\t{nume}\n"))
        else:
            mod, sha = val
            linii.append((nume, f"{mod} blob {sha}\t{nume}\n"))
    linii.sort(key=lambda x: x[0])          # git cere ordinea arborilor ca nume + "/"
    return git(depozit, "mktree", "--missing",
               intrare="".join(linie for _, linie in linii).encode()).decode().strip()


def comite_orphan(depozit: str, parinte: str, sterse: list[str], mesaj: str) -> str:
    """Commit fără părinte care conține arborele lui `parinte` minus `sterse`.

    „Orphan-push": bucla de istoric a oglinzii se rupe — commitul nou nu are părinte,
    deci paginile grave nu mai rămân în arborele public nici prin ancestry. Arborele se
    rescrie din blobs-urile existente, fără checkout și fără descărcarea fișierelor.
    """
    for cale in sterse:
        if not CALE_SIGURA.fullmatch(cale):
            raise Refuz(f"cale neasteptata, nu o trimit in arborele orphan: {cale!r}")
    fisiere = listeaza_meta(depozit, parinte)
    lipsa = sorted(c for c in sterse if c not in fisiere)
    if lipsa:
        raise Refuz(f"pagini cerute pentru orphan, dar inexistente in arbore: {lipsa[:3]}")
    scoase = set(sterse)
    arbore = _scrie_arbore(depozit, {c: m for c, m in fisiere.items() if c not in scoase})
    return git(depozit, "-c", "user.name=izz-oglinda",
               "-c", "user.email=actions@users.noreply.github.com",
               "commit-tree", arbore, intrare=mesaj.encode("utf-8")).decode().strip()


def impinge_orphan(depozit: str, commit: str, parinte: str, tinta: str | None = None) -> None:
    """Push cu `--force-with-lease` fixat pe `parinte`: dacă oglinda s-a mișcat între timp,
    push-ul e respins, nu suprascrie munca altcuiva."""
    mediu = dict(FARA_DESCARCARI)
    ref = f"refs/heads/{masurare.RAMURA}"
    with tempfile.TemporaryDirectory() as tmp:
        cheie = os.environ.get("MIRROR_DEPLOY_KEY")
        if cheie and tinta is None:
            fisier = os.path.join(tmp, "cheie")
            with open(fisier, "w", encoding="ascii", newline="\n") as f:
                f.write(cheie.strip() + "\n")
            os.chmod(fisier, stat.S_IRUSR | stat.S_IWUSR)
            mediu["GIT_SSH_COMMAND"] = (f"ssh -i {fisier} -o IdentitiesOnly=yes "
                                        "-o StrictHostKeyChecking=accept-new")
            tinta = URL_SSH
        # Un singur push per rulare. Lease-ul cere ca remote-ul sa fie exact `parinte`.
        # Pack THIN, deliberat: clona e partiala (`--filter=blob:none`), iar arborele
        # orphan refera blobs care exista doar pe remote. Un pack complet ar cere
        # descarcarea intregii oglinzi; pack-ul thin se bazeaza pe ce are deja remote-ul.
        git(depozit, "push", f"--force-with-lease={ref}:{parinte}",
            tinta or URL_CITIRE, f"{commit}:{ref}", mediu=mediu)


def orphan(sursa: str, aplica: bool, pagini: set[str], ramura: str | None = None,
           tinta: str | None = None) -> dict:
    """Scoate paginile grave printr-un commit fără părinte, doar pe oglindă.

    Gărzi (decizia Fable): doar pe ramura oglinzii (`RAMURA`), un singur push per
    rulare, `--force-with-lease`; fără pagini nu clonează și nu pushă nimic. Fără
    `--aplica` doar construiește commitul și raportează — dry-run implicit.
    """
    if ramura is not None and ramura != masurare.RAMURA:
        raise Refuz(f"orphan-push doar pe ramura oglinzii ({masurare.RAMURA}), nu pe {ramura!r}")
    verifica_pagini(pagini)
    if not pagini:
        return {"fisiere": 0, "commit": None, "sterse": [], "orphan": True}
    with tempfile.TemporaryDirectory() as tmp:
        depozit = os.path.join(tmp, "oglinda.git")
        parinte = cloneaza(sursa, depozit)
        fisiere = listeaza(depozit, parinte)
        sterse = selecteaza_retrase(fisiere, pagini)
        if not sterse:
            return {"fisiere": 0, "commit": None, "sterse": [], "orphan": True}
        directoare = pagini_din(sterse)
        mesaj = (f"orphan: {len(directoare)} pagini grave scoase din istoricul public "
                 f"(retentie 90 zile)")
        commit = comite_orphan(depozit, parinte, sterse, mesaj)
        # Commitul nu are părinte; arborele lui trebuie să fie exact arborele vechi minus sterse.
        parinti = git(depozit, "rev-list", "--parents", "-n", "1", commit).decode().split()
        if len(parinti) != 1:
            raise Refuz(f"commitul orphan are parinti ({parinti[1:]}), ar fi rescris istoricul")
        dupa = listeaza(depozit, commit)
        if set(fisiere) - set(dupa) != set(sterse) or set(dupa) - set(fisiere):
            raise Refuz("commitul orphan nu sterge exact paginile grave cerute")
        if aplica:
            impinge_orphan(depozit, commit, parinte, tinta)
        return {"fisiere": len(sterse), "commit": commit, "sterse": directoare, "orphan": True}


def pagini_grave() -> set[str]:
    """Paginile din treapta `grav` care au atins pragul de 90 de zile (marcate în manifest)."""
    from generator import anonimizare
    from tools import manifest_retentie

    manifest = manifest_retentie.incarca_manifest()
    return {
        rec["pagina_veche"]
        for rec in manifest.get("decizii", {}).values()
        if rec.get("tier") == anonimizare.GRAVITATE_GRAV
        and rec.get("tier_aplicat_la")
        and rec.get("pagina_veche")
    }


def comanda_orphan(aplica: bool) -> int:
    pagini = pagini_grave()
    if not pagini:
        print(">> orphan: nicio pagina grava la pragul de 90 de zile")
        return 0
    rezultat = orphan(URL_CITIRE, aplica, pagini)
    print(f">> orphan: {len(pagini)} pagini grave la prag, {rezultat['fisiere']} fisiere scoase; " + (
        "nimic de publicat" if rezultat["commit"] is None
        else f"{'PUBLICAT' if aplica else 'simulare'}: {rezultat['commit']}"))
    return 0


def comanda_retrase(aplica: bool) -> int:
    from generator import moderation

    mod = moderation.load()
    pagini = moderation.pagini_retrase(mod)
    for problema in moderation.probleme_retragere(mod):
        print(f"::warning::{problema}")
    if not pagini:
        print(">> retrase: nicio pagina de scos de pe oglinda")
        return 0
    rezultat = retrage(URL_CITIRE, aplica, pagini)
    print(f">> retrase: {len(pagini)} pagini cerute, {len(rezultat['sterse'])} gasite pe oglinda, "
          f"{rezultat['fisiere']} fisiere; " + (
              "nimic de publicat" if rezultat["commit"] is None
              else f"{'PUBLICAT' if aplica else 'simulare'}: {rezultat['commit']}"))
    return 0


def comanda_imagini(aplica: bool) -> int:
    marimi = masurare.arbore()
    rezultat = curata_imagini(URL_CITIRE, aplica)
    inainte = sum(marimi.values())
    dupa = inainte - sum(marimi.get(c, 0) for c in rezultat["sterse"])
    print(f">> {rezultat['imagini']} imagini, {rezultat['pagini']} pagini rescrise; "
          f"{inainte / masurare.MB:,.0f} MB -> ~{dupa / masurare.MB:,.0f} MB; "
          f"{'PUBLICAT' if aplica else 'simulare'}: {rezultat['commit']}")
    return 0


def comanda_plafon(aplica: bool) -> int:
    marimi = masurare.arbore()
    repo_kb = masurare.cere_api(f"repos/{masurare.REPO}")["size"]
    masurare.publica_raport(masurare.raport(marimi, repo_kb))
    masurare.semnaleaza_repo(repo_kb)
    total = sum(marimi.values())
    stare = masurare.verdict(total)
    if stare == "ok":
        return 0
    if stare == "avertizare":
        print(f"::warning::oglinda are {total / masurare.MB:,.0f} MB; la "
              f"{masurare.PLAFON_MB} MB se taie automat cele mai vechi pagini")
        return 0
    rezultat = taie_la_plafon(URL_CITIRE, aplica, marimi, datetime.now(timezone.utc).date())
    ramas = total - rezultat["eliberat"]
    masurare.publica_raport(f"\nDupa taiere: {ramas / masurare.MB:,.0f} MB, {rezultat['pagini']} pagini "
                            f"vechi scoase ({'publicat' if aplica else 'simulare'}).")
    print(f"::warning::plafon: {rezultat['pagini']} pagini vechi taiate, oglinda ramane la "
          f"{ramas / masurare.MB:,.0f} MB")
    if rezultat["in_ttl"]:
        # Asa a pierdut oglinda arhiva in decembrie 2026, luni la rand, fara un semn: publicarea
        # readucea paginile inca in fereastra, iar taierea le scotea din nou, impreuna cu arhiva.
        print(f"::error::plafon: {rezultat['in_ttl']} din paginile taiate sunt inca in fereastra de "
              f"{config.ARTICLE_TTL_DAYS} de zile; publicarea urmatoare le readuce. Articolele curente "
              f"nu mai incap pe oglinda: verifica ARTICLE_LIGHT_PAGES in jobul mirror")
        return 1
    return 1 if masurare.verdict(ramas) == "rosu" else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Curata oglinda GitHub Pages printr-un commit normal.")
    parser.add_argument("comanda", choices=["imagini", "plafon", "retrase", "orphan"])
    parser.add_argument("--aplica", action="store_true", help="publica; fara el e simulare")
    argumente = parser.parse_args()
    comanda = {"imagini": comanda_imagini, "plafon": comanda_plafon,
               "retrase": comanda_retrase, "orphan": comanda_orphan}[argumente.comanda]
    try:
        return comanda(argumente.aplica)
    except Refuz as refuz:
        print(f"::error::{refuz}")
    except subprocess.CalledProcessError as eroare:
        print(f"::error::git a esuat: {(eroare.stderr or b'').decode('utf-8', 'replace')[-500:]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
