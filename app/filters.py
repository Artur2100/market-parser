import re
from typing import Iterable

DEFAULT_EXCLUDED = (
    "тройчатка", "крапива", "чага", "осина", "ромашка", "пижма",
    "исландский мох",
)


def normalize(text: str) -> str:
    return re.sub(r"[^а-яёa-z0-9]+", " ", (text or "").lower()).strip()


def is_excluded(title: str, excluded_terms: Iterable[str] = DEFAULT_EXCLUDED) -> bool:
    normalized = f" {normalize(title)} "
    return any(f" {normalize(term)} " in normalized for term in excluded_terms)
