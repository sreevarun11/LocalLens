"""Shared interpretation of completed map searches and incomplete provider responses."""
from backend.app.schemas.base import ModuleResult
from backend.app.schemas.location import PlacesData


def usable(result: ModuleResult | None) -> bool:
    return bool(result and result.data is not None and result.status in ("available", "limited"))


def surveyed(result: ModuleResult[PlacesData] | None, category: str | None = None) -> bool:
    if not result or not result.data or result.status == "error":
        return False
    data = result.data
    if category and data.surveyed_categories and category not in data.surveyed_categories:
        return False
    # Older clients label a completed, empty query "unavailable".
    return usable(result) or data.query_completed


def place_metrics(result: ModuleResult[PlacesData] | None, category: str):
    if not surveyed(result, category):
        return None, None, False
    data = result.data
    matches = [p for p in data.places if p.category == category or
               (category == "parks" and p.subcategory == "park")]
    nearest = data.nearest_by_category.get(category, min((p.distance_m for p in matches), default=None))
    capped = bool(data.cap_reached or result.coverage.result_cap_reached)
    lower_bound = capped and (not data.counts_complete or category not in data.counts_by_category)
    count = data.counts_by_category.get(category, len(matches))
    return nearest, (None if lower_bound and not count else count), lower_bound
