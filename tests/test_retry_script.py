"""tools/retry.sh: a passing hiccup is retried, a lasting failure still stops the deploy."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash is not available")


def run(tmp_path, fail_times, attempts="3"):
    """Runs a command that fails `fail_times` times with exit code 7; returns the result and the number of runs."""
    command = f'echo x >> runs; [ "$(wc -l < runs)" -gt {fail_times} ] || exit 7'
    result = subprocess.run(
        [BASH, (ROOT / "tools/retry.sh").as_posix(), "bash", "-c", command],
        cwd=tmp_path,
        env={**os.environ, "RETRY_ATTEMPTS": attempts, "RETRY_DELAY_SECONDS": "0"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result, len((tmp_path / "runs").read_text().splitlines())


def test_success_runs_once(tmp_path):
    result, runs = run(tmp_path, 0)
    assert (result.returncode, runs) == (0, 1)
    assert "::warning::" not in result.stdout


def test_passing_hiccup_is_retried(tmp_path):
    result, runs = run(tmp_path, 2)
    assert (result.returncode, runs) == (0, 3)
    assert result.stdout.count("::warning::") == 2


def test_lasting_failure_keeps_its_exit_code(tmp_path):
    result, runs = run(tmp_path, 99)
    assert (result.returncode, runs) == (7, 3)
    assert "::error::" in result.stdout


def test_every_production_upload_is_retried():
    deploy = (ROOT / ".github/workflows/deploy-worker.yml").read_text(encoding="utf-8")
    uploads = re.findall(r"^.*wrangler@\S+ deploy.*$", deploy, re.MULTILINE)
    assert len(uploads) == 2
    assert all("bash tools/retry.sh npx" in line for line in uploads)
