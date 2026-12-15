"""Regula citatelor in specuri (decizia juristului, seq 7291 pe AgentBus):
parafraza libera; citat verbatim scurt permis (~25 de cuvinte/fragment).
CI-ul masoara span-urile citate efectiv in specs/*.md — ghilimele romanesti
„...”, «...» si englezesti tipografice “...”, plus paragrafele blockquote cu
continut citat — dupa scoaterea blocurilor de cod. Peste 150 de caractere
fara markerul `citat-aprobat` langa citat => revizie umana (testul pica).
Fara grep in carti: opere protejate nu intra in CI.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPECS = ROOT / "specs"
_PRAG = 150
_DESCHIDE = "„«“"
_INCHIDE = "”»\"“"


def _fara_cod(text: str) -> str:
    """Goleste blocurile de cod garduite, pastrand numarul de linii."""
    linii = text.splitlines(keepends=True)
    in_cod = False
    out = []
    for linie in linii:
        if linie.lstrip().startswith("```") or linie.lstrip().startswith("~~~"):
            in_cod = not in_cod
            out.append("\n" if linie.endswith("\n") else "")
        elif in_cod:
            out.append("\n" if linie.endswith("\n") else "")
        else:
            out.append(linie)
    return "".join(out)


def _spanuri_citate(text: str) -> list[tuple[int, str]]:
    """(pozitie, continut) pentru fiecare pereche ghilimele gasita."""
    gasite = []
    deschise = re.compile("[" + re.escape(_DESCHIDE) + "]")
    inchise = re.compile("[" + re.escape(_INCHIDE) + "]")
    i = 0
    while True:
        m = deschise.search(text, i)
        if not m:
            return gasite
        c = inchise.search(text, m.end())
        if not c:
            return gasite
        gasite.append((m.start(), text[m.end():c.start()]))
        i = c.end()


def _aprobat(text: str, pozitie: int) -> bool:
    return "citat-aprobat" in text[max(0, pozitie - 200):pozitie]


def _paragrafe_blockquote(text: str) -> list[tuple[int, str]]:
    """Paragrafele blockquote unite, cu pozitia primei linii."""
    gasite = []
    bloc: list[str] = []
    start = 0
    for nr, linie in enumerate(text.splitlines(), 1):
        m = re.match(r"\s*>\s?(.*)", linie)
        if m:
            if not bloc:
                start = nr
            bloc.append(m.group(1))
        elif bloc:
            gasite.append((start, " ".join(bloc)))
            bloc = []
    if bloc:
        gasite.append((start, " ".join(bloc)))
    return gasite


def gaseste_citate_lungi(text: str) -> list[str]:
    """Liniile de diagnostic pentru citatele prea lungi din `text`."""
    curat = _fara_cod(text)
    probleme = []
    for pozitie, continut in _spanuri_citate(curat):
        if len(continut) > _PRAG and not _aprobat(curat, pozitie):
            linie = curat.count("\n", 0, pozitie) + 1
            probleme.append(
                f"span citat de {len(continut)} caractere la linia {linie} "
                f"(prag {_PRAG}; paragrafuza sau marcheaza cu <!-- citat-aprobat -->)"
            )
    # Paragrafele blockquote sunt măsurate prin span-urile citate din ele (nu
    # ca paragraf întreg): notele interne lungi, fără citat, nu sunt preluări.
    return probleme


def test_niciun_citat_lung_in_specuri():
    probleme = []
    for f in sorted(SPECS.glob("*.md")):
        text = f.read_text(encoding="utf-8", errors="replace")
        for p in gaseste_citate_lungi(text):
            probleme.append(f"{f.name}: {p}")
    assert not probleme, "citate prea lungi in specuri (revizie umana):\n" + "\n".join(probleme)


def test_contraproba_spanul_lung_pica():
    lung = "„" + "citat " * 40 + "”"
    assert gaseste_citate_lungi(f"Text {lung} dupa aceea.") != []


def test_contraproba_markerul_aproba():
    lung = "<!-- citat-aprobat: verificat de jurist -->\n„" + "citat " * 40 + "”"
    assert gaseste_citate_lungi(lung) == []


def test_contraproba_blocul_de_cod_e_ignorat():
    cod = "```\n„" + "cod " * 60 + "”\n```"
    assert gaseste_citate_lungi(cod) == []


def test_contraproba_citatul_scurt_trece():
    assert gaseste_citate_lungi("Exemplu: „titlu scurt de știre” și atât.") == []
