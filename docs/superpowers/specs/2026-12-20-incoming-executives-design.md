# Incoming statewide officials: design

Status: approved by the owner 2026-12-20.

**Why.** Nine of the 13 statewide offices change hands in January 2027 (PSC District 5 on Jan 1, the other eight on Jan 11). `/ga-executive` should show who is coming now, be right on day one, and lose nobody's history.

## What is built

- **Incoming officials section** on `ga-executive.html`, below the current cards: photo, "Governor-elect", name, party, "Takes office January 11, 2027", "Succeeds Brian Kemp", candidate profile link. Also in the served HTML. Current officials and the party chart do not change until a handover.
- **Nine prepared records** in `ga-executive.json` `incoming[]`. The start date and predecessor are read from the seat (`ga-executive-seats.json`), never copied.
- **`scripts/promote_executives.py <officeId>… | --all`** performs a handover: `incoming` -> `officials`, outgoing -> `former`, and the seat's provisional holder becomes current. It refuses before the start date. `--date` corrects both sides to the actual oath date.
- **`former[]`** in `ga-executive.json`. Outgoing officials are moved there, never deleted. `build_seat_holds.py` and `build_id_crosswalk.py` read it, so they keep their holds and their vgId (`role.status: "former"`). Contact details are dropped (same rule as D5 for legislators).
- **The winner keeps their candidate vgId.** `electedCandidateId` on the record links the official to their candidacy, the mechanism the legislature rollover already uses. Without it the crosswalk would mint seven second ids.
- **A staged end date can still move.** Closed holds are append-only, but an end whose successor is still provisional is a forecast, so the oath date may correct it.

## Rules

- Never call someone the officeholder early. If the start date passes before the promotion is run, the card says "Term was due to begin …".
- The handover stays manual: dates need confirming against the oath, and search, executive orders and ids follow from it.

## Approaches considered

- **Flip by date in the browser:** no one has to act, but it asserts an oath nobody checked, and the ids and seat history would lag the page. Rejected.
- **Prepare on a branch and merge on the day:** nothing public now, and the branch goes stale as bots commit. Rejected.
- **Staged records plus a promotion script (chosen).**

## Not included

Past officeholders on the page, and holders before 2023 (no source chosen).
