#!/usr/bin/env python3
"""Build assets/data/id-crosswalk.json — one record per Georgia officeholder or
candidate, carrying every identifier we hold for them and how each was arrived at.

Why this file exists
--------------------
VoteGA already joins the same person across five systems that share no key:
Open States (OCD person id), legis.ga.gov (numeric member id), Congress.gov
(bioguide), the FEC (candidate id), and the Georgia Ethics Commission's
PeachFile (filer entity id). Those joins were resolved somewhere in this repo
but never written down; the PeachFile one was recomputed from a name heuristic
on every page load, so nothing outside votega.org could reuse it and nothing
inside it could audit it. This script materialises them once, with provenance.

What is genuinely new here
--------------------------
The federal half is largely a re-publication: unitedstates/congress-legislators
(public domain) already maps bioguide to FEC, GovTrack and OpenSecrets. We carry
those so a consumer needs one file rather than two, credited in `provenance`.

The Georgia half has no upstream equivalent. Nothing published anywhere maps an
Open States person — or a 2026 candidate — to their PeachFile filing.

Identity: why the *filing* is the key for candidates
----------------------------------------------------
Officeholders key on an id their upstream owns (OCD person id, bioguide), so a
vgId minted against one is stable by construction.

Candidates have no such id. races.json candidate ids are **positional** — see
make_candidate_id() in build_legislative_races.py, which ends the id with a row
index into the Secretary of State export, and that script's own warning that a
re-ordered source makes `ga-house-15-2026-d-3` point at a different person
(CODEBASE-REVIEW-2026-08-18.md finding 5.2). Minting a permanent vgId from a row
index would silently reassign identity on any re-export. The Secretary of State
publishes no candidate id to fall back on.

So a candidate's ledger key is their **campaign filing** — a PeachFile filer
entity id or an FEC candidate id, both assigned by the regulator and stable.
A candidate with no filing gets **no vgId at all** rather than one derived from a
row index: a visible hole is safer than an id that quietly comes to mean someone
else. Those records still appear, with `vgId: null` and a reason.

This also dedupes for free. Three sitting statewide executives are on the 2026
governor's ballot; their candidate rows resolve to the same filing as their
officeholder record, so the candidacy attaches to the existing person instead of
creating a second one.

A newcomer to the General Assembly is the same person as the candidate who won their
seat, and the roster says which: `electedCandidateId`, stamped by the biennium rollover
(lib/ga_members_elect.py, matched on seat and surname). Their record takes the vgId the
candidacy already published, never a second one, and the candidacy attaches to it with or
without a filing. Where both keys already hold DIFFERENT vgIds nothing is merged: the
record is flagged `ambiguous` for a `sameAs`.

A newcomer to Congress is the same person as the candidate who won their seat, and
races.json says which (`winner`, matched on seat and surname): their bioguide takes the vgId
already published, before the FEC mapping reaches us. A member who left Congress is read from
the frozen delegation (assets/data/federal-congresses/) and keeps a `former` record.

A person with two filings in one cycle (one per office sought — Georgia's 2026
ballot has such a case) is merged by an explicit `sameAs` in
id-crosswalk-overrides.json, never by guessing from names.

Usage:
    python scripts/build_id_crosswalk.py [output_path]
"""

import json
import os
import re
import sys
from datetime import datetime, timezone

from lib.ga_match import CHAMBER_TO_PEACHFILE, find_filers, member_scope, toks
from lib.atomic_io import write_json_atomic, atomic_write
from lib.ga_identity import (is_ocd_id, ledger_keys, executive_keys, executives_on_file, SLOTS as IDENTITY_SLOTS, ambiguities,
                             pin_patch, apply_slot_pins, KIND_LABELS, out_of_scope)
from lib.ga_members_elect import _same_surname, proposed_name
from lib.federal_pages import FROZEN_ROOT, chamber_of, former_records, load_frozen

SCHEMA_VERSION = 2

MEMBERS_FILE   = "assets/data/ga-members.json"
EXECUTIVE_FILE = "assets/data/ga-executive.json"
FEDERAL_FILE   = "assets/data/current-members.json"
FINANCE_FILE   = "assets/data/ga-campaign-finance.json"
FEC_FILE       = "assets/data/ga-fec-data.json"
RACES_FILE     = "assets/data/races.json"
OVERRIDES_FILE = "assets/data/ga-campaign-finance-overrides.json"
XWALK_OVERRIDES_FILE = "assets/data/id-crosswalk-overrides.json"
SESSIONS_SNAPSHOT_FILE = "scripts/data/ga-members-by-session.json"   # fetch_ga_members_by_session.py
LEGISLATOR_PAGES_FILE = "assets/data/ga-legislator-ledger.json"      # legisGaGovId -> roster id
SOAP_CHAMBER = {"House": "House of Representatives", "Senate": "Senate"}
SOAP_PARTY = {"Democrat": "Democratic"}
FROZEN_FEDERAL_ROOT = FROZEN_ROOT   # departed members of Congress (freeze_federal_congress.py)
RACE_CHAMBERS = {"U.S. House": "House of Representatives", "U.S. Senate": "Senate"}
LEGISLATORS = "unitedstates/congress-legislators (public domain)"


def former_legislators(snapshot, on_roster):
    """[(legisGaGovId, latest row, latest session description)] for everyone in the
    session snapshot who is not on the current roster, oldest legisGaGovId first."""
    meta = {str(s["id"]): s for s in (snapshot.get("metadata") or {}).get("sessions", [])}
    latest = {}
    # Regular sessions (an 8-digit library such as "20232024") name the biennium; a special
    # session only fills in a row when the member served in no regular session in scope.
    for sid in sorted(snapshot.get("sessions", {}),
                      key=lambda s: (len(meta.get(s, {}).get("library") or "") == 8, int(s))):
        for row in snapshot["sessions"][sid]:
            if row.get("id") is not None and row["id"] not in on_roster:
                latest[row["id"]] = (row, meta.get(sid, {}).get("description"))
    return [(gid, row, desc) for gid, (row, desc) in sorted(latest.items())]
LEDGER_FILE    = "assets/data/id-crosswalk-ledger.json"

OUTPUT_FILE = sys.argv[1] if len(sys.argv) > 1 else "assets/data/id-crosswalk.json"

#: ga-members.json holds four statewide executives alongside the legislature.
VOTING_CHAMBERS = ("Senate", "House of Representatives")

GOVTRACK_RE = re.compile(r'/congress/members/(\d+)')
OPENSECRETS_RE = re.compile(r'/(?:members-of-congress/[^/]*/summary\?cid=|person/)?([NC]\d{8})', re.I)


def load(path, default=None):
    if not os.path.exists(path):
        if default is None:
            raise SystemExit(f"Error: required input {path} is missing")
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------

class Ledger:
    """Assigns and remembers vgIds, keyed on a durable upstream id.

    Keys are `legis:<legisGaGovId>` (state legislators), a LEGACY roster id
    (`ocd-person/...`, `legis-<id>`, or a synthetic `ga-senate-7-vacant`), a bioguide
    id, `peachfile:<filerEntityId>` or `fec:<candidateId>` — never a races.json
    candidate id, which is positional, and never an identifier SLOT such as a
    later-arriving ocdPersonId. Assignments are append-only: a member who leaves
    keeps theirs so historical references stay resolvable.

    `merged` forwards a RETIRED vgId to the surviving one, for the case `alias()` cannot
    fix: two vgIds that were both already assigned to one person (a legislator who later
    filed for another office under a new committee). Assignments are never rewritten:
    the retired id's keys keep pointing at it, and every lookup follows the forward via
    `canonical()`. A merge happens only through an explicit `sameAs` override.
    """

    def __init__(self, path):
        self.path = path
        data = load(path, {"nextSeq": 1, "assign": {}})
        self.next_seq = data.get("nextSeq", 1)
        self.assign = dict(data.get("assign", {}))
        self.merged = dict(data.get("merged", {}))
        self._initial = dict(self.assign)

    def canonical(self, vg_id):
        """The surviving vgId for `vg_id` (itself unless it was retired by a merge)."""
        seen = set()
        while vg_id in self.merged:
            if vg_id in seen:
                raise SystemExit(f"Error: ledger merge cycle through {vg_id}")
            seen.add(vg_id)
            vg_id = self.merged[vg_id]
        return vg_id

    def id_for(self, natural_key):
        if natural_key not in self.assign:
            self.assign[natural_key] = f"vg-ga-p-{self.next_seq:06d}"
            self.next_seq += 1
        return self.canonical(self.assign[natural_key])

    def id_for_any(self, keys):
        """vgId for a person known by several keys, in resolution order.

        The first key already in the ledger wins, so a member minted under the legacy
        roster id keeps it; a brand-new member is minted under the FIRST key
        (legisGaGovId-derived). Nothing is aliased or rewritten, which keeps every
        existing entry exactly as published.
        """
        for k in keys:
            if k in self.assign:
                return self.canonical(self.assign[k])
        return self.id_for(keys[0])

    def alias(self, key, vg_id):
        """Point an additional natural key at an already-assigned vgId (a merge)."""
        self.assign.setdefault(key, vg_id)
        return self.canonical(self.assign[key])

    def merge(self, key, vg_id):
        """An explicit `sameAs`: `key` is the same person as `vg_id`.

        A key not yet in the ledger is simply pointed at `vg_id`. A key already assigned
        to a DIFFERENT vgId retires that id, forwarding it to `vg_id`; the assignment
        itself stays exactly as published.
        """
        survivor = self.canonical(vg_id)
        existing = self.assign.get(key)
        if existing is None:
            self.assign[key] = survivor
        elif self.canonical(existing) != survivor:
            retired = self.canonical(existing)
            self.merged[retired] = survivor
            for old, fwd in list(self.merged.items()):   # keep forwards one hop long
                if fwd == retired:
                    self.merged[old] = survivor
        return survivor

    @property
    def newly_assigned(self):
        return [k for k in self.assign if k not in self._initial]

    def save(self):
        payload = {
            "_comment": (
                "vgId assignments for assets/data/id-crosswalk.json. Append-only: an "
                "entry is never removed or renumbered, so a vgId published once always "
                "means the same person. Keys are durable ids — legis:<legisGaGovId> for "
                "state legislators (the primary key; resolved first), then the legacy "
                "roster id (ocd-person/..., legis-<id>) that entries were keyed on before "
                "that, a bioguide id for federal members, peachfile:<filerEntityId> or "
                "fec:<candidateId> for candidates. races.json candidate ids and identifier "
                "slots (ocdPersonId, ballotpediaId) are NEVER keys: the first is "
                "positional, the second arrives late and would mint a second vgId. "
                "Regenerated by scripts/build_id_crosswalk.py — do not hand-edit."
            ),
            "nextSeq": self.next_seq,
            "assign": dict(sorted(self.assign.items())),
        }
        if self.merged:
            payload["_mergedComment"] = (
                "merged: retired vgId -> surviving vgId. Written only by an explicit sameAs "
                "override joining two ids that were both already assigned to one person. "
                "Append-only like assign: a retired id keeps its assignments and is never "
                "reused; readers follow the forward."
            )
            payload["merged"] = dict(sorted(self.merged.items()))
        with atomic_write(self.path) as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
            f.write("\n")


# ---------------------------------------------------------------------------
# races.json traversal
# ---------------------------------------------------------------------------

def walk_candidates(races):
    """Yield (race, phase_name, ballot_name, candidate) for every ballot line."""
    for race in races.get("races", []):
        for phase_name, phase in (race.get("phases") or {}).items():
            for ballot_name, ballot in (phase.get("ballots") or {}).items():
                for cand in ballot:
                    yield race, phase_name, ballot_name, cand


def collect_candidacies(races):
    """candidate id (or member id) -> a merged candidacy record.

    One person on a primary and a runoff ballot for the same seat is one
    candidacy with two phases, not two candidacies.
    """
    out = {}
    for race, phase_name, ballot_name, cand in walk_candidates(races):
        key = cand.get("id") or cand.get("existingMemberId") or cand.get("memberId")
        if not key:
            continue
        entry = out.setdefault(key, {
            "candidateId": cand.get("id"),
            "raceId": race.get("id"),
            "level": race.get("level"),
            "office": race.get("chamber"),
            "district": race.get("district"),
            "cycle": race.get("cycle"),
            "party": cand.get("party"),
            "phases": [],
            "isIncumbent": False,
            "withdrawn": False,
            "disqualified": False,
            "memberId": cand.get("existingMemberId") or cand.get("memberId"),
            "name": cand.get("name"),
        })
        if phase_name not in entry["phases"]:
            entry["phases"].append(phase_name)
        entry["isIncumbent"] = entry["isIncumbent"] or bool(cand.get("isIncumbent")) or cand.get("type") == "incumbent"
        entry["withdrawn"] = entry["withdrawn"] or bool(cand.get("withdrawn"))
        entry["disqualified"] = entry["disqualified"] or bool(cand.get("disqualified"))
        if not entry["name"]:
            entry["name"] = cand.get("name")
        # Take the member link from ANY ballot row that carries it, not just the
        # first one seen. Two 2026 candidates (ga-house-94-2026-d-5,
        # ga-house-130-2026-d-4) are linked on their general row but not on the
        # primary row they won, so reading only the first row made whether they
        # deduped onto their officeholder record depend on dict ordering.
        if not entry["memberId"]:
            entry["memberId"] = cand.get("existingMemberId") or cand.get("memberId")
        if cand.get("fecCandidateId"):
            entry["fecCandidateId"] = cand["fecCandidateId"]
    return out


def candidate_backrefs(candidacies):
    """member id -> [votega candidate ids]."""
    out = {}
    for c in candidacies.values():
        if c["memberId"] and c["candidateId"]:
            out.setdefault(c["memberId"], [])
            if c["candidateId"] not in out[c["memberId"]]:
                out[c["memberId"]].append(c["candidateId"])
    return out


def offices_sought(candidacies):
    """member id -> [(office, district)] for state races they are a candidate in.

    A committee is registered against the office *sought*, not the one held, and
    PeachFile files it that way — so this is the pool to search first.
    """
    out = {}
    for c in candidacies.values():
        if c["level"] not in ("state", "state-executive") or not c["memberId"]:
            continue
        scope = (c["office"], c["district"])
        out.setdefault(c["memberId"], [])
        if scope not in out[c["memberId"]]:
            out[c["memberId"]].append(scope)
    return out


def link_elected(members, candidacies, finance, overrides, fec):
    """member id -> {candidateId, kind, filingId, provenance} for each roster member whose
    `electedCandidateId` names a candidacy here; marks that candidacy as the member's.

    Never a name match: the id was stamped at the rollover. The surname is checked only
    because races.json ids are positional, so a re-exported ballot cannot hand the link to
    someone else. A candidacy that is gone (a later cycle) is simply not linked; the
    ledger already holds the member's vgId.
    """
    out = {}
    for m in members:
        cid = m.get("electedCandidateId")
        cand = candidacies.get(cid) if cid else None
        if not cand or cand["memberId"] not in (None, m["id"]):
            continue
        if not _same_surname(proposed_name(cand["name"])[2], m.get("lastName"), m.get("name")):
            print(f"::warning::{m.get('name')} ({m['id']}): electedCandidateId {cid} now names "
                  f"{cand['name']!r}; not linked")
            continue
        kind, filing_id, prov = resolve_candidate_filing(cand, finance, overrides, fec)
        cand["memberId"] = m["id"]
        out[m["id"]] = {"candidateId": cid, "kind": kind, "filingId": filing_id,
                        "provenance": prov}
    return out


def link_winners(federal, races, candidacies, finance, overrides, fec):
    """bioguide -> [{memberId, kind, filingId, provenance}] for each Georgia member of
    Congress whose seat races.json says they won. Matched on the seat AND the surname, never
    on a name alone. A filed candidacy follows its filing; an unfiled one is marked theirs."""
    won = {}
    for race in races.get("races", []):
        cand = candidacies.get((race.get("winner") or {}).get("candidateId"))
        if race.get("level") != "federal" or not cand:
            continue
        chamber = RACE_CHAMBERS.get(race.get("chamber"))
        seat = (chamber, race.get("district") if chamber != "Senate" else None)
        won.setdefault(seat, []).append(cand)
    out = {}
    for m in federal:
        chamber = chamber_of(m)
        for cand in won.get((chamber, m.get("district") if chamber != "Senate" else None), []):
            if not _same_surname(proposed_name(cand["name"])[2], m.get("lastName"), m.get("name")):
                continue
            kind, filing_id, prov = resolve_candidate_filing(cand, finance, overrides, fec)
            out.setdefault(m["bioguideId"], []).append(
                {"memberId": cand["memberId"], "kind": kind, "filingId": filing_id,
                 "provenance": prov})
            if not filing_id:
                cand["memberId"] = cand["memberId"] or m["bioguideId"]
    return out


# ---------------------------------------------------------------------------
# Filing resolution
# ---------------------------------------------------------------------------

def norm_scope(scope):
    """races.json and ga-members.json spell chambers differently; both map to one
    PeachFile pool, so compare normalised or every legislator looks like they are
    running for a different office than they hold."""
    chamber, district = scope
    return CHAMBER_TO_PEACHFILE.get(chamber, chamber), district


def resolve_member_filing(member, finance, overrides, xwalk_overrides, backrefs, sought):
    """(filerEntityId, provenance) for a ga-members.json row."""
    filers, by_seat = finance["filers"], finance["bySeat"]
    by_office = finance.get("byOffice", {})

    own = xwalk_overrides.get(member["id"]) or xwalk_overrides.get(member.get("ocdPersonId"))
    if own:
        if own.get("peachfileNoFiling"):
            return None, {"method": "reviewed", "confidence": "confirmed-none",
                          "source": XWALK_OVERRIDES_FILE}
        if own.get("peachfileFilerEntityId"):
            return own["peachfileFilerEntityId"], {
                "method": "reviewed", "confidence": "high",
                "source": XWALK_OVERRIDES_FILE, "note": own.get("_note")}

    for key in list(backrefs.get(member["id"], [])) + [member["id"]]:
        ov = overrides.get(key)
        if not ov:
            continue
        if ov.get("noFiling"):
            return None, {"method": "reviewed", "confidence": "confirmed-none",
                          "source": OVERRIDES_FILE, "key": key}
        if ov.get("filerEntityId"):
            return ov["filerEntityId"], {"method": "reviewed", "confidence": "high",
                                         "source": OVERRIDES_FILE, "key": key}

    held = member_scope(member)
    scopes = list(sought.get(member["id"], []))
    if held[0] is not None and norm_scope(held) not in [norm_scope(s) for s in scopes]:
        scopes.append(held)
    if not scopes:
        return None, {"method": "out-of-scope", "confidence": None,
                      "note": "no PeachFile office mapping for this chamber"}

    for chamber, district in scopes:
        if chamber is None:
            continue
        hits = find_filers(member["name"], chamber, district, filers, by_seat, by_office)
        if len(hits) == 1:
            prov = {"method": "seat+surname", "confidence": "high",
                    "source": "scripts/lib/ga_match.py"}
            if norm_scope((chamber, district)) != norm_scope(held):
                prov["scope"] = "office-sought"
                prov["note"] = f"matched against {chamber}, the office sought in this cycle"
            return hits[0], prov
        if len(hits) > 1:
            return None, {"method": "seat+surname", "confidence": "ambiguous",
                          "candidates": hits,
                          "note": "multiple filings match; resolve in " + OVERRIDES_FILE}
    return None, {"method": "seat+surname", "confidence": "no-match",
                  "note": "no filing matched this person's seat or the office they seek"}


def resolve_candidate_filing(cand, finance, overrides, fec):
    """(kind, id, provenance) for a candidacy with no member record.

    kind is "peachfile" or "fec". Mirrors findFecId()/findGaFilers() in
    assets/scripts/campaign-finance.js, which still serves the live pages.
    """
    cid = cand["candidateId"]
    ov = overrides.get(cid) or {}
    if ov.get("noFiling"):
        return None, None, {"method": "reviewed", "confidence": "confirmed-none",
                            "source": OVERRIDES_FILE, "key": cid}
    if ov.get("filerEntityId"):
        return "peachfile", ov["filerEntityId"], {
            "method": "reviewed", "confidence": "high", "source": OVERRIDES_FILE, "key": cid}

    if cand["level"] in ("state", "state-executive"):
        hits = find_filers(cand["name"], cand["office"], cand["district"],
                           finance["filers"], finance["bySeat"], finance.get("byOffice", {}))
        if len(hits) == 1:
            return "peachfile", hits[0], {"method": "seat+surname", "confidence": "high",
                                          "source": "scripts/lib/ga_match.py"}
        if len(hits) > 1:
            return None, None, {"method": "seat+surname", "confidence": "ambiguous",
                                "candidates": hits,
                                "note": "multiple filings match; resolve in " + OVERRIDES_FILE}
        return None, None, {"method": "seat+surname", "confidence": "no-match"}

    if cand["level"] == "federal":
        if cand.get("fecCandidateId"):
            return "fec", cand["fecCandidateId"], {"method": "curated", "source": RACES_FILE}
        norm = " ".join(toks(cand["name"] or ""))
        office = cand["office"] or ""
        # A normalized name can cover several filings (16 do), and the single-valued
        # byNormalizedName keeps only one — so trusting it was claiming "high" confidence
        # for a pick we did not make. Read the full list, narrow by the office sought, and
        # report ambiguity when more than one survives rather than guessing.
        name_hits = (fec.get("byNormalizedNameAll", {}).get(norm)
                     or ([fec["byNormalizedName"][norm]]
                         if norm in fec.get("byNormalizedName", {}) else []))
        if len(name_hits) > 1:
            want = "S" if "Senate" in office else "H"
            same = [c for c in name_hits
                    if (fec["candidates"].get(c, {}).get("office") or "") == want]
            if same:
                name_hits = same
        if len(name_hits) == 1:
            return "fec", name_hits[0], {"method": "name-exact", "confidence": "high",
                                         "source": "FEC candidate index"}
        if len(name_hits) > 1:
            return None, None, {"method": "name-exact", "confidence": "ambiguous",
                                "candidates": sorted(name_hits),
                                "note": "one normalized name, several FEC filings; "
                                        "resolve in " + OVERRIDES_FILE}
        key = "S" if "Senate" in office else f"H{cand['district']}"
        last = (toks(cand["name"] or "") or [""])[-1]
        pool = fec.get("byDistrict", {}).get(key, [])
        hits = [c for c in pool
                if toks(fec["candidates"][c].get("lastName"))[-1:] == [last]] if last else []
        if len(hits) == 1:
            return "fec", hits[0], {"method": "district+surname", "confidence": "high",
                                    "source": "FEC candidate index"}
        if len(hits) > 1:
            return None, None, {"method": "district+surname", "confidence": "ambiguous",
                                "candidates": hits}
        return None, None, {"method": "district+surname", "confidence": "no-match"}

    # Local races: Georgia municipal filings are not in PeachFile and there is no
    # federal equivalent, so there is nothing to key these on.
    return None, None, {"method": "out-of-scope", "confidence": None,
                        "note": "no campaign finance source covers GA local offices"}


# ---------------------------------------------------------------------------
# Record shapes
# ---------------------------------------------------------------------------

def external_ids(member):
    """GovTrack / OpenSecrets ids parsed out of externalLinks. Those come from
    unitedstates/congress-legislators, so we are just reading a published id
    back out of a URL."""
    ids = {"govtrackId": None, "openSecretsId": None}
    for link in member.get("externalLinks") or []:
        url = link.get("url") or ""
        m = GOVTRACK_RE.search(url)
        if m:
            ids["govtrackId"] = int(m.group(1))
        if "opensecrets.org" in url:
            m = OPENSECRETS_RE.search(url)
            if m:
                ids["openSecretsId"] = m.group(1).upper()
    return ids


def blank_ids():
    return {
        "rosterId": None, "executiveId": None, "ocdPersonId": None, "legisGaGovId": None,
        "ballotpediaId": None, "bioguideId": None,
        "govtrackId": None, "openSecretsId": None,
        "fecCandidateIds": [], "peachfileFilerEntityIds": [],
        "votegaCandidateIds": [],
    }


def candidacy_record(cand, kind, filing_id, prov):
    return {
        "raceId": cand["raceId"],
        "candidateId": cand["candidateId"],
        "cycle": cand["cycle"],
        "level": cand["level"],
        "office": cand["office"],
        "district": cand["district"],
        "party": cand["party"],
        "phases": cand["phases"],
        "isIncumbent": cand["isIncumbent"],
        "withdrawn": cand["withdrawn"],
        "disqualified": cand["disqualified"],
        "peachfileFilerEntityId": filing_id if kind == "peachfile" else None,
        "fecCandidateId": filing_id if kind == "fec" else None,
        "filingProvenance": prov,
    }


def fec_id_for_office(fec, fec_ids, office):
    """The one of a person's FEC filings that belongs to the office being contested.

    A person can hold an H and an S filing in the same cycle, so "their FEC id" is not
    well defined without an office — picking fec_ids[0] would attach a Senate candidacy
    to the House filing purely because 'H' sorts before 'S'.
    """
    if not fec_ids:
        return None
    if len(fec_ids) == 1:
        return fec_ids[0]
    want = "S" if "Senate" in (office or "") else "H"
    same = [c for c in fec_ids
            if ((fec.get("candidates", {}).get(c) or {}).get("office") or "") == want]
    return same[0] if len(same) == 1 else fec_ids[0]


def add_filing(person, kind, filing_id):
    key = "peachfileFilerEntityIds" if kind == "peachfile" else "fecCandidateIds"
    if filing_id and filing_id not in person["ids"][key]:
        person["ids"][key].append(filing_id)


def federal_record(m, vg, fec_ids, backrefs, xwalk_overrides):
    """The crosswalk record for one Congress.gov member row, live or frozen."""
    terms = (m.get("terms") or {}).get("item") or []
    ext = external_ids(m)
    ids = blank_ids()
    ids["bioguideId"] = m["bioguideId"]
    ids["govtrackId"] = ext["govtrackId"]
    ids["openSecretsId"] = ext["openSecretsId"]
    ids["votegaCandidateIds"] = list(backrefs.get(m["bioguideId"], []))
    ids["fecCandidateIds"] = sorted(fec_ids)

    provenance = {"bioguideId": {"method": "authoritative", "source": "Congress.gov"}}
    try:
        pins, pin_note = pin_patch(xwalk_overrides, m["bioguideId"])
    except ValueError as e:
        raise SystemExit(f"Error: bad pinSlots override: {e}")
    apply_slot_pins(ids, provenance, pins, pin_note)
    if fec_ids:
        provenance["fecCandidateIds"] = {"method": "authoritative", "source": LEGISLATORS}
    for k in ("govtrackId", "openSecretsId"):
        if ids[k] is not None:
            provenance[k] = {"method": "authoritative", "source": LEGISLATORS}

    return {
        "vgId": vg,
        "name": {"full": m.get("name"), "first": m.get("firstName"), "last": m.get("lastName")},
        "role": {"level": "federal", "office": "legislator",
                 "chamber": terms[-1].get("chamber") if terms else None,
                 "district": m.get("district"), "party": m.get("partyName"), "status": None},
        "ids": ids, "candidacies": [], "provenance": provenance,
    }


def add_ids(person, record):
    """Add `record`'s identifiers and their provenance to a record already open for the same
    person. A value already there is never blanked."""
    for field, value in record["ids"].items():
        if isinstance(value, list):
            person["ids"][field] += [v for v in value if v not in person["ids"][field]]
        elif value is not None:
            person["ids"][field] = value
    person["provenance"].update(record["provenance"])


# ---------------------------------------------------------------------------

def executive_member(official, roster_exec):
    """A roster-shaped dict for one ga-executive.json official, so the officeholder loop and
    the filing matcher treat executives like every other officeholder.

    An official with a `legacyRosterId` that still has a roster row keeps that row's fields
    (name, slots, title), so nothing published for the four original executives changes. The
    rest are built from the executive file; their `title` is not an OFFICE_MAP key, so
    ga_match scopes them to no office and they resolve to no filer - finance matching for
    them is deliberately not switched on here.
    """
    base = dict(roster_exec.get(official.get("legacyRosterId")) or {})
    if not base:
        base = {"id": official.get("legacyRosterId") or official["id"], "name": official["name"],
                "firstName": official.get("firstName"), "lastName": official.get("lastName"),
                "party": official.get("party"), "chamber": "executive", "district": None,
                "status": None, "title": official["title"]}
        # The identity slots the roster row used to carry. Only values the official file
        # holds are published; every other slot is "out-of-scope" (no legisGaGovId as a
        # MEMBER), the same wording the roster producer used.
        prov = dict(official.get("idProvenance") or {})
        for slot in IDENTITY_SLOTS:
            base[slot] = official.get(slot)
            prov.setdefault(slot, out_of_scope())
        base["idProvenance"] = prov
    if base.get("legisGaGovId") is None and official.get("legisGaGovId") is not None:
        base["legisGaGovId"] = official["legisGaGovId"]
        base["_legisIdFromExecutiveFile"] = True
    base["status"] = official.get("status") or base.get("status")
    # Stamped from the certified win, so the vgId the candidacy published becomes theirs.
    base["electedCandidateId"] = official.get("electedCandidateId")
    return base


def officeholder_inputs(members, executives):
    """[(roster-shaped member, ga-executive.json official or None)] in output order.

    Legislators come from the roster. Statewide executives come from ga-executive.json; a
    roster row with chamber "executive" that no official claims via `legacyRosterId` stops
    the build rather than silently dropping a person who already holds a published vgId.
    """
    roster_exec = {m["id"]: m for m in members if m.get("chamber") == "executive"}
    claimed = {o["legacyRosterId"] for o in executives if o.get("legacyRosterId")}
    orphans = sorted(set(roster_exec) - claimed)
    if orphans:
        raise SystemExit("Error: ga-members.json has executive row(s) no ga-executive.json "
                         f"entry claims via legacyRosterId: {orphans}")
    ids = [o.get("id") for o in executives]
    if None in ids or len(set(ids)) != len(ids):
        raise SystemExit("Error: every ga-executive.json official needs a unique `id`")
    out = [(m, None) for m in members if m.get("chamber") != "executive"]
    out += [(executive_member(o, roster_exec), o) for o in executives]
    return out


def main():
    members   = load(MEMBERS_FILE)["members"]
    federal   = load(FEDERAL_FILE)["members"]
    finance   = load(FINANCE_FILE)
    fec       = load(FEC_FILE)
    races     = load(RACES_FILE)
    overrides = {k: v for k, v in load(OVERRIDES_FILE, {}).items() if not k.startswith("_")}
    xwalk_overrides = {k: v for k, v in load(XWALK_OVERRIDES_FILE, {}).items()
                       if not k.startswith("_")}

    officeholders_in = officeholder_inputs(members, executives_on_file(load(EXECUTIVE_FILE)))

    ledger      = Ledger(LEDGER_FILE)
    candidacies = collect_candidacies(races)
    elected     = link_elected([m for m, _ in officeholders_in],
                               candidacies, finance, overrides, fec)
    georgians   = [x for x in federal if x.get("state") == "Georgia"]
    winners     = link_winners(georgians, races, candidacies, finance, overrides, fec)
    backrefs    = candidate_backrefs(candidacies)
    sought      = offices_sought(candidacies)

    people = {}          # vgId -> record
    unkeyed = []         # records with no durable id, emitted with vgId None
    filing_owner = {}    # "peachfile:x" / "fec:x" -> vgId

    # --- Officeholders -------------------------------------------------------
    same_as = {k: v["sameAs"] for k, v in xwalk_overrides.items() if v.get("sameAs")}
    # Two ids both already assigned are joined first, whichever path reaches the person
    # below: a candidacy that names its member never passes through the filing's own key.
    for key, target in sorted(same_as.items()):
        if key in ledger.assign and target in ledger.assign:
            ledger.merge(key, ledger.assign[target])

    for m, exec_official in officeholders_in:
        # Primary key is legisGaGovId; the roster id is an opaque handle (the legacy ledger
        # key). `ocdPersonId` is a SLOT, only ever OCD-shaped or null. A statewide executive
        # is keyed by its ga-executive.json entry (see executive_keys).
        if exec_official:
            keys = executive_keys(exec_official.get("legacyRosterId"), m.get("legisGaGovId"),
                                  exec_official["id"])
        else:
            keys = ledger_keys(m.get("legisGaGovId"), m["id"])
        # A newcomer is looked up under their candidacy's filing too, AFTER their own keys,
        # so the vgId the candidacy published becomes theirs.
        link = elected.get(m["id"])
        own_key = natural = None
        if link and link["filingId"]:
            own_key = f"{link['kind']}:{link['filingId']}"
            natural = same_as.get(own_key, own_key)
        filing_keys = [k for k in (natural, own_key) if k and k in ledger.assign]
        vg = ledger.id_for_any([k for k in keys if k in ledger.assign] + filing_keys + keys)
        if exec_official:                   # every key an executive answers to lands on one vgId
            for k in keys:
                ledger.alias(k, vg)
        conflict = None
        if link:
            ledger.alias(keys[0], vg)
            if own_key and natural != own_key:          # an explicit sameAs on the filing
                vg = ledger.merge(own_key, vg)
            elif own_key:
                other = ledger.alias(own_key, vg)
                if other != vg:
                    conflict = other
        filer, prov = resolve_member_filing(m, finance, overrides, xwalk_overrides,
                                            backrefs, sought)
        # The filing the candidacy resolved to is theirs, unless a person reviewed the member's.
        if link and link["kind"] == "peachfile" and prov.get("method") != "reviewed":
            filer, prov = link["filingId"], link["provenance"]
        ids = blank_ids()
        ids["rosterId"] = exec_official.get("legacyRosterId") if exec_official else m["id"]
        ids["executiveId"] = exec_official["id"] if exec_official else None
        ids["legisGaGovId"] = m.get("legisGaGovId")
        slot_prov = m.get("idProvenance") or {}
        for slot in IDENTITY_SLOTS:
            ids[slot] = m.get(slot)
        if ids["ocdPersonId"] is not None and not is_ocd_id(ids["ocdPersonId"]):
            raise SystemExit(f"Error: {m['name']} has ocdPersonId {ids['ocdPersonId']!r}, "
                             f"which is not an OCD person id. Refusing to publish it.")
        ids["votegaCandidateIds"] = backrefs.get(m["id"], [])
        if filer:
            ids["peachfileFilerEntityIds"] = [filer]
            filing_owner[f"peachfile:{filer}"] = vg

        provenance = {"peachfileFilerEntityIds": prov}
        if link:
            provenance["votegaCandidateIds"] = {
                "method": "authoritative", "confidence": "high",
                "candidateId": link["candidateId"],
                "source": EXECUTIVE_FILE if exec_official else MEMBERS_FILE,
                "note": ("electedCandidateId, the certified winner of this office" if exec_official
                         else "electedCandidateId, stamped at the biennium rollover from the "
                              "certified winner of this seat")}
        if conflict:
            provenance["vgId"] = {
                "method": "seat+surname", "confidence": "ambiguous", "candidates": [conflict],
                "note": f"the filing {own_key} already carries {conflict}; join them with a "
                        f"sameAs in {XWALK_OVERRIDES_FILE}"}
            print(f"::warning::{m.get('name')}: {vg} and the candidacy's {conflict} are two "
                  f"ids for one person; needs a sameAs on {own_key}")
        for slot in IDENTITY_SLOTS:
            if slot_prov.get(slot):
                provenance[slot] = slot_prov[slot]
        # Human-reviewed slot pins (e.g. one of several Ballotpedia slugs). Applied here as
        # well as in the roster producer so a pin lands on the next crosswalk build rather
        # than waiting for the roster to regenerate. Slots are never ledger keys: no vgId moves.
        try:
            pins, pin_note = pin_patch(xwalk_overrides, m["id"], m.get("ocdPersonId"))
        except ValueError as e:
            raise SystemExit(f"Error: bad pinSlots override: {e}")
        apply_slot_pins(ids, provenance, pins, pin_note)
        if ids["legisGaGovId"] is not None:
            if (exec_official and m.get("_legisIdFromExecutiveFile")
                    and exec_official.get("legisGaGovIdBasis") != "members-service"):
                provenance["legisGaGovId"] = {
                    "method": "curated", "confidence": "unreviewed",
                    "source": EXECUTIVE_FILE, "note": exec_official.get("legisGaGovIdNote")}
            else:
                provenance["legisGaGovId"] = {
                    "method": "authoritative",
                    "source": "legis.ga.gov (General Assembly web services, Members)"}

        people[vg] = {
            "vgId": vg,
            "name": {"full": m.get("name"), "first": m.get("firstName"), "last": m.get("lastName")},
            "role": {
                "level": "state",
                "office": "legislator" if m.get("chamber") in VOTING_CHAMBERS else "statewide-executive",
                "chamber": m.get("chamber"), "district": m.get("district"),
                "party": m.get("party"), "status": m.get("status"),
                **({"title": exec_official["title"]} if exec_official else {}),
            },
            "ids": ids, "candidacies": [], "provenance": provenance,
        }

    seated = {p["ids"][k]: vg for vg, p in people.items()
              for k in ("rosterId", "ocdPersonId") if p["ids"].get(k)}

    def published_vg(key):
        """The vgId already assigned to a ledger key (following a sameAs), else None."""
        key = same_as.get(key, key)
        return ledger.canonical(ledger.assign[key]) if key in ledger.assign else None

    for m in georgians:
        bio = m["bioguideId"]
        # Every FEC filing this person holds, not just the one byBioguideId publishes.
        # A House member running for Senate has two live candidate ids in the cycle, and
        # recording only one both understates `fecCandidateIds` (documented as a list) and
        # leaves the other id unowned — so a candidate record that resolved to the *other*
        # id would miss the merge in filing_owner and mint a second vgId for one person.
        fec_ids = fec.get("byBioguideIdAll", {}).get(bio)
        if not fec_ids:
            one = fec.get("byBioguideId", {}).get(bio)
            fec_ids = [one] if one else []
        # A newcomer may already be published: as the candidate who won this seat (the FEC
        # mapping for a new member arrives later), or as a state legislator.
        won = winners.get(bio, [])
        known = []
        for w in won:
            if w["memberId"] and w["memberId"] != bio:
                known.append(seated.get(w["memberId"]) or published_vg(w["memberId"]))
            if w["filingId"]:
                known.append(published_vg(f"{w['kind']}:{w['filingId']}"))
        known += [published_vg(f"fec:{f}") for f in fec_ids]
        known = [v for v in known if v]
        if bio in same_as:
            vg = ledger.merge(bio, ledger.id_for(same_as[bio]))
        elif bio not in ledger.assign and known:
            vg = ledger.alias(bio, known[0])
        else:
            vg = ledger.id_for(bio)
        others = sorted(set(known) - {vg})

        added = [w for w in won if w["kind"] == "fec" and w["filingId"] not in fec_ids]
        record = federal_record(m, vg, set(fec_ids) | {w["filingId"] for w in added},
                                backrefs, xwalk_overrides)
        if added and not fec_ids:
            record["provenance"]["fecCandidateIds"] = added[0]["provenance"]
        if others:
            record["provenance"]["vgId"] = {
                "method": "seat+surname", "confidence": "ambiguous", "candidates": others,
                "note": f"{bio} is {vg}, but a candidacy or filing of theirs already carries "
                        f"{', '.join(others)}; join them with a sameAs in {XWALK_OVERRIDES_FILE}"}
            print(f"::warning::{m.get('name')}: {vg} and {', '.join(others)} are separate ids "
                  f"for one person; needs a sameAs")
        for fid in record["ids"]["fecCandidateIds"]:
            filing_owner[f"fec:{fid}"] = vg
            # Also a ledger key, so it outlives the FEC file's mapping: a member who leaves
            # mid-term drops out of byBioguideId, and a candidacy filed under this id would
            # otherwise mint a second vgId for them. Never overrides an existing assignment.
            ledger.alias(f"fec:{fid}", vg)

        held = people.get(vg)
        if held is None:
            people[vg] = record
        else:
            # One person on both rosters: in Congress from 3 January, still on the state
            # roster until the General Assembly rolls over. The federal office is current.
            add_ids(held, record)
            held["role"] = record["role"]

    # --- Candidates ----------------------------------------------------------
    # Officeholders first, above, so a candidacy whose filing already belongs to
    # one attaches to that person instead of creating a duplicate.
    departed = []        # candidacies of a member no longer on the roster (a rollover)
    for key, cand in sorted(candidacies.items()):
        if cand["memberId"]:                      # already an officeholder record
            owner = None
            for vg, p in people.items():
                if cand["memberId"] in (p["ids"]["rosterId"], p["ids"]["ocdPersonId"],
                                        p["ids"]["bioguideId"], p["ids"]["executiveId"]):
                    owner = vg
                    break
            if owner:
                prov = people[owner]["provenance"].get("peachfileFilerEntityIds") or {}
                filer = (people[owner]["ids"]["peachfileFilerEntityIds"] or [None])[0]
                fecid = fec_id_for_office(fec, people[owner]["ids"]["fecCandidateIds"],
                                          cand["office"])
                kind = "peachfile" if filer else ("fec" if fecid else None)
                people[owner]["candidacies"].append(
                    candidacy_record(cand, kind, filer or fecid, prov))
            else:
                departed.append(cand)             # attached to their former record below
            continue

        kind, filing_id, prov = resolve_candidate_filing(cand, finance, overrides, fec)

        if not filing_id:
            rec = {
                "vgId": None,
                "name": {"full": cand["name"], "first": None, "last": None},
                "role": None,
                "ids": blank_ids(),
                "candidacies": [candidacy_record(cand, None, None, prov)],
                "provenance": {"vgId": {
                    "method": "unkeyed",
                    "note": ("no campaign filing to key on, and races.json candidate ids are "
                             "positional row indices — see this script's header"),
                }},
            }
            rec["ids"]["votegaCandidateIds"] = [cand["candidateId"]] if cand["candidateId"] else []
            unkeyed.append(rec)
            continue

        own_key = f"{kind}:{filing_id}"
        natural = same_as.get(own_key, own_key)   # explicit merge, never inferred

        if natural in filing_owner:
            vg = filing_owner[natural]
        else:
            vg = ledger.id_for(natural)
            filing_owner[natural] = vg
        # A merged key must resolve to the same vgId however it was reached. Only an
        # explicit sameAs may retire an already-assigned vgId (Ledger.merge). Without one,
        # alias() records the key if it is new and otherwise leaves the ledger alone --
        # and its return value is deliberately IGNORED: a filing can carry a stale
        # second vgId from an earlier build (Payton's peachfile:105191 -> 000482),
        # and the owner found above must win, exactly as before.
        if natural != own_key:
            vg = ledger.merge(own_key, vg)
        else:
            ledger.alias(own_key, vg)
        filing_owner[own_key] = vg

        person = people.get(vg)
        if person is None:
            person = {
                "vgId": vg,
                "name": {"full": cand["name"], "first": None, "last": None},
                "role": None,
                "ids": blank_ids(),
                "candidacies": [],
                "provenance": {},
            }
            people[vg] = person
        add_filing(person, kind, filing_id)
        person["provenance"].setdefault(
            "peachfileFilerEntityIds" if kind == "peachfile" else "fecCandidateIds", prov)
        if cand["candidateId"] and cand["candidateId"] not in person["ids"]["votegaCandidateIds"]:
            person["ids"]["votegaCandidateIds"].append(cand["candidateId"])
        person["candidacies"].append(candidacy_record(cand, kind, filing_id, prov))

    # --- Former legislators -------------------------------------------------
    # Seat history (docs/seat-history-design.md) needs a vgId for everyone who held a
    # seat in scope, including members who left before the current roster. They come
    # from the committed session snapshot, are keyed `legis:<legisGaGovId>` (the
    # primary key, so they keep the same vgId if they ever return), and carry
    # role.status "former". A former member who is also a candidate already has a vgId
    # under their filing; a `sameAs` override on `legis:<id>` joins the two instead of
    # minting a second one.
    on_roster = {m.get("legisGaGovId") for m, _ in officeholders_in
                 if m.get("legisGaGovId") is not None}
    # A member who just left was keyed on their roster id (often an OCD id) while seated.
    # The page ledger, append-only, still says which one was theirs.
    pages = load(LEGISLATOR_PAGES_FILE, {}).get("people") or {}
    for gid, row, last_session in former_legislators(load(SESSIONS_SNAPSHOT_FILE, {}), on_roster):
        key = f"legis:{gid}"
        roster_id = (pages.get(str(gid)) or {}).get("rosterId")
        target = same_as.get(key)
        if target:
            vg = ledger.merge(key, filing_owner.get(target) or ledger.id_for(target))
        else:
            vg = ledger.id_for_any(ledger_keys(gid, roster_id))
            ledger.alias(key, vg)
        person = people.get(vg)
        prov = {"method": "authoritative",
                "source": "legis.ga.gov (General Assembly web services, Members/GetMembersBySession)"}
        if person is None:
            ids = blank_ids()
            person = people[vg] = {"vgId": vg, "name": None, "role": None,
                                   "ids": ids, "candidacies": [], "provenance": {}}
        # A record with no role is new, or one a sameAs-joined candidacy opened above:
        # either way this person is a former legislator.
        if person["role"] is None:
            first = row.get("nickname") or row.get("first")
            full = " ".join(x for x in (first, row.get("last"), row.get("suffix")) if x)
            person["name"] = {"full": full, "first": first, "last": row.get("last")}
            person["role"] = {"level": "state", "office": "legislator",
                              "chamber": SOAP_CHAMBER.get(row.get("chamber"), row.get("chamber")),
                              "district": row.get("district"),
                              "party": SOAP_PARTY.get(row.get("party"), row.get("party")),
                              "status": "former", "lastSession": last_session}
        if person["ids"].get("legisGaGovId") is None:
            person["ids"]["legisGaGovId"] = gid
            person["provenance"]["legisGaGovId"] = prov
        if roster_id and not person["ids"].get("rosterId"):
            person["ids"]["rosterId"] = roster_id

    # --- Former members of Congress -----------------------------------------
    # current-members.json drops them on 3 January; the frozen delegation still has them.
    for m, congress in former_records(federal, load_frozen(FROZEN_FEDERAL_ROOT)):
        bio = m["bioguideId"]
        vg = (ledger.merge(bio, ledger.id_for(same_as[bio])) if bio in same_as
              else ledger.id_for(bio))
        record = federal_record(m, vg, fec.get("byBioguideIdAll", {}).get(bio) or [],
                                backrefs, xwalk_overrides)
        record["role"].update(status="former", lastCongress=congress)
        for fid in record["ids"]["fecCandidateIds"]:
            filing_owner.setdefault(f"fec:{fid}", vg)
        person = people.get(vg)
        if person is None:
            people[vg] = record
            continue
        if person["role"] is None:      # opened by a sameAs-joined candidacy above
            person["name"], person["role"] = record["name"], record["role"]
        add_ids(person, record)

    # A departed member's ballot rows still carry their roster id or bioguide id.
    by_member = {p["ids"][k]: p for p in people.values()
                 for k in ("rosterId", "bioguideId") if p["ids"].get(k)}
    for cand in departed:
        person = by_member.get(cand["memberId"])
        if person is None:
            continue
        kind, filing_id, prov = resolve_candidate_filing(cand, finance, overrides, fec)
        own_key = f"{kind}:{filing_id}"
        if filing_id and filing_owner.setdefault(own_key, person["vgId"]) != person["vgId"]:
            kind = filing_id = None               # another record already carries it
        if filing_id:
            add_filing(person, kind, filing_id)
            person["provenance"].setdefault(
                "peachfileFilerEntityIds" if kind == "peachfile" else "fecCandidateIds", prov)
        if cand["candidateId"] and cand["candidateId"] not in person["ids"]["votegaCandidateIds"]:
            person["ids"]["votegaCandidateIds"].append(cand["candidateId"])
        person["candidacies"].append(candidacy_record(cand, kind, filing_id, prov))

    records = sorted(people.values(), key=lambda r: r["vgId"])
    records += sorted(unkeyed, key=lambda r: (r["name"]["full"] or "", r["candidacies"][0]["raceId"]))

    # --- Metadata ------------------------------------------------------------
    def count(pred):
        return sum(1 for r in records if pred(r))

    officeholders = [r for r in records if r["role"]]
    cand_only = [r for r in records if not r["role"]]
    ambiguous = [r["vgId"] or r["name"]["full"] for r in records
                 for p in r["provenance"].values()
                 if isinstance(p, dict) and p.get("confidence") == "ambiguous"]

    payload = {
        "metadata": {
            "schemaVersion": SCHEMA_VERSION,
            "schemaStability": (
                "Stable field names and meanings. Additive since version 2: rosterId, "
                "executiveId (statewide executives, from ga-executive.json), "
                "ballotpediaId, and metadata.mergedVgIds (a retired vgId forwards to "
                "the surviving one; follow it); ocdPersonId is now ONLY an OCD person id "
                "or null (it used to carry the roster id, which can be legis-<id>). "
                "Changed in version 2: "
                "peachfileFilerEntityId and fecCandidateId became the lists "
                "peachfileFilerEntityIds / fecCandidateIds, because a person who files "
                "for two offices in one cycle has one filing per office; and a "
                "candidacies[] array was added. Records may carry vgId: null — see "
                "provenance.vgId for why."
            ),
            "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "count": len(records),
            # Retired vgId -> surviving vgId. A retired id appears on no record; a
            # consumer holding one should follow this map. Additive in version 2.
            "mergedVgIds": dict(sorted(ledger.merged.items())),
            "scope": ("Georgia officeholders and 2026 ballot candidates: state legislators, "
                      "statewide executives, the Georgia federal delegation, and every "
                      "candidate on a race in races.json; plus former state legislators who "
                      "served in a session in seat-history scope (role.status \"former\", "
                      "keyed legis:<legisGaGovId>)."),
            "sources": [
                "legis.ga.gov (General Assembly web services) — legisGaGovId, the primary key for state legislators",
                "openstates/people (CC0 1.0) — ocdPersonId, ballotpediaId (cross-references, resolved on legisGaGovId)",
                "Congress.gov — bioguideId",
                "unitedstates/congress-legislators (public domain) — fecCandidateIds, govtrackId, openSecretsId",
                "Georgia Ethics Commission PeachFile — peachfileFilerEntityIds (derived, see provenance)",
                "votega.org races.json — candidacies, votegaCandidateIds",
            ],
            "provenanceMethods": {
                "authoritative": "the upstream source publishes this id for this person directly",
                "reviewed": "a human confirmed this match; recorded in an overrides file",
                "curated": "hand-entered in this repo's own data",
                "seat+surname": "derived by scripts/lib/ga_match.py — scoped to the seat, surname required",
                "name-exact": "exact match against the FEC candidate name index",
                "district+surname": "FEC candidates in the district, matched on surname",
                "unkeyed": "no durable upstream id exists for this person; vgId is null",
                "out-of-scope": "this identifier does not apply to this person",
                "unresolved": "no lookup has populated this identifier yet; a null here is NOT a claim that none exists",
            },
            "coverage": {
                "people": len(records),
                "officeholders": len(officeholders),
                "candidateOnly": len(cand_only),
                "withVgId": count(lambda r: r["vgId"] is not None),
                "unkeyed": count(lambda r: r["vgId"] is None),
                "withAnyFiling": count(lambda r: r["ids"]["peachfileFilerEntityIds"]
                                       or r["ids"]["fecCandidateIds"]),
                "candidacies": sum(len(r["candidacies"]) for r in records),
                "ambiguous": ambiguous,
            },
        },
        "people": records,
    }

    with atomic_write(OUTPUT_FILE) as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    ledger.save()

    cov = payload["metadata"]["coverage"]
    print(f"Wrote {OUTPUT_FILE}: {cov['people']} people "
          f"({cov['officeholders']} officeholders, {cov['candidateOnly']} candidate-only)")
    print(f"  with a stable vgId : {cov['withVgId']}")
    print(f"  unkeyed (no filing): {cov['unkeyed']}")
    print(f"  candidacies        : {cov['candidacies']}")
    for field, rows in sorted(ambiguities(records).items()):
        print(f"  AMBIGUOUS {KIND_LABELS.get(field, field)} matches left unresolved: {len(rows)}")
    if ledger.newly_assigned:
        print(f"  newly minted vgIds : {len(ledger.newly_assigned)}")


if __name__ == "__main__":
    main()
