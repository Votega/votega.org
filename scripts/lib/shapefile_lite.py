"""Minimal ESRI shapefile reader (stdlib only): dBASE attributes plus polygon rings and centroids.

Enough for the precinct map: `read_polygons(base)` returns one dict per record with the record's
attributes, its rings as (lon, lat) lists, and its area-weighted centroid. Handles polygon (type 5)
records with any number of parts; a null shape (type 0) comes back with `rings=[]` and
`centroid=None`. Not a general GIS library: no projections, no Z/M values, no holes logic beyond what
the signed-area centroid formula already does (holes are wound opposite to shells, so they subtract).
"""
import struct


def read_dbf(path):
    """Rows of a .dbf file as dicts of stripped strings (latin-1, the dBASE default)."""
    with open(path, 'rb') as f:
        data = f.read()
    n, header_len, record_len = struct.unpack('<IHH', data[4:12])
    fields, i = [], 32
    while data[i] != 0x0D:
        fields.append((data[i:i + 11].split(b'\0')[0].decode('latin-1'), data[i + 16]))
        i += 32
    rows, off = [], header_len
    for _ in range(n):
        rec, p, row = data[off + 1:off + record_len], 0, {}
        for name, length in fields:
            row[name] = rec[p:p + length].decode('latin-1').strip()
            p += length
        rows.append(row)
        off += record_len
    return rows


def _ring_moments(pts):
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        c = x0 * y1 - x1 * y0
        a += c
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    return a / 2, cx, cy


def centroid(rings):
    """Area-weighted centroid of a polygon given as rings; the vertex mean if the area is ~0."""
    area = cx = cy = 0.0
    for ring in rings:
        a, x, y = _ring_moments(ring)
        area += a
        cx += x
        cy += y
    if abs(area) < 1e-12:
        pts = [p for r in rings for p in r]
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None
    return (cx / (6 * area), cy / (6 * area))


def read_shapes(path):
    """Polygon records of a .shp file, in file order: a list of ring lists (possibly empty)."""
    with open(path, 'rb') as f:
        data = f.read()
    off, out = 100, []
    while off < len(data):
        _, content_words = struct.unpack('>ii', data[off:off + 8])
        rec = data[off + 8:off + 8 + content_words * 2]
        off += 8 + content_words * 2
        if struct.unpack('<i', rec[:4])[0] == 0:
            out.append([])
            continue
        nparts, npts = struct.unpack('<ii', rec[36:44])
        parts = list(struct.unpack(f'<{nparts}i', rec[44:44 + 4 * nparts])) + [npts]
        base = 44 + 4 * nparts
        xy = struct.unpack(f'<{2 * npts}d', rec[base:base + 16 * npts])
        pts = list(zip(xy[0::2], xy[1::2]))
        out.append([pts[s:e] for s, e in zip(parts, parts[1:])])
    return out


def read_polygons(base):
    """Attributes + rings + centroid for each record of `<base>.shp` / `<base>.dbf`."""
    rows, shapes = read_dbf(base + '.dbf'), read_shapes(base + '.shp')
    if len(rows) != len(shapes):
        raise ValueError(f'{base}: {len(rows)} attribute rows but {len(shapes)} shapes')
    return [{'attr': r, 'rings': s, 'centroid': centroid(s) if s else None} for r, s in zip(rows, shapes)]
