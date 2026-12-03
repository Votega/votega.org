"""Match the precinct names in an election's results to the precincts of a boundary file, within one county.

Results and boundary files rarely spell a precinct the same way ("001 Harbins A" vs id 1 / "HARBINS A",
"Moses MS" vs "MOSES MIDDLE SCHOOL", "P4" vs "4"), so matching goes in three passes, each one-to-one:

  1. exact, after `norm()` (case, punctuation, leading zeros, common abbreviations), against the
     boundary's name, its id, "id name", or the name without a leading number;
  2. the same with the results name's leading number dropped;
  3. fuzzy: difflib ratio >= FUZZY_MIN on the names without leading numbers, best pairs first, and only
     when the best candidate clearly beats the next one (FUZZY_MARGIN), so a tie is never guessed.

A results precinct that clears none of them is left unmatched (None): it was created or renamed after the
boundary file was drawn. The caller reports how many and how many votes, and never guesses a location.
"""
import difflib
import re

FUZZY_MIN = 0.75
FUZZY_MARGIN = 0.05     # the best fuzzy candidate must beat the runner-up by this much

ABBR = {
    'MS': 'MIDDLE SCHOOL', 'ES': 'ELEMENTARY SCHOOL', 'HS': 'HIGH SCHOOL', 'ELEM': 'ELEMENTARY',
    'BC': 'BAPTIST CHURCH', 'CH': 'CHURCH', 'CHR': 'CHURCH', 'CTR': 'CENTER', 'CNTR': 'CENTER',
    'TNG': 'TRAINING', 'N': 'NORTH', 'S': 'SOUTH', 'E': 'EAST', 'W': 'WEST', 'MT': 'MOUNT',
    'COMM': 'COMMUNITY', 'REC': 'RECREATION', 'LIB': 'LIBRARY', 'FD': 'FIRE DEPARTMENT',
    'VFD': 'VOLUNTEER FIRE DEPARTMENT', 'GOVT': 'GOVERNMENT', 'BLDG': 'BUILDING',
    'UMC': 'UNITED METHODIST CHURCH', 'FBC': 'FIRST BAPTIST CHURCH', 'ADMIN': 'ADMINISTRATION',
    'CO': 'COUNTY',
}


def norm(s):
    """Upper-case, drop punctuation and filler words, strip leading zeros, expand abbreviations."""
    s = s.upper().replace('&', ' AND ')
    s = re.sub(r'\b(PRECINCT|PCT|VOTING|DISTRICT|DIST)\b', ' ', s)
    s = re.sub(r'[^A-Z0-9]+', ' ', s)
    out = []
    for t in s.split():
        t = re.sub(r'^0+(?=\d)', '', t)
        t = re.sub(r'^P(?=\d+$)', '', t)          # "P4" -> "4"
        out.append(ABBR.get(t, t))
    return ' '.join(' '.join(out).split())


def strip_lead_num(key):
    """'1 HARBINS A' -> 'HARBINS A'; a key that is only a number is returned unchanged."""
    return re.sub(r'^\d+[A-Z]? (?=\S)', '', key)


def match_county(names, polys, id_field='PRECINCT_I', name_field='PRECINCT_N'):
    """Map each results precinct name to one boundary record (a dict with 'attr') or None.

    Returns (matched, how): matched[name] is the record or None; how[name] is
    'exact' / 'name-only' / 'fuzzy0.87' / 'none'.
    """
    keys = {}
    for i, p in enumerate(polys):
        ident, nm = norm(p['attr'].get(id_field, '')), norm(p['attr'].get(name_field, ''))
        for k in {nm, ident, norm(ident + ' ' + nm), strip_lead_num(nm)}:
            if k:
                keys.setdefault(k, []).append(i)
    used, matched, how, pending = set(), {}, {}, []

    def take(name, idxs, method):
        free = [i for i in dict.fromkeys(idxs) if i not in used]
        if len(free) == 1:
            used.add(free[0])
            matched[name], how[name] = polys[free[0]], method
            return True
        return False

    for name in names:
        k = norm(name)
        if not (take(name, keys.get(k, []), 'exact') or take(name, keys.get(strip_lead_num(k), []), 'name-only')):
            pending.append(name)
    rest = [i for i in range(len(polys)) if i not in used]
    scored, best = [], {}
    for name in pending:
        k = strip_lead_num(norm(name))
        ratios = []
        for i in rest:
            other = strip_lead_num(norm(polys[i]['attr'].get(name_field, '')))
            r = difflib.SequenceMatcher(None, k, other).ratio()
            ratios.append(r)
            scored.append((r, name, i))
        ratios.sort(reverse=True)
        best[name] = (ratios + [0, 0])[:2]
    scored.sort(key=lambda t: (-t[0], t[1], t[2]))
    for ratio, name, i in scored:
        if ratio < FUZZY_MIN:
            break
        if name in matched or i in used:
            continue
        if best[name][0] - best[name][1] < FUZZY_MARGIN:
            continue        # two boundary precincts fit about equally well: do not guess between them
        used.add(i)
        matched[name], how[name] = polys[i], f'fuzzy{ratio:.2f}'
    for name in names:
        matched.setdefault(name, None)
        how.setdefault(name, 'none')
    return matched, how
