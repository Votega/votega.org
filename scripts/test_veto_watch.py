#!/usr/bin/env python3
"""The veto watch notices vetoes, states each stage correctly, and does not nag.

Replays this term's three real federal vetoes (as the Senate published them on 2026-12-20)
and Georgia's HB 1192 override attempt, then the cases that have not happened yet.
No network, no GitHub. Run: python scripts/test_veto_watch.py
"""
import copy
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watch_vetoes as S  # noqa: E402
from lib import veto_watch as W  # noqa: E402

failures = []
HOUSE_Q = "Passage, Objections of the President To The Contrary Notwithstanding"
TODAY = date(2026, 12, 20)


def check(label, got, want):
    if got == want:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, want {want!r}")
        failures.append(label)


def veto_xml(bill, title, day, month, year="", house=("", "", "", ""), senate=("", "", "", ""), kind="R"):
    def action(tag, a):
        return (f'<{tag} type="{a[0]}"><date>{a[1]}</date><vote number="1"><yeas>{a[2]}</yeas>'
                f"<nays>{a[3]}</nays></vote></{tag}>")
    return (f'<veto type="{kind}"><veto_no>1</veto_no><measure_number>{bill}</measure_number>'
            f'<subject> {title} </subject><date_vetoed day="{day}" month="{month}"'
            + (f' year="{year}"' if year else "") + "/>"
            '<message_no><number link="https://www.govinfo.gov/x.pdf">H.Doc. 119-1</number></message_no>'
            + action("house_action", house) + action("senate_action", senate) + "</veto>")


def listing(new="", old=""):
    return ('<?xml version="1.0"?><veto_table><president><last>Trump</last></president>'
            f'<congress number="119"><session number="2" year="2026">{new}</session>'
            f'<session number="1" year="2025">{old}</session></congress></veto_table>').encode()


H185 = veto_xml("H.R.185", "Epstein Files Transparency Act II", 16, 12, 2026,
                ("O", "Dec 17", 415, 5), ("O", "Dec 17", 98, 1))
H504 = veto_xml("H.R.504", "Miccosukee Reserved Area Amendments Act", 29, 12, "", ("S", "Jan 8, 2026", 236, 188))
H131 = veto_xml("H.R.131", "Finish the Arkansas Valley Conduit Act", 29, 12, "", ("S", "Jan 8, 2026", 248, 177))


def roll(chamber, number, text, yea, nay, day, motion=HOUSE_Q):
    return {"chamber": chamber, "billType": "hr", "billNumber": number, "motionText": motion,
            "resultText": text, "title": "T", "yea": yea, "nay": nay, "date": day}


VOTES = {"metadata": {"congress": 119}, "votes": {
    "H2026_0379": roll("House", "185", "Passed", 415, 5, "2026-12-17"),
    "S119_2_00316": roll("Senate", "185", "Veto Overridden", 98, 1, "2026-12-17", "On Overriding the Veto"),
    "H2026_0008": roll("House", "504", "Failed", 236, 188, "2026-01-08"),
    "H2026_0009": roll("House", "131", "Failed", 248, 177, "2026-01-08")}}
LAWS = {"metadata": {"congress": 119}, "laws": [{"type": "hr", "number": "185", "enactedOverVeto": True}]}
CURATED = {"bills": [{"voteIds": {"House": "H2026_0379"}}]}


def case(v, votes=VOTES, laws=LAWS, curated=CURATED, today=TODAY):
    return W.federal_case(v, votes, laws, curated, today)


print("reading the Senate's list")
vetoes = W.parse_list(listing(H185, H504 + H131))
by = {v["number"]: v for v in vetoes}
check("three vetoes, newest first", [W.label(v) for v in vetoes], ["H.R. 185", "H.R. 504", "H.R. 131"])
check("a veto date with no year takes the session's", by["131"]["vetoed"], "2025-12-29")
check("a vote date with no year follows the veto", by["185"]["chambers"]["House"]["date"], "2026-12-17")
check("...into January when it must", W._action_date("Jan 4", "2026-12-30"), "2027-01-04")
check("a chamber that has not voted is absent", list(by["504"]["chambers"]), ["House"])
for label, raw in (("a block page", b"<html><body>Access Denied</body></html>"), ("junk", b"not xml"),
                   ("a bill number we cannot read", listing(veto_xml("???", "x", 1, 1, 2026)))):
    try:
        W.parse_list(raw)
        check(f"{label} is refused", "parsed", "ValueError")
    except ValueError:
        check(f"{label} is refused", True, True)
INDEX = ('<td><a href="BidenJ.htm">Joseph R. Biden</a> (2021-2025)</td>'
         '<td><a href="TrumpDJ2.htm">Donald J. Trump</a> (2025-2029)</td>')
check("the current President's file", W.current_list_url(INDEX, 2026),
      "https://www.senate.gov/legislative/vetoes/TrumpDJ2.xml")
check("the next President's, once listed",
      W.current_list_url(INDEX + '<a href="NextP.htm">P. Next</a> (2029-2033)', 2029),
      "https://www.senate.gov/legislative/vetoes/NextP.xml")

print("this term's real vetoes")
c = case(by["185"])
check("H.R. 185: overridden, everything matches, nothing to refresh",
      (c["stage"], c["problems"], c["refresh"]), ("Veto overridden", [], []))
check("...and is known to be a Key Vote already", "Already a Key Vote." in c["body"], True)
for n in ("504", "131"):
    c = case(by[n])
    check(f"H.R. {n}: sustained by the House, everything matches",
          (c["stage"], c["problems"], c["refresh"]), ("Veto sustained", [], []))
check("a vote that is not a Key Vote is suggested", "Candidate: `H2026_0008`" in case(by["504"])["body"], True)

print("the first days of an override")
none = {"metadata": {"congress": 119}, "votes": {}}
half = {"metadata": {"congress": 119}, "votes": {k: VOTES["votes"][k] for k in ("H2026_0379",)}}
no_law = {"metadata": {"congress": 119}, "laws": []}
signed = {"metadata": {"congress": 119}, "laws": [{"type": "hr", "number": "185", "enactedOverVeto": False}]}
c = case(by["185"], none, no_law)
check("votes we lack start the votes job first", (c["refresh"], c["problems"]), (["votes"], []))
check("one chamber missing also does", case(by["185"], half, no_law)["refresh"], ["votes"])
check("then the laws job", case(by["185"], VOTES, no_law)["refresh"], ["laws"])
check("...also when the law reads as signed", case(by["185"], VOTES, signed)["refresh"], ["laws"])
late = date(2026, 12, 26)
check("after a week, still missing is a problem and refreshes stop",
      [(len(x["problems"]), x["refresh"]) for x in (case(by["185"], none, no_law, today=late),
                                                   case(by["185"], VOTES, signed, today=late))],
      [(3, []), (1, [])])

print("mistakes it should catch")
bad = copy.deepcopy(VOTES)
bad["votes"]["H2026_0379"]["yea"] = 414
check("a count that differs", case(by["185"], bad)["problems"],
      ["House vote: we have 414–5, overridden; the Senate lists 415–5, overridden"])
law504 = {"metadata": {"congress": 119}, "laws": [{"type": "hr", "number": "504"}]}
check("a law whose veto stood", len(case(by["504"], laws=law504)["problems"]), 1)

print("other stages")
fresh = W.parse_list(listing(veto_xml("S.J.Res.12", "A resolution", 18, 12, 2026)))[0]
check("no vote yet", (W.label(fresh), case(fresh)["stage"]), ("S.J.Res. 12", "Vetoed; no override vote yet"))
check("Congress ends first", case(fresh, today=date(2027, 1, 3))["stage"], "Vetoed; Congress ended with no override vote")
pocket = W.parse_list(listing(veto_xml("H.R.9", "x", 18, 12, 2026, kind="P")))[0]
check("pocket veto", case(pocket)["stage"], "Pocket veto (no override vote is possible)")
one = W.parse_list(listing(veto_xml("H.R.185", "x", 16, 12, 2026, ("O", "Dec 17", 415, 5))))[0]
check("one chamber", case(one, half)["stage"], "House voted to override; the other chamber has not voted")
moved = {"metadata": {"congress": 120}, "votes": {}}
c = case(by["185"], moved, {"metadata": {"congress": 120}, "laws": []}, today=date(2027, 1, 20))
check("once our data is the 120th's, the old veto is not called a mismatch",
      (c["stage"], c["problems"], c["refresh"]), ("Veto overridden", [], []))
extra = W.add_unlisted(W.parse_list(listing("", H504 + H131)), VOTES)
check("an override vote the Senate's list lacks is still caught",
      [(W.label(v), case(v)["stage"]) for v in extra if v.get("unlisted")], [("H.R. 185", "Veto overridden")])
check("...and is the same issue once it is listed", W.key(extra[-1]), W.key(by["185"]))

print("an unreadable or shrunken list")
url = "https://www.senate.gov/legislative/vetoes/TrumpDJ2.xml"
good = S.next_state({"vetoes": []}, url, vetoes, None, TODAY)
down = S.next_state(good, None, None, "did not load", date(2026, 12, 21))
check("vetoes are kept and the first failure is dated", (down["vetoes"] == vetoes, down["failingSince"]), (True, "2026-12-21"))
check("a second failure changes nothing, so nothing is committed",
      S.next_state(down, None, None, "other error", date(2026, 12, 22)) == down, True)
check("recovery clears it", S.next_state(down, url, vetoes, None, date(2026, 12, 23)) == good, True)
check("a list that lost a veto is a bad read",
      (S.next_state(good, url, vetoes[1:], None, TODAY)["failingSince"],
       len(S.next_state(good, url, [], None, TODAY)["vetoes"])), ("2026-12-20", 3))
check("a new President's empty list is fine", S.next_state(good, url.replace("TrumpDJ2", "NextP"), [], None, TODAY)["failingSince"], None)
served = {W.COUNTS_PAGE: INDEX.encode(), url: listing(H185)}
check("reading follows the index", [len(x) if isinstance(x, list) else x for x in S.read_list(TODAY, served.get)], [url, 1, None])
check("a block page is reported, not read as no vetoes",
      S.read_list(TODAY, {W.COUNTS_PAGE: INDEX.encode(), url: b"<html></html>"}.get)[1], None)


def ga(identifier="HB 1192", kind="vetoed", votes=(), decided="2026-05-12", number=6, message=True):
    return {"identifier": identifier, "session": "2025_26", "title": "T", "billUrl": "u",
            "status": "x", "stage": {"kind": kind, "label": "Vetoed" if kind == "vetoed" else kind},
            "governorAction": {"status": "Vetoed", "decisionDate": decided, "vetoNumber": number},
            "governorStatements": [{"kind": "veto"}] if message else [],
            "passageVotes": [{"chamber": ch, "date": d, "time": "15:22", "motionText": m, "result": r, "yea": y, "nay": n}
                             for ch, d, m, r, y, n in votes]}


print("Georgia")
hb1192 = ga(votes=[("lower", "2026-03-03", "PASSAGE", "pass", 170, 0), ("lower", "2026-06-22", "Veto Override", "fail", 94, 77)])
got = W.georgia_cases({"bills": [hb1192]}, "2026-01-01")
check("HB 1192: an attempt issue and the year's list",
      [(x["title"], x["stage"], x["problems"]) for x in got],
      [("Veto watch: Georgia HB 1192 override attempt (2025-26)", "Veto sustained", []),
       ("Veto watch: Georgia 2026 vetoes", "1 bill vetoed", [])])
check("vetoes from before the watch began open nothing", W.georgia_cases({"bills": [hb1192]}), [])
won = ga(votes=[("lower", "2026-06-22", "Veto Override", "pass", 130, 40), ("upper", "2026-06-23", "VETO OVERRIDE", "pass", 40, 10)])
x = W.georgia_cases({"bills": [won]}, "2026-01-01")[0]
check("a successful override the tracker still calls Vetoed is a problem", (x["stage"], len(x["problems"])), ("Veto overridden", 1))
many = W.georgia_cases({"bills": [ga(f"HB {i}", number=i, message=i > 2) for i in range(1, 31)]}, "2026-01-01")
check("thirty vetoes are one issue, naming the missing messages",
      (len(many), many[0]["stage"], "2 veto message(s) not imported yet (HB 1, HB 2)" in many[0]["body"]), (1, "30 bills vetoed", True))

print("issues")
waiting, done = case(by["185"], none, no_law), case(by["185"])
check("a new veto opens an issue", [s["do"] for s in W.plan([waiting], [])], ["create"])
issue = {"number": 7, "state": "OPEN", "body": waiting["body"].replace("\n", "\r\n")}
check("nothing new, nothing written", W.plan([waiting], [issue]), [])
step = W.plan([done], [issue])[0]
check("facts filled in quietly when the stage is the same", (step["do"], step["comment"], step["reopen"]), ("edit", None, False))
ticked = waiting["body"].replace("- [ ] I decided", "- [x] I decided")
step = W.plan([done], [{**issue, "body": ticked}])[0]
check("a ticked box stays ticked", ("- [x] I decided" in step["body"], step["body"].count("- [ ]")), (True, 2))
early = case(one, half)
step = W.plan([done], [{**issue, "body": early["body"]}])[0]
check("a new stage is commented", "Now: Veto overridden" in step["comment"], True)
closed = {**issue, "state": "CLOSED"}
check("a closed issue stays closed for small changes", W.plan([done], [closed]), [])
step = W.plan([case(by["185"], bad)], [{**closed, "body": done["body"]}])[0]
check("...and reopens for a problem, naming it", (step["reopen"], "414" in step["comment"]), (True, True))
out = W.outage_case("2026-12-21", "did not load")
src = {"number": 9, "state": "OPEN", "body": out["body"]}
check("the outage issue closes itself on recovery", [s["do"] for s in W.plan([done], [src, {**issue, "body": done["body"]}])], ["close"])
check("...stays quiet while it lasts", W.plan([out], [src]), [])
check("...and reopens for the next outage", W.plan([out], [{**src, "state": "CLOSED"}])[0]["reopen"], True)
calls = []
S.apply_plan([{"do": "create", "title": "t", "body": "b"},
              {"do": "edit", "number": 7, "body": "b", "reopen": True, "comment": "c"},
              {"do": "close", "number": 9, "comment": "c"}], run=lambda *a, stdin=None: calls.append(a[:3]) or "")
check("the steps reach gh", calls, [("issue", "create", "--title"), ("issue", "edit", "7"), ("issue", "reopen", "7"),
                                    ("issue", "comment", "7"), ("issue", "close", "9")])

if failures:
    print(f"\n{len(failures)} failure(s): {failures}")
    sys.exit(1)
print("\nAll veto watch checks passed.")
