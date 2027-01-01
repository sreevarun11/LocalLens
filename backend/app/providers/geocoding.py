import httpx
import logging
from typing import Literal
from backend.app.providers.base import GeocodingProvider, StoragePolicy
from backend.app.schemas.location import AutocompletePrediction, LocationDetails
from backend.app.config import settings

logger = logging.getLogger(__name__)

class GoogleGeocodingProvider(GeocodingProvider):
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or settings.GOOGLE_MAPS_SERVER_KEY

    @property
    def name(self) -> str:
        return "Google Maps Platform"

    @property
    def license(self) -> str:
        return "Google Maps Platform Terms of Service"

    @property
    def attribution_url(self) -> str:
        return "https://cloud.google.com/maps-platform/terms"

    @property
    def storage_policy(self) -> StoragePolicy:
        return "live_only"

    @property
    def max_results(self) -> int:
        return 5

    @property
    def capabilities(self) -> list[str]:
        return ["autocomplete", "details", "reverse_geocode"]

    async def autocomplete(self, query: str, session_token: str | None = None) -> list[AutocompletePrediction]:
        if not self.api_key:
            return []
        
        url = "https://maps.googleapis.com/maps/api/place/autocomplete/json"
        params = {
            "input": query,
            "components": "country:in",
            "key": self.api_key,
            "language": "en"
        }
        if session_token:
            params["sessiontoken"] = session_token
            
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("status") not in ("OK", "ZERO_RESULTS") or not isinstance(data.get("predictions"), list):
                        raise ValueError("Invalid autocomplete response")
                    preds = []
                    for item in data.get("predictions", []):
                        if query.isdecimal() and ("postal_code" not in item.get("types", [])
                                                  or query not in item.get("description", "")):
                            continue
                        struct = item.get("structured_formatting", {})
                        preds.append(AutocompletePrediction(
                            place_id=(f"google_pin_{query}_{item['place_id']}" if query.isdecimal()
                                      else item.get("place_id")),
                            description=item.get("description", ""),
                            main_text=struct.get("main_text", item.get("description", "")),
                            secondary_text=struct.get("secondary_text"),
                            provider=self.name
                        ))
                    return sorted(preds, key=lambda p: "telangana" not in p.description.casefold())
                raise ValueError("Google search unavailable")
        except (KeyError, AttributeError, TypeError) as exc:
            raise ValueError("Invalid autocomplete response") from exc

    async def get_details(self, place_id: str, session_token: str | None = None) -> LocationDetails | None:
        if not self.api_key:
            return None
        original_id = place_id
        selected_pin = None
        if place_id.startswith("google_pin_"):
            parts = place_id.split("_", 3)
            if len(parts) != 4 or len(parts[2]) != 6 or not parts[2].isdecimal():
                return None
            _, _, selected_pin, place_id = parts
            
        url = "https://maps.googleapis.com/maps/api/place/details/json"
        params = {
            "place_id": place_id,
            "fields": "place_id,name,formatted_address,geometry,address_components",
            "key": self.api_key
        }
        if session_token:
            params["sessiontoken"] = session_token
            
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params)
                if resp.status_code == 200:
                    result = resp.json().get("result", {})
                    loc = result.get("geometry", {}).get("location", {})
                    lat = loc.get("lat")
                    lng = loc.get("lng")
                    if lat is None or lng is None:
                        return None
                        
                    # Extract address components
                    locality, city, state, country, postal = None, None, None, None, None
                    for comp in result.get("address_components", []):
                        types = comp.get("types", [])
                        if "sublocality" in types or "neighborhood" in types:
                            locality = comp.get("long_name")
                        elif "locality" in types:
                            city = comp.get("long_name")
                        elif "administrative_area_level_1" in types:
                            state = comp.get("long_name")
                        elif "country" in types:
                            country = comp.get("long_name")
                        elif "postal_code" in types:
                            postal = comp.get("long_name")
                            
                    if selected_pin and selected_pin != postal:
                        return None
                    return LocationDetails(
                        place_id=original_id,
                        formatted_address=result.get("formatted_address", result.get("name", "")),
                        approximate_postal=bool(selected_pin),
                        name=(locality or city or f"PIN {selected_pin}") if selected_pin else result.get("name", ""),
                        lat=lat,
                        lng=lng,
                        locality=locality,
                        city=city,
                        state=state,
                        country=country,
                        postal_code=postal,
                        provider=f"{self.name} · approximate postal centre" if selected_pin else self.name
                    )
        except Exception as e:
            logger.error(f"Google place details error ({type(e).__name__})")
        return None

    async def reverse_geocode(self, lat: float, lng: float) -> LocationDetails | None:
        if not self.api_key:
            return None
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        params = {"latlng": f"{lat},{lng}", "key": self.api_key}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params)
                if resp.status_code == 200:
                    results = resp.json().get("results", [])
                    if results:
                        first = results[0]
                        return LocationDetails(
                            place_id=first.get("place_id", f"coords_{lat}_{lng}"),
                            formatted_address=first.get("formatted_address", f"{lat:.4f}, {lng:.4f}"),
                            name=first.get("formatted_address", "").split(",")[0],
                            lat=lat,
                            lng=lng,
                            provider=self.name
                        )
        except Exception as e:
            logger.error(f"Google reverse geocode error ({type(e).__name__})")
        return None


class PhotonGeocodingProvider(GeocodingProvider):
    """
    Fallback open geocoding provider based on Komoot Photon / OpenStreetMap.
    Used when Google API key is not configured or as secondary fallback.
    """
    @property
    def name(self) -> str:
        return "Photon (OpenStreetMap contributors)"

    @property
    def license(self) -> str:
        return "ODbL 1.0"

    @property
    def attribution_url(self) -> str:
        return "https://photon.komoot.io/"

    @property
    def storage_policy(self) -> StoragePolicy:
        return "storable"

    @property
    def max_results(self) -> int:
        return 5

    @property
    def capabilities(self) -> list[str]:
        return ["autocomplete", "details", "reverse_geocode"]

    _HYD_BBOX = "78.20,17.20,78.70,17.65"
    _TELANGANA_BBOX = "77.24,15.80,81.35,19.92"
    _HYD_HINTS = ("hyderabad", "secunderabad", "cyberabad", "ranga reddy", "rangareddy", "medchal", "serilingampally", "kukatpally", "gachibowli")
    _PERIPHERAL_TERMS = ("tanda", "flyover", "highway", "road", "junction", "jn", "graveyard", "bus stop", "stop", "station", "cross", "phase")
    _LOCALITY_OSM_VALUES = {"city", "town", "suburb", "quarter", "neighbourhood", "village", "locality", "district", "borough"}

    @staticmethod
    def _in_bbox(lat: float | None, lon: float | None, min_lon: float, min_lat: float, max_lon: float, max_lat: float) -> bool:
        if lat is None or lon is None:
            return False
        return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon

    def _parse_photon_features(self, features: list[dict]) -> list[dict]:
        parsed = []
        for idx, feat in enumerate(features):
            if not isinstance(feat, dict):
                continue
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates")
            if not isinstance(coords, list) or len(coords) < 2:
                continue
            lon, lat = coords[:2]
            if not all(type(v) in (int, float) for v in (lat, lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            if str(props.get("countrycode", "IN")).upper() != "IN":
                continue
            name = props.get("name") or props.get("district") or props.get("city") or props.get("postcode")
            if not name:
                continue
            city = props.get("city") or props.get("state") or props.get("country", "")
            osm_id = str(props.get("osm_id", idx))
            desc_parts = [p for p in [name, props.get("district"), props.get("city"), props.get("state"), props.get("country"), props.get("postcode")] if p]
            desc = ", ".join(dict.fromkeys(desc_parts))

            if lat is not None and lon is not None:
                place_id = f"photon_{lat:.6f}_{lon:.6f}_{osm_id}"
            else:
                place_id = f"photon_{osm_id}"

            parsed.append({
                "pred": AutocompletePrediction(
                    place_id=place_id,
                    description=desc,
                    main_text=name,
                    secondary_text=city,
                    provider=self.name
                ),
                "lat": lat,
                "lon": lon,
                "osm_value": str(props.get("osm_value", "")).lower(),
                "osm_type": str(props.get("type", "")).lower(),
            })
        return parsed

    def _is_peripheral_match(self, item: dict, primary_lower: str) -> bool:
        main_lower = item["pred"].main_text.strip().lower()
        for term in self._PERIPHERAL_TERMS:
            if term in main_lower and term not in primary_lower:
                return True
        return False

    async def autocomplete(self, query: str, session_token: str | None = None) -> list[AutocompletePrediction]:
        url = "https://photon.komoot.io/api/"
        headers = {"User-Agent": "LocalLens/4.0 (contact: info@locallens.app)"}
        try:
            async with httpx.AsyncClient(timeout=3.5) as client:
                params = {"q": query, "limit": 12, "countrycode": "in"}
                resp = await client.get(url, params=params, headers=headers)
                if resp.status_code != 200:
                    raise ValueError("Photon search unavailable")
                features = resp.json().get("features")
                if not isinstance(features, list):
                    raise ValueError("Invalid feature collection")
                if query.isdecimal():
                    features = [
                        f for f in features if isinstance(f, dict)
                        and (props := f.get("properties"))
                        and str(props.get("postcode")) == query
                        and props.get("type") in {"postcode", "city", "locality", "district"}
                        and props.get("osm_key") not in {"amenity", "shop", "office", "tourism"}
                    ]
                candidates = self._parse_photon_features(features)
                if query.isdecimal():
                    for candidate in candidates:
                        pred = candidate["pred"]
                        pred.place_id = f"photon_pin_{query}_{pred.place_id}"
                        pred.provider = f"{self.name} · approximate postal centre"
                if features and not candidates:
                    raise ValueError("Invalid feature coordinates")
                candidates.sort(key=lambda c: "telangana" not in c["pred"].description.casefold())

                if "," in query:
                    parts = query.split(",", 1)
                    primary_token = parts[0].strip()
                    secondary_hint = parts[1].strip().lower()
                    primary_lower = primary_token.lower()

                    has_central_match = any(
                        c["pred"].main_text.strip().lower() == primary_lower and not self._is_peripheral_match(c, primary_lower)
                        for c in candidates
                    )
                    if len(primary_token) >= 2 and (len(candidates) < 3 or not has_central_match):
                        is_hyd_hint = any(h in secondary_hint for h in self._HYD_HINTS)
                        is_tg_hint = is_hyd_hint or "telangana" in secondary_hint or any(
                            self._in_bbox(c["lat"], c["lon"], 77.24, 15.80, 81.35, 19.92) for c in candidates
                        )
                        fb_params: dict[str, str | int] = {"q": primary_token, "limit": 5, "countrycode": "in"}
                        if is_hyd_hint or any(self._in_bbox(c["lat"], c["lon"], 78.20, 17.20, 78.70, 17.65) for c in candidates):
                            fb_params["bbox"] = self._HYD_BBOX
                        elif is_tg_hint:
                            fb_params["bbox"] = self._TELANGANA_BBOX
                        elif candidates and candidates[0]["lat"] is not None and candidates[0]["lon"] is not None:
                            fb_params["lat"] = candidates[0]["lat"]
                            fb_params["lon"] = candidates[0]["lon"]

                        fb_resp = await client.get(url, params=fb_params, headers=headers)
                        if fb_resp.status_code == 200:
                            candidates.extend(self._parse_photon_features(fb_resp.json().get("features", [])))

                        # Deduplicate by normalized name + rounded coordinates (~110m)
                        deduped: list[dict] = []
                        seen_keys: set[tuple] = set()
                        for item in candidates:
                            lat_r = round(item["lat"], 3) if item["lat"] is not None else None
                            lon_r = round(item["lon"], 3) if item["lon"] is not None else None
                            key = (item["pred"].main_text.strip().lower(), lat_r, lon_r)
                            if key in seen_keys:
                                continue
                            seen_keys.add(key)
                            deduped.append(item)

                        def _rank_key(item: dict) -> tuple:
                            main_lower = item["pred"].main_text.strip().lower()
                            exact = 0 if main_lower == primary_lower else (1 if main_lower.startswith(primary_lower) else 2)
                            periph = 1 if self._is_peripheral_match(item, primary_lower) else 0
                            is_loc_type = 0 if (item["osm_value"] in self._LOCALITY_OSM_VALUES or item["osm_type"] in self._LOCALITY_OSM_VALUES) else 1
                            in_hyd = 0 if self._in_bbox(item["lat"], item["lon"], 78.20, 17.20, 78.70, 17.65) else 1
                            return (periph, exact, is_loc_type, in_hyd)

                        deduped.sort(key=_rank_key)
                        candidates = deduped

                return [c["pred"] for c in candidates[:self.max_results]]
        except (KeyError, IndexError) as exc:
            raise ValueError("Invalid location response") from exc

    async def get_details(self, place_id: str, session_token: str | None = None) -> LocationDetails | None:
        if place_id.startswith("photon_pin_"):
            pin = place_id.split("_")[2]
            if len(pin) != 6 or not pin.isdecimal():
                return None
            # Use the chosen postal feature itself. Reverse lookup can return a business.
            match = next((p for p in await self.autocomplete(pin) if p.place_id == place_id), None)
            if not match:
                return None
            _, _, _, _, lat, lng, *_ = place_id.split("_")
            return LocationDetails(place_id=place_id, name=match.main_text, locality=match.main_text,
                                   formatted_address=match.description, lat=float(lat), lng=float(lng),
                                   postal_code=pin, approximate_postal=True, provider=match.provider)
        # 1. If place_id has embedded coords: "photon_{lat}_{lng}_{osm_id}" or "coords_{lat}_{lng}"
        if place_id.startswith("photon_") or place_id.startswith("coords_"):
            parts = place_id.split("_")
            if len(parts) >= 3:
                try:
                    lat, lng = float(parts[1]), float(parts[2])
                    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                        return None
                    rev = await self.reverse_geocode(lat, lng)
                    if rev:
                        return rev.model_copy(update={"place_id": place_id, "lat": lat, "lng": lng,
                                                      "latitude": lat, "longitude": lng})
                    return LocationDetails(
                        place_id=place_id,
                        formatted_address=f"{lat:.4f}, {lng:.4f}",
                        name=f"{lat:.4f}, {lng:.4f}",
                        lat=lat,
                        lng=lng,
                        provider=self.name
                    )
                except Exception as e:
                    logger.error(f"Error parsing coordinates from place identifier ({type(e).__name__})")

        # 2. Fallback: treat place_id as search query or lookup via Photon API
        cleaned = place_id.replace("photon_", "").replace("coords_", "").strip()
        if cleaned:
            try:
                url = "https://photon.komoot.io/api/"
                params = {"q": cleaned, "limit": 1}
                async with httpx.AsyncClient(timeout=6.0) as client:
                    headers = {"User-Agent": "LocalLens/4.0 (contact: info@locallens.app)"}
                    resp = await client.get(url, params=params, headers=headers)
                    if resp.status_code == 200:
                        data = resp.json()
                        features = data.get("features", [])
                        if features:
                            feat = features[0]
                            coords = feat.get("geometry", {}).get("coordinates", [])
                            if len(coords) >= 2:
                                lon, lat = coords[0], coords[1]
                                return await self.reverse_geocode(lat, lon)
            except Exception as e:
                logger.error(f"Photon get_details query fallback error ({type(e).__name__})")

        return None

    async def reverse_geocode(self, lat: float, lng: float) -> LocationDetails | None:
        url = "https://photon.komoot.io/reverse"
        params = {"lat": lat, "lon": lng}
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                headers = {"User-Agent": "LocalLens/4.0 (contact: info@locallens.app)"}
                resp = await client.get(url, params=params, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    features = data.get("features", [])
                    if features:
                        props = features[0].get("properties", {})
                        name = props.get("name") or props.get("district") or props.get("city") or f"{lat:.4f}, {lng:.4f}"
                        desc_parts = [p for p in [name, props.get("district"), props.get("city"), props.get("state"), props.get("country")] if p]
                        desc = ", ".join(desc_parts)
                        return LocationDetails(
                            place_id=f"coords_{lat}_{lng}",
                            formatted_address=desc,
                            name=name,
                            lat=lat,
                            lng=lng,
                            locality=props.get("district") or props.get("locality"),
                            city=props.get("city"),
                            state=props.get("state"),
                            country=props.get("country"),
                            postal_code=props.get("postcode"),
                            provider=self.name
                        )
        except Exception as e:
            logger.error(f"Photon reverse geocode error ({type(e).__name__})")
        return LocationDetails(
            place_id=f"coords_{lat}_{lng}",
            formatted_address=f"{lat:.4f}, {lng:.4f}",
            name=f"{lat:.4f}, {lng:.4f}",
            lat=lat,
            lng=lng,
            provider=self.name
        )
