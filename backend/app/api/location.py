import asyncio
import re
import sqlite3

import httpx
from backend.app.providers import local_search
from fastapi import APIRouter, HTTPException, Query
from backend.app.providers.geocoding import GoogleGeocodingProvider, PhotonGeocodingProvider
from backend.app.schemas.location import AutocompletePrediction, LocationDetails
from backend.app.config import settings

router = APIRouter(prefix="/location", tags=["Location"])

google_geocoder = GoogleGeocodingProvider()
photon_geocoder = PhotonGeocodingProvider()

@router.get("/autocomplete", response_model=list[AutocompletePrediction])
async def autocomplete(
    query: str = Query(..., min_length=2, max_length=100, description="Search query string"),
    session_token: str | None = Query(None, description="Optional Google session token")
):
    term = query.strip()
    pin = re.fullmatch(r"PIN\s*([1-9][0-9]{5})", term, re.IGNORECASE)
    if pin:
        term = pin.group(1)
    if len(term) < 2 or (term.isdecimal() and not re.fullmatch("[1-9][0-9]{5}", term)):
        return []
    try:
        results = await asyncio.to_thread(local_search.autocomplete, term)
        if results:
            return results
    except sqlite3.Error:
        pass  # A missing local file must not disable working online sources.

    providers = [google_geocoder, photon_geocoder] if settings.GOOGLE_MAPS_SERVER_KEY else [photon_geocoder]
    timed_out = False
    failed = False
    for provider in providers:
        try:
            results = await asyncio.wait_for(provider.autocomplete(term, session_token), timeout=4)
            if results:
                return results
        except (asyncio.TimeoutError, httpx.TimeoutException):
            timed_out = True
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            failed = True
    if timed_out:
        raise HTTPException(504, "Location lookup timed out.")
    if failed:
        raise HTTPException(503, "Location providers temporarily unavailable.")
    return []

@router.get("/district", response_model=list[LocationDetails])
def district_places(district: str = Query(..., min_length=1, max_length=100)):
    try:
        return local_search.district_places(district)
    except sqlite3.Error:
        raise HTTPException(503, "District search is unavailable.") from None


@router.get("/details", response_model=LocationDetails)
async def get_details(
    place_id: str = Query(..., description="Place ID or coordinate identifier"),
    session_token: str | None = Query(None, description="Optional Google session token")
):
    if place_id.startswith(("osm_n", "post_", "pin_")):
        try:
            details = await asyncio.to_thread(local_search.details, place_id)
        except sqlite3.Error:
            raise HTTPException(503, "Local search is unavailable.") from None
    elif settings.GOOGLE_MAPS_SERVER_KEY and not place_id.startswith(("photon_", "coords_")):
        details = await google_geocoder.get_details(place_id, session_token)
    else:
        details = await photon_geocoder.get_details(place_id, session_token)
    if details:
        return details

    raise HTTPException(status_code=404, detail="Location details not found for the requested place ID.")

@router.get("/reverse", response_model=LocationDetails)
async def reverse_geocode(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0)
):
    if settings.GOOGLE_MAPS_SERVER_KEY:
        details = await google_geocoder.reverse_geocode(lat, lng)
        if details:
            return details

    details = await photon_geocoder.reverse_geocode(lat, lng)
    if details:
        return details

    raise HTTPException(status_code=404, detail="Unable to resolve coordinates to an address.")
