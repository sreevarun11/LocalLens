"""Rebuild the independent, read-only locality and postal index from source archives."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from statistics import median
from collections import defaultdict
from math import hypot
import tempfile
import unicodedata
import zipfile

import osmium
from shapely import Point, STRtree
from shapely.geometry import shape

DATA = Path(__file__).resolve().parents[1] / "backend" / "data"
PLACES = ("city", "town", "suburb", "quarter", "neighbourhood", "locality", "village", "hamlet")


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if c.isalnum())


def build():
    features = json.loads((DATA / "telangana_districts.geojson").read_text(encoding="utf-8"))["features"]
    tree = STRtree([shape(f["geometry"]) for f in features])
    pbf = DATA / "tmp/telangana.osm.pbf"
    postal = DATA / "tmp/IN.zip"
    with tempfile.TemporaryDirectory(dir=DATA / "tmp") as tmp:
        target = Path(tmp) / "india_search.db"
        db = sqlite3.connect(target)
        try:
            db.executescript("""
                CREATE TABLE locations(id TEXT PRIMARY KEY, name TEXT, district TEXT, state TEXT,
                    lat REAL, lng REAL, kind TEXT, priority INTEGER, pin TEXT, accuracy INTEGER);
                CREATE TABLE aliases(term TEXT, ref TEXT);
                CREATE TABLE metadata(source TEXT, sha256 TEXT);
            """)
            for path in (postal, pbf):
                with path.open("rb") as stream:
                    db.execute("INSERT INTO metadata VALUES (?, ?)", (path.name, hashlib.file_digest(stream, "sha256").hexdigest()))
            def add(row, names):
                db.execute("INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?,?)", row)
                db.executemany("INSERT INTO aliases VALUES (?,?)", [
                    (term, row[0]) for term in sorted({normalize(name) for name in names if name}) if term
                ])

            points = defaultdict(list)
            nodes = osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(osmium.filter.KeyFilter("place", "addr:postcode"))
            for n in nodes:
                pin = n.tags.get("addr:postcode", "")
                if n.location.valid() and re.fullmatch("[1-9][0-9]{5}", pin):
                    points[pin].append((n.location.lat, n.location.lon))
                kind = n.tags.get("place")
                name = n.tags.get("name:en") or n.tags.get("name")
                if not name or kind not in PLACES or not n.location.valid():
                    continue
                lat, lon = n.location.lat, n.location.lon
                matches = tree.query(Point(lon, lat), predicate="intersects")
                if not len(matches):
                    continue
                district = features[min(matches)]["properties"]["district"]
                pin = n.tags.get("addr:postcode", "")
                aliases = [name] + [alias for tag in ("name", "name:te", "alt_name", "short_name", "official_name")
                                    for alias in n.tags.get(tag, "").split(";")]
                add((f"osm_n{n.id}", name, district, "Telangana", lat, lon, kind, PLACES.index(kind),
                     pin if re.fullmatch("[1-9][0-9]{5}", pin) else None, None), aliases)

            db.execute("CREATE TABLE postal_points(pin TEXT PRIMARY KEY, lat REAL, lng REAL, district TEXT)")
            for pin, positions in points.items():
                if len(set(positions)) < 3:
                    continue
                x, y = map(median, zip(*positions))
                # An actual tagged point near the cluster centre, never an invented address.
                nearby = [p for p in positions if hypot(p[0]-x, p[1]-y) < 0.05]
                if len(set(nearby)) < 3 or len(nearby) <= len(positions) / 2:
                    continue
                lat, lon = min(nearby, key=lambda p: hypot(p[0]-x, p[1]-y))
                matches = tree.query(Point(lon, lat), predicate="intersects")
                if len(matches):
                    district = features[min(matches)]["properties"]["district"]
                    db.execute("INSERT INTO postal_points VALUES (?,?,?,?)", (pin, lat, lon, district))
            with zipfile.ZipFile(postal) as archive, archive.open("IN.txt") as raw:
                seen = set()
                for fields in csv.reader(io.TextIOWrapper(raw, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE):
                    country, pin, name, state, _, district, _, _, _, lat, lon, accuracy = fields
                    if country != "IN" or not re.fullmatch("[1-9][0-9]{5}", pin) or not name or not lat or not lon:
                        continue
                    lat, lon = float(lat), float(lon)
                    if not (6 <= lat <= 38 and 68 <= lon <= 98):
                        continue
                    identity = "\t".join(fields)
                    if identity in seen:
                        continue
                    seen.add(identity)
                    ref = "post_" + hashlib.sha256(identity.encode()).hexdigest()[:24]
                    add((ref, name, district, state, lat, lon, "postal area", 8, pin, int(accuracy or 0)), [])
            db.executescript("""
                CREATE INDEX alias_prefix ON aliases(term, ref);
                CREATE INDEX postcode ON locations(pin);
            """)
            counts = db.execute("SELECT SUM(kind != 'postal area'), COUNT(DISTINCT pin) FROM locations").fetchone()
            if min(counts) < 1000 or db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Incomplete search data")
            db.commit()
        finally:
            db.close()
        target.replace(DATA / "india_search.db")
        print("OSM places and distinct PIN codes:", *counts)


if __name__ == "__main__":
    build()
