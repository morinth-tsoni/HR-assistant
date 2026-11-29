"""Redact common contact and name formats immediately before provider serialization."""

import logging
import re

UP = "A-ZА-ЯЁӘҒҚҢӨҰҮҺІ"
LOW = "a-zа-яёәғқңөұүһі"
WORD = f"[{UP}][{LOW}]{{1,40}}(?:-[{UP}][{LOW}]{{1,40}})?"
INITIAL = f"[{UP}]\\."
PATTERNS = (
    re.compile(r"(?i)[\w.+%-]+@[\w.-]+\.[\w-]{2,}"),
    re.compile(r"(?<!\w)(?:\+\s*|00)?(?:\d[ ()\-.]*){9,14}\d(?!\w)"),
    re.compile(
        rf"(?<!\w)(?:{WORD}\s+{INITIAL}\s*{INITIAL}|{INITIAL}\s*{INITIAL}\s*{WORD}|{WORD}(?:[ \t]+{WORD}){{1,2}})(?!\w)"
    ),
)


def clean(value):
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, str):
        for pattern in PATTERNS:
            value = pattern.sub("[…]", value)
    return value


def provider_basis(basis):
    # Preserve structural identifiers used in source validation.
    result = dict(basis)
    for field in ("objective", "company_context"):
        if field in result:
            result[field] = clean(result[field])
    if "evidence" in result:
        result["evidence"] = [{**item, "value": clean(item["value"])} for item in result["evidence"]]

    def wording(node):
        if isinstance(node, list):
            return [wording(v) for v in node]
        if isinstance(node, dict):
            return {k: clean(v) if k in ("text_ru", "text_kk") else wording(v) for k, v in node.items()}
        return node

    result = wording(result)
    if result != basis:
        logging.getLogger("hr_platform.audit").warning("provider_pii_redacted")
    return result
