# Locality and PIN search

Search reads a separate immutable SQLite index. It does not write to the amenities R*Tree or the application database. A successful lookup returns the source alongside each option. No result falls through to configured Google Places and then Photon. A failed lookup returns an outage or timeout error. Only successful empty lookups display a no-match message.

## Rebuilding the public data

1. In a data preparation environment use Python 3.11 or later with `requirements-data.txt`. Keep raw inputs in the ignored `backend/data/tmp` directory. Use the [Telangana OSM extract](https://download.openstreetmap.fr/extracts/asia/india/telangana.osm.pbf) as `telangana.osm.pbf` and the [GeoNames India postal archive](https://download.geonames.org/export/zip/IN.zip) as `IN.zip`. Keep `backend/data/telangana_districts.geojson` alongside the packaged datasets.
2. From the repository root run `python -B scripts/build_search_index.py` with the preview stopped. The builder records both source SHA-256 digests in the index metadata, checks the temporary index and replaces only `backend/data/india_search.db`. Review changed counts and search results before distribution.
3. If boundaries change, also run `node scripts/build_atlas.mjs`. It projects the original district rings to a common scale at the state's middle latitude, then writes the overview paths and static SVG. Validate 33 distinct districts and inspect all changes.
4. Run `python -B -m scripts.check_release_assets` and the isolated `tests.test_atlas_search` suite. Keep online provider checks separate. Confirm that updated address data still resolves to the correct district and postal area.

## Reading results

For a PIN with several indexed localities, select the intended result with a click or the arrow keys and Enter. Links containing only that PIN require a choice. The search list distinguishes same-name features such as a suburb and a neighbourhood using their mapped type. Reports keep the selected centre in their private snapshot.

Locality coordinates are named [OpenStreetMap](https://www.openstreetmap.org/copyright) nodes. The index includes aliases and alternate spellings. A postal code may cover several places. Where enough independent OSM postcode observations cluster together, the search can match a GeoNames postal name to a nearby OSM place. The postcode cluster is only a check on locality matches, including alternate endings such as -palli and -pally. A tagged business or house is never used as the centre. If no place matches, search uses consistent postal directory records or falls back to online postal features. All PIN centres are approximate. No point describes the boundaries of a PIN or the entrance to a property.

Keep attribution to OpenStreetMap contributors and [GeoNames](https://www.geonames.org/export/zip/) visible. Review attribution, licence and redistribution requirements for the specific extracts before release. Do not mix optional live-only Google place details into the index or private report evidence.
