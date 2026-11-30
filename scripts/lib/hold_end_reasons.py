"""Suggested end reasons for the legislators who do not return at a General Assembly
rollover (docs/seat-history-design.md, Phase 3 follow-up: the January 11 rollover).

At the rollover, build_seat_holds.py closes every 2025-26 hold whose member is not back
in the same seat and refuses to run until assets/data/seat-hold-overrides.json gives each
one an `endedBy`. Most of those reasons are already implied by the election record:

  * the member was on this seat's ballot and someone else won it -> `lost`
    (primary, general or runoff);
  * the member was not on this seat's ballot (retired, or ran for something else),
    or withdrew before the vote -> `did-not-run`;
  * the seat goes to a runoff the member is in -> no suggestion until it is decided.

What the member did elsewhere is context for the reviewer only, never the reason: a
win or loss elsewhere is the same vgId's next hold or candidacy (design doc, endedBy).
`term-limited` never applies to the General Assembly, which has no term limits.

`propose()` is pure: it reads the members-elect rows (lib/ga_members_elect.build, from
races.json), the crosswalk's candidacies, the roster and the open holds, and returns one
suggestion per outgoing member. Each carries a draft override marked `_suggested: true`;
build_seat_holds.py refuses an entry still carrying that mark, so a draft can only be
committed after a person has confirmed it and deleted the mark.
"""

CHAMBER_BODY = {"House of Representatives": "ga-house", "Senate": "ga-senate"}
CHAMBER_SHORT = {"House of Representatives": "HD", "Senate": "SD"}

#: The site's results page for each phase of the 2026 cycle (the first source on a draft).
RESULTS_PAGES = {
    "primary": "https://votega.org/ga-primary-results/",
    "primary-runoff": "https://votega.org/ga-primary-runoff-results/",
    "general": "https://votega.org/ga-general-2026-results/",
    "runoff": "https://votega.org/ga-general-2026-runoff-results/",
}
PHASE_WORDS = {"primary": "primary", "general": "general election", "runoff": "runoff"}
PARTY_ADJ = {"Democrat": "Democratic"}


def _seat_label(chamber, district):
    return f"{CHAMBER_SHORT.get(chamber, chamber)} {district}"


def _race_label(race):
    if race.get("chamber") in ("Georgia House of Representatives", "Georgia State Senate"):
        short = "HD" if "House" in race["chamber"] else "SD"
        return f"{short} {race.get('district')}"
    return race.get("displayTitle") or race.get("chamber") or race.get("id")


def _outcome(race, candidate_id):
    winner = (race or {}).get("winner") or {}
    if not winner:
        return "undecided"
    return "won" if winner.get("candidateId") == candidate_id else "lost"


def _loss_phase(cand, race):
    """The phase this candidacy went out in. A candidacy that reached the runoff lost
    there; one that reached only the primary lost the primary (or its runoff, when the
    party's primary had one: the crosswalk records a primary runoff as 'runoff' without
    a general phase)."""
    phases = cand.get("phases") or []
    if "runoff" in phases:
        return "runoff" if "general" in phases else "primary-runoff"
    if "general" in phases:
        return "general"
    return "primary"


def propose(elect_seats, people, members, open_holds, races, cycle):
    """One suggestion per member who holds a seat now and is not returning to it.

    elect_seats: ga_members_elect.build(...)["seats"]
    people:      id-crosswalk.json "people"
    members:     ga-members.json "members"
    open_holds:  legislative holds in seat-holds.json with end None
    races:       races.json "races"
    Returns (suggestions, unmatched): unmatched lists open holds no seat row accounts
    for (neither returning nor succeeded), which a person must look at.
    """
    by_member_id = {m.get("id"): m for m in members}
    person_by_gid = {(p.get("ids") or {}).get("legisGaGovId"): p for p in people
                     if (p.get("ids") or {}).get("legisGaGovId") is not None}
    race_by_id = {r.get("id"): r for r in races}
    hold_by_gid = {(h.get("ids") or {}).get("legisGaGovId"): h for h in open_holds}

    # A member who won the other chamber is matched to their win by name when the
    # crosswalk has no candidacy for them; that row's `from` says which seat they leave.
    moved_to = {(r["from"].get("chamber"), r["from"].get("district")): r
                for r in elect_seats if r.get("kind") == "moving" and r.get("from")}

    accounted, out = set(), []
    for row in elect_seats:
        if row.get("kind") in ("returning", "moving"):
            accounted.add(row.get("legisGaGovId"))   # a mover's old seat is succeeded below
        succ = row.get("succeeds")
        if not succ:
            continue
        member = by_member_id.get(succ.get("memberId")) or {}
        gid = member.get("legisGaGovId")
        accounted.add(gid)
        hold = hold_by_gid.get(gid)
        person = person_by_gid.get(gid) or {}
        race = race_by_id.get(row.get("raceId")) or {}
        seat = _seat_label(row["chamber"], row["district"])
        cands = [c for c in person.get("candidacies") or [] if c.get("cycle") == cycle]
        here = next((c for c in cands if c.get("raceId") == row.get("raceId")), None)
        elsewhere = [c for c in cands if c is not here]
        winner = (race.get("winner") or {}).get("name")

        s = {"chamber": row["chamber"], "district": row["district"], "seat": seat,
             "name": succ.get("name"), "legisGaGovId": gid,
             "seatId": hold.get("seatId") if hold else None,
             "vgId": person.get("vgId"), "successor": winner, "review": []}
        if hold is None:
            s["review"].append("no open hold for this member in seat-holds.json")
        if not person:
            s["review"].append("member not in id-crosswalk.json: no candidacies to read")

        if here and not (here.get("withdrawn") or here.get("disqualified")):
            if row.get("kind") == "pending":
                s.update(endedBy=None, status="awaiting-runoff",
                         basis=f"on the {race.get('phases', {}).get('runoff', {}).get('electionDate', 'runoff')} "
                               f"runoff ballot for {seat}; 'lost' if they lose it, no end if they win")
            else:
                phase = _loss_phase(here, race)
                party = PARTY_ADJ.get(here.get("party"), here.get("party"))
                where = (f"the {cycle} {party} primary" if phase == "primary"
                         else f"the {cycle} {party} primary runoff" if phase == "primary-runoff"
                         else f"the {cycle} {PHASE_WORDS[phase]}")
                s.update(endedBy="lost", status="suggested", phase=phase,
                         basis=f"lost {where} for {seat}" + (f"; {winner} won the seat" if winner else ""))
        else:
            if here:
                how = "was disqualified" if here.get("disqualified") else "withdrew"
                basis = f"qualified for {seat} but {how} before the vote"
                s["review"].append(f"{how}: confirm the reason is did-not-run")
            else:
                basis = f"was not on the {cycle} ballot for {seat}"
            if row.get("kind") == "pending":
                s["review"].append("the seat's runoff is undecided, but this member is not in it")
            s.update(endedBy="did-not-run", status="suggested", phase="primary", basis=basis)

        s["elsewhere"] = []
        for c in elsewhere:
            r = race_by_id.get(c.get("raceId")) or {}
            s["elsewhere"].append({"raceId": c.get("raceId"), "race": _race_label(r),
                                   "outcome": "withdrew" if c.get("withdrawn") else _outcome(r, c.get("candidateId"))})
        dest = moved_to.get((row["chamber"], row["district"]))
        if dest and dest.get("raceId") not in {e["raceId"] for e in s["elsewhere"]}:
            s["elsewhere"].append({"raceId": dest["raceId"],
                                   "race": _seat_label(dest["chamber"], dest["district"]),
                                   "outcome": "won"})
        if s["elsewhere"]:
            s["basis"] += "; also ran for " + ", ".join(f"{e['race']} ({e['outcome']})" for e in s["elsewhere"])

        if s["endedBy"] and s["seatId"] and gid is not None:
            sources = [RESULTS_PAGES[s["phase"]]]
            if (person.get("ids") or {}).get("ballotpediaId"):
                sources.append("https://ballotpedia.org/" + person["ids"]["ballotpediaId"])
            s["draft"] = {"legisGaGovId": gid, "seatId": s["seatId"], "_name": s["name"],
                          "endedBy": s["endedBy"], "_suggested": True,
                          "_note": s["basis"][0].upper() + s["basis"][1:] + ".",
                          "_sources": sources}
        out.append(s)

    unmatched = [h for gid, h in hold_by_gid.items() if gid not in accounted]
    return out, unmatched
