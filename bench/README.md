# Second Brain bench (Phase 0)

A fixed quiz the system grades itself against, so every later feature
earns its claims with numbers. Spec: docs/bench-think-autolink-spec.md,
Phase 0.

## Run it

```bash
second-brain bench                        # sample vault + sample cases
second-brain bench --json                 # same, machine readable
second-brain bench --cases ~/my-cases.jsonl   # your cases, your vault
second-brain bench --cases ~/my-cases.jsonl --vault ~/SecondBrain
```

With no `--cases`, the bench runs the shipped sample cases against the
shipped sample vault in this folder. With `--cases`, it runs your case
file against your configured vault (or `--vault`). The scorecard prints
to the terminal and is written to `<vault>/output/bench-<date>.md`.

## What it measures

- QA cases: each question goes through the current retrieval path and
  scores a hit when an expected page lands in the top 5 results. The
  current path is keyword retrieval, the deterministic fallback the spec
  defines. No model calls are made, so the bench works with LM Studio
  off and on a 4 GB machine.
- Link cases: each source page goes through a dry-run candidate pass.
  Candidate mentions come from explicit wikilinks, exact page titles,
  SCHEMA.md aliases, and bare first names of people (the deliberate
  near-miss generator). The precision gate applies a mention only when
  it resolves to exactly one page. Ambiguous mentions are held, missing
  ones become suggested pages, and nothing is written to the vault.
  Reports link precision (correct applied divided by all applied) and
  link recall (found divided by expected).
- Fact cases: each question is answered only from the vault's
  `output/facts.json`, per the numbers rule. A case with `expect_value`
  passes only when the facts file value matches. A case with
  `expect_absent: true` passes only when the metric is not recorded, so
  the correct answer is "not recorded" and no number is stated.

## Case format

One JSON object per line in a .jsonl file:

```json
{"type":"qa","id":"q01","question":"...","expect_pages":["wiki/projects/example.md"]}
{"type":"link","id":"l01","page":"wiki/concepts/example.md","expect_links":["people/example-person"]}
{"type":"fact","id":"f01","question":"how many placements so far?","expect_metric":"placements.count"}
```

`expect_pages` are vault relative paths with the .md extension.
`expect_links` are wiki relative page ids without the extension.
Fact cases may add `expect_value` or `expect_absent` as described above.

## Your own cases

The sample cases prove the bench runs. The real baseline comes from
cases you write against your own vault (about 30 QA and 20 link cases)
and keep outside this repo, because a real vault is private. See
CASE-WORKSHEET.md for how to write cases that measure honestly.

Baseline scores are recorded before Phase 1 work starts. Targets are
set from the baseline, never invented first.
