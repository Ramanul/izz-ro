# Felia 2, PR 2 — criteriul scris, reparația și mostrele după risc (2026-12-05)

Din `Documents\izz-lectura-claude\lista_implementare_izz_20261030.md`, Felia 2 „Frâna”, rândurile 18-20. Mandat: Alexandru, 05.12.2026, „Da, continuă” (după PR 1, #617). Lista cere explicit textele scrise, deci este instrucțiunea explicită cerută de §10 pentru `content/legal/`.

**Scop.**
1. `content/legal/corrections.md` primește trei secțiuni noi, fără să schimbe ce promite deja:
   - **Ce declanșează examinarea** (criteriul): o eroare de fapt sau o vătămare concretă (date personale, victimă identificabilă, risc fizic, o faptă ilegală sau o declarație atribuită greșit unei persoane ori instituții). Simplul dezacord cu tonul sau concluzia nu declanșează examinarea. Un raport nu retrage și nu cere scuze automat: decide un om, după criteriul ăsta.
   - **Retragerea**: când vătămarea e confirmată, articolul se retrage. Durata se spune deschis și se numără de la decizie, nu de la sesizare: o reconstruire completă, 25-39 de minute, plus cel mult 5 minute de cache. Pagina dispare și din arhivă. Fără numele fișierelor interne în textul public.
   - **Reparația**: ce a fost greșit, ce fel de vătămare a produs (fără nimic care să identifice din nou persoana atinsă), o scuză, ce se schimbă ca să nu se repete. Se publică în jurnalul de corecții de pe aceeași pagină (și în fluxul RSS deja existent). Fără plafon: nu limităm câte reparații facem sau cât de vechi e articolul (decizia proprietarului din 30.10).
   Nu promite butonul „M-a rănit” (PR 3, încă neconstruit): calea de azi rămâne „Raportează o eroare” și contact@izz.ro.
2. `tools/revizuire_zilnica.py`: secțiunea **Mostre după risc** (de citit, nu de acționat), cel mult 3 articole ale zilei din două bazine: `ton.subiect_greu` (moarte sau violență în titlu) și acuzație penală în titlu (arestat, condamnat, inculpat, DNA, DIICOT etc.). Ordinea: sinteze C (AI-ul a scris mai mult), apoi articole de la surse noi (`surse_noi`, prima apariție azi), apoi restul; egalitatea se rupe după `sha256(url)` (determinist, fără favorizarea alfabetică a rubricilor). Fiecare rând: de ce a fost ales, titlul, adresa izz.ro (`https://izz.ro/<rubrică>/<slug>/`) și sursa. Lipsă = secțiunea nu apare.
3. Teste: textul paginii conține criteriul, durata și cei patru pași ai reparației; selecția mostrelor (plafon 3, ordine, determinism, nimic când nu e nici subiect greu, nici acuzație penală).

**Măsurat [FAPT], 28.11-04.12.2026:** pe zi 306-957 articole, 4-33 cu subiect greu (1-3 sinteze C) și încă 5-35 cu acuzație penală în titlu (0-2 sinteze C). Deci plafonul de 3 alege, nu doar copiază.

**Consultare (Carbon, 05.12, BLOCAT → acceptat / respins).**
- Acceptat: atribuirea greșită a unei fapte ilegale intră în criteriu; durata se numără de la decizie; fără nume de fișiere interne; „pe cine a atins” devine „ce fel de vătămare”, fără reidentificare; unde se publică reparația; al doilea bazin de risc (acuzații penale); egalitatea după hash, nu după URL.
- Respins: plafonul „în limita capacității”, fiindcă „fără plafon” e decizia proprietarului (lista, rândul 20). „Sursă nouă” nedefinită: e definită în cod (`revizuire_zilnica.py:37`, prima apariție azi).
- Pentru proprietar, nu în PR-ul ăsta: repo-ul `Ramanul/izz-ro` e PUBLIC și ține `data/articles.json`, iar articolul retras rămâne în stare (așa ține retragerea), deci titlul și rezumatul lui rămân citibile pe GitHub. Plus istoricul git al ambelor depozite publice.
- Notat, în afara PR-ului: alertele push deja trimise nu se retrag (sunt manuale, `tools/alerta_push.py`); pagina retrasă dă 404, nu 410 (Worker, zonă protejată).

**Audit pe diff (Arena QUAD 4/4 + Neon, 05.12, cerut de Alexandru: „vorbește cu arena și neon”).** Rapoarte: `.review/frana-pr2/` (local, nepublicat).
- Consens 5/5, aplicat:
  - „Dispare din arhivă” depinde de #617, deci #617 intră primul; textul spune și ce nu dispare (copiile altora, istoricul tehnic).
  - Durata e „de regulă”, „măsurată în prezent”, cu rularea eșuată spusă deschis.
  - „Nimic de făcut” nu mai contrazice mostrele.
  - Regexul pierde „dna”, care după normalizare e și „Dna Popescu”. DNA se caută cu majuscule pe titlul original. Regexul câștigă `fraud*`, `arest`, `corupt*`, `dosarul penal`, `urmărire penală` etc., iar eticheta devine „penal în titlu”. Remăsurat: 6-47 pe zi, 1-4 sinteze C.
- Majoritate, aplicat:
  - egalitatea în ordine se rupe pe pagină, nu pe URL (care poate lipsi);
  - importul `ton` picat nu se mai ascunde sub „nimic”;
  - titlurile externe sunt neutralizate în issue (`@`, `#`, backticks);
  - formulări: „prin ea însăși”, „descris precis”, „ce efect a avut, atât cât e cunoscut”, „pentru partea care ține de noi”, trimitere GDPR spre `/legal/privacy/`.
- Respins, cu motiv:
  - cotă per bazin (1/5): plafonul și ordinea ajung;
  - titlu trunchiat (1/5): regula repo-ului interzice headline-uri trunchiate.
- Pentru proprietar: o scuză publicată poate fi invocată ca recunoaștere (3/5). Riscul e asumat editorial, iar avizul juridic e decizia lui.

**Nu se atinge.** Butonul „M-a rănit” (Worker + KV + Turnstile = resurse noi în cont, acordul proprietarului), pagina „Ce s-a reparat” (Felia 9), `takedown.md` (drepturi de autor, alt subiect), randarea articolelor.

**Limită.** `revizuire_zilnica.py` promitea „o zi normală în trei rânduri”. Cu mostrele, o zi normală are până la 6 rânduri în plus (titlu de secțiune + câte un rând pe mostră): lista le cere explicit („puține, alese după risc”).

**Verificare.** `python -m pytest tests/test_revizuire_zilnica.py tests/test_pagini_legale_frana.py -q`, `python -m ruff check .`, apoi randarea paginii (`python -m generator.main --render-only` sau testul de randare existent pentru `/legal/`).
