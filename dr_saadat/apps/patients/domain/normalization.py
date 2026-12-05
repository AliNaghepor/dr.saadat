"""Canonical text and Iranian national-identifier normalization."""

from __future__ import annotations

import re
import unicodedata

_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)
_TEXT_TRANSLATION = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه"})


def normalize_digits(value: str) -> str:
    return value.translate(_DIGIT_TRANSLATION)


def normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", normalize_digits(value))
    normalized = normalized.translate(_TEXT_TRANSLATION).replace("\u200c", " ")
    return " ".join(normalized.split()).casefold()


def normalize_phone(value: str) -> str:
    normalized = normalize_digits(value).strip()
    normalized = re.sub(r"[\s()\-]", "", normalized)
    if normalized.startswith("0098"):
        normalized = "0" + normalized[4:]
    elif normalized.startswith("+98"):
        normalized = "0" + normalized[3:]
    elif normalized.startswith("00"):
        normalized = "+" + normalized[2:]
    return normalized


def is_valid_iranian_national_id(value: str) -> bool:
    if len(value) != 10 or not value.isascii() or not value.isdigit():
        return False
    if len(set(value)) == 1:
        return False
    checksum = int(value[-1])
    remainder = sum(int(value[index]) * (10 - index) for index in range(9)) % 11
    expected = remainder if remainder < 2 else 11 - remainder
    return checksum == expected


def normalize_search_document(*values: str) -> str:
    return normalize_text(" ".join(value for value in values if value))
