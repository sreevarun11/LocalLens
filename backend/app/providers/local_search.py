"""Read-only place and PIN lookup. The index contains no account or provider credentials."""
from contextlib import closing
from difflib import get_close_matches
from functools import lru_cache
import re
import sqlite3
import unicodedata

from backend.app.config import PROJECT_ROOT
from backend.app.schemas.location import AutocompletePrediction, LocationDetails

INDEX = PROJECT_ROOT / "backend/data/india_search.db"


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


def _connection():
    db = sqlite3.connect(INDEX.as_uri() + "?mode=ro&immutable=1", uri=True)
    db.row_factory = sqlite3.Row
    return db


@lru_cache(maxsize=1)
def _terms():
    with closing(_connection()) as db:
        return tuple(row[0] for row in db.execute("SELECT DISTINCT term FROM aliases"))


def _name_rows(db, query):
    name, _, hint = query.partition(",")
    term = normalize(name)
    if len(term) < 2:
        return []
    sql = """SELECT l.*, a.term FROM aliases a JOIN locations l ON a.ref=l.id WHERE """
    rows = db.execute(sql + "a.term >= ? AND a.term < ?", (term, term + chr(0x10FFFF))).fetchall()
    if not rows and 4 <= len(term) <= 40:
        # Restrict typo matching to names of similar length, never to postal codes.
        choices = (t for t in _terms() if abs(len(t) - len(term)) <= 2 and t[:1] == term[:1])
        for near in get_close_matches(term, choices, n=3, cutoff=0.81):
            rows.extend(db.execute(sql + "a.term=?", (near,)).fetchall())
    hint = normalize(hint)
    return sorted(rows, key=lambda r: (r["term"] != term, bool(hint) and normalize(r["district"]) not in hint,
                                        r["priority"], len(r["name"]), r["name"], r["id"]))


def _office_spellings(name):
    """Account for alternate transliterations, only in an observed PIN cluster."""
    term = normalize(name)
    yield term
    if term.endswith(("palli", "pally")):
        yield term[:-1] + ("y" if term.endswith("i") else "i")


def _postal_rows(db, pin):
    rows = db.execute("SELECT * FROM locations WHERE pin=? ORDER BY priority,accuracy DESC,name,id", (pin,)).fetchall()
    point = db.execute("SELECT * FROM postal_points WHERE pin=?", (pin,)).fetchone()
    # A postcode observation may be a clinic, shop or house. It is only a
    # geographic constraint on office-name matches, never the returned centre.
    matches = {}
    for row in rows:
        if row["priority"] < 8:
            matches[row["id"]] = dict(row, id=f"pin_{pin}_{row['id']}")
        elif point:
            for term in _office_spellings(row["name"]):
                candidates = db.execute("""
                    SELECT l.* FROM aliases a JOIN locations l ON l.id=a.ref
                    WHERE a.term=? AND l.lat BETWEEN ? AND ? AND l.lng BETWEEN ? AND ?
                    AND l.priority < 8 AND (l.pin IS NULL OR l.pin=?) ORDER BY priority, l.id
                """, (term, point["lat"] - .045, point["lat"] + .045,
                      point["lng"] - .045, point["lng"] + .045, pin)).fetchall()
                if candidates:
                    for loc in candidates:
                        matches.setdefault(loc["id"], dict(loc, id=f"pin_{pin}_{loc['id']}", pin=pin))
                    break
    if matches:
        return list(matches.values())
    # Where local observations contradict a broad directory coordinate, let
    # online postal providers try instead of moving the search to a distant town.
    return [row for row in rows if not point or (
        abs(row["lat"] - point["lat"]) <= .045 and abs(row["lng"] - point["lng"]) <= .045
    )]


def _detail(row):
    postal = row["id"].startswith(("post_", "pin_"))
    source = ("GeoNames" if row["kind"] == "postal area" else
              "OSM + GeoNames" if postal else "OpenStreetMap")
    label = "approximate postal centre" if postal else row["kind"]
    parts = [row["name"], row["district"], row["state"], row["pin"]]
    address = ", ".join(dict.fromkeys(p for p in parts if p))
    return LocationDetails(place_id=row["id"], name=row["name"], locality=row["name"],
                           formatted_address=address, district=row["district"], state=row["state"],
                           country="India", postal_code=row["pin"], lat=row["lat"], lng=row["lng"],
                           approximate_postal=postal, provider=f"{source} · {label}")


def autocomplete(query: str) -> list[AutocompletePrediction]:
    with closing(_connection()) as db:
        rows = _postal_rows(db, query) if query.isdecimal() else _name_rows(db, query)
        results = {}
        # Some PINs include a suburb and a smaller neighbourhood with the same
        # name. Keep both coordinates and use the mapped feature type to tell them apart.
        kinds = {}
        for row in rows:
            if row["id"] in results:
                continue
            d = _detail(row)
            if query.isdecimal():
                kinds.setdefault(d.formatted_address, set()).add(row["kind"])
            results[d.place_id] = AutocompletePrediction(
                place_id=d.place_id, description=d.formatted_address, main_text=d.name,
                secondary_text=d.formatted_address[len(d.name):].lstrip(", "), provider=d.provider)
            if len(results) == 7:
                break
        if kinds:
            for row in rows:
                result = results.get(row["id"])
                if result and len(kinds[result.description]) > 1:
                    result.secondary_text = f"{row['kind'].capitalize()} · {result.secondary_text}"
        return list(results.values())


def details(place_id: str) -> LocationDetails | None:
    with closing(_connection()) as db:
        if re.fullmatch(r"pin_[1-9][0-9]{5}(?:_osm_n[0-9]+)?", place_id):
            rows = _postal_rows(db, place_id.split("_")[1])
            if place_id.count("_") == 1:
                # A bare legacy link cannot tell us which locality was intended.
                row = rows[0] if len(rows) == 1 else None
            else:
                row = next((r for r in rows if r["id"] == place_id), None)
        else:
            row = db.execute("SELECT * FROM locations WHERE id=?", (place_id,)).fetchone()
        return _detail(row) if row else None


def selected_postal_area(name: str, place_id: str | None, lat: float | None, lng: float | None) -> LocationDetails | None:
    """Resolve indexed centres, preserving coordinates for a selected online postal feature."""
    remote = re.fullmatch(r"(photon|google)_pin_([1-9][0-9]{5})_.+", place_id or "")
    if remote and lat is not None and lng is not None:
        source, pin = remote.groups()
        # Keep only the postal context, never a provider-specific ID or business address.
        label = name.strip() if source == "photon" and pin not in name else "Postal area"
        return LocationDetails(place_id=f"postal_{pin}", name=label, postal_code=pin,
                               formatted_address=f"{label}, {pin}", lat=lat, lng=lng,
                               approximate_postal=True, provider=f"{source} · approximate postal centre")
    if place_id and place_id.startswith(("pin_", "post_")):
        area = details(place_id)
        if not area or not area.approximate_postal:
            raise ValueError("Postal selection no longer available")
        return area
    if place_id:
        raise ValueError("Unrecognised postal selection")
    bare = re.fullmatch(r"(?:PIN\s*)?([1-9][0-9]{5})", name.strip(), re.IGNORECASE)
    if bare:
        area = details("pin_" + bare.group(1))
        if not area:
            raise ValueError("Select a postal locality before continuing")
        return area
    return None


def district_places(district: str) -> list[LocationDetails]:
    with closing(_connection()) as db:
        rows = db.execute("""SELECT * FROM locations WHERE district=? COLLATE NOCASE
                             AND priority < 8 ORDER BY priority, name, id LIMIT 6""", (district,))
        return [_detail(row) for row in rows]
