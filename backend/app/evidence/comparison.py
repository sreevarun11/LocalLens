from typing import Literal
from pydantic import BaseModel, Field
from backend.app.schemas.base import ModuleResult, DataSourceInfo, Coverage
from backend.app.schemas.location import PlacesData
from backend.app.schemas.modules import AirQualityData, WaterQualityData, CrimeData, CommuteData
from backend.app.evidence.coverage import place_metrics, surveyed, usable
from backend.app.evidence.personalization import PriorityKey

ComparabilityStatus = Literal["comparable", "partly_comparable", "not_comparable"]

class ComparisonRow(BaseModel):
    category: str
    priority: PriorityKey | str
    metric: str
    label: str
    val_a: str | int | float | None = None
    val_b: str | int | float | None = None
    unit: str | None = None
    comparability: ComparabilityStatus
    comparability_reason: str | None = None
    difference_statement: str | None = None
    source_a: str
    source_b: str
    caveat: str | None = None

class LocalityComparisonSummary(BaseModel):
    locality_a_name: str
    locality_b_name: str
    radius_m: int = 1500
    key_differences: list[str]
    data_gaps: list[str]
    coverage_differences: list[str]
    rows: list[ComparisonRow]

class ComparisonEngine:
    @staticmethod
    def compare_localities(
        loc_a_name: str,
        loc_b_name: str,
        places_a: ModuleResult[PlacesData] | None,
        places_b: ModuleResult[PlacesData] | None,
        env_a: ModuleResult[AirQualityData] | None,
        env_b: ModuleResult[AirQualityData] | None,
        water_a: ModuleResult[WaterQualityData] | None,
        water_b: ModuleResult[WaterQualityData] | None,
        crime_a: ModuleResult[CrimeData] | None,
        crime_b: ModuleResult[CrimeData] | None,
        priorities: list[PriorityKey] | None = None,
        radius_m: int = 1500
    ) -> LocalityComparisonSummary:
        rows: list[ComparisonRow] = []
        key_differences: list[str] = []
        data_gaps: list[str] = []
        coverage_diffs: list[str] = []

        active_priorities = priorities or [
            "education", "healthcare", "transport", "daily_life", "parks", "environment"
        ]

        # 1. Compare Places Categories
        cat_labels = {
            "education": "Schools & Education",
            "healthcare": "Healthcare Facilities",
            "transport": "Public Transit & Stops",
            "daily_life": "Daily Essentials & Groceries",
            "lifestyle": "Cafes & Lifestyle",
            "parks": "Parks & Green Spaces",
            "safety_infrastructure": "Emergency & Safety Infrastructure"
        }

        source_a_name = places_a.sources[0].name if (places_a and places_a.sources) else "Unknown"
        source_b_name = places_b.sources[0].name if (places_b and places_b.sources) else "Unknown"
        same_source = (source_a_name == source_b_name) and (source_a_name != "Unknown")

        # OSM completeness caveat
        is_osm = "OpenStreetMap" in source_a_name or "OpenStreetMap" in source_b_name
        osm_caveat = "Map-data completeness varies by area; a lower count may reflect fewer mapped features." if is_osm else None

        for prio in active_priorities:
            if prio in cat_labels:
                nearest_a, count_a, cap_a = place_metrics(places_a, prio)
                nearest_b, count_b, cap_b = place_metrics(places_b, prio)

                # Evaluate Comparability
                comp_status: ComparabilityStatus = "comparable"
                comp_reason: str | None = None
                if count_a is None or count_b is None:
                    comp_status = "not_comparable"
                    comp_reason = "Search coverage is incomplete for this category."
                elif (not same_source or places_a.source_updated_at != places_b.source_updated_at
                      or places_a.data.radius_m != radius_m or places_b.data.radius_m != radius_m):
                    comp_status = "not_comparable"
                    comp_reason = "Different data sources, survey radii or map dates."
                elif cap_a or cap_b:
                    comp_status = "partly_comparable"
                    comp_reason = "Provider result cap reached on one or both sides; counts represent lower bounds."

                # Nearest Distance Row
                diff_dist = None
                if comp_status != "comparable":
                    diff_dist = None
                elif nearest_a is not None and nearest_b is not None:
                    if abs(nearest_a - nearest_b) >= 200:
                        if nearest_a < nearest_b:
                            diff_dist = f"{loc_a_name} has a facility within {nearest_a}m; {loc_b_name}'s nearest listed is {nearest_b}m."
                        else:
                            diff_dist = f"{loc_b_name} has a facility within {nearest_b}m; {loc_a_name}'s nearest listed is {nearest_a}m."
                        key_differences.append(diff_dist)
                    else:
                        diff_dist = f"Similar proximity: {nearest_a}m in {loc_a_name} vs {nearest_b}m in {loc_b_name}."
                elif (nearest_a is None and count_a) or (nearest_b is None and count_b):
                    diff_dist = None
                elif nearest_a is not None and nearest_b is None:
                    diff_dist = f"{loc_a_name} has a facility within {nearest_a}m; no listing found in {loc_b_name} within search radius."
                    key_differences.append(diff_dist)
                elif nearest_a is None and nearest_b is not None:
                    diff_dist = f"{loc_b_name} has a facility within {nearest_b}m; no listing found in {loc_a_name} within search radius."
                    key_differences.append(diff_dist)
                else:
                    diff_dist = "No listings found in either locality within search radius."

                rows.append(ComparisonRow(
                    category=prio,
                    priority=prio,
                    metric="nearest_distance_m",
                    label=f"{cat_labels[prio]} (Nearest Distance)",
                    val_a=nearest_a,
                    val_b=nearest_b,
                    unit="meters",
                    comparability=comp_status,
                    comparability_reason=comp_reason,
                    difference_statement=diff_dist,
                    source_a=source_a_name,
                    source_b=source_b_name,
                    caveat=osm_caveat
                ))

                # Count within radius row
                diff_count = None
                val_a_display = f"≥ {count_a}" if cap_a and count_a is not None else count_a
                val_b_display = f"≥ {count_b}" if cap_b and count_b is not None else count_b
                if comp_status == "partly_comparable":
                    diff_count = "One or both searches reached the provider result limit. Counts are lower bounds where marked."
                elif comp_status == "comparable" and count_a != count_b:
                    diff_count = f"{count_a} listings identified in {loc_a_name} vs {count_b} in {loc_b_name}."

                radius_km_str = f"{radius_m / 1000:g} km" if radius_m >= 1000 else f"{radius_m} m"
                rows.append(ComparisonRow(
                    category=prio,
                    priority=prio,
                    metric="count_within_radius",
                    label=f"{cat_labels[prio]} (Count in {radius_km_str})",
                    val_a=val_a_display,
                    val_b=val_b_display,
                    unit="listings",
                    comparability=comp_status,
                    comparability_reason=comp_reason,
                    difference_statement=diff_count,
                    source_a=source_a_name,
                    source_b=source_b_name,
                    caveat=osm_caveat
                ))

        def source(result):
            return result.sources[0].name if result and result.sources else "Unknown"

        def metric(category, key, label, a, b, left, right, caveat, unit=None, aligned=True):
            both = a is not None and b is not None
            comparable = both and aligned and source(left) == source(right) != "Unknown"
            if not both:
                missing = [name for name, value in ((loc_a_name, a), (loc_b_name, b)) if value is None]
                data_gaps.append(f"{label} unavailable for {', '.join(missing)}.")
            rows.append(ComparisonRow(
                category=category, priority=category, metric=key, label=label,
                val_a=a, val_b=b, unit=unit, source_a=source(left), source_b=source(right),
                comparability="comparable" if comparable else "not_comparable",
                comparability_reason=None if comparable else "Missing data or different sources, periods or geographic levels.",
                caveat=caveat,
            ))
            return comparable

        aqi_a = env_a.data.aqi if usable(env_a) else None
        aqi_b = env_b.data.aqi if usable(env_b) else None
        aligned = bool(usable(env_a) and usable(env_b) and env_a.provenance_kind == env_b.provenance_kind
                       and env_a.data.aqi_scale == env_b.data.aqi_scale == "US AQI"
                       and env_a.measured_at is not None and env_a.measured_at == env_b.measured_at
                       and env_a.data.model_grid_resolution_km == env_b.data.model_grid_resolution_km)
        if metric("environment", "aqi", "Ambient Air Quality (US AQI)", aqi_a, aqi_b, env_a, env_b,
                  "Regional model grids and monitoring stations cannot resolve building conditions.", "US AQI", aligned):
            if abs(aqi_a - aqi_b) >= 10:
                key_differences.append(f"US AQI in {loc_a_name} is {aqi_a} and in {loc_b_name} is {aqi_b}.")

        def groundwater(result):
            if usable(result) and result.data.assessment_category:
                w = result.data
                return f"{w.assessment_category} ({w.data_level}, {w.category_year or 'year unavailable'})"

        if water_a or water_b:
            aligned = bool(usable(water_a) and usable(water_b) and water_a.data.category_year
                           and water_a.data.category_year == water_b.data.category_year
                           and water_a.data.data_level == water_b.data.data_level)
            metric("water", "assessment_category", "Groundwater classification", groundwater(water_a),
                   groundwater(water_b), water_a, water_b, "Regional extraction pressure does not establish potability.",
                   aligned=aligned)
        if crime_a or crime_b:
            def nearest_facility(result):
                if usable(result):
                    return min((f.distance_m for f in getattr(result.data, "nearby_facilities", [])), default=None)
            metric("safety_infrastructure", "nearest_emergency_m", "Nearest mapped emergency facility",
                   nearest_facility(crime_a), nearest_facility(crime_b), crime_a, crime_b,
                   "Facility proximity cannot establish incident rates or response times.", "meters",
                   aligned=bool(usable(crime_a) and usable(crime_b)
                                and crime_a.coverage.radius_m == crime_b.coverage.radius_m == radius_m
                                and crime_a.source_updated_at == crime_b.source_updated_at
                                and not crime_a.coverage.result_cap_reached and not crime_b.coverage.result_cap_reached))

        data_gaps.extend(["Building-level drinking water quality requires on-site verification.",
                          "Locality-level crime statistics are unavailable from the integrated sources."])
        for name, result in ((loc_a_name, places_a), (loc_b_name, places_b)):
            if not surveyed(result):
                data_gaps.append(f"Map search unavailable for {name}.")
                continue
            count = result.coverage.result_count
            if count is not None:
                qualifier = "at least " if result.coverage.result_cap_reached and not result.data.counts_complete else ""
                coverage_diffs.append(f"{name} returned {qualifier}{count} mapped listings from {source(result)}.")

        return LocalityComparisonSummary(
            locality_a_name=loc_a_name,
            locality_b_name=loc_b_name,
            radius_m=radius_m,
            key_differences=key_differences,
            data_gaps=data_gaps,
            coverage_differences=coverage_diffs,
            rows=rows
        )
