"""What a federal roll call was about, where the chambers' own wording hides it.

Two things the official records do not say plainly:

  * A veto override. The House calls it "Passage, Objections of the President To The
    Contrary Notwithstanding", the Senate "On Overriding the Veto". Its outcome is its own
    vocabulary too: "Veto Sustained" means the override FAILED.
  * A bill's name. The Senate often gives only the official title ("A bill to advance
    responsible policies."), while the House record of the same bill has its short title.

polish() runs over the whole file on every build, because held roll calls are never
re-fetched. It is idempotent: the Senate's own title is kept in `officialTitle`.
"""
import re

#: Same rule as isVetoOverride() in assets/scripts/votega-votes-table.js.
OVERRIDE = re.compile(r"objections of the president|overriding the veto", re.IGNORECASE)

_GENERIC = re.compile(r"^(a bill|an act|an original|a joint resolution|a concurrent resolution)\b",
                      re.IGNORECASE)
_SHORT_TITLE = re.compile(r"\bAct( [IVX]+)?(,? (of )?\d{4})?$")
_LONG_FORM = re.compile(r"^(an act|a bill|to|providing|disapproving|disappoving|establishing|making|relating)\b",
                        re.IGNORECASE)


def is_override(meta):
    return bool(OVERRIDE.search((meta or {}).get("motionText") or ""))


def override_result(result_text):
    """'Pass' when the veto was overridden, 'Fail' when it stood, None if it says neither."""
    low = (result_text or "").lower()
    if "sustained" in low or "fail" in low or "not passed" in low:
        return "Fail"
    if "overridden" in low or "pass" in low:
        return "Pass"
    return None


def _measure(meta):
    return (meta.get("billType"), meta.get("billNumber")) if meta.get("billNumber") else None


def polish(votes):
    """Fix override results and generic Senate titles in place. Returns (results, titles) changed."""
    names = {}
    for v in votes.values():
        if v.get("chamber") == "House" and _measure(v) and v.get("title"):
            names.setdefault(_measure(v), set()).add(v["title"])
    results = titles = 0
    for v in votes.values():
        if is_override(v):
            got = override_result(v.get("resultText"))
            if got and v.get("result") != got:
                v["result"] = got
                results += 1
        if v.get("chamber") != "Senate" or not _measure(v):
            continue
        official = v.get("officialTitle") or v.get("title") or ""
        known = names.get(_measure(v)) or set()
        # Only an unambiguous short title: the House may have voted under two names, or
        # under a long form that says no more than the Senate's.
        if not _GENERIC.match(official) or len(known) != 1:
            continue
        name = next(iter(known))
        if _LONG_FORM.match(name) or not _SHORT_TITLE.search(name) or v.get("title") == name:
            continue
        v["officialTitle"], v["title"] = official, name
        titles += 1
    return results, titles


def mark_laws(laws_doc, votes_doc):
    """Set `enactedOverVeto` on every law: True when both chambers voted to override.
    Returns the labels of the laws marked. Bill numbers restart each Congress, so votes of
    another Congress mark nothing."""
    passed = {}
    if (laws_doc.get("metadata") or {}).get("congress") == (votes_doc.get("metadata") or {}).get("congress"):
        for v in votes_doc.get("votes", {}).values():
            if is_override(v) and override_result(v.get("resultText")) == "Pass":
                passed.setdefault(_measure(v), set()).add(v.get("chamber"))
    marked = []
    for law in laws_doc.get("laws", []):
        law["enactedOverVeto"] = passed.get((law.get("type"), law.get("number"))) == {"House", "Senate"}
        if law["enactedOverVeto"]:
            marked.append(law.get("billLabel"))
    return marked
