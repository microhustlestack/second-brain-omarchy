#!/usr/bin/env python3
"""Second Brain bench engine (Phase 0).

Deterministic self-grading for a Second Brain vault. No model calls, no
database, no network requirement. QA cases are graded through the keyword
retrieval path (the graceful degradation path the spec defines), link cases
through a dry-run candidate pass scored against the precision gate, and
fact cases through the facts file lookup (the numbers rule).

Usage:
  run-bench.py --vault <path> --cases <file> --out <scorecard.md> [--json]

Exit code is 0 when the bench ran end to end, even if some cases fail.
A bench is a measurement, not a gate. Usage and IO errors exit 2.
"""

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "who",
    "what", "where", "when", "why", "how", "many", "much", "does", "do",
    "did", "in", "on", "at", "of", "for", "to", "and", "or", "each",
    "per", "so", "far", "with", "by", "it", "its", "this", "that",
    "there", "their", "they", "from", "into", "about", "over", "under",
}

CORPUS_DIRS = ("wiki", "1-Projects", "2-Areas", "3-Resources", "4-Archives")


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


def strip_frontmatter(text):
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            nl = text.find("\n", end + 1)
            return text[nl + 1:] if nl != -1 else ""
    return text


def frontmatter(text):
    data = {}
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            for line in text[4:end].splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    data[key.strip()] = value.strip()
    return data


def page_title(text, path):
    for line in text.splitlines():
        m = re.match(r"#\s+(.+)", line)
        if m:
            return m.group(1).strip()
    return path.stem.replace("-", " ").title()


def load_pages(vault):
    pages = []
    for dirname in CORPUS_DIRS:
        root = vault / dirname
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.md")):
            raw = path.read_text(encoding="utf-8")
            rel = path.relative_to(vault).as_posix()
            pages.append({
                "path": rel,
                "id": rel[:-3] if rel.endswith(".md") else rel,
                "wiki_id": rel[5:-3] if rel.startswith("wiki/") and rel.endswith(".md") else rel,
                "title": page_title(raw, path),
                "type": frontmatter(raw).get("type", ""),
                "body": strip_frontmatter(raw),
            })
    return pages


def retrieve(pages, question, limit=5):
    qtokens = set(tokens(question))
    scored = []
    for page in pages:
        title_tokens = tokens(page["title"])
        path_tokens = tokens(page["id"].replace("/", " ").replace("-", " "))
        body_tokens = tokens(page["body"])
        score = 0
        for tok in qtokens:
            score += 5 * title_tokens.count(tok)
            score += 2 * path_tokens.count(tok)
            score += min(body_tokens.count(tok), 3)
        scored.append((score, page["path"]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [path for score, path in scored if score > 0][:limit]


def load_aliases(vault):
    schema = vault / "SCHEMA.md"
    aliases = {}
    if not schema.is_file():
        return aliases
    in_alias_section = False
    for line in schema.read_text(encoding="utf-8").splitlines():
        heading = re.match(r"#{1,6}\s+(.*)", line)
        if heading:
            in_alias_section = "alias" in heading.group(1).lower()
            continue
        if in_alias_section:
            m = re.match(r"\s*[-*]\s*(.+?)\s*(?:->|=>)\s*(\S+)\s*$", line)
            if m:
                target = m.group(2)
                if target.endswith(".md"):
                    target = target[:-3]
                if target.startswith("wiki/"):
                    target = target[5:]
                aliases[m.group(1).strip()] = target
    return aliases


def find_mentions(text, needle):
    pattern = r"(?<!\w)" + re.escape(needle) + r"(?!\w)"
    return [m.span() for m in re.finditer(pattern, text, flags=re.IGNORECASE)]


def link_candidates(page, pages, aliases):
    """Dry-run candidate pass. Returns (applied, held, suggested).

    Candidate mentions come from explicit wikilinks, exact page titles,
    SCHEMA.md aliases, and bare first names of people (the deliberate
    near-miss generator). The precision gate applies a mention only when
    it resolves to exactly one page. Nothing is written anywhere.
    """
    body = page["body"]
    by_title = {}
    for other in pages:
        by_title.setdefault(other["title"].lower(), []).append(other["wiki_id"])
    mentions = {}

    def add_mention(text_key, ids):
        mentions.setdefault(text_key, set()).update(ids)

    for m in re.finditer(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", body):
        name = m.group(1).strip()
        add_mention(name, by_title.get(name.lower(), []))

    title_spans = []
    for other in pages:
        spans = find_mentions(body, other["title"])
        if spans:
            title_spans.extend(spans)
            if other["path"] != page["path"]:
                add_mention(other["title"], [other["wiki_id"]])

    for alias, target in aliases.items():
        if find_mentions(body, alias):
            add_mention(alias, [target])

    people = [p for p in pages if p["type"] == "person" and p["path"] != page["path"]]
    first_names = {}
    for person in people:
        first = person["title"].split()[0]
        first_names.setdefault(first.lower(), []).append(person["wiki_id"])
    for first_lower, ids in first_names.items():
        first = first_lower.title()
        spans = [span for span in find_mentions(body, first)
                 if not any(span[0] < t[1] and t[0] < span[1] for t in title_spans)]
        if spans:
            add_mention(first, ids)

    applied, held, suggested = set(), [], []
    for mention, ids in sorted(mentions.items()):
        ids = {i for i in ids if i != page["wiki_id"]}
        if len(ids) == 1:
            applied.update(ids)
        elif len(ids) > 1:
            held.append(mention)
        else:
            suggested.append(mention)
    return applied, held, suggested


def load_facts(vault):
    facts_file = vault / "output" / "facts.json"
    if not facts_file.is_file():
        return None
    try:
        data = json.loads(facts_file.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    if isinstance(data, dict):
        data = data.get("facts", [])
    records = {}
    for record in data:
        if isinstance(record, dict) and "metric" in record:
            records[record["metric"]] = record
    return records


def values_equal(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def lm_studio_status():
    try:
        req = urllib.request.Request("http://localhost:1234/v1/models")
        with urllib.request.urlopen(req, timeout=1) as resp:
            return "reachable" if resp.status == 200 else "unreachable"
    except Exception:
        return "unreachable"


def main():
    parser = argparse.ArgumentParser(description="Second Brain bench (Phase 0)")
    parser.add_argument("--vault", required=True)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    vault = Path(args.vault)
    cases_file = Path(args.cases)
    if not vault.is_dir():
        print(f"Vault not found: {vault}", file=sys.stderr)
        return 2
    if not cases_file.is_file():
        print(f"Cases file not found: {cases_file}", file=sys.stderr)
        return 2

    cases = []
    for lineno, line in enumerate(cases_file.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            cases.append(json.loads(line))
        except ValueError:
            print(f"Bad JSON on line {lineno} of {cases_file}", file=sys.stderr)
            return 2

    pages = load_pages(vault)
    aliases = load_aliases(vault)
    facts = load_facts(vault)
    by_path = {p["path"]: p for p in pages}

    results = {"qa": [], "link": [], "fact": []}

    for case in cases:
        ctype = case.get("type")
        if ctype == "qa":
            top = retrieve(pages, case["question"])
            expected = case.get("expect_pages", [])
            hit = any(page in top for page in expected)
            results["qa"].append({
                "id": case["id"], "question": case["question"],
                "expected": expected, "top": top, "pass": hit,
            })
        elif ctype == "link":
            source = by_path.get(case["page"])
            if source is None:
                results["link"].append({
                    "id": case["id"], "page": case["page"], "pass": False,
                    "error": "source page not in vault",
                    "expected": case.get("expect_links", []), "applied": [],
                    "held": [], "suggested": [],
                })
                continue
            applied, held, suggested = link_candidates(source, pages, aliases)
            expected = set()
            for target in case.get("expect_links", []):
                target = target[:-3] if target.endswith(".md") else target
                if target.startswith("wiki/"):
                    target = target[5:]
                expected.add(target)
            results["link"].append({
                "id": case["id"], "page": case["page"],
                "expected": sorted(expected), "applied": sorted(applied),
                "held": held, "suggested": suggested,
                "correct": len(applied & expected),
                "pass": applied == expected,
            })
        elif ctype == "fact":
            record = facts.get(case["expect_metric"]) if facts else None
            if case.get("expect_absent"):
                passed = record is None
                stated = "not recorded" if record is None else str(record.get("value"))
            elif "expect_value" in case:
                passed = record is not None and values_equal(record.get("value"), case["expect_value"])
                stated = str(record.get("value")) if record else "not recorded"
            else:
                passed = record is not None
                stated = str(record.get("value")) if record else "not recorded"
            results["fact"].append({
                "id": case["id"], "question": case["question"],
                "metric": case["expect_metric"], "stated": stated, "pass": passed,
            })
        else:
            print(f"Unknown case type in case {case.get('id', '?')}: {ctype}", file=sys.stderr)
            return 2

    qa_total = len(results["qa"])
    qa_hits = sum(1 for r in results["qa"] if r["pass"])
    hit_rate = qa_hits / qa_total if qa_total else 0.0

    link_applied = sum(len(r["applied"]) for r in results["link"])
    link_correct = sum(r.get("correct", 0) for r in results["link"])
    link_expected = sum(len(r["expected"]) for r in results["link"])
    precision = link_correct / link_applied if link_applied else 1.0
    recall = link_correct / link_expected if link_expected else 1.0

    fact_total = len(results["fact"])
    fact_passed = sum(1 for r in results["fact"] if r["pass"])
    fact_rate = fact_passed / fact_total if fact_total else 0.0

    lm_status = lm_studio_status()

    summary = {
        "date": args.date,
        "vault": str(vault),
        "cases": str(cases_file),
        "qa": {"total": qa_total, "hits": qa_hits, "hit_rate_at_5": round(hit_rate, 3)},
        "link": {
            "cases": len(results["link"]), "applied": link_applied,
            "correct": link_correct, "expected": link_expected,
            "precision": round(precision, 3), "recall": round(recall, 3),
        },
        "fact": {"total": fact_total, "passed": fact_passed, "pass_rate": round(fact_rate, 3)},
        "retrieval_mode": "keyword (deterministic, no model calls)",
        "lm_studio": lm_status,
    }

    lines = []
    lines.append(f"# Second Brain bench scorecard: {args.date}")
    lines.append("")
    lines.append(f"Vault: {vault}")
    lines.append(f"Cases: {cases_file}")
    lines.append(f"Retrieval: keyword path (deterministic, no model calls). LM Studio: {lm_status}.")
    lines.append("The bench measures the current system. Targets are set from this")
    lines.append("baseline, never invented first.")
    lines.append("")
    lines.append("## Scores")
    lines.append("")
    lines.append("| Measure | Score | Detail |")
    lines.append("|---|---|---|")
    lines.append(f"| QA hit rate at 5 | {hit_rate:.3f} | {qa_hits} of {qa_total} cases |")
    lines.append(f"| Link precision | {precision:.3f} | {link_correct} correct of {link_applied} applied |")
    lines.append(f"| Link recall | {recall:.3f} | {link_correct} found of {link_expected} expected |")
    lines.append(f"| Fact cases | {fact_rate:.3f} | {fact_passed} of {fact_total} passed, numbers only from output/facts.json |")
    lines.append("")
    lines.append("## QA cases")
    lines.append("")
    for r in results["qa"]:
        mark = "PASS" if r["pass"] else "FAIL"
        lines.append(f"- {mark} {r['id']}: {r['question']}")
        lines.append(f"  expected: {', '.join(r['expected'])}")
        lines.append(f"  top 5: {', '.join(r['top']) if r['top'] else '(no results)'}")
    lines.append("")
    lines.append("## Link cases (dry run, nothing applied to the vault)")
    lines.append("")
    for r in results["link"]:
        mark = "PASS" if r["pass"] else "FAIL"
        lines.append(f"- {mark} {r['id']}: {r['page']}")
        lines.append(f"  expected: {', '.join(r['expected'])}")
        lines.append(f"  applied: {', '.join(r['applied']) if r['applied'] else '(none)'}")
        if r["held"]:
            lines.append(f"  held by the gate (ambiguous): {', '.join(r['held'])}")
        if r["suggested"]:
            lines.append(f"  suggested pages (no match): {', '.join(r['suggested'])}")
        if "error" in r:
            lines.append(f"  error: {r['error']}")
    lines.append("")
    lines.append("## Fact cases")
    lines.append("")
    for r in results["fact"]:
        mark = "PASS" if r["pass"] else "FAIL"
        lines.append(f"- {mark} {r['id']}: {r['question']} (metric: {r['metric']}, stated: {r['stated']})")
    lines.append("")

    scorecard = "\n".join(lines)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(scorecard, encoding="utf-8")

    if args.json:
        print(json.dumps({"summary": summary, "results": results}, indent=2))
    else:
        print(scorecard)
        print(f"Scorecard written to: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
