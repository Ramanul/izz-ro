#!/usr/bin/env python
"""Smoke-test pe site-ul LIVE — verifica regulile de format ale ownerului dupa deploy.

  BASE_URL=https://izz.ro python tools/smoke_live.py    # 0 = ok, 1 = incalcari

Ruleaza in GitHub Actions (runnerii au acces la internet; sandbox-urile de dev nu).
La exit!=0 ownerul e anuntat automat de GitHub. Verifica LIVE, nu codul — prinde
si regresiile de deploy/cache, nu doar pe cele de cod.

Reguli verificate (CLAUDE.md sectiunea 7, decizia ownerului):
  home:    descriptorul "Raportul stirilor principale" prezent; carduri cu linia
           Sursa:/Surse: cu nume-LINK extern; fara "Citeste"; fara "Provenienta"
  articol: fara disclaimerul metodologic (traieste doar in /legal/method);
           exact un sources-box cu linkuri externe; fara btn-source
"""
import datetime as dt
import html
from html.parser import HTMLParser
import http.client
import os
import random
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

FRESH_MAX_HOURS = 48   # cel mai nou articol de pe live trebuie sa fie mai recent de-atat

BASE = os.getenv("BASE_URL", "https://izz.ro").rstrip("/")
# Originea de build, fara WAF-ul zonei. `deploy-failover.yml` si `monitor.yml` folosesc deja
# acelasi principiu: un challenge servit runnerului e INCONCLUIENT, nu un defect de continut.
# Se foloseste DOAR cand primarul ne-a servit un challenge — altfel verificam exact domeniul.
FALLBACK = os.getenv("SMOKE_FALLBACK_BASE",
                     "https://izz-ro.andifreelancer2.workers.dev").rstrip("/")
N_ARTICLES = 5
# Standalone probe: the contract test keeps these route prefixes in sync with config.
ARTICLE_CATEGORIES = {"general", "regional", "judetean", "local", "politic", "economic",
                      "extern", "sport", "ai", "tech", "auto", "sanatate", "cultura",
                      "lifestyle", "discounturi"}
UA = {"User-Agent": "izz-smoke/1.0 (+https://izz.ro)"}
# Semnele interstitialului anti-bot Cloudflare (corp sau antet). „Just a moment" e titlul
# paginii de challenge; `cf-chl`/`challenge-platform` sunt in markup-ul si JS-ul ei.
_CHALLENGE_MARKS = (b"cf-chl", b"challenge-platform", b"Just a moment", b"__cf_chl")

fails: list = []


class _ArticleMarkup(HTMLParser):
    """Distinguish the retired notice paragraph from functional correction notices."""

    def __init__(self, html: str):
        super().__init__()
        self.legacy_notice = False
        self.images: list[str] = []
        self._archive_figure = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "p" and "notice" in classes:
            self.legacy_notice = True
        if tag == "figure":
            self._archive_figure = "arhiva-foto" in classes
        if tag == "img" and ("article-art" in classes or self._archive_figure):
            self.images.append(attrs.get("src") or "")

    def handle_endtag(self, tag):
        if tag == "figure":
            self._archive_figure = False


def _article_paths(sitemap: str) -> list[str]:
    paths = []
    for url in re.findall(r"<loc>([^<]+)</loc>", sitemap):
        path = urlsplit(url).path
        parts = path.strip("/").split("/")
        if len(parts) == 2 and parts[0] in ARTICLE_CATEGORIES:
            paths.append(path)
    return paths


def _origin_for(path: str) -> str:
    """Originea pentru `path`: pe `izz-ro.<cont>.workers.dev`, comuta pe ciobul potrivit."""
    if not (BASE.startswith(("https://izz-ro.", "http://izz-ro.")) and BASE.endswith(".workers.dev")):
        return BASE
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from generator import shard
    return shard.workers_origin_for(BASE, path)


def _descriptor() -> str:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from generator import config
    return html.escape(config.SITE["descriptor"])


def _check_article_images(markup: _ArticleMarkup, page: str) -> None:
    """Photos are optional; every photo actually emitted must load as an image."""
    for src in markup.images:
        media = urlsplit(src)
        base_url = _origin_for(media.path or "/")
        base = urlsplit(base_url)
        ok_art = False
        # A photo probe only needs HTTP(S). The explicit transport cannot open local
        # files or any of urllib's other URL schemes, even with malformed page markup.
        detail = ""
        if (src and media.scheme in ("", "http", "https") and media.path
                and base.scheme in ("http", "https") and base.hostname):
            allowed_hosts = {base.hostname, urlsplit(BASE).hostname}
            if base.hostname in {"izz.ro", "www.izz.ro"}:
                allowed_hosts.update({"izz.ro", "www.izz.ro"})
            target = base_url + media.path + ("?" + media.query if media.query else "")
            for _ in range(5):
                address = urlsplit(target)
                if address.scheme not in {"http", "https"} or address.hostname not in allowed_hosts:
                    break
                connection = None
                try:
                    transport = (http.client.HTTPSConnection if address.scheme == "https"
                                 else http.client.HTTPConnection)
                    connection = transport(address.hostname, address.port, timeout=30)
                    apath = address.path + ("?" + address.query if address.query else "")
                    connection.request("GET", apath, headers=UA)
                    response = connection.getresponse()
                    if response.status in {301, 302, 303, 307, 308}:
                        target = urljoin(target, response.getheader("Location", ""))
                        continue
                    content_type = response.getheader("Content-Type", "")
                    size = len(response.read())
                    detail = f" (HTTP {response.status}, {content_type}, {size} bytes)"
                    ok_art = response.status == 200 and content_type.startswith("image/") and size > 5000
                    break
                except Exception as exc:
                    detail = f" ({type(exc).__name__})"
                    break
                finally:
                    if connection is not None:
                        connection.close()
        check(ok_art, page, "fotografia de pe pagina se incarca real (>5KB)" + detail)


def _e_challenge(exc: Exception) -> bool:
    """True daca exceptia e un challenge anti-bot Cloudflare, nu un raspuns de site.

    Corpul se citeste O SINGURA data si se tine minte pe obiectul exceptiei: acelasi
    `HTTPError` trece de doua ori pe aici (o data in reincercare, o data la alegerea
    originii), iar `exc.read()` consuma stream-ul — la a doua citire ar iesi b'' si un
    challenge servit fara antet `cf-mitigated` ar fi ratat exact cand conta.
    """
    if not isinstance(exc, urllib.error.HTTPError):
        return False
    if str((exc.headers or {}).get("cf-mitigated", "")).lower() == "challenge":
        return True
    corp = getattr(exc, "_izz_corp", None)
    if corp is None:
        try:
            corp = exc.read(4096)
        except Exception:  # noqa: BLE001 - daca nu pot citi corpul, nu e challenge dovedit
            return False
        try:
            exc._izz_corp = corp
        except Exception:  # noqa: BLE001 - obiect fara __dict__: fara cache, dar corect
            pass
    return any(marca in corp for marca in _CHALLENGE_MARKS)


def _interstitial(html: str) -> bool:
    """Acelasi challenge, dar servit cu 200 (Cloudflare o face cand clientul nu e „browser")."""
    cap = html[:4000].encode("utf-8", "replace")
    return any(marca in cap for marca in _CHALLENGE_MARKS)


def get(path: str) -> str:
    req = urllib.request.Request(_origin_for(path) + path, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def head(path: str):
    """Returneaza headerele raspunsului (fara corp) pentru un path pe live."""
    req = urllib.request.Request(_origin_for(path) + path, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.headers, r


def _get_cu_reincercare(path: str, incercari: int = 2, pauza: float = 5.0) -> str:
    """`get` cu o a doua incercare pe erori TRANZITORII (retea, 5xx).

    `monitor.yml` reincearca de trei ori din exact acelasi motiv: o singura eroare de retea pe
    un esantion de cinci articole transforma un site sanatos in job rosu.
    """
    ultima: Exception | None = None
    for i in range(incercari):
        try:
            return get(path)
        except urllib.error.HTTPError as exc:
            ultima = exc
            if exc.code < 500 or _e_challenge(exc):
                raise
        except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
            ultima = exc
        if i + 1 < incercari:
            time.sleep(pauza)
    raise ultima  # type: ignore[misc]


def check(cond: bool, page: str, rule: str) -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {rule}")
    if not cond:
        fails.append(f"{page}: {rule}")


def _alege_originea() -> str:
    """Primarul sau, la challenge, originea de build. Nu ridica: daca ambele cad, primul `get`
    din `main` pica la fel ca inainte (rosul ramane semnalul corect pentru un site jos)."""
    global BASE
    try:
        home = _get_cu_reincercare("/")
        if not _interstitial(home):
            return home
    except Exception as exc:  # noqa: BLE001
        if not _e_challenge(exc):
            raise
        print(f"::warning::izz.ro a servit un bot challenge runnerului ({exc})")
    else:
        print("::warning::izz.ro a servit interstitialul de challenge cu HTTP 200")
    if not FALLBACK:
        raise urllib.error.URLError("challenge pe izz.ro si SMOKE_FALLBACK_BASE e gol")
    print(f"reiau probele pe originea de build {FALLBACK} — ACELASI build, fara WAF-ul zonei "
          f"(stratul public rămâne acoperit de uptime-monitor, care trateaza challenge-ul separat)")
    BASE = FALLBACK
    return get("/")


def main() -> int:
    print(f"=== smoke live pe {BASE} ===")

    print("home:")
    home = _alege_originea()
    cards = re.findall(r'<article class="card.*?</article>', home, re.S)
    # Din config, nu scris aici: textul s-a schimbat o data si proba a ramas la cel vechi.
    check(_descriptor() in home, "/", "descriptorul brand prezent")
    check(len(cards) >= 10, "/", f"minim 10 carduri (gasite: {len(cards)})")
    check("Proveniență" not in home, "/", "eticheta 'Proveniență' nu exista (doar Sursă/Surse)")
    check(all('class="sources-inline"' in c for c in cards), "/", "fiecare card are linia de surse")
    check(all(re.search(r'sources-inline[^§]*?<a href="http', c, re.S) for c in cards),
          "/", "numele surselor sunt linkuri externe pe fiecare card")
    check(">Citește<" not in home and "read-more" not in home, "/", "fara CTA 'Citește' pe carduri")

    # PWA: un audit extern (4 oct 2026) a raportat „manifest.json lipseste, PWA rupt". In cod
    # manifestul exista, e linkat in <head> si e testat (`tests/test_pwa.py`), iar `/manifest.json`
    # nu e o cale standard — deci raportul era o masuratoare a altei intrebari. Intrebarea REALA,
    # singura care nu se poate verifica din sandboxul de dev (fara egress catre izz.ro): serveste
    # Cloudflare tipul corect de continut? Un `Content-Type` generic face Chromium sa ignore
    # manifestul TACUT — instalarea nu merge, dar nimic nu se plange.
    print("PWA / manifest:")
    try:
        headers, _ = head("/static/site.webmanifest")
        ct = headers.get("Content-Type", "")
        check("manifest" in ct, "/static/site.webmanifest",
              f"Content-Type e de manifest (primit: {ct or 'lipsa'})")
    except Exception as e:
        check(False, "/static/site.webmanifest", f"manifestul se descarca ({e})")

    print("prospetime:")
    sitemap = get("/sitemap.xml")
    # cel mai nou lastmod de articol (data publicarii) -> deploy-ul chiar publica
    # continut proaspat. Prinde site-ul INGHETAT (deploy sarit), pe care verificarile
    # de format nu-l vad. (5-9 iul 2026: [skip ci] pe commit sarea build-ul Cloudflare.)
    lastmods = re.findall(r"<lastmod>(\d{4}-\d{2}-\d{2})</lastmod>", sitemap)
    newest = max(lastmods) if lastmods else "—"
    fresh = False
    try:
        age_h = (dt.datetime.now(dt.timezone.utc).date() - dt.date.fromisoformat(newest)).days * 24
        fresh = age_h <= FRESH_MAX_HOURS
    except ValueError:
        pass
    check(fresh, "/sitemap.xml",
          f"cel mai nou articol e recent (lastmod {newest}, prag {FRESH_MAX_HOURS}h)")

    print(f"articole (esantion {N_ARTICLES} din sitemap):")
    arts = _article_paths(sitemap)
    random.shuffle(arts)
    check(len(arts) >= N_ARTICLES, "articole", "esantionul are suficiente articole")
    with_cover = 0
    with_art = 0
    first_art = ""
    for p in arts[:N_ARTICLES]:
        html = get(p)
        page = p[:60]
        markup = _ArticleMarkup(html)
        check(not markup.legacy_notice, page, "fara disclaimer metodologic pe articol")
        check(html.count('class="sources-box"') == 1, page, "exact un sources-box")
        check(re.search(r'sources-box.*?<a href="http', html, re.S) is not None,
              page, "sursele din box sunt linkuri externe")
        check("btn-source" not in html, page, "fara btn-source")
        # og:image: fie coperta PROPRIE a articolului (fereastra recenta,
        # `OG_COVER_MAX_ARTICLES`), fie coperta CATEGORIEI pentru arhiva. Oricare ar fi,
        # fisierul trebuie sa se incarce: un og:image care da 404 e mai rau decat niciunul,
        # fiindca retelele sociale il cacheaza ca imagine stricata.
        m = re.search(r'property="og:image" content="([^"]+)"', html)
        cover_url = m.group(1) if m else ""
        check(bool(cover_url), page, "articolul are og:image")
        if "/cover.jpg" in cover_url:
            with_cover += 1
        if cover_url:
            cpath = re.sub(r"^https?://[^/]+", "", cover_url)
            try:
                req = urllib.request.Request(_origin_for(cpath) + cpath, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    ok_img = (r.headers.get("Content-Type", "").startswith("image/")
                              and len(r.read()) > 5000)
            except Exception:
                ok_img = False
            check(ok_img, page, "og:image exista si e imagine reala (>5KB)")
        # Since 17 Oct the article deliberately omits generated decoration when no photo
        # exists. Check real photos, including archive portraits, without requiring one.
        _check_article_images(markup, page)
        if markup.images:
            with_art += 1
            first_art = first_art or markup.images[0]
    print(f"  .. {with_art}/{N_ARTICLES} din esantion au fotografie (optional)")
    print(f"  .. {with_cover}/{N_ARTICLES} din esantion au coperta og proprie "
          f"(restul folosesc coperta categoriei -- normal pe arhiva)")

    # headere de securitate + cache (livrate 2026-07-12): verifica pe LIVE ca
    # Cloudflare chiar le serveste din _headers, nu doar ca fisierul exista in repo.
    print("headere (securitate + cache):")
    try:
        hd, _ = head("/")
        check("Strict-Transport-Security" in hd, "/", "HSTS prezent pe live")
        check("Content-Security-Policy" in hd, "/", "CSP prezent pe live")
        check(hd.get("X-Content-Type-Options", "").lower() == "nosniff",
              "/", "X-Content-Type-Options: nosniff pe live")
    except Exception as e:
        check(False, "/", f"headerele HTML se citesc pe live ({e})")

    # cache pe o imagine reala de articol: trebuie sa fie lung (max-age >= 1 zi),
    # nu TTL-ul implicit de 4h (regula ignorata daca pattern-ul n-are '/' -- fix 2026-07-12)
    if first_art:
        ipath = re.sub(r"^https?://[^/]+", "", first_art)
        try:
            hd, _ = head(ipath)
            cc = hd.get("Cache-Control", "")
            m = re.search(r"max-age=(\d+)", cc)
            age = int(m.group(1)) if m else 0
            check(age >= 86400, ipath[:60], f"cache imagine >= 1 zi (Cache-Control: {cc or 'lipsa'})")
        except Exception as e:
            check(False, ipath[:60], f"headerele imaginii se citesc pe live ({e})")

    # LIVRABILITATE + regresie vizuala (2026-07-13): prinde clasa de bug in care un
    # fix corect in cod NU ajunge la utilizator. /static/* se serveste immutable/30d;
    # daca un CSS/JS n-are ?v= content-hash, o schimbare (ex. culoarea unui placeholder)
    # ramane blocata in cache-ul vizitatorului pana la 30 de zile. Verificam pe LIVE.
    print("livrabilitate (cache-busting + placeholder carduri):")
    assets = re.findall(r'(?:href|src)="([^"]*/static/[^"]+)"', home)
    code_assets = [a for a in assets if ".css" in a or ".js" in a]
    unversioned = [a for a in code_assets if "?v=" not in a]
    check(not unversioned, "/",
          f"CSS/JS servite cu ?v= content-hash (neversionate: {unversioned or 'niciuna'})")
    # placeholder-ul .card-media NU trebuie sa aiba fundal inchis (--ink) -> altfel la
    # click pe o rubrica licarea dreptunghiuri negre pana se decodeaza coperta lazy
    css_url = next((a for a in code_assets if ".css" in a), "")
    if css_url:
        cpath = re.sub(r"^https?://[^/]+", "", css_url)
        try:
            css = get(cpath)
            m = re.search(r"\.card-media\s*\{([^}]*)\}", css)
            bgm = re.search(r"background:\s*([^;]+)", m.group(1)) if m else None
            bg = bgm.group(1).strip() if bgm else ""
            check(bg != "" and "var(--ink)" not in bg, cpath[:50],
                  f"placeholder .card-media nu e fundal inchis (background: {bg or 'negasit'})")
        except Exception as e:
            check(False, cpath[:50], f"styles.css se citeste pe live ({e})")

    if fails:
        print(f"\nFAIL — {len(fails)} incalcari pe live:")
        for f in fails:
            print("  -", f)
        # Adnotarile se citesc din API-ul de check-runs; jurnalele binare ale jobului nu sunt
        # intotdeauna accesibile (masurat 2026-10-11: `gh run view --log-failed` -> EOF pe
        # repo-ul asta, iar adnotarea automata spune doar „exit code 1"). Fara astea, un esec
        # de smoke e nediagnosticabil din afara browserului.
        for f in fails[:10]:
            print(f"::error title=smoke live::{f}")
        if len(fails) > 10:
            print(f"::error title=smoke live::... si alte {len(fails) - 10} incalcari (jurnalul)")
        return 1
    print("\nOK: site-ul live respecta formatul.")
    return 0


if __name__ == "__main__":
    # Windows: cp1252 nu are „ș"/„ț", deci un `print` cu diacritice arunca
    # UnicodeEncodeError si scriptul iese cu 1 — indistingibil de un esec real de
    # continut. Masurat 2026-08-20: `qa_check.py` iesea cu 1 pe date valide, iar cu
    # PYTHONIOENCODING=utf-8 cu 0. In CI (Linux, UTF-8) nu se vede. Acelasi idiom ca
    # in `scan_homepages.py`, extins la toate punctele de intrare cu diacritice.
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
