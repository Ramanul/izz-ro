"""Provider Gemini prin REST (fara SDK/grpc).

GEMINI_API_KEY poate contine mai multe chei (separate prin virgula/spatiu).
Cheile suplimentare sunt opt-in; cotele sunt per proiect, nu per cheie.
"""
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request

from .base import Provider

# Modelele sunt încercate serial, în ordinea configurată. GEMINI_MODEL rămâne
# compatibil pentru configurațiile vechi cu un singur model.
DEFAULT_MODELS = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
)


def _models() -> list[str]:
    configured = (os.getenv("GEMINI_MODELS") or os.getenv("GEMINI_MODEL") or "").strip()
    if not configured:
        return list(DEFAULT_MODELS)
    result = []
    for model in re.split(r"[,\s]+", configured):
        if model and model not in result:
            result.append(model)
    return result or list(DEFAULT_MODELS)


MODELS = _models()
MODEL = MODELS[0]
# Plafonul de output (include si tokenii de rationament la modelele thinking).
# 16384 previne trunchierile MAX_TOKENS pe loturi si model C.
MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS") or "16384")
# finishReason al fiecărui răspuns 200, pe rulare (main.py îl pune în jurnalul de triaj).
MOTIVE_OPRIRE: dict = {}
# Baza URL a API-ului. Poti ruta prin Cloudflare AI Gateway (cache, retry,
# rate-limit, observabilitate) setand GEMINI_BASE_URL la URL-ul gateway-ului:
#   https://gateway.ai.cloudflare.com/v1/<account_id>/<gateway>/google-ai-studio
# Fara env -> direct la Google, comportament neschimbat. Calea si cheia raman la fel.
# `or` (nu doar default-ul getenv): in GitHub Actions ${{ vars.X }} nesetat da "",
# nu absenta -> tratam sirul gol tot ca "direct la Google".
BASE_URL = (os.getenv("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com").rstrip("/")
ENDPOINT = BASE_URL + "/v1beta/models/{model}:generateContent"
THROTTLE = float(os.getenv("GEMINI_THROTTLE", "4.0"))   # pauza intre apeluri: ~15 req/min, sub plafonul RPM free-tier (2s tripa 429 la mijloc de rulare)
RETRIES_PER_KEY = 2
REQUEST_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT") or "45")
_THINKING_LEVELS = frozenset({"low", "medium", "high", "xhigh"})
_THINKING_OFF = frozenset({"off", "none", "default", "disabled"})
_THINKING_PREFIXES = ("gemini-4-", "gemini-3.8-", "gemini-3.6-")
_THINKING_EXCLUDED = ("lite", "tts", "image", "live", "audio", "embedding")
_XHIGH_MODELS = ("gemini-4-hydrogen", "gemini-4-neon")
# Circuit-breaker pe rulare: fara el, fiecare apel reporneste de la primul model din
# GEMINI_MODELS, deci un model fara cota (429 pe toate cheile) sau inexistent (404)
# costa pana la chei x RETRIES_PER_KEY cereri + backoff la FIECARE lot, nu o data.
# 404 = modelul nu exista pentru cheie -> oprit imediat. 400 poate tine de payload,
# deci cere repetitie. Contoarele sunt consecutive: un succes le reseteaza.
MODEL_400_LIMIT = 3
MODEL_EXHAUSTED_LIMIT = 2
# Modelele oprite in rularea curenta, cu motivul (main.py / jurnalul de triaj le pot citi).
MODELE_OPRITE: dict = {}
_COD_ORDINE = ("429", "500", "502", "503", "504", "timeout", "network")


def _failure_label(exc) -> str:
    """Eticheta fixa de esec (fara text brut/chei) pentru diagnosticarea epuizarii."""
    if isinstance(exc, urllib.error.HTTPError):
        return str(exc.code)
    reason = getattr(exc, "reason", None)
    if isinstance(exc, (TimeoutError, socket.timeout)) or isinstance(
        reason, (TimeoutError, socket.timeout)
    ):
        return "timeout"
    return "network"


def _format_codes(counts: dict) -> str:
    return ",".join(f"{c}={counts[c]}" for c in _COD_ORDINE if counts.get(c))


def _supports_thinking_level(model: str) -> bool:
    m = (model or "").strip().lower().removeprefix("models/")
    return m.startswith(_THINKING_PREFIXES) and not any(
        tag in m for tag in _THINKING_EXCLUDED
    )


def _thinking_level(model: str) -> str | None:
    if not _supports_thinking_level(model):
        return None
    lvl = (os.getenv("GEMINI_THINKING_LEVEL") or "low").strip().lower()
    if lvl in _THINKING_OFF:
        return None
    if lvl not in _THINKING_LEVELS:
        print(f"   Gemini: GEMINI_THINKING_LEVEL={lvl!r} invalid -> thinkingConfig omis")
        return None
    m = (model or "").strip().lower().removeprefix("models/")
    if lvl == "xhigh" and not m.startswith(_XHIGH_MODELS):
        return "high"
    return lvl


def _extract_text(data: dict) -> str:
    """Extrage textul non-thought din candidatul 0, tolerant la content/parts lipsa."""
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return ""
    content = candidates[0].get("content") or {}
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts") or []
    if not isinstance(parts, list):
        return ""
    return "".join(
        p["text"]
        for p in parts
        if isinstance(p, dict)
        and p.get("thought") is not True
        and isinstance(p.get("text"), str)
    ).strip()


def _keys() -> list:
    # Lista initiala ramane neschimbata, inclusiv cand contine deja mai multe chei.
    keys = [k for k in re.split(r"[,\s]+", os.getenv("GEMINI_API_KEY", "").strip()) if k]
    if os.getenv("GEMINI_EXTRA_KEYS_ENABLED", "").strip().lower() == "true":
        for name in ("GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4"):
            for key in re.split(r"[,\s]+", os.getenv(name, "").strip()):
                if key and key not in keys:
                    keys.append(key)
    return keys


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self):
        self._keys = _keys()
        self._idx = 0  # cheia curenta (persista intre apeluri -> evita cheile moarte)
        self._disabled: set = set()
        self._strikes_400: dict = {}
        self._strikes_exhausted: dict = {}
        self._codes_exhausted: dict[str, dict[str, int]] = {}

    def _active_models(self) -> list:
        active = [m for m in MODELS if m not in self._disabled]
        if not active:
            # Breaker-ul a oprit tot: nu lasam rularea fara AI. Repornim modelele oprite
            # pentru cota/400 (pot reveni), nu si pe cele cu 404 (nu exista pentru cheie),
            # si resetam contoarele, ca breaker-ul sa poata lucra din nou.
            self._disabled = {m for m in self._disabled if MODELE_OPRITE.get(m) == "404"}
            for model in MODELS:
                if model not in self._disabled:
                    MODELE_OPRITE.pop(model, None)
            self._strikes_400.clear()
            self._strikes_exhausted.clear()
            self._codes_exhausted.clear()
            active = [m for m in MODELS if m not in self._disabled]
        return active or list(MODELS)

    def _disable(self, model: str, reason: str) -> None:
        if model in self._disabled:
            return
        self._disabled.add(model)
        MODELE_OPRITE[model] = reason
        print(f"   Gemini: modelul {model} oprit pentru restul rularii ({reason})")

    def _record_failure(self, model: str, code, codes: dict | None = None) -> None:
        if code == 404:
            self._disable(model, "404")
        elif code == 400:
            self._strikes_400[model] = self._strikes_400.get(model, 0) + 1
            if self._strikes_400[model] >= MODEL_400_LIMIT:
                self._disable(model, f"400 x{MODEL_400_LIMIT}")
        else:
            if codes:
                acc = self._codes_exhausted.setdefault(model, {})
                for label, count in codes.items():
                    acc[label] = acc.get(label, 0) + count
            self._strikes_exhausted[model] = self._strikes_exhausted.get(model, 0) + 1
            if self._strikes_exhausted[model] >= MODEL_EXHAUSTED_LIMIT:
                detail = _format_codes(self._codes_exhausted.pop(model, {}))
                suffix = f" ({detail})" if detail else ""
                self._disable(model, f"toate cheile epuizate x{MODEL_EXHAUSTED_LIMIT}{suffix}")

    def available(self) -> bool:
        return bool(self._keys)

    def _payload(self, system: str, user: str, model: str = "") -> bytes:
        # Payload-ul e construit per model: thinkingBudget ramane interzis pe 3.x/4 (da 400),
        # iar thinkingConfig.thinkingLevel se ataseaza doar modelelor 4 / 3.8 / 3.6 non-lite
        # ca sa evite latentul implicit high/medium. flash-lite si modelele vechi il omit.
        gen_config: dict = {
            "temperature": 0.2,
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "responseMimeType": "application/json",
        }
        level = _thinking_level(model)
        if level is not None:
            gen_config["thinkingConfig"] = {"thinkingLevel": level}
        return json.dumps({
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": user}]}],
            "generationConfig": gen_config,
        }).encode("utf-8")

    def _complete(self, system: str, user: str) -> str:
        try:
            return self._complete_request(system, user)
        except Exception as exc:
            # Erorile upstream pot contine date sensibile, inclusiv in raspunsul HTTP.
            message = str(exc)
            for key in sorted(self._keys, key=len, reverse=True):
                message = message.replace(key, "[REDACTED]")
            raise RuntimeError(f"Gemini {type(exc).__name__}: {message}") from None

    def _complete_request(self, system: str, user: str) -> str:
        if not self._keys:
            raise RuntimeError("GEMINI_API_KEY lipsește.")
        if THROTTLE:
            time.sleep(THROTTLE)
        last_exc = None
        # Încearcă modelele pe rând; fiecare cerere se încheie înaintea următoarei.
        for model in self._active_models():
            body = self._payload(system, user, model)
            model_rejected = False
            rejected_code = None
            empty_response = False
            counts: dict[str, int] = {}
            for _ in range(len(self._keys)):
                key = self._keys[self._idx]
                url = ENDPOINT.format(model=model)
                key_label: str | None = None  # rezultat terminal per cheie per trecere, nu per retry
                for attempt in range(RETRIES_PER_KEY):
                    try:
                        req = urllib.request.Request(
                            url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key}
                        )
                        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                            data = json.load(resp)
                        # De ce s-a oprit modelul, numărat pe rulare: MAX_TOKENS taie coada unui
                        # lot, iar SAFETY/RECITATION pot întoarce 200 fără text util.
                        candidates = data.get("candidates") or []
                        motiv = (
                            candidates[0].get("finishReason")
                            if candidates and isinstance(candidates[0], dict)
                            else None
                        ) or "NECUNOSCUT"
                        MOTIVE_OPRIRE[motiv] = MOTIVE_OPRIRE.get(motiv, 0) + 1
                        text = _extract_text(data)
                        if not text:
                            last_exc = RuntimeError(f"Gemini 200 fara text (finishReason={motiv})")
                            empty_response = True
                            break
                        self._strikes_400.pop(model, None)
                        self._strikes_exhausted.pop(model, None)
                        self._codes_exhausted.pop(model, None)
                        return text
                    except urllib.error.HTTPError as exc:
                        try:
                            detail = exc.read(600).decode("utf-8", "replace").strip()
                        except Exception:
                            detail = ""
                        if detail:
                            exc.msg = f"{exc.msg} | {detail}"
                        last_exc = exc
                        if exc.code in (429, 500, 502, 503, 504):
                            key_label = _failure_label(exc)
                            if attempt < RETRIES_PER_KEY - 1:
                                time.sleep(2 ** (attempt + 1))
                                continue
                            break  # limită/eroare temporară: încearcă următoarea cheie/model
                        if exc.code in (400, 404):
                            model_rejected = True
                            rejected_code = exc.code
                            break  # model indisponibil sau incompatibil: încearcă următorul
                        raise
                    except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
                        last_exc = exc
                        key_label = _failure_label(exc)
                        break  # timeout/rețea: încearcă următoarea cheie/model
                if key_label and not model_rejected:
                    counts[key_label] = counts.get(key_label, 0) + 1
                self._idx = (self._idx + 1) % len(self._keys)
                if model_rejected or empty_response:
                    break
            if not empty_response:
                self._record_failure(model, rejected_code, counts)
        raise last_exc
