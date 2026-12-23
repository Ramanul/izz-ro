"""Verifica accesul la catalogul Gemini, fara generare sau afisarea secretelor.

Ruleaza DOAR pe main prin workflow-ul dedicat. Nu dovedeste ca exista cota
pentru generare, ca proiectele sunt distincte sau ca un gateway este configurat.

Pe langa lista fixa, cheia 1 listeaza modelele gemini-* NOI din catalog (doar nume si
limite) si face UN apel minimal de proba pe cele care se potrivesc cu
GEMINI_PROBE_PATTERN: un model poate aparea in catalog cu cota zero pe free tier.
"""
import time
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash")
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
PROBE_PATTERN = os.getenv("GEMINI_PROBE_PATTERN") or r"gemini-4|hydrogen"
PROBE_MAX = 3
HYDROGEN = "gemini-4-hydrogen"  # modelul de sinteza dorit primul; se probeaza pe FIECARE cheie
PIPELINE_MODELS = (HYDROGEN, "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
SAFE_ERROR_STATUSES = frozenset({
    "RESOURCE_EXHAUSTED",
    "UNAVAILABLE",
    "PERMISSION_DENIED",
    "INVALID_ARGUMENT",
    "NOT_FOUND",
    "DEADLINE_EXCEEDED",
    "INTERNAL",
    "UNAUTHENTICATED",
})
PROBE_PAUSE = 1.0
PROBE_DEADLINE_S = 300.0
NEW_MAX = 30


def _pipeline_models():
    configured = (os.getenv("GEMINI_MODELS") or os.getenv("GEMINI_MODEL") or "").strip()
    if not configured:
        return PIPELINE_MODELS
    models = []
    for model in re.split(r"[,\s]+", configured):
        if model and model not in models:
            models.append(model)
    return tuple(models) or PIPELINE_MODELS


def _key_for(number):
    name = "GEMINI_API_KEY" if number == 1 else f"GEMINI_API_KEY_{number}"
    tokens = [part for part in re.split(r"[,\s]+", os.getenv(name, "").strip()) if part]
    return tokens[0] if tokens else ""


def _safe_error_meta(exc):
    """Extrage doar campuri din vocabular fix din HTTPError; niciodata text brut sau chei."""
    try:
        raw = exc.read(16384)
    except (OSError, ValueError, AttributeError):
        return {}
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except (UnicodeDecodeError, ValueError, TypeError):
        return {}
    if isinstance(payload, list):
        payload = next((item for item in payload if isinstance(item, dict)), None)
    if not isinstance(payload, dict):
        return {}
    err = payload.get("error")
    if not isinstance(err, dict):
        return {}
    meta = {}
    status = err.get("status")
    if isinstance(status, str) and status in SAFE_ERROR_STATUSES:
        meta["status"] = status
    msg = err.get("message")
    if isinstance(msg, str) and re.search(r"limit:\s*0(?![\d.])", msg, re.IGNORECASE):
        meta["quota_zero"] = True
    details = err.get("details")
    if isinstance(details, list):
        _extract_detail_meta(details, meta)
    return meta


def _extract_detail_meta(details, meta):
    for entry in details:
        if not isinstance(entry, dict):
            continue
        _check_quota_id(entry.get("quotaId"), meta)
        violations = entry.get("violations")
        if isinstance(violations, list):
            for v in violations:
                if isinstance(v, dict):
                    _check_quota_id(v.get("quotaId"), meta)
                    if not meta.get("quota_zero"):
                        desc = v.get("description")
                        if isinstance(desc, str) and re.search(r"limit:\s*0(?![\d.])", desc, re.IGNORECASE):
                            meta["quota_zero"] = True
        delay = entry.get("retryDelay")
        if isinstance(delay, str) and "retry_s" not in meta:
            m = re.fullmatch(r"(\d{1,5})(?:\.\d+)?s", delay.strip())
            if m:
                sec = int(m.group(1))
                if 0 <= sec <= 86400:
                    meta["retry_s"] = sec


def _check_quota_id(quota_id, meta):
    if not isinstance(quota_id, str) or "scope" in meta:
        return
    if "PerDay" in quota_id:
        meta["scope"] = "PerDay"
    elif "PerMinute" in quota_id:
        meta["scope"] = "PerMinute"


def check_key(key, opener=urllib.request.urlopen):
    """Returneaza status fix si modelele gasite; niciodata detalii sau chei."""
    status, catalog = list_catalog(key, opener)
    return status, {name for name in catalog if name in MODELS}


def list_catalog(key, opener=urllib.request.urlopen):
    """Status + {nume: model} pentru modelele cu generateContent."""
    if not key:
        return "missing", {}
    found = {}
    token = ""
    try:
        for _ in range(10):
            query = {"pageSize": 1000}
            if token:
                query["pageToken"] = token
            request = urllib.request.Request(
                ENDPOINT + "?" + urllib.parse.urlencode(query),
                headers={"x-goog-api-key": key},
            )
            with opener(request, timeout=20) as response:
                data = json.load(response)
            for model in data.get("models", []):
                name = model.get("name", "").removeprefix("models/")
                if "generateContent" in model.get("supportedGenerationMethods", []):
                    found[name] = model
            token = data.get("nextPageToken") or ""
            if not token:
                return "ok", found
        return "incomplete", found
    except urllib.error.HTTPError as exc:
        return f"http_{exc.code}" if 100 <= exc.code <= 599 else "error", {}
    except Exception:
        return "error", {}


def new_models(catalog):
    """Modelele gemini-* din catalog care nu sunt in lista fixa, sortate."""
    return sorted(n for n in catalog if n.startswith("gemini-") and n not in MODELS)


def _supports_thinking_low(model):
    m = (model or "").strip().lower().removeprefix("models/")
    return m.startswith(("gemini-4-", "gemini-3.8-", "gemini-3.6-")) and not any(
        tag in m for tag in ("lite", "tts", "image", "live", "audio", "embedding")
    )


def probe(key, model, opener=urllib.request.urlopen):
    """Un apel minimal; intoarce doar campuri fixe (fara text, fara detalii de eroare)."""
    gen_config = {"maxOutputTokens": 1024, "responseMimeType": "application/json"}
    if _supports_thinking_low(model):
        gen_config["thinkingConfig"] = {"thinkingLevel": "low"}
    body = json.dumps({
        "contents": [{"parts": [{"text": 'Raspunde exact cu JSON-ul {"ok": true}'}]}],
        "generationConfig": gen_config,
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{ENDPOINT}/{urllib.parse.quote(model)}:generateContent", data=body,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    start = time.monotonic()
    try:
        with opener(request, timeout=60) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        result = {"http": exc.code, "ms": int((time.monotonic() - start) * 1000)}
        result.update(_safe_error_meta(exc))
        return result
    except Exception as exc:
        return {"http": "error", "err": type(exc).__name__}
    candidate = (data.get("candidates") or [{}])[0]
    # Partile `thought` (rationament) nu fac parte din raspuns; tokenii lor intra in plafon.
    parts = (candidate.get("content") or {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    try:
        json_ok = json.loads(text) == {"ok": True}
    except ValueError:
        json_ok = False
    usage = data.get("usageMetadata") or {}
    return {
        "http": 200, "ms": int((time.monotonic() - start) * 1000),
        "finish": candidate.get("finishReason", "?"), "json_ok": json_ok,
        "thoughts": usage.get("thoughtsTokenCount", 0), "out": usage.get("candidatesTokenCount", 0),
    }


def main(skip_probe_models=None):
    enabled = os.getenv("GEMINI_EXTRA_KEYS_ENABLED", "true").strip().lower() == "true"
    print(f"::notice title=Configuratie fallback::Chei suplimentare {'permise' if enabled else 'dezactivate'}")
    for number in range(1, 5):
        key = _key_for(number)
        status, found = check_key(key)
        if number == 1 and status == "ok":
            new_status, catalog = list_catalog(key)
            if new_status == "ok":
                report_new(key, catalog, skip_models=skip_probe_models)
        models = ", ".join(f"{i}={'da' if model in found else 'nu'}" for i, model in enumerate(MODELS, 1))
        level = "notice" if status == "ok" else "warning"
        print(f"::{level} title=Gemini cheia {number}::catalog={status}; modele {models}")
    mapping = "; ".join(f"{i}={model}" for i, model in enumerate(MODELS, 1))
    print(f"::notice title=Interpretare::{mapping}; catalogul nu garanteaza cota sau generare")


def report_new(key, catalog, opener=urllib.request.urlopen, skip_models=None):
    fresh = new_models(catalog)
    shown = ", ".join(
        f"{n}(in={catalog[n].get('inputTokenLimit', '?')},out={catalog[n].get('outputTokenLimit', '?')})"
        for n in fresh[:NEW_MAX]
    )
    more = f" +{len(fresh) - NEW_MAX}" if len(fresh) > NEW_MAX else ""
    print(f"::notice title=Modele noi in catalog (cheia 1)::{len(fresh)}: {shown or '-'}{more}")
    try:
        pattern = re.compile(PROBE_PATTERN, re.IGNORECASE)
    except re.error:
        print("::warning title=Proba generare::GEMINI_PROBE_PATTERN invalid; folosesc implicitul")
        pattern = re.compile(r"gemini-4|hydrogen", re.IGNORECASE)
    matched = [n for n in fresh if pattern.search(n)][:PROBE_MAX]
    if not matched:
        print(f"::notice title=Proba generare::niciun model nou potrivit cu /{PROBE_PATTERN}/")
    skip = skip_models or set()
    candidates = [n for n in matched if n not in skip]
    for model in candidates:
        result = probe(key, model, opener)
        fields = "; ".join(f"{k}={v}" for k, v in result.items())
        level = "notice" if result.get("http") == 200 else "warning"
        print(f"::{level} title=Proba {model}::{fields}")


def probe_hydrogen_all_keys(opener=urllib.request.urlopen):
    """Un apel minimal pe Hydrogen cu fiecare cheie; numele modelului sta in mesaj, nu in titlu
    (GitHub ascunde `title=` din log). Intoarce lista de coduri, fara chei si fara text."""
    codes = []
    for number in range(1, 5):
        key = _key_for(number)
        if not key:
            print(f"::notice title=Hydrogen::cheia {number}: lipseste")
            codes.append("missing")
            continue
        result = probe(key, HYDROGEN, opener)
        fields = "; ".join(f"{k}={v}" for k, v in result.items())
        level = "notice" if result.get("http") == 200 else "warning"
        print(f"::{level} title=Hydrogen::cheia {number}: model={HYDROGEN}; {fields}")
        codes.append(result.get("http"))
    return codes


def probe_pipeline_models_all_keys(
    models=None,
    opener=urllib.request.urlopen,
    pause=PROBE_PAUSE,
    deadline_s=PROBE_DEADLINE_S,
    sleep=time.sleep,
):
    """Probeaza matricea chei x modele pipeline in ordine key-major, cu vocabular fix."""
    models = tuple(models) if models is not None else _pipeline_models()
    enabled = os.getenv("GEMINI_EXTRA_KEYS_ENABLED", "true").strip().lower() == "true"
    print(f"Matrice Gemini ({len(models)} modele x 4 chei, extra_keys={enabled}):")
    start = time.monotonic()
    seen_keys = {}
    seen_results = {}
    results = {}
    summary_rows = []
    did_call = False
    for number in range(1, 5):
        key = _key_for(number)
        if not key:
            for model in models:
                results[(number, model)] = "missing"
                print(f"  cheia {number}: model={model}; http=missing")
            summary_rows.append((number, ["missing"] * len(models)))
            continue
        dup_of = seen_keys.get(key)
        if dup_of is None:
            seen_keys[key] = number
            seen_results[number] = {}
        same_suffix = f"; same_as={dup_of}" if dup_of is not None else ""
        row_cells = []
        for model in models:
            if dup_of is not None and model in seen_results.get(dup_of, {}):
                result = dict(seen_results[dup_of][model])
                fields = "; ".join(f"{k}={v}" for k, v in result.items())
                print(f"  cheia {number}: model={model}; {fields}{same_suffix} (cached)")
            elif (time.monotonic() - start) >= deadline_s:
                results[(number, model)] = "skipped"
                print(f"  cheia {number}: model={model}; http=skipped{same_suffix}")
                row_cells.append("skipped")
                continue
            else:
                if did_call and pause > 0:
                    sleep(pause)
                result = probe(key, model, opener)
                did_call = True
                seen_results[number][model] = dict(result)
                fields = "; ".join(f"{k}={v}" for k, v in result.items())
                print(f"  cheia {number}: model={model}; {fields}{same_suffix}")
            code = result.get("http")
            results[(number, model)] = code
            cell = str(code)
            if "status" in result:
                cell += f"({result['status']})"
            if result.get("quota_zero"):
                cell += "[q=0]"
            if "scope" in result:
                cell += f"[{result['scope']}]"
            if dup_of is not None:
                cell += f"[same={dup_of}]"
            row_cells.append(cell)
        summary_rows.append((number, row_cells))
    compact = " | ".join(
        f"k{num}: " + ",".join(str(results[(num, m)]) for m in models) for num in range(1, 5)
    )
    print(f"::notice title=Matrice Gemini 4x4::{compact}")
    summary_path = os.getenv("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        _append_step_summary(summary_path, models, summary_rows)
    return results


def _append_step_summary(summary_path, models, summary_rows):
    lines = [
        "### Matrice Gemini (vocabular fix)",
        "",
        "| Cheie | " + " | ".join(models) + " |",
        "| --- | " + " | ".join("---" for _ in models) + " |",
    ]
    for number, cells in summary_rows:
        lines.append(f"| cheia {number} | " + " | ".join(cells) + " |")
    try:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    active_models = _pipeline_models()
    main(skip_probe_models=set(active_models))
    probe_pipeline_models_all_keys(models=active_models)
