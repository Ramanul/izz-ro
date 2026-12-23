#!/usr/bin/env python
"""Bot conversațional @gemini — răspunde pe issue/PR din cota GRATUITĂ Google AI Studio.

  python tools/gemini_chat.py <prompt.md> <raspuns.md>

Tiparul API e același cu tools/pr_review_gemini.py (cascada de aliasuri, reîncercări pe
coduri tranzitorii, fără `thinkingConfig` — respins de Gemini 3.x, IZZ-0075), dar output
e text liber, nu JSON: răspunsul merge ca comentariu GitHub, nu prin poarta de
falsificabilitate. Cheia e aceeași deja probată live de gemini-review.yml.
Contract: jurnalele -> stderr, `model=<slug>` -> stdout, răspunsul -> fișierul din argv[2].
Cheile: GEMINI_API_KEY și GEMINI_API_KEY_2..4 (conturi diferite). Pentru fiecare model se încearcă
toate cheile înainte de modelul următor; un 429 (cotă) trece imediat la cheia următoare.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE_URL = (os.getenv("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com").rstrip("/")
ENDPOINT = BASE_URL + "/v1beta/models/{model}:generateContent?key={key}"

# Aliasuri, nu versiuni fixe — cele cu număr de versiune expiră la Google și dau 404
# "no longer available" (capcana documentată în pr_review_gemini.py și generator/providers/gemini.py).
MODELS = [os.getenv("GEMINI_CHAT_MODEL") or "gemini-flash-latest", "gemini-flash-lite-latest"]

# Coduri pe care API-ul însuși le declară temporare (aceeași listă probată în pr_review_gemini.py).
TRANZITORII = {429, 500, 502, 503, 504}
PAUZE = [4, 12, 30]
# Bugete de timp (secunde): jobul are 10 minute în total, deci modelul principal, oricâte chei ar fi,
# nu are voie să consume timpul rezervei și al publicării răspunsului (Codex P2, PR #612).
BUGET_PRINCIPAL = 300
BUGET_REZERVA = 150


def _chei() -> list[str]:
    """Cheile nevide, fără duplicate, în ordinea GEMINI_API_KEY, _2, _3, _4."""
    chei: list[str] = []
    for nume in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4"):
        k = (os.getenv(nume) or "").strip()
        if k and k not in chei:
            chei.append(k)
    return chei


def _intreaba(chei: list[str] | str, prompt: str) -> tuple[str, str] | None:
    """(model, text) sau None. Corpul erorii se tipărește mereu (IZZ-0074); cheia nu se tipărește."""
    if isinstance(chei, str):
        chei = [chei]
    for i, model in enumerate(MODELS):
        termen = time.monotonic() + (BUGET_PRINCIPAL if i == 0 else BUGET_REZERVA)
        for nr, key in enumerate(chei, start=1):
            if time.monotonic() >= termen:
                print(f">> bugetul de timp pentru {model} s-a terminat", file=sys.stderr)
                break
            rezultat = _intreaba_cu_cheie(model, nr, key, prompt, termen)
            if rezultat is not None:
                return rezultat
    return None


def _intreaba_cu_cheie(model: str, nr: int, key: str, prompt: str,
                       termen: float = float("inf")) -> tuple[str, str] | None:
    for pauza in [0] + PAUZE:
        if time.monotonic() + pauza >= termen:
            return None  # nu mai e timp nici de pauză, nici de încercare
        if pauza:
            print(f">> aștept {pauza}s și reîncerc ({model}, cheia #{nr})", file=sys.stderr)
            time.sleep(pauza)
        body = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 4096},
        }).encode("utf-8")
        req = urllib.request.Request(ENDPOINT.format(model=model, key=key), data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            ramas = termen - time.monotonic()
            with urllib.request.urlopen(req, timeout=max(5, min(120, ramas))) as r:
                data = json.load(r)
            candidat = (data.get("candidates") or [{}])[0]
            text = "".join(p.get("text", "") for p in (candidat.get("content") or {}).get("parts", []))
            if text.strip():
                print(f">> model folosit: {model} (cheia #{nr})", file=sys.stderr)
                return model, text
            print(f">> {model}: răspuns gol (finishReason={candidat.get('finishReason')})",
                  file=sys.stderr)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200].replace("\n", " ")
            print(f">> {model} (cheia #{nr}) -> HTTP {e.code}: {detail}", file=sys.stderr)
            if e.code == 429 or e.code not in TRANZITORII:
                return None  # cotă epuizată sau eroare permanentă -> cheia/modelul următor
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            print(f">> {model} (cheia #{nr}) -> {type(e).__name__}: {e}", file=sys.stderr)
    return None


def main() -> int:
    if len(sys.argv) < 3:
        raise SystemExit("Utilizare: gemini_chat.py <prompt.md> <raspuns.md>")
    chei = _chei()
    if not chei:
        print("GEMINI_API_KEY lipsește.", file=sys.stderr)
        return 1
    print(f">> chei disponibile: {len(chei)}", file=sys.stderr)
    prompt = open(sys.argv[1], encoding="utf-8").read()
    rezultat = _intreaba(chei, prompt)
    if rezultat is None:
        print("Toate modelele Gemini au eșuat după reîncercări.", file=sys.stderr)
        return 1
    model, text = rezultat
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(text)
    print(model)
    return 0


if __name__ == "__main__":
    sys.exit(main())
