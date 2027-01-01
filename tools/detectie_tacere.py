#!/usr/bin/env python3
"""Detecția tăcerii: verifică că mecanismele-cheie chiar rulează (PLAN UNIFICAT #10).

Un cron care moare tăcut arată identic, din afară, cu un sistem sănătos — uptime-ul
poate fi verde pe un site înghețat. Unelta verifică CABLAJUL (ultimul commit de conținut,
ultima rulare a fiecărui workflow programat, eșecurile consecutive ale publicării) și
EFECTUL: vârsta celei mai noi știri servite de site. Orice depășire de plafon = tăcere.

De ce și efectul: între 30 dec 2026 și 1 ian 2027 publicarea a picat de nouă ori la rând.
Alerta #638 s-a deschis, dar (1) nu chema pe nimeni, iar editarea ei nu trimite notificări;
(2) s-a închis singură pe 1 ian la 08:52, cu site-ul tot pe 29 decembrie, fiindcă PR-ul de
reparație atinsese `data/articles.json` și commitul lui trecea drept conținut nou.

Ieșiri: 0 = totul viu; 1 = tăcere detectată (detalii în stdout + alerta.md);
2 = nu am putut verifica (fail-closed: tăcerea detectorului e tot tăcere).
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_probe  # noqa: E402

# (workflow, plafon_ore): cât maxim poate tăcea un mecanism viu. Plafoanele sunt calibrate pe
# CADENȚA MĂSURATĂ (gh run list, 100 de rulări per workflow, 2026-10-11), nu pe cron-ul scris:
# GitHub livrează cererile `schedule` rarite, iar cron-ul de pe hârtie nu spune nimic despre
# ce se întâmplă în realitate. Măsurat atunci — median / p90 / maxim, în ore:
#   build.yml   5,1 / 7,0 / 9,0      monitor.yml 4,8 / 6,8 / 8,9
#   smoke.yml   0,8 / 4,5 / 7,6      feedcheck   23,8 / ~25 / 25 (fără golurile de dinainte
#                                                          de activarea programării)
# Vechile plafoane erau 6h pentru primele trei: 20% dintre intervalele NORMALE ale build.yml
# depășeau 6h, deci detectorul suna la fiecare ~a cincea rulare — și a sunat: două alerte în
# două zile (9 și 10 octombrie), ambele pe mecanisme care rulau normal, doar târziu. O alertă
# care sună pe normal e o alertă ignorată. 12h = maximul măsurat + ~30% marjă; feedcheck 30h.
MECANISME = [
    ("build.yml", 12),
    ("monitor.yml", 12),
    ("smoke.yml", 12),
    ("feedcheck.yml", 30),
]
# Cadența de conținut: măsurată pe ultimele 200 de commituri ale `data/articles.json`
# (2026-09-01 → 2026-10-11): mediană 4,7h, p90 6,9h, maxim 15,0h. Plafonul vechi de 6h cădea
# sub p90, deci alerga pe gol; 12h prinde o înghețare reală (inclusiv cele două ferestre de
# 14-15h din istoric) fără să confunde o întârziere de planificator cu o avarie.
PLAFON_CONTINUT_ORE = 12
# Commitul pipeline-ului (`build.yml`). Orice alt commit pe fișier (reparații, reformatări)
# nu e conținut publicat și nu are voie să închidă alerta.
MESAJ_CONTINUT = "update content"
# Vârsta celei mai noi știri de pe LIVE. Nu 6h: pe 247 de intervale între publicări
# (2026-10-15 → 2026-12-29) mediana e 6,1h, deci 126 ar fi sunat pe normal. Peste 12h sunt
# 19, peste 18h 5, peste 24h 2. Avaria obișnuită o prinde mai repede regula de eșecuri.
PLAFON_LIVE_ORE = 18
ORIGINI_LIVE = ("https://izz.ro", "https://izz-ro.andifreelancer2.workers.dev")
# Un singur eșec se repară de obicei singur la rularea următoare (19 din 32 de serii, 500 de
# rulări, sept-dec 2026); două la rând înseamnă că publicarea e oprită.
ESECURI_LA_RAND = 2
TITLU_ALERTA = "ALERTA tacere pipeline"
REAMINTIRE_ORE = 12


def _gh(*args: str) -> str:
    rezultat = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if rezultat.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:2])} a eșuat: {rezultat.stderr.strip()[:200]}")
    return rezultat.stdout


def _varsta_ore(iso: str, acum: datetime) -> float:
    moment = datetime.fromisoformat(iso.strip().replace("Z", "+00:00"))
    return (acum - moment).total_seconds() / 3600.0


def ultimul_commit_continut(acum: datetime, repo: str) -> float | None:
    """Vârsta în ore a ultimului commit de conținut al pipeline-ului; None dacă nu există."""
    # -X GET obligatoriu: gh api cu flag-uri de campuri (-f/-F) face implicit POST,
    # iar POST pe /commits intoarce 404 (prins la prima rulare reala, 2026-09-05).
    iesire = _gh("api", f"repos/{repo}/commits", "-X", "GET", "-f", "path=data/articles.json",
                 "-F", "per_page=50", "--jq",
                 f'[.[] | select(.commit.message | startswith("{MESAJ_CONTINUT}"))][0].commit.committer.date')
    date = iesire.strip()
    return _varsta_ore(date, acum) if date and date != "null" else None


def ultima_rulare(workflow: str, acum: datetime, repo: str) -> float | None:
    """Vârsta în ore a ultimei rulări a workflow-ului; None dacă nicio rulare."""
    iesire = _gh("run", "list", "--workflow", workflow, "--repo", repo,
                 "--limit", "1", "--json", "createdAt", "--jq", ".[0].createdAt")
    date = iesire.strip()
    return _varsta_ore(date, acum) if date and date != "null" else None


def esecuri_la_rand(workflow: str, repo: str) -> int:
    """Câte dintre ultimele rulări ÎNCHEIATE au picat una după alta (anulările nu contează)."""
    iesire = _gh("run", "list", "--workflow", workflow, "--repo", repo, "--status", "completed",
                 "--limit", "20", "--json", "conclusion", "--jq", ".[].conclusion")
    numar = 0
    for verdict in iesire.split():
        if verdict == "success":
            break
        numar += verdict in {"failure", "timed_out", "startup_failure"}
    return numar


def verifica_live() -> str | None:
    """Problema de prospețime de pe site, sau None. Prima origine care răspunde clar decide.

    Un challenge sau o rețea picată („unknown") nu e dovadă de îngheț: se trece la originea
    următoare, iar disponibilitatea rămâne treaba lui `monitor.yml`.
    """
    for origine in ORIGINI_LIVE:
        stare = public_probe.probe_site(origine, max_age_hours=PLAFON_LIVE_ORE)
        print(f"live {origine}: {stare.state}: {stare.detail}")
        if stare.state != "unknown":
            return None if stare.state == "ok" else f"live {origine}: {stare.detail}"
    return None


def _antet(repo: str) -> str:
    """Mențiunea e cea care trimite notificarea: botul deschide issue-ul fără destinatar."""
    return f"@{repo.split('/')[0]} publicarea pe izz.ro cere atenție.\n\n"


def reaminteste(repo: str, acum: datetime, text: str) -> bool:
    """Comentariu nou pe alerta deja deschisă, cel mult unul la REAMINTIRE_ORE.

    Workflow-ul doar editează corpul issue-ului, iar o editare nu notifică pe nimeni.
    """
    iesire = _gh("issue", "list", "--repo", repo, "--state", "open", "--search",
                 f"{TITLU_ALERTA} in:title", "--json", "number,createdAt", "--jq",
                 '.[0] | select(. != null) | [.number, .createdAt] | @tsv')
    if not iesire.strip():
        return False  # prima alertă: o deschide workflow-ul, cu mențiunea în corp
    numar, deschisa = iesire.split()
    # `gh issue list --json comments` da doar prima pagina (100): dupa ~50 de zile de alerta
    # deschisa, „ultimul comentariu" ar fi ramas inghetat si am fi comentat la fiecare rulare.
    comentarii = _gh("api", "--paginate", f"repos/{repo}/issues/{numar}/comments",
                     "--jq", ".[].created_at").split()
    ultimul = max([deschisa, *comentarii])
    if _varsta_ore(ultimul, acum) < REAMINTIRE_ORE:
        return False
    _gh("issue", "comment", numar, "--repo", repo, "--body", text)
    return True


def _incearca_reamintirea(repo: str, acum: datetime, text: str) -> None:
    """Reamintirea nu are voie sa schimbe codul de iesire al detectorului."""
    try:
        reaminteste(repo, acum, text)
    except (RuntimeError, ValueError) as exc:
        print(f"reamintirea nu a plecat: {exc}")


def constata(repo: str, acum: datetime) -> list[str]:
    """Toate încălcările de tăcere, ca mesaje citibile. Lista goală = totul viu."""
    probleme: list[str] = []
    varsta = ultimul_commit_continut(acum, repo)
    if varsta is None:
        probleme.append("commit de conținut: niciunul găsit pe data/articles.json")
    elif varsta > PLAFON_CONTINUT_ORE:
        probleme.append(f"conținut înghețat: ultimul commit pe data/articles.json "
                        f"are {varsta:.1f}h (plafon {PLAFON_CONTINUT_ORE}h)")
    for workflow, plafon in MECANISME:
        varsta = ultima_rulare(workflow, acum, repo)
        if varsta is None:
            probleme.append(f"workflow `{workflow}`: nicio rulare înregistrată")
        elif varsta > plafon:
            probleme.append(f"workflow `{workflow}` tăcut: ultima rulare "
                            f"{varsta:.1f}h în urmă (plafon {plafon}h)")
    esecuri = esecuri_la_rand("build.yml", repo)
    if esecuri >= ESECURI_LA_RAND:
        probleme.append(f"publicarea a picat de {esecuri} ori la rând (`build.yml`)")
    live = verifica_live()
    if live:
        probleme.append(live)
    return probleme


def main() -> int:
    repo = os.environ.get("GITHUB_REPOSITORY", "Ramanul/izz-ro")
    acum = datetime.now(timezone.utc)
    try:
        probleme = constata(repo, acum)
    except (RuntimeError, ValueError) as exc:
        mesaj = f"Detectorul nu a putut verifica ({exc}). Tăcerea detectorului e tot tăcere."
        print(f"NECLAR: {mesaj} Trateaz-o ca incident.")
        Path("alerta.md").write_text(
            "## Tăcere pipeline — NECLAR — " + acum.isoformat(timespec="seconds") + "\n\n"
            + _antet(repo) + mesaj + "\n",
            encoding="utf-8",
        )
        _incearca_reamintirea(repo, acum, _antet(repo) + mesaj)
        return 2
    if not probleme:
        print("OK: mecanismele programate au rulat în plafon.")
        return 0
    print("TĂCERE DETECTATĂ:")
    for p in probleme:
        print(f"  - {p}")
    alerta = ("## Tăcere pipeline — " + acum.isoformat(timespec="seconds") + "\n\n"
              + _antet(repo) + "\n".join(f"- {p}" for p in probleme) + "\n")
    Path("alerta.md").write_text(alerta, encoding="utf-8")
    _incearca_reamintirea(repo, acum, alerta)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
