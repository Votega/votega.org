"""Members-elect: the General Assembly the certified general election produced, staged
before the legislature's own roster for the new biennium exists.

legis.ga.gov lists a new session's members only around convening, so until then a
newcomer has no legisGaGovId and no legislator page. What we DO know is who won each
seat (races.json, certified) and, through id-crosswalk.json, which winners already sit
in the General Assembly. `build()` turns that into one row per seat:

  * kind "returning": the seat's current member was re-elected to it;
  * kind "moving":    a sitting member won a seat in the other chamber (or another
                      district); their page keeps its history and its old URL redirects
                      (lib/ga_ledger.py), only the address changes;
  * kind "new":       someone not in the General Assembly. `name` is the name their
                      page will be published under: their name exactly as on the ballot
                      (owner decision 2026-11-30), so `nameApproved` is true. The URL is
                      slugged on it and never changes afterwards (RECURRING-TASKS.md §3
                      step 5, newMemberNameReview). To use another name, edit
                      name/firstName/lastName by hand; a rebuild keeps an edited name,
                      and `nameApproved: false` holds one back from the rollover;
  * kind "pending":   no certified winner yet (a runoff).

Each new row also has an `incoming` object: the profile data legis.ga.gov never supplies,
added BY HAND and each value with the URL it was confirmed at:

    "incoming": {
      "birthDate": "1980-05-02",  "birthDateSource": "https://...",
      (or "birthYear": 1980,      "birthYearSource": "https://...", never both)
      "ballotpediaId": "Page_Title", "ballotpediaIdSource": "https://ballotpedia.org/Page_Title"
    }

All of it is optional; an unknown value is left out, never guessed. A rebuild keeps it,
keyed by candidateId. Nothing legis.ga.gov supplies (portrait, contact, residence, press,
website, committees, party, termStart) belongs here; `incoming_errors()` rejects it.

At the rollover, generate_ga_members_soap.py --new-biennium calls `apply_staged_names()`
(approved names onto the newcomers the listing returns, matched by seat and checked by
last name), `apply_staged_profiles()` (the same match: stamps `electedCandidateId`, which
keeps the member the same crosswalk person as their candidacy, and applies `incoming`
without overwriting a value the source has) and `cohort_check()` (the listing's newcomers
against the seats we expect to change hands). All only report into the roster's `review`;
none blocks the run.

The pages read it too: winners' candidate pages say when they take office, and
/ga-state-reps lists the members-elect, both until the convening date
(build_entity_pages.py).
"""
import datetime
import json
import os
import re

from lib.ga_identity import staged_provenance
from lib.ga_legislator_pages import PERMALINK, base_slug

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ELECT_PATH = os.path.join(REPO_ROOT, "assets", "data", "ga-members-elect.json")

#: races.json chamber -> roster chamber.
CHAMBERS = {
    "Georgia House of Representatives": "House of Representatives",
    "Georgia State Senate": "Senate",
}
PARTIES = {"Democrat": "Democratic", "Democratic": "Democratic", "Republican": "Republican"}
_SUFFIX = re.compile(r"^(jr|sr|ii|iii|iv|v)\.?$", re.IGNORECASE)
_INITIAL = re.compile(r"^[A-Za-z]\.?$")
#: incoming value -> the key holding the URL it was confirmed at.
INCOMING_FIELDS = {"birthDate": "birthDateSource", "birthYear": "birthYearSource",
                   "ballotpediaId": "ballotpediaIdSource"}
#: Georgia's constitutional minimum age to serve, a sanity check on researched dates.
MIN_AGE = {"Senate": 25, "House of Representatives": 21}


def proposed_name(ballot_name):
    """(name, first, last) in the roster's style from a ballot name.

    'Gary "Ward" Black Jr.' -> ('Ward Black', 'Ward', 'Black'): a quoted nickname becomes
    the first name, a middle initial and a suffix are dropped. Multi-word surnames are
    kept whole ('Elsie Cason Napier'), since a ballot cannot tell a middle name from a
    compound surname; that is what the approval is for."""
    text = (ballot_name or "").replace(",", " ").strip()
    nick = re.search(r"[\"“”']([^\"“”']+)[\"“”']", text)
    text = re.sub(r"[\"“”'][^\"“”']+[\"“”']", " ", text)
    words = [w for w in text.split() if not _SUFFIX.match(w)]
    if not words:
        return (ballot_name or "").strip(), "", ""
    first, rest = words[0], [w for w in words[1:] if not _INITIAL.match(w)]
    if nick:
        first = nick.group(1).strip()
    last = " ".join(rest) if rest else ""
    name = " ".join(x for x in (first, last) if x)
    return name, first, last


def ballot_page_name(ballot_name):
    """(name, first, last) for a new member's page: the name exactly as on the ballot
    (spaces tidied), with first and last names split out for the roster's firstName /
    lastName. The last name leaves out a suffix and a nickname, so the rollover's surname
    check compares like with like: 'Gary "Ward" Black Jr.' -> last name 'Black'."""
    name = " ".join((ballot_name or "").split())
    words = name.split()
    first = words[0] if words else ""
    return name, first, proposed_name(ballot_name)[2]


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _words(text):
    return [_norm(w) for w in re.split(r"[\s\-]+", text or "") if _norm(w)]


def _surname_words(text):
    """_words without trailing generational suffixes: legis.ga.gov writes them into
    lastName ('Jones II', 'Walker, III'), and a staged lastName never carries one."""
    words = _words(text)
    while len(words) > 1 and _SUFFIX.match(words[-1]):
        words.pop()
    return words


def _same_surname(staged_last, legis_last, legis_name):
    """True when the staged surname and the legislature's name for the person agree as
    whole words: the staged surname is the legislature's lastName or the end of its full
    name, or (a compound surname such as 'Daniels Hooper') ends in the legislature's
    lastName. Never a substring match: 'Lee' must not match 'Ashlee'."""
    staged = _surname_words(staged_last)
    if not staged:
        return False
    legis = _surname_words(legis_last)
    full = _surname_words(legis_name)
    return (staged == legis
            or staged == full[-len(staged):]
            or (bool(legis) and staged[-len(legis):] == legis))


def _unique_name_match(ballot_name, members):
    """The one sitting member whose name is the ballot name in the roster's style (or
    whose first and last names both appear in it), else None."""
    name, first, last = proposed_name(ballot_name)
    ballot = _norm(ballot_name)
    hits = [m for m in members
            if _norm(m.get("name")) == _norm(name)
            or (_norm(m.get("lastName")) and _norm(m.get("lastName")) == _norm(last)
                and _norm(m.get("firstName")) and _norm(m.get("firstName")) in ballot)]
    return hits[0] if len(hits) == 1 else None


def _person_by_candidate(crosswalk):
    """candidateId -> legisGaGovId for every crosswalk person who has one."""
    out = {}
    for p in (crosswalk or {}).get("people") or []:
        gid = (p.get("ids") or {}).get("legisGaGovId")
        for cid in (p.get("ids") or {}).get("votegaCandidateIds") or []:
            if gid is not None:
                out[cid] = gid
    return out


def _seat(chamber, district):
    try:
        return chamber, int(district)
    except (TypeError, ValueError):
        return chamber, district


def build(races, members, crosswalk, year, previous=None, generated_at=None):
    """The members-elect document for the biennium starting in `year` (odd)."""
    cycle = year - 1
    sitting = [m for m in members if m.get("legisGaGovId") is not None
               and m.get("chamber") in CHAMBERS.values()
               and m.get("status") not in ("Resigned", "Removed", "Deceased")]
    by_gid = {m["legisGaGovId"]: m for m in sitting}
    by_seat = {_seat(m.get("chamber"), m.get("district")): m for m in sitting}
    gid_of = _person_by_candidate(crosswalk)
    # A name edited by hand (it no longer equals the ballot name it was built from) is kept
    # across rebuilds; every other new member's name follows the ballot.
    edited = {s.get("candidateId"): s for s in ((previous or {}).get("seats") or [])
              if s.get("kind") == "new" and s.get("nameApproved")
              and s.get("name") != ballot_page_name(s.get("ballotName"))[0]}

    # Hand-added profile data follows the candidate, whatever the row becomes.
    incoming = {s.get("candidateId"): s["incoming"]
                for s in ((previous or {}).get("seats") or [])
                if s.get("candidateId") and s.get("incoming")}

    seats = []
    for race in races:
        chamber = CHAMBERS.get(race.get("chamber"))
        rid = race.get("id") or ""
        if not chamber or race.get("cycle") != cycle or "special" in rid:
            continue
        seat = _seat(chamber, race.get("district"))
        row = {"chamber": seat[0], "district": seat[1], "raceId": rid}
        winner = race.get("winner") or None
        member = None
        if not winner:
            row["kind"] = "pending"
            runoff = ((race.get("phases") or {}).get("runoff") or {}).get("electionDate")
            if runoff:
                row["runoffDate"] = runoff
        else:
            cid = winner.get("candidateId")
            member = by_gid.get(gid_of.get(cid))
            party = PARTIES.get(winner.get("party"), winner.get("party"))
            row.update({"candidateId": cid, "party": party})
            if member is None:
                # The crosswalk does not link every candidacy to the person (a sitting
                # member running for the other chamber): fall back to a UNIQUE name match.
                member = _unique_name_match(winner.get("name"), sitting)
                if member is not None:
                    row["matchedBy"] = "name"
            if member:
                same = _seat(member.get("chamber"), member.get("district")) == seat
                row.update({"kind": "returning" if same else "moving", "name": member.get("name"),
                            "memberId": member.get("id"),
                            "legisGaGovId": member.get("legisGaGovId")})
                if not same:
                    row.update({"from": {"chamber": member.get("chamber"),
                                         "district": member.get("district"),
                                         "url": member.get("votegaUrl")}})
            else:
                kept = edited.get(cid)
                if kept:
                    name, first, last = kept["name"], kept.get("firstName"), kept.get("lastName")
                else:
                    name, first, last = ballot_page_name(winner.get("name"))
                row.update({"kind": "new", "ballotName": winner.get("name"), "name": name,
                            "firstName": first, "lastName": last, "nameApproved": True})
            if row["kind"] == "new" or cid in incoming:
                row["incoming"] = incoming.get(cid, {})
            if row["kind"] != "returning":
                row["expectedUrl"] = PERMALINK.format(
                    base_slug({"name": row["name"], "chamber": seat[0], "district": seat[1]}))
        outgoing = by_seat.get(seat)
        if outgoing and (not member or outgoing is not member):
            row["succeeds"] = {"name": outgoing.get("name"), "memberId": outgoing.get("id"),
                               "url": outgoing.get("votegaUrl")}
        seats.append(row)

    seats.sort(key=lambda s: (s["chamber"] != "Senate", s["district"]
                              if isinstance(s["district"], int) else 9999))
    counts = {}
    for s in seats:
        counts[s["kind"]] = counts.get(s["kind"], 0) + 1
    from lib.ga_roster import convening_date  # local: ga_roster pulls in the SOAP stack
    return {
        "metadata": {
            "biennium": f"{year}_{str(year + 1)[-2:]}",
            "takesOffice": convening_date(year).isoformat(),
            "source": f"races.json certified {cycle} general results; id-crosswalk.json "
                      f"for winners already in the General Assembly",
            "generatedAt": generated_at,
            "seats": len(seats),
            "counts": counts,
            "namesAwaitingApproval": sum(1 for s in seats
                                         if s["kind"] == "new" and not s["nameApproved"]),
        },
        "seats": seats,
    }


def load(path=ELECT_PATH):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def in_effect(doc, today=None):
    """True while the members-elect are still elect: before the convening date."""
    if not doc:
        return False
    today = today or datetime.date.today()
    try:
        return today < datetime.date.fromisoformat(doc["metadata"]["takesOffice"])
    except (KeyError, TypeError, ValueError):
        return False


def _seat_rows(doc, tag):
    if not doc or (doc.get("metadata") or {}).get("biennium") != tag:
        return None
    return {_seat(s["chamber"], s["district"]): s for s in doc.get("seats") or []}


def incoming_errors(doc):
    """Why any row's hand-added `incoming` data cannot be used, as readable lines."""
    errors, pages = [], {}
    takes_office = str(((doc or {}).get("metadata") or {}).get("takesOffice") or "")
    for s in (doc or {}).get("seats") or []:
        data = s.get("incoming")
        if data is None:
            continue
        where = f"{s.get('chamber')} district {s.get('district')}"

        def err(msg):
            errors.append(f"{where}: {msg}")

        if not isinstance(data, dict):
            err("incoming must be an object")
            continue
        unknown = sorted(set(data) - set(INCOMING_FIELDS) - set(INCOMING_FIELDS.values()))
        if unknown:
            err(f"unknown incoming key(s) {unknown} (legis.ga.gov supplies everything else)")
        for field, source in INCOMING_FIELDS.items():
            if (field in data) != (source in data):
                err(f"{field} and {source} go together")
            elif source in data and not str(data[source]).startswith(("https://", "http://")):
                err(f"{source} must be a URL")
        if "birthDate" in data and "birthYear" in data:
            err("give birthDate or birthYear, not both")
        year = None
        if "birthDate" in data:
            text = str(data["birthDate"])
            try:
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", text):
                    raise ValueError
                year = datetime.date.fromisoformat(text).year
            except ValueError:
                err(f"birthDate {data['birthDate']!r} is not a YYYY-MM-DD date")
        elif "birthYear" in data:
            if type(data["birthYear"]) is int:
                year = data["birthYear"]
            else:
                err(f"birthYear {data['birthYear']!r} is not a whole number")
        if year is not None and takes_office[:4].isdigit():
            age = int(takes_office[:4]) - year
            if not MIN_AGE.get(s.get("chamber"), 21) <= age <= 100:
                err(f"born {year} would be {age} on taking office, outside what the seat allows")
        title = data.get("ballotpediaId")
        if "ballotpediaId" in data:
            if not isinstance(title, str) or not title or re.search(r"[\s/]", title):
                err(f"ballotpediaId {title!r} is not a bare Ballotpedia page title")
            elif title in pages:
                err(f"ballotpediaId {title!r} is also on {pages[title]}")
            else:
                pages[title] = where
    return errors


def _match_new(seats, m):
    """(row, None) for the new-member row that is this newcomer, else (None, why not).

    The one test of "this listing newcomer is that certified winner": same seat, row kind
    "new", and the staged surname agrees with the legislature's name for them."""
    row = seats.get(_seat(m.get("chamber"), m.get("district")))
    if not row or row.get("kind") != "new":
        return None, "no staged new member for this seat"
    if not _same_surname(row.get("lastName"), m.get("lastName"), m.get("name") or ""):
        return None, f"last name does not match the staged winner {row.get('ballotName')!r}"
    return row, None


def apply_staged_profiles(members, incoming_ids, doc, tag, sidecar=None):
    """For each newcomer matched to a new-member seat: stamp `electedCandidateId` and apply
    the seat's `incoming` data. Call after apply_staged_names(), before
    apply_identity_slots(). Returns (applied, not_applied, slots) -- review lines, plus
    {legisGaGovId: {slot: (value, provenance)}} for apply_identity_slots(staged=) -- or
    None when there is no staged file for `tag`.

    Nothing the source already has is overwritten: a birth date or year on the record
    (an override), or a Ballotpedia id in the identity `sidecar`. A staged birth date that
    contradicts legis.ga.gov's own month-and-day `birthdayMonthDay` is not applied."""
    seats = _seat_rows(doc, tag)
    if seats is None:
        return None
    sidecar_people = (sidecar or {}).get("people") or {}
    applied, not_applied, slots = [], [], {}
    for m in members:
        gid = m.get("legisGaGovId")
        if gid not in incoming_ids:
            continue
        who = f"{m.get('name')} ({m.get('chamber')} district {m.get('district')})"

        def skip(why):
            not_applied.append(f"{who}: {why}")

        row, why = _match_new(seats, m)
        if row is None or not row.get("candidateId"):
            skip(f"not linked: {why or 'the staged row names no candidate'}")
            continue
        m.setdefault("electedCandidateId", row["candidateId"])
        cid = m["electedCandidateId"]
        data, got = row.get("incoming") or {}, []

        date, year = data.get("birthDate"), data.get("birthYear")
        have = m.get("birthDate") or m.get("birthYear")
        if not (date or year):
            if not have:
                skip("no birth date staged")
        elif have:
            field = "birthDate" if m.get("birthDate") else "birthYear"
            skip(f"already has {field} {have}")
        elif date:
            born = datetime.date.fromisoformat(date)
            published = (m.get("birthdayMonthDay") or "").strip()
            if published and published != f"{_MONTHS[born.month - 1]} {born.day}":
                skip(f"staged birth date {date} disagrees with legis.ga.gov's birthday "
                     f"{published!r}")
            else:
                m.update({"birthDate": date, "birthYear": born.year})
                got.append("birthDate")
        else:
            m["birthYear"] = year
            got.append("birthYear")

        page = data.get("ballotpediaId")
        theirs = (sidecar_people.get(str(gid)) or {}).get("ballotpediaId")
        if theirs:
            if page:
                skip(f"the source already has ballotpediaId {theirs!r}")
        elif page:
            slots[gid] = {"ballotpediaId": (
                page, staged_provenance(data.get("ballotpediaIdSource"), cid))}
            got.append("ballotpediaId")
        else:
            skip("no Ballotpedia id staged")

        applied.append(f"{who}: candidate {cid} linked"
                       + (f"; applied {', '.join(got)}" if got else ""))
    return applied, not_applied, slots


def apply_staged_names(members, incoming_ids, doc, tag):
    """Rename each newcomer the new listing returns to the approved staged name for their
    seat. Returns (applied, not_applied) as review lines, or None when there is no staged
    file for `tag`. A newcomer is renamed only when the seat's row is kind "new", its name
    is approved, and the staged last name appears in the legislature's name for them
    (so a runoff or an error in our results never renames the wrong person)."""
    seats = _seat_rows(doc, tag)
    if seats is None:
        return None
    applied, not_applied = [], []
    for m in members:
        if m.get("legisGaGovId") not in incoming_ids:
            continue
        formal = m.get("name") or ""
        where = f"{m.get('chamber')} district {m.get('district')}"
        staged = seats.get(_seat(m.get("chamber"), m.get("district")))
        if staged and staged.get("kind") == "new" and not staged.get("nameApproved"):
            not_applied.append(f"{formal} ({where}): staged name {staged.get('name')!r} "
                               f"is not approved")
            continue
        row, why = _match_new(seats, m)
        if row is None:
            not_applied.append(f"{formal} ({where}): {why}")
            continue
        m.update({"name": row["name"], "firstName": row.get("firstName") or m.get("firstName"),
                  "lastName": row.get("lastName") or m.get("lastName")})
        applied.append(f"{formal} -> {row['name']} ({where})")
    return applied, not_applied


def cohort_check(members, incoming_ids, doc, tag):
    """Differences between the new listing and the seats we expected to change, as review
    lines; None without a staged file for `tag`. Empty means the two agree."""
    seats = _seat_rows(doc, tag)
    if seats is None:
        return None
    out = []
    got_new = {_seat(m.get("chamber"), m.get("district")): m for m in members
               if m.get("legisGaGovId") in incoming_ids}
    for seat, row in sorted(seats.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        where = f"{seat[0]} district {seat[1]}"
        if row.get("kind") == "new" and seat not in got_new:
            out.append(f"{where}: expected new member {row.get('name')!r}, the listing has none")
        if row.get("kind") in ("returning", "moving"):
            if seat in got_new:
                out.append(f"{where}: expected {row.get('name')!r} (already a member), the "
                           f"listing has newcomer {got_new[seat].get('name')!r}")
            held = next((m for m in members if m.get("legisGaGovId") == row.get("legisGaGovId")),
                        None)
            if held and _seat(held.get("chamber"), held.get("district")) != seat:
                out.append(f"{where}: expected {row.get('name')!r} here, the listing has them "
                           f"in {held.get('chamber')} district {held.get('district')}")
    for seat, m in sorted(got_new.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        row = seats.get(seat)
        if not row or row.get("kind") not in ("new", "pending"):
            out.append(f"{seat[0]} district {seat[1]}: newcomer {m.get('name')!r} where no new "
                       f"member was expected")
    return out


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def long_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"


def office_label(chamber, district):
    title = "State Senator" if chamber == "Senate" else "State Representative"
    house = "Senate" if chamber == "Senate" else "House"
    return f"{title} for {house} District {district}"


def candidate_takes_office(doc, candidate_id, today=None):
    """{"date", "dateLabel", "office"} for a certified winner who is NEW to the General
    Assembly, while the members-elect are still elect; else None. (Returning and moving
    members already have a legislator page, which their candidate page redirects to.)"""
    if not candidate_id or not in_effect(doc, today):
        return None
    for s in doc.get("seats") or []:
        if s.get("kind") == "new" and s.get("candidateId") == candidate_id:
            date = doc["metadata"]["takesOffice"]
            return {"date": date, "dateLabel": long_date(date),
                    "office": office_label(s["chamber"], s["district"])}
    return None


_PARTY_ABBR = {"Democratic": "D", "Republican": "R"}


def page_view(doc, urls, today=None):
    """What /ga-state-reps shows as Members-elect: the seats that change hands, by
    chamber, with links resolved through the entity URL map. {} once the members-elect
    take office (or with no file), so the section disappears on its own."""
    if not in_effect(doc, today):
        return {}
    cand = (urls or {}).get("candidate") or {}
    legis = (urls or {}).get("ga-legislator") or {}
    groups = []
    for chamber in ("Senate", "House of Representatives"):
        rows = []
        for s in doc.get("seats") or []:
            if s["chamber"] != chamber or s["kind"] == "returning":
                continue
            succeeds = (s.get("succeeds") or {}).get("name")
            if s["kind"] == "new":
                url = cand.get(s.get("candidateId"))
                note = "New member" + (f" · succeeds {succeeds}" if succeeds else "")
            elif s["kind"] == "moving":
                url = legis.get(s.get("memberId"))
                frm = s.get("from") or {}
                house = "Senate" if frm.get("chamber") == "Senate" else "House"
                note = (f"Moves from {house} District {frm.get('district')}"
                        + (f" · succeeds {succeeds}" if succeeds else ""))
            else:
                url = None
                when = s.get("runoffDate")
                note = (f"Runoff {long_date(when)}" if when else "Result pending")
                note += f" · now held by {succeeds}" if succeeds else ""
            rows.append({"district": s["district"], "name": s.get("name") or "To be decided",
                         "party": _PARTY_ABBR.get(s.get("party"), s.get("party") or ""),
                         "kind": s["kind"], "url": url, "note": note})
        if rows:
            groups.append({"chamber": chamber, "rows": rows})
    date = doc["metadata"]["takesOffice"]
    return {"takesOffice": date, "takesOfficeLabel": long_date(date),
            "changing": sum(len(g["rows"]) for g in groups), "groups": groups}
