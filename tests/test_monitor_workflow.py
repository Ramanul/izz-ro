"""Pasul din `monitor.yml` rulat cu adevarat, cu sonda inlocuita.

2026-12-23: `PUB=$(probe_site ...)` prindea si textul „OK: ..." al sondei, nu doar codul ei. Variabila
nu era niciodata exact "0" sau "1", deci monitorul era rosu cu toate originile sanatoase si, mai rau,
n-ar fi numit niciodata o cadere reala a izz.ro. Verificat pe rularea 51413717246.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
IZZ, WORKER, OGLINDA = "https://izz.ro", "https://izz-ro.andifreelancer2.workers.dev", "https://ramanul.github.io"
SONDA = """#!/bin/sh
case "$2" in
  https://izz.ro) cod=$COD_IZZ ;;
  https://ramanul.github.io) cod=$COD_OGLINDA ;;
  *) cod=$COD_WORKER ;;
esac
echo "STARE: $2: mesaj de proba"
exit "$cod"
"""


def _bash():
    """bash-ul din Git pe Windows: cel din System32 porneste WSL, care nu vede fisierele de proba."""
    git = shutil.which("git")
    if os.name == "nt" and git:
        candidati = (p / "bin" / "bash.exe" for p in Path(git).resolve().parents)
        return next((str(c) for c in candidati if c.exists()), None)
    return shutil.which("bash")


BASH = _bash()


def _pas():
    flux = yaml.safe_load((ROOT / ".github/workflows/monitor.yml").read_text(encoding="utf-8"))
    return next(p["run"] for p in flux["jobs"]["probe"]["steps"] if "public_probe.py" in p.get("run", ""))


@pytest.mark.skipif(not BASH, reason="fara bash")
@pytest.mark.parametrize("izz, worker, oglinda, iesire, mesaj", [
    (0, 0, 0, 0, None),
    (0, 1, 0, 0, "::warning::originea primară nu e verificată"),
    (0, 0, 1, 0, "::warning::mirror-ul nu e verificat"),
    (2, 0, 0, 0, "::warning::izz.ro neconcludent"),
    (1, 0, 0, 1, "::error::izz.ro are o eroare reală"),
    (137, 0, 0, 1, "::error::izz.ro are o eroare reală"),
    (0, 1, 1, 1, "::error::nicio origine de rezervă"),
    (0, 2, 2, 1, "::error::nicio origine de rezervă"),
])
def test_verdictul_monitorului_urmeaza_codurile_sondei(tmp_path, izz, worker, oglinda, iesire, mesaj):
    sonda = tmp_path / "python"
    sonda.write_text(SONDA, encoding="utf-8", newline="\n")
    sonda.chmod(0o755)
    mediu = {**os.environ, "ALT_ORIGIN": WORKER, "COD_IZZ": str(izz), "COD_WORKER": str(worker),
             "COD_OGLINDA": str(oglinda), "SONDA_DIR": tmp_path.as_posix()}
    # GitHub ruleaza pasii cu `bash -e`; PATH-ul se pune in shell, ca forma lui difera pe Windows.
    pregatire = 'cd "$SONDA_DIR" && PATH="$PWD:$PATH"\n'
    r = subprocess.run([BASH, "-e", "-c", pregatire + _pas()], env=mediu, capture_output=True,
                       text=True, encoding="utf-8", timeout=60)

    assert r.returncode == iesire, r.stdout + r.stderr
    adnotari = [x for x in r.stdout.splitlines() if x.startswith("::")]
    assert (not adnotari) if mesaj is None else any(x.startswith(mesaj) for x in adnotari), r.stdout
    for origine in (IZZ, WORKER, OGLINDA):
        assert f"STARE: {origine}: " in r.stderr, "mesajul sondei trebuie sa ajunga in jurnal"
