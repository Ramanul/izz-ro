# Întrebări despre o știre: pasaje, nu răspunsuri

**Stare:** implementat 2026-12-23. **Cod:** `generator/intrebari.py`, `templates/_intrebari.html`,
`static/intreaba.js`, `static/pasaje.js`, modul întrebare din `static/search.js`.

## Ce vede cititorul
Sub corpul știrii, înainte de Surse: un câmp, până la trei rânduri „Ce s-a mai scris despre X?"
(doar subiecte cu pagină proprie) și, la sinteze, „De unde vine această știre?". Întrebarea duce la
`/cauta/`, care arată pasaje întregi, deja publicate, cu statut, publicații, dată și cuvintele găsite.

## Decizii și motive
- **Extractiv, fără model generativ.** Un răspuns redactat pe loc ar fi o afirmație a noastră fără
  sursă și fără verificare. Un pasaj întreg poate fi controlat de cititor în două secunde.
- **Tăcere în loc de aproximare.** Fără pasaj spunem câte știri am citit, nu că răspunsul nu există.
- **Versiunile care diferă apar mereu împreună.** Una singură ar părea fapt.
- **Subiect greu (moarte, violență): fără bară, fără subiecte, fără pasaje.** Marcajul e pozitiv: o
  pagină fără `.intrebari-bara` nu e citată, deci o schimbare de șablon duce la tăcere.
- **Întrebarea stă în fragmentul adresei** (`#intreb=…&din=…`), care nu ajunge la server.
- **Căutarea rulează numai pe `/cauta/`**: Pagefind cere `'wasm-unsafe-eval'`, permis doar acolo.
- **Fără rândul „Ce confirmă mai multe publicații?"**: pagina are deja secțiunea, imediat deasupra.
- **Fără microfon** (`Permissions-Policy: microphone=()`; dictarea trimite vocea la un terț) și
  **fără cercuri cu poze de categorii** (banda de categorii face același lucru, mai ușor).

## Regula de potrivire (`alege` în `static/pasaje.js`)
Din arhivă, toate condițiile: cel puțin două cuvinte cu înțeles; măcar unul în titlu; toate în titlu
plus UN enunț din pasaj; jumătate chiar în pasaj; vorbele lipite în întrebare apropiate și în text
(2 poziții, 6 pentru verbul de după „când/cine/ce"); numele proprii în aceeași ordine.
Din știrea de plecare ajung două treimi din cuvinte, dar niciodată fără un număr, o siglă sau un nume
propriu din întrebare; cuvintele lipsă sunt afișate.

## Măsurat pe arhiva live (2026-12-23, 34.676 de știri)
Întrebări scrise de mână; pasajele au fost citite și judecate de un singur evaluator.

| Regula | Set | Întrebări cu pasaj | Pasaje | Pe lângă subiect |
|---|---|---|---|---|
| toate cuvintele în titlu + pasaj | 1 (100) | 53 | 102 | ~17 |
| + vorbe lipite apropiate | 2, nevăzut (60) | 24 | 43 | ~7 |
| + un cuvânt în titlu, un enunț, ordinea numelor | 1 + 2 + 3 (220) | 67 | 112 | ~3 |

Setul 3 (60) a fost scris înainte de ultima regulă. Greutate: +264 de octeți mediană per articol.

## Ce rămâne slab
- Omonimele („buletin de vot" / „buletin electronic") și întrebările de cultură generală.
- O întrebare din trei primește pasaj; restul primesc lista de rezultate și „Caută fără: …".
- Cel mult trei pagini citite; nimic din arhivă când economizorul de date e pornit.
