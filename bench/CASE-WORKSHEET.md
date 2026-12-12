# Worksheet: writing bench cases for your own vault

Keep your finished case file outside the repo. A real vault is private,
and so is its quiz. Aim for about 30 QA cases and 20 link cases.

## QA cases

1. One fact per question. "Who sponsors the fair and when is it?" is
   two cases, not one.
2. The expected page must actually contain the answer. Open it and
   check before you write the case down.
3. Phrase the question the way you would ask it out loud, not in the
   page's own words. A bench that only passes on exact wording proves
   nothing.
4. Mix easy and hard: a few questions whose answer sits in one obvious
   page, a few whose topic is spread across three pages.

## Link cases

1. Pick source pages that already mention other pages by name in
   ordinary sentences.
2. List in `expect_links` only the links a careful human would add by
   hand from that page.
3. Include at least five deliberate near-misses across the set: two
   people who share a first name, an org and a project with similar
   names, a nickname that could mean two pages. Near-misses are what
   the precision gate exists for. A link set with no near-misses cannot
   prove the gate works.
4. Never fix the vault to make a case pass. A failing case is the
   bench doing its job.

## Fact cases

1. One metric per case, named exactly as it appears in
   `output/facts.json`.
2. Add `expect_value` with the current counted value.
3. Add at least two cases with `expect_absent: true` for numbers people
   ask about that the brain has never counted. Those cases guard the
   numbers rule: the right answer is "not recorded", not a guess.

## Recording the baseline

Run `second-brain bench --cases <your file>` and keep the scorecard it
writes to `output/bench-<date>.md`. That scorecard is the baseline.
Targets for Phase 1 are set from it, with the owner, after it exists.
