"""Passphrase gate. PASSPHRASES holds comma-separated label:phrase pairs; counts reset on restart."""
import os
import re
import time
from collections import Counter

SOLVE_LIMIT             = 100
MAX_FAILURES_PER_MINUTE = 10

_failures = []         # times of recent wrong guesses, app-wide
_solves   = Counter()  # solves used per label


def _normalize(phrase: str) -> str:
    return re.sub(r"[\W_]", "", phrase.casefold())


def _log(text: str):
    print(f"[gate] {text}", flush=True)


def phrases() -> dict[str, str]:
    """Normalized phrase -> label."""
    pairs = [p.split(":", 1) for p in os.getenv("PASSPHRASES", "").split(",") if p.strip()]
    if not pairs or any(len(p) != 2 or not p[0].strip() or not _normalize(p[1]) for p in pairs):
        raise RuntimeError("PASSPHRASES must be set to comma-separated label:phrase pairs.")
    return {_normalize(phrase): label.strip() for label, phrase in pairs}


def login(phrase: str) -> str | None:
    """The phrase's label, or None if it is wrong or there were too many recent wrong guesses."""
    now = time.monotonic()
    _failures[:] = [t for t in _failures if now - t < 60]
    if len(_failures) >= MAX_FAILURES_PER_MINUTE:
        _log("login blocked: too many failed attempts")
        return None
    label = phrases().get(_normalize(phrase))
    if label is None:
        _failures.append(now)
        _log("login failed")
    else:
        _log(f"login label={label}")
    return label


def is_active(label: str) -> bool:
    return label in phrases().values()


def claim_solve(label: str):
    """Counts one solve against the label, or raises if it may not run one."""
    if not is_active(label):
        raise ValueError("This visitor's access is no longer active, so no more solves can run.")
    if _solves[label] >= SOLVE_LIMIT:
        raise ValueError(f"This visitor has used all {SOLVE_LIMIT} solves, so no more can run.")
    _solves[label] += 1
    _log(f"solve label={label} count={_solves[label]}")
