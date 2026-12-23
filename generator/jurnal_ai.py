"""Jurnalul observational al apelurilor AI (Felia 5, forma minima).

Un rand JSONL per apel `Provider.complete`: furnizor, model, versiunea
promptului, reusit sau picat cu motivul, durata si contoarele cumulative.
E materia prima pentru pragurile de oprire din Felia 5: fara jurnal,
o cadere sistemica a AI-ului e indistinctibila de „n-a fost nimic nou".

Nu arunca NICIODATA: un jurnal care opreste pipeline-ul e mai rau decat
un jurnal lipsa. Calea se ia din `IZZ_JURNAL_AI` (implicit
`data/jurnal_ai.jsonl`, salvat ca artefact CI, necomis in git).
"""
import json
import os
from datetime import datetime, timezone


def _cale() -> str:
    return os.getenv("IZZ_JURNAL_AI", os.path.join("data", "jurnal_ai.jsonl"))


def _prompt_version() -> str:
    try:
        from generator import config

        return str(config.PROMPT_VERSION)
    except Exception:
        return "necunoscut"


def jurnalizeaza(*, provider: str, model, ok: bool, error=None,
                 duration_ms: int = 0, calls: int = 0, failures: int = 0) -> None:
    try:
        linie = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "provider": provider,
            "model": model,
            "prompt_version": _prompt_version(),
            "ok": bool(ok),
            "error": (str(error)[:200] if error else None),
            "duration_ms": int(duration_ms),
            "calls": int(calls),
            "failures": int(failures),
        }
        cale = _cale()
        dirname = os.path.dirname(cale)
        if dirname:
            os.makedirs(dirname, exist_ok=True)
        with open(cale, "a", encoding="utf-8") as f:
            f.write(json.dumps(linie, ensure_ascii=False) + "\n")
    except Exception:
        pass
