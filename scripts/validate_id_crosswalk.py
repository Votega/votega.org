#!/usr/bin/env python3
"""Validate assets/data/id-crosswalk.json before it is committed or published.

The crosswalk's value is that a consumer can trust an id mapping without
re-deriving it, so the checks aim at the ways a mapping goes wrong silently — a
dangling reference, one upstream id claimed by two people, a vgId that changes
meaning — rather than at whether the file parses.

Two checks matter most over time:

* **Append-only ledger.** A vgId published once and later pointing at a different
  person is worse than no crosswalk at all, because downstream data keyed on it
  becomes quietly wrong.
* **No positional ledger keys.** races.json candidate ids end in a row index into
  the Secretary of State export and shift between exports (see
  build_legislative_races.py:128 and CODEBASE-REVIEW-2026-08-18.md 5.2). If one
  ever becomes a ledger key, identity silently reassigns on the next re-export.

There is deliberately NO absolute floor on the number of people or keyed people.
The old `>= 600 people` / `>= 550 keyed` were the world's numbers: 480 of the 747
records are 2026 ballot candidates, so the count is a fact about the cycle, not
about the build, and falls by two thirds when races.json moves on (or a field
qualifies thin). What a partial build actually does is fail to carry through
records its INPUTS hold, so that is what is checked, cycle-agnostically: every
roster member, every Georgia federal member and every races.json candidate id
must be accounted for (see unaccounted_inputs). Movement in coverage against the
committed file is REPORTED, not gated (see tier2); identity itself is guarded
by the append-only ledger check below, which is the loss that matters.

Run:
    python scripts/validate_id_crosswalk.py [--report-out report.md]

Exit 0 = valid. Exit 1 = one or more errors (details on stdout).
"""

import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.federal_pages import FROZEN_ROOT, load_frozen  # noqa: E402
from lib.ga_identity import (SLOTS, is_ocd_id, ledger_keys, executive_keys, executives_on_file, ambiguities, pin_patch,  # noqa: E402
                             REMEDIES, KIND_LABELS, PINS_FIELD)

CROSSWALK_FILE = "assets/data/id-crosswalk.json"
LEDGER_FILE    = "assets/data/id-crosswalk-ledger.json"
OVERRIDES_FILE = "assets/data/id-crosswalk-overrides.json"
MEMBERS_FILE   = "assets/data/ga-members.json"
EXECUTIVE_FILE = "assets/data/ga-executive.json"
FEDERAL_FILE   = "assets/data/current-members.json"
FINANCE_FILE   = "assets/data/ga-campaign-finance.json"
FEC_FILE       = "assets/data/ga-fec-data.json"
RACES_FILE     = "assets/data/races.json"

EXPECTED_SCHEMA_VERSION = 2

#: Coverage moving by more than this share against the committed file is worth a
#: line in the report. Reported, never gated -- see the module docstring.
MATERIAL_SHIFT = 0.20

COVERAGE_KEYS = ("people", "officeholders", "candidateOnly", "withVgId",
                 "withAnyFiling", "candidacies")

#: A races.json candidate id — positional, and therefore never a valid ledger key.
POSITIONAL_ID = re.compile(r'^ga-(house|senate)-\d+-\d{4}-[a-z]+-\d+$')

#: Ledger keys we do accept. The third alternative covers the synthetic member ids
#: ga-members.json injects for seats Open States doesn't track (a vacancy, or a
#: member seated mid-session) — e.g. ga-house-177-vacant, ga-senate-7-carden. Those
#: are member ids, not ballot positions: they have no cycle year and no trailing
#: index, which is what keeps them distinct from POSITIONAL_ID above.
#: `legis:<n>` is the primary key for state legislators; `legis-<n>` is a roster id (the
#: legacy key) for a member Open States had not catalogued.
VALID_LEDGER_KEY = re.compile(
    r'^(legis:\d+|legis-\d+|ocd-person/[0-9a-f-]+|[A-Z]\d{6}|ga-(house|senate)-\d+-[a-z]+'
    r'|peachfile:\d+|fec:[A-Z0-9]+|exec:[a-z0-9-]+)$')

errors, warnings = [], []


def err(msg):
    errors.append(f"  {msg}")


def warn(msg):
    warnings.append(f"  {msg}")


def load(path, default=None):
    if not os.path.exists(path):
        if default is None:
            raise SystemExit(f"Error: required input {path} is missing")
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git_show(path):
    try:
        out = subprocess.run(["git", "show", f"HEAD:{path}"], capture_output=True, check=True,
                             cwd=REPO_ROOT)
        return json.loads(out.stdout)
    except (subprocess.CalledProcessError, json.JSONDecodeError, FileNotFoundError):
        return None


def tracked_at_head(path):
    """True if HEAD has `path`, False if it does not, None if git could not say."""
    try:
        out = subprocess.run(["git", "ls-tree", "--name-only", "HEAD", "--", path],
                             capture_output=True, check=True, text=True, cwd=REPO_ROOT)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return bool(out.stdout.strip())


def ledger_baseline_errors(old, tracked):
    """Why the append-only check could not run, as (errors, warnings).

    Only a ledger that HEAD genuinely does not have yet may skip the check. If HEAD has
    it but it could not be read (git missing, not a repository, unparseable JSON), or git
    could not say either way, skipping would let a renumbering through, so that fails.
    """
    if old is not None:
        return [], []
    if tracked is False:
        return [], ["ledger has no committed baseline yet — append-only check skipped"]
    if tracked is None:
        return [f"could not ask git whether HEAD has {LEDGER_FILE} — the append-only "
                f"check cannot run"], []
    return [f"HEAD has {LEDGER_FILE} but it could not be read as JSON — the append-only "
            f"check cannot run"], []


def ledger_append_only_errors(old_assign, new_assign):
    """A published assignment may never be dropped or point at a different vgId."""
    errors = []
    for key, vg in (old_assign or {}).items():
        if key not in new_assign:
            errors.append(f"ledger dropped assignment {key} -> {vg} (the ledger is append-only)")
        elif new_assign[key] != vg:
            errors.append(f"ledger renumbered {key}: was {vg}, now {new_assign[key]} "
                          f"(a published vgId must never change meaning)")
    return errors


def unaccounted_inputs(people, members, federal, cand_ids):
    """Input records the crosswalk failed to carry through. Returns error strings.

    The crosswalk is derived from the roster, the Georgia federal delegation and
    races.json, so a file that omits any of their records contradicts its own
    inputs -- whatever the cycle, and unlike a head-count floor it moves with
    them. Candidate ids may be merged onto one person (a person in two races) but
    each must still be claimed by someone.
    """
    errors = []
    # The roster `id` is an opaque handle: it is published as ids.rosterId, and (older
    # files) as ocdPersonId. Either accounts for the member.
    ocd = {v for p in people for v in ((p.get("ids") or {}).get("rosterId"),
                                        (p.get("ids") or {}).get("ocdPersonId")) if v}
    bio = {(p.get("ids") or {}).get("bioguideId") for p in people}
    claimed = {c for p in people for c in (p.get("ids") or {}).get("votegaCandidateIds") or []}
    for label, missing in (
            ("roster member(s) in ga-members.json",
             sorted(m["id"] for m in members if m["id"] not in ocd)),
            ("Georgia federal member(s) in current-members.json",
             sorted(m["bioguideId"] for m in federal
                    if m.get("state") == "Georgia" and m["bioguideId"] not in bio)),
            ("races.json candidate id(s)", sorted(set(cand_ids) - claimed))):
        if missing:
            errors.append(f"{len(missing)} {label} have no record in the crosswalk, "
                          f"e.g. {', '.join(missing[:3])} -- a partial build")
    return errors


def known_bio_ids(federal, frozen):
    """Every bioguide id the crosswalk may reference: the live roster's, and those of former
    members in a frozen delegation (they leave current-members.json at the turnover)."""
    return ({m["bioguideId"] for m in federal}
            | {bio for f in frozen.values() for bio in f["members"]})


def known_ocd_ids(members, executives):
    """Every OCD-shaped id the crosswalk may legitimately reference.

    The roster's ids and ocdPersonId slots, plus the statewide executives'. Executives left
    the roster, so the id an executive carries (their `legacyRosterId`, and `ocdPersonId`
    where the file holds one) is known only through ga-executive.json. Omitting them
    rejected Burt Jones's carried OCD id the day his roster row was removed.
    """
    ids = {m["id"] for m in members} | {m["ocdPersonId"] for m in members if m.get("ocdPersonId")}
    for o in executives:
        ids |= {v for v in (o.get("legacyRosterId"), o.get("ocdPersonId")) if v}
    return ids


def slot_errors(people, members):
    """Identity-slot invariants. Returns error strings.

    `ocdPersonId` is contracted to hold an OCD person id or null -- never the roster's
    opaque `id`, which is `legis-<legisGaGovId>` for a member Open States has not
    catalogued. A slot is also never a bare claim: every roster slot carries provenance,
    and a value never rides with a provenance that says it is unresolved.
    """
    errors = []
    for p in people:
        ids = p.get("ids") or {}
        who = p.get("vgId") or (p.get("name") or {}).get("full")
        v = ids.get("ocdPersonId")
        if v is not None and not is_ocd_id(v):
            errors.append(f"{who}: ocdPersonId {v!r} is not an OCD person id (a roster handle "
                          f"belongs in rosterId)")
    for m in members:
        who = f"{m.get('name')} ({m.get('legisGaGovId')})"
        prov = m.get("idProvenance")
        for slot in SLOTS:
            if slot not in m:
                errors.append(f"{who}: roster member has no {slot} slot (null if unknown)")
                continue
            val = m[slot]
            if slot == "ocdPersonId" and val is not None and not is_ocd_id(val):
                errors.append(f"{who}: roster ocdPersonId {val!r} is not an OCD person id")
            pv = (prov or {}).get(slot)
            if not isinstance(pv, dict) or not pv.get("method"):
                errors.append(f"{who}: {slot} has no provenance (a bare null reads as a claim)")
            elif val is not None and pv["method"] in ("unresolved", "out-of-scope"):
                errors.append(f"{who}: {slot} has a value but provenance says {pv['method']}")
            elif val is None and pv.get("confidence") == "high":
                errors.append(f"{who}: {slot} is null but provenance claims a high-confidence match")
    return errors


def ledger_identity_errors(people, assign):
    """One person, one vgId -- however many keys the ledger holds for them.

    legisGaGovId is the primary key (`legis:<n>`); the legacy roster id is the fallback;
    an identifier SLOT (ocdPersonId) is never a key. Walk every key a person could be
    known by and require they agree, so a late-arriving ocdPersonId that some code keyed
    on (minting a second vgId for the same person) is caught.
    """
    errors = []
    for p in people:
        vg = p.get("vgId")
        ids = p.get("ids") or {}
        if not vg:
            continue
        who = f"{vg} ({(p.get('name') or {}).get('full')})"
        if ids.get("executiveId"):
            keys = executive_keys(ids.get("rosterId"), ids.get("legisGaGovId"), ids["executiveId"])
        else:
            keys = ledger_keys(ids.get("legisGaGovId"), ids.get("rosterId"))
        if not keys and ids.get("ocdPersonId"):         # an older file with no rosterId
            keys = [ids["ocdPersonId"]]
        if ids.get("bioguideId"):
            keys.append(ids["bioguideId"])
        if keys:
            present = [k for k in keys if k in assign]
            if not present:
                errors.append(f"{who} has no ledger entry under any of {keys}")
                continue
            if assign[present[0]] != vg:
                errors.append(f"{who} is not the ledger's assignment for {present[0]} "
                              f"(ledger says {assign[present[0]]}) -- resolution order is {keys}")
        # Slots must never have become keys that disagree with the person's vgId.
        slot_keys = [ids.get(s) for s in SLOTS if ids.get(s)]
        for k in slot_keys + list(keys):
            if k in assign and assign[k] != vg:
                errors.append(f"{who}: two vgIds for one person -- ledger key {k} is {assign[k]}")
    return errors


def resolve(merged, vg):
    """Follow a retired vgId's forward (ledger `merged`) to the surviving id."""
    seen = set()
    while vg in merged and vg not in seen:
        seen.add(vg)
        vg = merged[vg]
    return vg


def merge_errors(assign, merged, overrides, old_merged=None, people=(), published=None):
    """Tier 1: a ledger forward (retired vgId -> survivor) must be explicit and sound.

    A forward is only ever written by an explicit `sameAs` override that joins two ids
    both already assigned, so every forward must (1) name ids the ledger really issued,
    (2) be one hop to a live id (no chains, no cycles), (3) be justified by a sameAs
    override with a `_note` whose key sits on the retired id and whose target sits on
    the survivor, (4) never disappear or change once committed, and (5) leave the
    retired id on no published record. `published` is the crosswalk's mergedVgIds.
    """
    errors = []
    issued = set(assign.values())
    for retired, survivor in merged.items():
        if retired not in issued:
            errors.append(f"merged forward from {retired}, which the ledger never issued")
        if survivor not in issued:
            errors.append(f"merged forward {retired} -> {survivor}: survivor was never issued")
        if survivor in merged:
            errors.append(f"merged forward {retired} -> {survivor} is a chain "
                          f"({survivor} is itself retired); forwards must be one hop")
        if retired == survivor:
            errors.append(f"merged forward {retired} points at itself")
        why = [k for k, p in overrides.items()
               if p.get("sameAs") and assign.get(k) == retired
               and resolve(merged, assign.get(p["sameAs"])) == survivor]
        if not why:
            errors.append(f"merged forward {retired} -> {survivor} has no sameAs override "
                          f"behind it (a key on {retired} with sameAs a key on {survivor})")
        elif not all(overrides[k].get("_note") for k in why):
            errors.append(f"merged forward {retired} -> {survivor}: its sameAs override "
                          f"needs a _note recording the evidence")
    for retired, survivor in (old_merged or {}).items():
        if retired not in merged:
            errors.append(f"ledger dropped merged forward {retired} -> {survivor} "
                          f"(forwards are append-only)")
        elif merged[retired] != survivor:
            errors.append(f"ledger changed merged forward {retired}: was {survivor}, "
                          f"now {merged[retired]}")
    for p in people:
        if p.get("vgId") in merged:
            errors.append(f"record {p['vgId']} ({(p.get('name') or {}).get('full')}) "
                          f"uses a retired vgId; it forwards to {merged[p['vgId']]}")
    if published is not None and published != merged:
        errors.append("id-crosswalk.json metadata.mergedVgIds does not match the ledger's merged")
    return errors


def pin_errors(people, overrides):
    """Every `pinSlots` override must be well-formed and must have landed. Error strings.

    A pin that silently did not apply leaves the reviewer believing an ambiguity is
    resolved while the published slot is still null.
    """
    errors = []
    by_key = {}
    for p in people:
        ids = p.get("ids") or {}
        for k in (ids.get("rosterId"), ids.get("ocdPersonId"), ids.get("bioguideId")):
            if k:
                by_key[k] = p
    for key, entry in (overrides or {}).items():
        if key.startswith("_") or not isinstance(entry, dict) or PINS_FIELD not in entry:
            continue
        try:
            pins, _ = pin_patch({key: entry}, key)
        except ValueError as e:
            errors.append(str(e))
            continue
        person = by_key.get(key)
        if person is None:
            errors.append(f"{PINS_FIELD} override {key} matches no person in the crosswalk")
            continue
        for slot, value in (pins or {}).items():
            if (person.get("ids") or {}).get(slot) != value:
                errors.append(f"{PINS_FIELD} override {key}: {slot} is "
                              f"{(person.get('ids') or {}).get(slot)!r}, not the pinned {value!r}")
            if ((person.get("provenance") or {}).get(slot) or {}).get("method") != "reviewed":
                errors.append(f"{PINS_FIELD} override {key}: {slot} lacks 'reviewed' provenance")
    return errors


def ambiguity_sections(people):
    """One tier-2 section per KIND of ambiguity, each with its own remedy."""
    sections = []
    for field, rows in sorted(ambiguities(people).items()):
        lines = []
        for r in rows:
            cands = " | ".join(f"`{c}`" for c in r["candidates"]) or "(no candidates recorded)"
            lines.append(f"- {r['name']} (`{r['key']}`): {cands}")
        remedy = REMEDIES.get(field, f"no override exists for `{field}` yet -- see its provenance")
        sections.append((f"Ambiguous {KIND_LABELS.get(field, field)} matches awaiting review "
                         f"({len(rows)})", lines + ["", f"To resolve: {remedy}."]))
    return sections


#: Ids that follow a person. Candidate ids are positional, so a move can also be a
#: re-exported ballot -- one more reason this is reported rather than gated.
FOLLOWED_IDS = ("rosterId", "executiveId", "legisGaGovId", "bioguideId",
                "peachfileFilerEntityIds", "fecCandidateIds", "votegaCandidateIds")


def moved_id_lines(old_people, people, merged):
    """Published identity that changed vgId with no forward, as report lines.

    Two shapes, both invisible to the ledger check (no assignment changes): an id the
    committed file published on one vgId is now on another, and an officeholder's vgId is on
    no record at all. A candidate who simply leaves the ballot is expected, and not listed.
    """
    def values(p):
        ids = p.get("ids") or {}
        for field in FOLLOWED_IDS:
            value = ids.get(field)
            for v in value if isinstance(value, list) else [value]:
                if v is not None:
                    yield field, v

    owner = {key: p for p in people for key in values(p)}
    live = {p.get("vgId") for p in people}
    lines = []
    for old in old_people:
        was = old.get("vgId")
        if not was:
            continue
        now_vg = resolve(merged, was)
        moved = {}
        for field, v in values(old):
            new = owner.get((field, v))
            if new is not None and new.get("vgId") != now_vg:
                moved.setdefault((new.get("vgId"), (new.get("name") or {}).get("full")),
                                 []).append(f"{field} {v}")
        for (vg, name), what in moved.items():
            to = f"`{vg}`" if vg else "no vgId"
            lines.append(f"- {name}: `{was}` -> {to} ({', '.join(what)})")
        if not moved and now_vg not in live and old.get("role"):
            lines.append(f"- {(old.get('name') or {}).get('full')}: `{was}` is on no record "
                         f"and has no forward")
    return lines


def tier2(new_meta, old_meta, ambiguous=(), people=None, old_people=None, merged=None):
    """Identity movement, coverage movement and open review queues. [(heading, [lines])]."""
    sections = []
    moves = moved_id_lines(old_people or [], people or [], merged or {})
    if moves:
        sections.append((f"Published ids that moved to another vgId ({len(moves)})", moves + [
            "", "A vgId published once should keep naming the same person. Where both ids are "
            "one person, join them with a sameAs in id-crosswalk-overrides.json (read its "
            "_why_sameAs_exists first: the direction is permanent). A move can also be "
            "right: a corrected filing match, or a re-exported ballot (candidate ids are "
            "positional)."]))
    ncov = (new_meta or {}).get("coverage") or {}
    ocov = ((old_meta or {}).get("coverage") or {}) if old_meta else {}
    moved = []
    for k in COVERAGE_KEYS:
        n, o = ncov.get(k), ocov.get(k)
        if isinstance(n, int) and isinstance(o, int) and o > 0 and abs(n - o) / o > MATERIAL_SHIFT:
            moved.append(f"- {k}: {o} -> {n} ({(n - o) / o:+.0%})")
    if moved:
        sections.append((f"Coverage moved more than {MATERIAL_SHIFT:.0%} against the committed file",
                         moved + ["", "Expected when the ballot changes (a primary, a certified "
                                  "result, a new cycle's field). Unexpected for officeholders; "
                                  "the ledger check has already confirmed no published vgId "
                                  "changed meaning."]))
    if people is not None:
        sections += ambiguity_sections(people)
    elif ambiguous:
        sections.append(("Ambiguous matches awaiting review",
                         [f"- {a}" for a in ambiguous]))
    return sections


def render(sections):
    out = ["## ID crosswalk: what changed in `id-crosswalk.json`", ""]
    if not sections:
        out.append("No material change this run.")
    else:
        out.append("None of these blocked the update -- the data is committed.")
        out.append("")
        for heading, lines in sections:
            out += [f"### {heading}", ""] + lines + [""]
    return "\n".join(out).rstrip() + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-out", help="write the tier-2 markdown report here")
    args = ap.parse_args()

    if not os.path.exists(CROSSWALK_FILE):
        print(f"Error: {CROSSWALK_FILE} does not exist", file=sys.stderr)
        return 1

    data   = load(CROSSWALK_FILE)
    people = data.get("people", [])
    meta   = data.get("metadata", {})
    ledger = load(LEDGER_FILE, {"assign": {}})
    raw_assign = ledger.get("assign", {})
    merged = ledger.get("merged", {})
    # Every identity comparison below reads through the merge forwards; the append-only
    # check reads the raw assignments, which are never rewritten.
    assign = {k: resolve(merged, v) for k, v in raw_assign.items()}

    members = load(MEMBERS_FILE)["members"]
    federal = load(FEDERAL_FILE)["members"]
    filers  = load(FINANCE_FILE)["filers"]
    fec     = load(FEC_FILE)
    races   = load(RACES_FILE)

    ocd_ids  = known_ocd_ids(members, executives_on_file(load(EXECUTIVE_FILE)))
    bio_ids  = known_bio_ids(federal, load_frozen(os.path.join(REPO_ROOT, FROZEN_ROOT)))
    filer_ids = set(filers)
    fec_ids  = set(fec.get("candidates", {}))
    cand_ids = set()
    for race in races.get("races", []):
        for phase in (race.get("phases") or {}).values():
            for ballot in (phase.get("ballots") or {}).values():
                for c in ballot:
                    if c.get("id"):
                        cand_ids.add(c["id"])
    race_ids = {r["id"] for r in races.get("races", [])}

    # --- Envelope ------------------------------------------------------------
    if meta.get("schemaVersion") != EXPECTED_SCHEMA_VERSION:
        err(f"schemaVersion is {meta.get('schemaVersion')}, expected {EXPECTED_SCHEMA_VERSION}")
    if meta.get("count") != len(people):
        err(f"metadata.count ({meta.get('count')}) != len(people) ({len(people)})")
    for msg in unaccounted_inputs(people, members, federal, cand_ids):
        err(msg)
    for msg in slot_errors(people, members):
        err(msg)

    with_vgid = sum(1 for p in people if p.get("vgId"))

    # --- Per-record structure ------------------------------------------------
    seen_vg = {}
    for p in people:
        name = (p.get("name") or {}).get("full")
        vg = p.get("vgId")
        for key in ("name", "ids", "candidacies", "provenance"):
            if key not in p:
                err(f"{vg or name}: missing required key '{key}'")
        if vg:
            if vg in seen_vg:
                err(f"duplicate vgId {vg}: {seen_vg[vg]} and {name}")
            seen_vg[vg] = name
        else:
            # An unkeyed record must say why, or a reader cannot tell a deliberate
            # hole from a build that silently failed to assign.
            if not (p.get("provenance") or {}).get("vgId"):
                err(f"{name}: vgId is null with no provenance.vgId explaining why")
            if not p.get("candidacies"):
                err(f"{name}: vgId is null and no candidacies — nothing identifies this record")
        if p.get("role") is None and not p.get("candidacies"):
            err(f"{vg or name}: no role and no candidacies — record has no reason to exist")

    # --- Every external id must resolve upstream -----------------------------
    for p in people:
        vg, ids = p.get("vgId") or (p.get("name") or {}).get("full"), p.get("ids", {})
        if ids.get("ocdPersonId") and ids["ocdPersonId"] not in ocd_ids:
            err(f"{vg} references unknown ocdPersonId {ids['ocdPersonId']}")
        if ids.get("bioguideId") and ids["bioguideId"] not in bio_ids:
            err(f"{vg} references unknown bioguideId {ids['bioguideId']}")
        for f in ids.get("peachfileFilerEntityIds") or []:
            if f not in filer_ids:
                err(f"{vg} references unknown peachfileFilerEntityId {f}")
        for f in ids.get("fecCandidateIds") or []:
            if f not in fec_ids:
                err(f"{vg} references unknown fecCandidateId {f}")
        for cid in ids.get("votegaCandidateIds") or []:
            if cid not in cand_ids:
                err(f"{vg} references unknown votega candidate id {cid}")
        for c in p.get("candidacies") or []:
            if c.get("raceId") not in race_ids:
                err(f"{vg} has a candidacy in unknown race {c.get('raceId')}")

    # --- No upstream id may be claimed by two people -------------------------
    # The invariant that makes the file safe to join on: two people sharing a
    # filing means one is being credited with the other's fundraising.
    scalar_keys = ("rosterId", "executiveId", "ocdPersonId", "ballotpediaId", "bioguideId",
                   "legisGaGovId", "govtrackId", "openSecretsId")
    list_keys   = ("peachfileFilerEntityIds", "fecCandidateIds", "votegaCandidateIds")
    for key in scalar_keys + list_keys:
        owners = {}
        for p in people:
            val = p.get("ids", {}).get(key)
            vals = val if key in list_keys else ([val] if val is not None else [])
            for v in vals or []:
                owners.setdefault(v, []).append(p.get("vgId") or (p.get("name") or {}).get("full"))
        for v, holders in owners.items():
            if len(set(holders)) > 1:
                err(f"{key} {v} is claimed by {len(set(holders))} people: {', '.join(map(str, set(holders)))}")

    # --- Ambiguous matches must never keep an id -----------------------------
    for p in people:
        for field, prov in (p.get("provenance") or {}).items():
            if not isinstance(prov, dict) or prov.get("confidence") != "ambiguous":
                continue
            if p.get("ids", {}).get(field):
                err(f"{p.get('vgId')} kept {field} despite an ambiguous match")

    # --- Ledger --------------------------------------------------------------
    for key, vg in raw_assign.items():
        if POSITIONAL_ID.match(key):
            err(f"ledger key {key!r} is a positional races.json candidate id — "
                f"those shift between SoS exports and must never key identity")
        elif not VALID_LEDGER_KEY.match(key):
            warn(f"ledger key {key!r} is not a recognised durable-id form")

    # Every keyed record must match the ledger's assignment, resolved in order
    # (legisGaGovId, then the legacy roster id) -- see ledger_identity_errors.
    for msg in ledger_identity_errors(people, assign):
        err(msg)
    for p in people:
        if not p.get("vgId"):
            continue
        ids = p["ids"]
        if (ids.get("rosterId") or ids.get("executiveId") or ids.get("ocdPersonId")
                or ids.get("bioguideId")):
            continue
        if (p.get("role") or {}).get("status") == "former":
            # A former legislator (seat history) is keyed legis:<legisGaGovId>.
            key = f"legis:{ids.get('legisGaGovId')}"
            if ids.get("legisGaGovId") is None or assign.get(key) != p["vgId"]:
                err(f"{p['vgId']} ({p['name']['full']}) is a former legislator but ledger "
                    f"key {key} maps to {assign.get(key)}")
            continue
        # Candidate-only: every filing it carries must point at this same vgId.
        keys = [f"peachfile:{f}" for f in ids.get("peachfileFilerEntityIds") or []]
        keys += [f"fec:{f}" for f in ids.get("fecCandidateIds") or []]
        if not keys:
            err(f"{p['vgId']} ({p['name']['full']}) has a vgId but no durable key")
        for k in keys:
            if assign.get(k) != p["vgId"]:
                err(f"ledger key {k} maps to {assign.get(k)}, but the record carrying that "
                    f"filing is {p['vgId']} ({p['name']['full']})")

    old = git_show(LEDGER_FILE)
    base_errs, base_warns = ledger_baseline_errors(
        old, None if old is not None else tracked_at_head(LEDGER_FILE))
    for msg in base_errs:
        err(msg)
    for msg in base_warns:
        warn(msg)
    for msg in ledger_append_only_errors((old or {}).get("assign"), raw_assign):
        err(msg)

    # --- Merge forwards (retired vgId -> survivor) ---------------------------
    xov_all = {k: v for k, v in load(OVERRIDES_FILE, {}).items() if not k.startswith("_")}
    for msg in merge_errors(raw_assign, merged, xov_all,
                            old_merged=(old or {}).get("merged") or {},
                            people=people, published=meta.get("mergedVgIds") or {}):
        err(msg)

    # --- sameAs merges must actually merge -----------------------------------
    xov = {k: v for k, v in load(OVERRIDES_FILE, {}).items() if not k.startswith("_")}
    for key, patch in xov.items():
        target = patch.get("sameAs")
        if not target:
            continue
        if key not in assign:
            warn(f"sameAs override {key} -> {target} did not apply (key unused this build)")
        elif assign.get(key) != assign.get(target):
            err(f"sameAs override {key} -> {target} did not merge: "
                f"{assign.get(key)} vs {assign.get(target)}")

    # --- Report --------------------------------------------------------------
    cov = meta.get("coverage", {})
    amb = cov.get("ambiguous") or []
    print(f"{len(people)} people | {with_vgid} keyed | {cov.get('unkeyed')} unkeyed | "
          f"{cov.get('candidacies')} candidacies | {len(amb)} ambiguous")
    for field, rows in sorted(ambiguities(people).items()):
        warn(f"{len(rows)} ambiguous {KIND_LABELS.get(field, field)} matches left unresolved "
             f"(e.g. {', '.join(str(r['name']) for r in rows[:3])}) — to resolve: "
             f"{REMEDIES.get(field, 'see provenance')}")
    for msg in pin_errors(people, xov):
        err(msg)

    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(w)
    if not errors:
        old_doc = git_show(CROSSWALK_FILE)
        report = render(tier2(meta, (old_doc or {}).get("metadata"), amb, people,
                              old_people=(old_doc or {}).get("people"), merged=merged))
        if args.report_out:
            with open(args.report_out, "w", encoding="utf-8") as f:
                f.write(report)
        print()
        print(report)
    if errors:
        print(f"\n{len(errors)} error(s):", file=sys.stderr)
        for e in errors:
            print(e, file=sys.stderr)
        return 1
    print("\nid-crosswalk.json is valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
