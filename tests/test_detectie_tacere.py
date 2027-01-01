"""Detectorul de tăcere: logica de verdict, izolată de rețea (gh e stub-uit)."""
from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("detectie_tacere", ROOT / "tools" / "detectie_tacere.py")
dt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dt)
VERIFICA_LIVE, ESECURI_LA_RAND, REAMINTESTE = dt.verifica_live, dt.esecuri_la_rand, dt.reaminteste
Obs = dt.public_probe.Observation


@pytest.fixture(autouse=True)
def _fara_retea(monkeypatch):
    """Nicio probă reală: fiecare test își declară singur avaria."""
    monkeypatch.setattr(dt, "verifica_live", lambda: None)
    monkeypatch.setattr(dt, "esecuri_la_rand", lambda wf, repo: 0)
    monkeypatch.setattr(dt, "reaminteste", lambda repo, acum, text: False)


def _live(monkeypatch, *stari):
    raspunsuri = iter(stari)
    monkeypatch.setattr(dt.public_probe, "probe_site", lambda url, max_age_hours: next(raspunsuri))
    return VERIFICA_LIVE()


def test_stirea_veche_de_pe_live_e_alerta_chiar_daca_exista_commit_nou(monkeypatch):
    """1 ian 2027: commitul de reparatie a inchis alerta cu site-ul inghetat de 62h."""
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 0.1)
    monkeypatch.setattr(dt, "ultima_rulare", lambda wf, acum, repo: 0.1)
    monkeypatch.setattr(dt, "verifica_live", lambda: "live https://izz.ro: conținut înghețat")
    assert dt.constata("Ramanul/izz-ro", datetime.now(timezone.utc)) == ["live https://izz.ro: conținut înghețat"]


def test_live_neconcludent_trece_la_originea_urmatoare(monkeypatch):
    assert "63h" in _live(monkeypatch, Obs("unknown", "challenge"), Obs("error", "63h"))
    assert _live(monkeypatch, Obs("unknown", "challenge"), Obs("unknown", "retea")) is None
    assert _live(monkeypatch, Obs("ok", "1h")) is None


@pytest.mark.parametrize("esecuri, alerte", [(0, 0), (1, 0), (2, 1), (9, 1)])
def test_publicarea_picata_de_doua_ori_la_rand_e_alerta(monkeypatch, esecuri, alerte):
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 1.0)
    monkeypatch.setattr(dt, "ultima_rulare", lambda wf, acum, repo: 0.1)
    monkeypatch.setattr(dt, "esecuri_la_rand", lambda wf, repo: esecuri)
    assert len(dt.constata("Ramanul/izz-ro", datetime.now(timezone.utc))) == alerte


@pytest.mark.parametrize("istoric, asteptat", [
    ("failure\nfailure\nsuccess\nfailure\n", 2), ("success\nfailure\n", 0),
    ("failure\ncancelled\nfailure\nsuccess\n", 2), ("", 0),
])
def test_numaratoarea_esecurilor_se_opreste_la_prima_reusita(monkeypatch, istoric, asteptat):
    monkeypatch.setattr(dt, "_gh", lambda *a: istoric)
    assert ESECURI_LA_RAND("build.yml", "Ramanul/izz-ro") == asteptat


def test_commitul_de_continut_e_doar_al_pipeline_ului(monkeypatch):
    apeluri = []
    monkeypatch.setattr(dt, "_gh", lambda *a: apeluri.append(a) or "null")
    assert dt.ultimul_commit_continut(datetime.now(timezone.utc), "Ramanul/izz-ro") is None
    assert 'startswith("update content")' in apeluri[0][-1]
    flux = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
    assert f'"{dt.MESAJ_CONTINUT}"' in flux, "mesajul pipeline-ului s-a schimbat: detectorul nu-l mai vede"


def test_varsta_ore_parseaza_iso_si_z():
    acum = datetime(2026, 9, 5, 12, 0, tzinfo=timezone.utc)
    assert dt._varsta_ore("2026-09-05T10:00:00Z", acum) == 2.0
    assert dt._varsta_ore("2026-09-05T10:00:00+00:00", acum) == 2.0


def test_totul_viul_daca_toate_mecanismele_au_rulat_curand(monkeypatch):
    acum = datetime.now(timezone.utc)
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 1.0)
    monkeypatch.setattr(dt, "ultima_rulare", lambda wf, acum, repo: 0.2)
    assert dt.constata("Ramanul/izz-ro", acum) == []


def test_continut_inghetat_este_constatare(monkeypatch):
    acum = datetime.now(timezone.utc)
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 99.0)
    monkeypatch.setattr(dt, "ultima_rulare", lambda wf, acum, repo: 0.2)
    probleme = dt.constata("Ramanul/izz-ro", acum)
    assert len(probleme) == 1
    assert "înghețat" in probleme[0]


def test_intarzierea_normala_a_planificatorului_nu_e_alerta(monkeypatch):
    """Regresia care a produs doua alerte false in doua zile (9-10 oct 2026).

    Masurat pe 200 de commituri de continut si 100 de rulari per workflow: median 4,7h / p90
    6,9h la continut, 5,1h / 7,0h la build.yml. Un gol de 9h e NORMAL (planificatorul GitHub
    livreaza rar) si nu are voie sa deschida un issue — altfel alerta isi pierde sensul.
    """
    acum = datetime.now(timezone.utc)
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 9.0)
    monkeypatch.setattr(dt, "ultima_rulare",
                        lambda wf, acum, repo: 9.0 if wf == "build.yml" else 0.2)
    assert dt.constata("Ramanul/izz-ro", acum) == []


def test_workflow_niciodata_rulat_si_tacut_este_constatare(monkeypatch):
    acum = datetime.now(timezone.utc)
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 1.0)
    def fals(wf, acum, repo):
        return None if wf == "smoke.yml" else 0.1
    monkeypatch.setattr(dt, "ultima_rulare", fals)
    probleme = dt.constata("Ramanul/izz-ro", acum)
    assert any("smoke.yml" in p and "nicio rulare" in p for p in probleme)
    assert len(probleme) == 1


def test_main_exit_2_cand_gh_esueaza(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dt, "ultimul_commit_continut",
                        lambda acum, repo: (_ for _ in ()).throw(RuntimeError("gh lipsa")))
    cod = dt.main()
    assert cod == 2
    assert "NECLAR" in capsys.readouterr().out
    # NECLAR e tot incident: alerta.md se scrie si la 2, altfel pasul de alerta din
    # workflow murea pe "open alerta.md: no such file or directory" (prins real).
    assert "NECLAR" in (tmp_path / "alerta.md").read_text(encoding="utf-8")


def test_api_call_foloseste_get_explicit(monkeypatch):
    # gh api cu flag-uri de campuri face implicit POST; POST /commits = 404.
    apeluri = []

    def fals(args, **kwargs):
        apeluri.append(list(args))
        class R:
            returncode = 0
            stdout = "2026-09-05T10:00:00Z\n"
            stderr = ""
        return R()

    monkeypatch.setattr(dt.subprocess, "run", fals)
    dt.ultimul_commit_continut(datetime.now(timezone.utc), "Ramanul/izz-ro")
    assert apeluri, "api nu a fost chemat"
    assert "-X" in apeluri[0] and "GET" in apeluri[0]


def test_main_exit_1_si_scrie_alerta_la_tacere(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dt, "ultimul_commit_continut", lambda acum, repo: 99.0)
    monkeypatch.setattr(dt, "ultima_rulare", lambda wf, acum, repo: 99.0)
    cod = dt.main()
    assert cod == 1
    alerta = (tmp_path / "alerta.md").read_text(encoding="utf-8")
    assert "înghețat" in alerta
    assert alerta.count("@Ramanul") == 1, "fara mentiune, alerta nu notifica pe nimeni"


@pytest.mark.parametrize("ore, comenteaza", [(1, False), (11, False), (13, True)])
def test_reamintirea_pleaca_cel_mult_o_data_la_12_ore(monkeypatch, ore, comenteaza):
    acum = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
    apeluri = []

    def gh(*a):
        apeluri.append(a)
        if a[1] == "list":
            return f"638\t{(acum - timedelta(days=60)).isoformat()}\n"
        return f"{(acum - timedelta(hours=ore)).isoformat()}\n" if a[0] == "api" else ""

    monkeypatch.setattr(dt, "_gh", gh)
    assert REAMINTESTE("Ramanul/izz-ro", acum, "text") is comenteaza
    assert "--paginate" in apeluri[1]
    assert [a[1] for a in apeluri] == ["list", "--paginate"] + (["comment"] if comenteaza else [])


def test_fara_alerta_deschisa_nu_se_comenteaza(monkeypatch):
    monkeypatch.setattr(dt, "_gh", lambda *a: "")
    assert REAMINTESTE("Ramanul/izz-ro", datetime.now(timezone.utc), "text") is False


def test_si_detectorul_care_nu_poate_verifica_reaminteste(monkeypatch, tmp_path):
    def crapa(repo, acum):
        raise RuntimeError("gh a picat")

    trimise = []
    monkeypatch.setattr(dt, "constata", crapa)
    monkeypatch.setattr(dt, "reaminteste", lambda repo, acum, text: trimise.append(text) or True)
    monkeypatch.chdir(tmp_path)
    assert dt.main() == 2
    assert len(trimise) == 1 and "gh a picat" in trimise[0]
