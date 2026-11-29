from .metrics import MINIMUM_GROUP_SIZE

THEMES = {
    "workload": ("переработ", "сверхуроч", "артық жұмыс", "overtime"),
    "burnout": ("выгоран", "выгор", "қажу", "күйзел", "burnout"),
    "management": ("руководств", "началь", "басшылық", "management"),
    "pay": ("оплат", "зарплат", "жалақы", "еңбекақы", "salary"),
}


def risk(previous, current, rows):
    if current["hidden"]:
        return {}
    reasons = []
    for metric, threshold in (("score", 10), ("rate", 10)):
        a, b = previous.get(metric), current.get(metric)
        if a is not None and b is not None and a - b >= threshold:
            reasons.append(metric)
    texts = [" ".join(c for c in comments if isinstance(c, str)).casefold() for _, comments in rows]
    for theme, words in THEMES.items():
        if sum(any(w in text for w in words) for text in texts) >= MINIMUM_GROUP_SIZE:
            reasons.append(theme)
    return {"risk": "red" if len(reasons) >= 2 else "yellow" if reasons else "green", "reasons": reasons}
