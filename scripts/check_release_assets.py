"""Validate packaged, read-only reference files without loading application settings."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
FONT_STYLES = {
    "NotoSans": ("Regular", "Italic", "Bold", "BoldItalic"),
    "NotoSansMono": ("Regular", "Bold"),
    "NotoSerif": ("Regular", "Bold"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_assets(root=ROOT):
    backend = root / "backend"
    data = backend / "data"
    fonts = backend / "app" / "assets" / "fonts"
    require((backend / "migrations" / "001_initial_schema.sql").stat().st_size > 0,
            "Missing initial schema")
    require((backend / "migrations" / "002_google_oauth.sql").stat().st_size > 0,
            "Missing Google account migration")
    require((backend / "migrations" / "003_shortlist.sql").stat().st_size > 0,
            "Missing shortlist migration")
    from reportlab.pdfbase.ttfonts import TTFont
    for family, styles in FONT_STYLES.items():
        for style in styles:
            name = f"{family}-{style}"
            font = TTFont(name, str(fonts / f"{name}.ttf"), validate=1)
            require(bool(font.face.charToGlyph), f"Unreadable font {name}")

    def load(name):
        return json.loads((data / name).read_text(encoding="utf-8"))

    features = load("telangana_districts.geojson")["features"]
    require(len(features) == 33 and all(
        f["geometry"]["type"] in ("Polygon", "MultiPolygon") and f["geometry"]["coordinates"]
        for f in features
    ), "Incomplete district boundaries")
    for year, suffix, records in ((2022, "", "ocs_mandals"), (2024, "_2024", "assessment_units")):
        water = load(f"telangana_water_resources{suffix}.json")
        require(str(year) in water["metadata"]["reporting_period"] and
                len(water["districts"]) == len(features) and water[records],
                f"Incomplete groundwater assessment for {year}")

    search = (data / "india_search.db").resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(search, uri=True)) as db:
        require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "Invalid search index")
        for table in ("aliases", "postal_points", "locations", "metadata"):
            require(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(), "Missing search data")
    uri = (data / "telangana_places.db").resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "Invalid places database")
        count = db.execute("SELECT COUNT(*) FROM osm_places").fetchone()[0]
        indexed = db.execute("SELECT COUNT(*) FROM osm_places_rtree").fetchone()[0]
        require(count > 0 and count == indexed, "Incomplete spatial index")
        require(not db.execute("""
            SELECT 1 FROM osm_places p LEFT JOIN osm_places_rtree r ON r.id_int = p.rowid
            WHERE r.id_int IS NULL OR p.lat NOT BETWEEN r.min_lat AND r.max_lat
               OR p.lng NOT BETWEEN r.min_lng AND r.max_lng LIMIT 1
        """).fetchone(), "Spatial index does not match place coordinates")
        require(db.execute("SELECT 1 FROM dataset_metadata WHERE key = 'dataset_timestamp' AND value <> ''").fetchone(),
                "Missing spatial extract date")


if __name__ == "__main__":
    check_assets()
    print("[PASS] Report fonts, schema, district polygons, groundwater years and places index")
