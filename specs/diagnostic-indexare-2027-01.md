# Grupare și indexare — măsurători din 1 ianuarie 2027

## 1. De ce sunt puține sinteze
- Bugetul AI (40 apeluri) se consumă integral, dar clusterele trec primele (3 rulări CI citite).
- Regruparea post-AI era plafonată la 3 grupuri/rulare. Pe 10 ferestre de 24h rămâneau nelipite
  1–14 grupuri (medie ~8). Plafonul e acum 9; câștig estimat 10–15% mai multe sinteze, nemăsurat pe live.
- Un apel AI picat tehnic marca grupul ca eșuat definitiv; reparat.
- Neschimbat deliberat: pragurile de potrivire și respingerile „aceeași origine” (6–7 pe rulare).

## 2. Indexare (doar diagnoză, nimic schimbat în reguli)
- `generator/select.py::_dedup` compară titlurile pe toată fereastra de 90 de zile, fără limită de timp.
  Din 51.111 articole din stare rămân 40.298: 10.813 ascunse, din care 6.649 la peste 3 zile de cel care
  le-a ascuns; 9.565 doar pe criteriul „4 cuvinte comune” (Jaccard < 0,55). Exemple citite: știri diferite.
  O pagină deja publicată dispare când apare un titlu mai nou care seamănă.
- Live: 9 din 48 articole din stare (eșantion pe vârste) răspund 404 și lipsesc din sitemap;
  40 din 40 adrese din sitemap răspund 200. Legătura cu cele 4.085 „404” din Search Console e
  probabilă, nu dovedită (lipsește exportul de adrese).
- A doua cale spre 404, din cod: articolele absorbite într-o sinteză sunt scoase din stare, fără
  redirect. Efectul pe live: neverificat.
- „Pagină alternativă cu canonical corect” (7.013): www/http dau 301, `?query` și workers.dev dau 200
  cu canonical pe `izz.ro`. Comportament normal pe eșantion.
- Cloudflare (audit log 8–16 dec., doar citire): nicio modificare de reguli WAF/bot. Ultima regulă
  proprie modificată: 8 nov. (blocare crawlere de antrenare și boți neverificați).

## Aplicat (aprobat de proprietar, 1 ianuarie)
`_dedup` consideră dublură doar titluri publicate la cel mult 72h. Măsurat local: 44.846 pagini publicabile
față de 39.931. Adresa ascunsă în 72h, ca și cea a unui articol absorbit într-o sinteză (de acum înainte), primește
o pagină de mutare (`generator/redirectari.py`). Absorbirile anterioare nu au fost consemnate.

## De comparat în Search Console după update-ul Google din ianuarie
Aceleași ferestre de 28 de zile, înainte (bază: 409 clicuri, 11.532 afișări) și după:
clicuri, afișări, CTR, poziție medie; pagini indexate; „404” (4.085); „alternativă cu canonical” (7.013);
clicuri pe sinteze față de articole cu o singură sursă. Exportul paginilor cu clicuri completează lista
protejată la retenție, azi goală.
