"""Check local documentation links, protected context and the implementation DAG."""
import hashlib
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
CONTEXT_SHA256 = "7f2396d55f63115297d180260eddafe06d7043f33673805383fa013634d21125"


def without_code(text):
    text = re.sub(r"^```[^\n]*\n.*?^```[^\n]*$", "", text, flags=re.M | re.S)
    return re.sub(r"`[^`\n]+`", "", text)


def anchors(path):
    content = path.read_text(encoding="utf-8-sig")
    found = set(re.findall(r"\b(?:id|name)=[\"']([^\"']+)[\"']", content))
    if path.suffix.lower() != ".md":
        return found
    content = re.sub(r"^```[^\n]*\n.*?^```[^\n]*$", "", content, flags=re.M | re.S)
    counts = {}
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", content, re.M):
        heading = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", heading)
        heading = re.sub(r"<[^>]+>", "", heading).replace("`", "").lower()
        slug = re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        found.add(slug + (f"-{count}" if count else ""))
    return found


def check_links():
    paths = sorted(set([ROOT / "README.md", ROOT / "backend/README.md", *ROOT.glob("docs/**/*.md")]))
    checked, errors, cache = 0, [], {}
    for path in paths:
        content = without_code(path.read_text(encoding="utf-8-sig"))
        links = [left or right for left, right in re.findall(r"!?\[[^\]\n]+\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[^)]*)?\)", content)]
        links += re.findall(r"^\[[^\]]+\]:\s*(\S+)", content, re.M)
        for link in links:
            parsed = urlsplit(link)
            if parsed.scheme or parsed.netloc:
                continue
            target = (ROOT / unquote(parsed.path).lstrip("/") if parsed.path.startswith("/") else path.parent / unquote(parsed.path)).resolve() if parsed.path else path
            checked += 1
            if not target.is_file():
                errors.append(f"{path.relative_to(ROOT)}: missing {link}")
            elif parsed.fragment:
                if target not in cache:
                    cache[target] = anchors(target)
                if unquote(parsed.fragment) not in cache[target]:
                    errors.append(f"{path.relative_to(ROOT)}: missing anchor {link}")
    if errors:
        raise AssertionError("\n".join(errors))
    print(f"Documentation: {len(paths)} Markdown files, {checked} local links/anchors passed")


def check_plan():
    content = (ROOT / "docs/planning/product-backlog.md").read_text(encoding="utf-8")
    stage, graph, stages = None, {}, set()
    for line in content.splitlines():
        match = re.match(r"## Этап (\d+)", line)
        if match:
            stage = int(match[1])
            stages.add(stage)
        if not re.match(r"\| NEXT-\d+ \|", line):
            continue
        cells = line.split("|")
        task = cells[1].strip()
        assert task not in graph, "Duplicate task: " + task
        graph[task] = (stage, re.findall(r"NEXT-\d+", cells[3]))
    assert len(graph) == 32 and stages == set(range(10)), "Unexpected task/stage count"
    visited, active = set(), set()
    def visit(task):
        assert task not in active, "Dependency cycle at " + task
        if task in visited:
            return
        active.add(task)
        for dependency in graph[task][1]:
            assert dependency in graph, "Unknown dependency: " + dependency
            assert graph[dependency][0] <= graph[task][0], "Future-stage dependency: " + task
            visit(dependency)
        active.remove(task)
        visited.add(task)
    for task in graph:
        visit(task)
    decisions = (ROOT / "docs/planning/roles-and-decisions.md").read_text(encoding="utf-8")
    assert all(f"N-{number:03d}" in decisions for number in range(1, 20)), "Missing product decision"
    print("Plan: 32 unique tasks, 10 stages, valid DAG, 19 decisions present")


def check_protected_context():
    raw = (ROOT / "docs/context.txt").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == CONTEXT_SHA256, "Protected docs/context.txt changed"
    tracked = set(subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0"))
    assert not any(path == "main.py" or path.startswith(("templates/", "static/")) for path in tracked), "Legacy prototype returned to the active tree"
    print("Protected context unchanged; legacy prototype absent from active tracked tree")


if __name__ == "__main__":
    check_links()
    check_plan()
    check_protected_context()
