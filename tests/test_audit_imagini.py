"""B5: auditul numara intrarile si golurile de artist/licenta/pagina."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "audit_imagini.py"


def test_audit_raporteaza_goluri_si_absente(tmp_path):
    (tmp_path / "leadphotos.json").write_text(json.dumps({
        "a1": {"artist": "Ana", "license": "CC0", "page": "https://commons.example/a1"},
        "a2": {"artist": "", "license": "CC BY-SA 4.0", "page": ""},
        "a3": {"miss": True},
    }), encoding="utf-8")
    # portraits.json lipseste intentionat: trebuie raportat ca absent, nu crash.
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--data-dir", str(tmp_path)],
        capture_output=True, text=True, timeout=60, check=True,
    )
    assert "leadphotos.json: total=2" in out.stdout and "miss=1" in out.stdout
    assert "artist=1" in out.stdout and "page=1" in out.stdout and "license=0" in out.stdout
    assert "portraits.json: total=0" in out.stdout and "ABSENT" in out.stdout
