"use strict";
// Potrivirea pasajelor (static/pasaje.js): regula „mai bine nimic decât ceva care seamănă".
// Partea pură rulează fără dependențe; contractul cu șablonul e verificat în
// tests/test_intrebari.py pe HTML randat.
const assert = require("node:assert/strict");
const { test } = require("node:test");
const P = require("../static/pasaje.js");

const stire = (titlu, ...texte) => ({ titlu, greu: false, pasaje: texte.map((text) => ({ text })) });

test("formele aceluiași cuvânt se potrivesc", () => {
  for (const [a, b] of [["impozitul", "impozitelor"], ["pensii", "pensiile"], ["salariul", "salariului"],
    ["constanta", "constantei"], ["alegeri", "alegerile"], ["orasului", "orasele"], ["taxe", "taxele"],
    ["premier", "premierul"], ["guvern", "guvernului"], ["spital", "spitalele"], ["strada", "strazi"]]) {
    assert.ok(P.potrivesc(a, b), `${a} ~ ${b}`);
  }
});

test("cuvinte diferite care seamănă NU se potrivesc", () => {
  for (const [a, b] of [["ministru", "minister"], ["ministrul", "ministerul"], ["carte", "cartier"],
    ["casa", "casier"], ["pensii", "pensiune"], ["port", "portar"], ["iran", "irak"],
    ["2026", "2027"], ["24", "2400"], ["trafic", "traficant"]]) {
    assert.ok(!P.potrivesc(a, b), `${a} !~ ${b}`);
  }
});

test("rămân doar cuvintele cu înțeles", () => {
  assert.deepEqual(P.cuvinte("Când se închid casieriile din Bistrița?"), ["inchid", "casieriile", "bistrita"]);
  assert.deepEqual(P.cuvinte("Ce s-a întâmplat?"), []);
  assert.deepEqual(P.cuvinte("Cât costă 2.000 de lei?"), ["costa", "2000", "lei"]);
});

test("sigla scrisă cu majuscule trece de lista de cuvinte goale", () => {
  assert.deepEqual(P.cuvinte("Ce lege are UE despre AI?"), ["lege", "ue", "ai"]);
  assert.ok(!P.cuvinte("ce ai spus").includes("ai"));
  assert.ok(!P.cuvinte("CE AI SPUS DESPRE PENSII").includes("ai"));
});

test("recunoaște întrebarea, nu orice căutare", () => {
  assert.ok(P.eIntrebare("cine este luca niculescu"));
  assert.ok(P.eIntrebare("pensii 2027?"));
  assert.ok(!P.eIntrebare("inundatii"));
  assert.ok(!P.eIntrebare("buget 2027"));
});

test("arhiva cere toate cuvintele; unul lipsă înseamnă tăcere", () => {
  const s = stire("Impozitul minim dispare", "Ministerul Finanțelor elimină impozitul minim pe cifra de afaceri din 2027.");
  assert.ok(P.alege("impozitul pe afaceri în 2027", s, false));
  assert.equal(P.alege("impozitul pe afaceri în 2028", s, false), null);
  assert.equal(P.alege("impozitul", s, false), null, "un singur cuvânt nu e întrebare");
});

test("titlul singur nu ajunge: jumătate din cuvinte stau în pasaj", () => {
  const s = stire("Bugetul de stat 2027 pentru sănătate", "Deputații se reunesc luni.");
  assert.equal(P.alege("buget sanatate", s, false), null);
});

test("subiectul greu nu dă niciodată pasaje", () => {
  const s = { ...stire("Accident la Cluj", "Accident la Cluj, trafic blocat."), greu: true };
  assert.equal(P.alege("accident cluj", s, false), null);
  assert.equal(P.alege("accident cluj", s, true), null);
});

test("adresa de plecare acceptă doar o cale de știre de pe site", () => {
  assert.equal(P.caleCurata("/local/incendiu-zoom-beach/"), "/local/incendiu-zoom-beach/");
  for (const rea of ["//evil.ro/x/", "https://evil.ro/", "/local/../x/", "/a/b?x=1", "javascript:alert(1)", "", null]) {
    assert.equal(P.caleCurata(rea), "", String(rea));
  }
});

test("indicativele rămân întregi, iar numerele simple nu se lipesc de cuvinte", () => {
  assert.deepEqual(P.bucati("F-16, A1 și DN17: 5G, 2,5% din 10.500 la 17 decembrie"),
    ["f16", "a1", "si", "dn17", "5g", "2,5", "din", "10500", "la", "17", "decembrie"]);
  assert.equal(P.potrivesc("5g", "5"), false);
});

test("cuvintele scurte au plural din listă, nu din regulă", () => {
  for (const [a, b] of [["lege", "legi"], ["taxa", "taxele"], ["scoala", "scolile"], ["copil", "copiilor"],
    ["pensie", "pensiilor"], ["spital", "spitale"], ["strada", "strazi"], ["energia", "energiei"]]) {
    assert.ok(P.potrivesc(a, b), a + " ~ " + b);
  }
  // Perechi semnalate la revizie (2026-12-23): aceeași formă aproape, alt subiect.
  for (const [a, b] of [["gaza", "gaze"], ["taxe", "taxi"], ["roma", "romi"], ["franta", "franci"],
    ["scoala", "scoate"], ["politie", "politic"], ["pensie", "pensiune"]]) {
    assert.equal(P.potrivesc(a, b), false, a + " / " + b);
  }
});

test("o siglă singură rămâne subiect", () => {
  assert.deepEqual(P.cuvinte("AI?"), ["ai"]);
  assert.deepEqual(P.cuvinte("AI 2026?"), ["ai", "2026"]);
});

test("„de luni” nu e întrebare, „de ce” este", () => {
  assert.equal(P.eIntrebare("de luni crește TVA"), false);
  assert.ok(P.eIntrebare("de ce crește TVA"));
});

test("vorbele lipite în întrebare trebuie să fie apropiate și în text", () => {
  const cauta = (q, s) => P.alege(q, s, false);
  // Cazuri reale, găsite pe arhivă în 2026-12-23: toate cuvintele erau acolo, subiectul nu.
  assert.equal(cauta("Ce se întâmplă cu pensiile speciale?",
    stire("Gorjenii pot cumpăra vechime pentru pensie printr-un contract special",
      "Casa Județeană de Pensii Gorj explică procedura pentru perioadele nelucrate.")), null);
  assert.equal(cauta("Când este Evaluarea Națională 2027?",
    stire("ANAF va corela salariile cu indicatori",
      "Agenția Națională de Administrare Fiscală va implementa un nou sistem automatizat de evaluare începând cu anul 2027.")), null);
  assert.ok(cauta("Când începe extracția de gaze din Neptun Deep?",
    stire("Zăcământul Neptun Deep va aduce sute de milioane de euro",
      "Extracția gazelor din Marea Neagră va începe în 2027.")));
  assert.ok(cauta("Cine a premiat Transelectrica?",
    stire("Transelectrica a fost premiată pentru proiectul energetic", "Transelectrica a fost distinsă la o gală.")));
});

test("primarul nu e primăria, bugetul nu e bugetarul", () => {
  assert.equal(P.potrivesc("primarul", "primaria"), false);
  assert.ok(P.potrivesc("primaria", "primariei"));
  assert.ok(P.potrivesc("primarul", "primarului"));
  assert.equal(P.potrivesc("bugetul", "bugetarilor"), false);
});

test("numerele: zecimala cu punct rămâne întreagă, anul nu se lipește de numărul de după", () => {
  assert.deepEqual(P.bucati("TVA crește cu 2.5% în 2024 300 de firme, 1.250.000 lei"),
    ["tva", "creste", "cu", "2,5", "in", "2024", "300", "de", "firme", "1250000", "lei"]);
});

test("știrea de plecare nu pierde tăcut cuvântul care distinge", () => {
  const s = stire("Primarul Sectorului 4 a primit o amendă", "Primarul Sectorului 4 a primit o amendă de 5.000 de lei.");
  assert.equal(P.alege("Ce amendă a primit primarul Sectorului 1?", s, true), null);
  const cu = P.alege("Ce amendă a primit primarul Sectorului 4 ieri dimineață?", s, true);
  assert.deepEqual(cu.lipsa, ["dimineata"]);
  assert.deepEqual(P.obligatorii("Cât a plătit Dacia pentru F-16 în UE?"), ["dacia", "f16", "ue"]);
});

test("fără niciun cuvânt în titlu, știrea e despre altceva", () => {
  const s = stire("Parcarea supraetajată din Satu Mare va fi inaugurată", "Noua investiție urmează modelul din Oradea.");
  assert.equal(P.alege("Ce investiții sunt la Oradea?", s, false), null);
});

test("mesajul fără pasaj afirmă doar ce s-a verificat", () => {
  const ok = stire("x", "y"), greu = { ...ok, greu: true };
  assert.match(P.deCeNimic(["a"], [null], 1, false), /Nu am putut citi/);
  assert.match(P.deCeNimic(["a"], [greu, null], 2, false), /moarte sau violență/);
  assert.match(P.deCeNimic(["a"], [ok, ok], 3, false), /În cele 2 știri citite/);
  assert.match(P.deCeNimic(["a"], [ok], 1, true), /Economizorul de date/);
  assert.match(P.deCeNimic(["a"], [], 0, false), /Nicio știre din arhivă/);
});

test("cuvintele care sunt și nume interne din JavaScript nu strică potrivirea", () => {
  for (const w of ["constructor", "constructorul", "valueof", "prototype"]) assert.equal(P.potrivesc(w, "pensie"), false);
  assert.ok(P.potrivesc("constructorul", "constructorii"));
});

test("un nume propriu din două cuvinte își păstrează ordinea", () => {
  const s = stire("CFR Cluj și Universitatea Craiova au remizat", "Rezultatul e lipsit de valoare pentru CFR Cluj și Universitatea Craiova.");
  assert.equal(P.alege("Ce rezultat are Universitatea Cluj?", s, false), null);
  assert.ok(P.alege("Ce rezultat are Universitatea Craiova?", s, false));
});

test("sigla AI nu se potrivește cu verbul „ai”", () => {
  assert.equal(P.alege("Ce face AI la școală?", stire("Ce ai la școală", "Ce ai de făcut la școală dacă lipsești."), true), null);
  assert.ok(P.alege("Ce face AI la școală?", stire("AI la școală", "Elevii folosesc AI la școală."), false));
});

test("„2 000 de euro” rămâne obligatoriu, iar numele de la începutul întrebării la fel", () => {
  const s = stire("Primăria dă 5.000 de euro elevilor", "Primăria dă 5.000 de euro elevilor olimpici.");
  assert.equal(P.alege("Cine dă 2 000 de euro elevilor olimpici?", s, true), null);
  assert.deepEqual(P.obligatorii("Universitatea Cluj rezultate"), ["universitatea", "cluj"]);
  assert.deepEqual(P.obligatorii("CE REZULTAT ARE 2027"), ["2027"]);
});
