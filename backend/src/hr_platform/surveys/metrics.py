"""Pure, published-question arithmetic shared by reports and future overviews."""
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

MINIMUM_GROUP_SIZE = 5  # Minimum number of responses for a disclosed group or metric.
METHOD_VERSION = "demo-v1"


def answer_state(question, value):
    if value is None or isinstance(value, str) and not value.strip() or isinstance(value, list) and not value:
        return "missing"
    kind = question.type
    ids = {option.id for option in question.options or []}
    if kind == "scale":
        valid = type(value) is int and question.scale_min <= value <= question.scale_max
    elif kind == "text":
        valid = isinstance(value, str) and len(value) <= 4000
    elif kind == "single_choice":
        valid = isinstance(value, str) and value in ids
    else:
        valid = isinstance(value, list) and all(isinstance(item, str) and item in ids for item in value) and len(set(value)) == len(value)
    return "valid" if valid else "invalid"


def rounded(numerator, denominator, places):
    return float((Decimal(numerator) / Decimal(denominator)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def question_metrics(question, answers):
    values = [row.get(question.id) if isinstance(row, dict) else None for row in answers]
    states = Counter(answer_state(question, value) for value in values)
    valid = [value for value in values if answer_state(question, value) == "valid"]
    ready = len(valid) >= MINIMUM_GROUP_SIZE
    mean = distribution = choices = None
    selections = 0
    if question.type == "scale" and ready:
        counts = Counter(valid)
        mean = rounded(sum(valid), len(valid), 2)
        distribution = [{"value": score, "count": counts[score], "percent": rounded(100 * counts[score], len(valid), 1)} for score in range(question.scale_min, question.scale_max + 1)]
    if question.type in {"single_choice", "multiple_choice"}:
        marks = [item for value in valid for item in (value if isinstance(value, list) else [value])]
        selections = len(marks)
        if ready:
            counts = Counter(marks)
            choices = [{"option_id": option.id, "count": counts[option.id], "percent": rounded(100 * counts[option.id], len(valid), 1)} for option in question.options]
    return {"question": question.model_dump(mode="json"), "valid_count": len(valid), "missing_count": states["missing"], "invalid_count": states["invalid"], "status": "empty" if not valid else "ready" if ready else "insufficient_data", "mean": mean, "distribution": distribution, "choice_distribution": choices, "selection_count": selections if ready else None}
