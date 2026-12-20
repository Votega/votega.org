# Veto watch: design

Status: approved by the owner 2026-12-20. Trial period: see "Graduating".

**Why.** Nothing noticed a veto until a chamber voted on it, and the jobs that record those votes run on Sundays. The first successful override of this term (H.R. 185, 2026-12-17) was shown as a signed law. The owner wants each veto caught, tracked, and watched by a person until the process has proved itself.

## What it does

`watch-vetoes.yml` runs `scripts/watch_vetoes.py` twice a day.

1. **Detect.** Federal: the Senate's veto list, as XML (`senate.gov/legislative/vetoes/<President>.xml`; the current President's file is found from `vetoCounts.htm`, so nothing is renamed in 2029). Georgia: `governorAction` and "Veto Override" votes in `ga-bills.json`. Backup: override roll calls in our own federal votes that the Senate's list lacks.
2. **One issue per federal veto,** one per Georgia override attempt, and one per year for all Georgia vetoes (dozens can land at once). Label `veto-watch`. The body is rewritten only when a fact changes, ticked boxes are kept, and a comment is added only when the stage or the number of problems changes.
3. **Refresh the site.** A vote the Senate lists and we lack starts `update-federal-votes`; an override with no correctly labeled law starts `update-presidential-laws`. The next run starts the second once the first has landed.
4. **Check our work.** Vote counts, outcomes and the law label are compared with the Senate's. Something missing is "waiting" for 7 days and a problem after that. A count that disagrees is a problem at once.
5. **Key Votes** are suggested, never added.

## Rules

- `WATCH_FROM` (2026-12-01): older vetoes open no issue.
- An unreadable source never looks like "no vetoes": the last good list is kept in `docs/veto-watch.json`, and after 3 days an issue says the source is down. A list that has lost a veto we hold counts as unreadable. senate.gov has blocked us before (2026-10-25).
- A closed issue is reopened only when its stage changes or a problem appears.
- When our vote data has moved on to a new Congress, an older veto is "not compared", never a mismatch.

## Graduating

After two federal vetoes have gone through with nothing to correct, the owner can decide whether a finished, matching issue should close itself. Until then issues close only by hand.

## Approaches considered

- **Congress.gov bill actions:** needs a key and a sweep of every updated bill to find a handful of vetoes. The fallback if the Senate file goes away.
- **Waiting for override votes only:** misses every veto Congress never votes on.
- **The Senate's XML list (chosen).**

## Not included

A public page listing vetoes.
