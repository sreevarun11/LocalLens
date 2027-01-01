import asyncio
import os
import hashlib
import base64
import json
from fastapi import Response
import uuid
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Any

from backend.app.config import DATA_DIR, settings
from backend.app.db.repository import InsufficientReportCredits, Repository
from backend.app.auth.dependencies import get_current_user, get_current_verified_user
from backend.app.reports.pdf_generator import generate_report_pdf
from backend.app.providers.places import OverpassPlacesProvider, TelanganaPlacesProvider
from backend.app.providers.local_search import selected_postal_area
from backend.app.providers.environment import OpenMeteoAirQualityProvider, TelanganaWaterQualityProvider
from backend.app.providers.safety import TelanganaSafetyProvider
from backend.app.evidence.builder import EvidenceBuilder
from backend.app.evidence.comparison import ComparisonEngine
from backend.app.evidence.personalization import PersonalizationEngine, DistancePreference
from backend.app.evidence.coverage import surveyed, place_metrics, usable
from backend.app.schemas.base import EvidenceItem

router = APIRouter(prefix="/api/reports", tags=["Decision Reports"])

REPORTS_DIR = str(DATA_DIR / "reports")
os.makedirs(REPORTS_DIR, exist_ok=True)
logger = logging.getLogger(__name__)

class PropertyContextInput(BaseModel):
    property_address: str | None = None
    floor_level: str | None = None
    unit_facing: str | None = None
    water_source_declared: str | None = None
    power_backup_declared: str | None = None
    rent_or_price: str | None = None
    user_notes: str | None = None

class GenerateReportRequest(BaseModel):
    locality_name: str
    postal_place_id: str | None = None
    comparison_postal_place_id: str | None = None
    exact_location: bool = False
    radius_m: int = Field(default=1500, ge=300, le=5000)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    distance_preferences: list[DistancePreference] = Field(default_factory=list)
    comparison_locality_name: str | None = None
    comparison_lat: float | None = Field(default=None, ge=-90, le=90)
    comparison_lng: float | None = Field(default=None, ge=-180, le=180)
    user_profile: str = "family"
    user_priorities: list[str] = Field(default_factory=lambda: ["education", "healthcare", "transport", "daily_life"])
    sections_included: list[str] = Field(default_factory=lambda: ["summary", "amenities", "environment", "checklist", "sources"])
    property_context: PropertyContextInput | None = None

@router.post("/generate")
async def generate_report(req: GenerateReportRequest, user: dict = Depends(get_current_verified_user)):
    """
    Server-side storable report generation.
    Enforces email verification, credit deduction, and non-proprietary data storage.
    """
    user_id = user["id"]
    
    # 1. Credit Check (unblock legacy unverified accounts when no SMTP email verification is enabled)
    credits_data = Repository.get_credits(user_id)
    if (
        not settings.EMAIL_VERIFICATION_ENABLED
        and not user.get("is_email_verified", True)
        and credits_data["credits_remaining"] == 0
        and credits_data["credits_used"] == 0
    ):
        Repository.verify_user_email(user_id)
        credits_data = Repository.get_credits(user_id)

    if credits_data["credits_remaining"] is None:
        raise HTTPException(503, "Credit balance unavailable. No report was generated.")
    if credits_data["credits_remaining"] <= 0:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="You have used all available report credits. Please purchase additional credits."
        )

    # Bind the label and all measurements to the same selected point. A street
    # address in property notes alone does not geocode the building.
    try:
        area = None if req.exact_location else selected_postal_area(req.locality_name, req.postal_place_id, req.lat, req.lng)
        second = (selected_postal_area(req.comparison_locality_name, req.comparison_postal_place_id,
                                       req.comparison_lat, req.comparison_lng)
                  if req.comparison_locality_name else None)
    except ValueError:
        raise HTTPException(422, "Please select the locality again before generating a report.") from None
    if area:
        req = req.model_copy(update={"locality_name": area.name, "lat": area.lat, "lng": area.lng})
    if second:
        req = req.model_copy(update={"comparison_locality_name": second.name,
                                     "comparison_lat": second.lat, "comparison_lng": second.lng})
    resolved_locality_name = f"{area.name} · {area.postal_code}" if area else req.locality_name.strip()
    comparison_label = (f"{second.name} · {second.postal_code}" if second else req.comparison_locality_name)
    postal_context = {
        key: item.model_dump() for key, item in (("primary", area), ("comparison", second)) if item
    }

    # 2. Server-side fetch of strictly storable data (Telangana Spatial DB / OSM Overpass + Open-Meteo + CGWB Telangana + Safety)
    overpass_provider = OverpassPlacesProvider()
    telangana_places = TelanganaPlacesProvider()
    env_provider = OpenMeteoAirQualityProvider()
    water_provider = TelanganaWaterQualityProvider()
    safety_provider = TelanganaSafetyProvider()

    # Route places queries through statewide local spatial database when in Telangana
    map_extract_date = None
    if telangana_places.is_point_in_telangana(req.lat, req.lng) and telangana_places.is_available():
        places_result = await telangana_places.get_nearby_places(req.lat, req.lng, radius_m=req.radius_m)
        map_extract_date = telangana_places.get_metadata().get("dataset_timestamp")
    else:
        places_result = await overpass_provider.get_nearby_places(req.lat, req.lng, radius_m=req.radius_m)

    env_result = await env_provider.get_air_quality(req.lat, req.lng)
    water_result = await water_provider.get_water_quality(req.lat, req.lng, locality=req.locality_name)
    safety_result = await safety_provider.get_safety_and_crime_data(req.lat, req.lng, radius_m=req.radius_m)

    # 3. Derive Evidence & Personalization
    locality_key = "report_target"
    evidence_items, gaps = EvidenceBuilder.build_evidence(
        locality_key=locality_key,
        places_res=places_result,
        env_res=env_result,
        water_res=water_result,
        crime_res=safety_result
    )

    findings_list, gap_callouts, verify_on_site = PersonalizationEngine.evaluate(
        evidence_items=evidence_items,
        gaps=gaps,
        profile=req.user_profile,  # type: ignore
        selected_priorities=req.user_priorities,  # type: ignore
        distance_preferences=req.distance_preferences
    )

    findings = [f.model_dump() for f in findings_list]
    checklist = [q.question for q in verify_on_site]

    # Amenity breakdown rows for PDF with honest status tracking & safety unification
    categories = ["healthcare", "education", "safety_infrastructure", "daily_life", "transport", "lifestyle"]
    if "parks" in req.user_priorities:
        categories.append("parks")
    categories.sort(key=lambda cat: req.user_priorities.index(cat) if cat in req.user_priorities else len(req.user_priorities))
    counts = {}
    safety_facilities = safety_result.data.nearby_facilities if usable(safety_result) else []

    amenity_rows = []
    for cat in categories:
        nearest_m, cat_count, lower_bound = place_metrics(places_result, cat)
        nearest_name = next((p.name for p in places_result.data.places
                             if (p.category == cat or (cat == "parks" and p.subcategory == "park"))
                             and p.distance_m == nearest_m), None) if surveyed(places_result) else None
        if cat == "safety_infrastructure" and safety_facilities:
            nearest = min(safety_facilities, key=lambda f: f.distance_m)
            nearest_m, nearest_name = nearest.distance_m, nearest.name
            cat_count, lower_bound = len(safety_facilities), bool(safety_result.coverage.result_cap_reached)
        row_status = ("error" if places_result.status == "error" else "unavailable") if cat_count is None else (
            "limited" if lower_bound or cat_count == 0 else "available"
        )
        counts[cat] = cat_count
        amenity_rows.append({
            "category": cat,
            "count": cat_count,
            "lower_bound": lower_bound,
            "nearest_m": nearest_m,
            "nearest_name": nearest_name,
            "status": row_status
        })

    env_data = env_result.data.model_dump() if usable(env_result) else None
    if env_data and env_result.measured_at:
        env_data["measured_at"] = env_result.measured_at.isoformat(timespec="minutes")
    water_data = water_result.data.model_dump() if usable(water_result) else None
    safety_data = safety_result.data.model_dump() if usable(safety_result) else None

    # Fetch real comparison locality metrics when comparison coordinates are supplied
    comparison_data: dict[str, Any] | None = None
    if req.comparison_locality_name and req.comparison_lat is not None and req.comparison_lng is not None:
        if telangana_places.is_point_in_telangana(req.comparison_lat, req.comparison_lng) and telangana_places.is_available():
            comp_places_coro = telangana_places.get_nearby_places(req.comparison_lat, req.comparison_lng, radius_m=req.radius_m)
        else:
            comp_places_coro = overpass_provider.get_nearby_places(req.comparison_lat, req.comparison_lng, radius_m=req.radius_m)

        comp_results = await asyncio.gather(
            comp_places_coro,
            env_provider.get_air_quality(req.comparison_lat, req.comparison_lng),
            water_provider.get_water_quality(req.comparison_lat, req.comparison_lng, locality=req.comparison_locality_name),
            safety_provider.get_safety_and_crime_data(req.comparison_lat, req.comparison_lng, radius_m=req.radius_m),
            return_exceptions=True
        )
        comp_places = comp_results[0] if not isinstance(comp_results[0], Exception) else None
        comp_env = comp_results[1] if not isinstance(comp_results[1], Exception) else None
        comp_water = comp_results[2] if not isinstance(comp_results[2], Exception) else None
        comp_safety = comp_results[3] if not isinstance(comp_results[3], Exception) else None

        comp_metrics = {cat: place_metrics(comp_places, cat) for cat in categories}
        comp_counts = {k: count if not capped else None for k, (_, count, capped) in comp_metrics.items()}
        lower_bounds = {k: count for k, (_, count, capped) in comp_metrics.items() if capped and count}
        comp_nearest_by_category = {k: v[0] for k, v in comp_metrics.items()}
        comp_safety_facs = comp_safety.data.nearby_facilities if usable(comp_safety) else None
        if comp_safety_facs:
            lower_bounds.pop("safety_infrastructure", None)
            if comp_safety.coverage.result_cap_reached:
                lower_bounds["safety_infrastructure"] = len(comp_safety_facs)
            comp_counts["safety_infrastructure"] = None if comp_safety.coverage.result_cap_reached else len(comp_safety_facs)
            comp_nearest_by_category["safety_infrastructure"] = min(f.distance_m for f in comp_safety_facs)
        # Use the same comparability decisions as the interactive view. Only store
        # those decisions, never raw provider responses. Parks may overlap recreation.
        comparison = ComparisonEngine.compare_localities(
            req.locality_name, req.comparison_locality_name, places_result, comp_places, env_result, comp_env,
            water_result, comp_water, safety_result, comp_safety, priorities=categories, radius_m=req.radius_m)
        comparable = {row.category: row.comparability == "comparable" for row in comparison.rows
                      if row.metric in ("count_within_radius", "aqi", "assessment_category")}
        if safety_facilities or comp_safety_facs:
            comparable["safety_infrastructure"] = any(
                row.metric == "nearest_emergency_m" and row.comparability == "comparable" for row in comparison.rows)
        complete = "parks" not in categories and all(value is not None for value in comp_counts.values())
        comparison_data = {
            "locality_name": req.comparison_locality_name,
            "comparable": comparable,
            "total_amenities": sum(comp_counts.values()) if complete else None,
            "same_map_source": bool(places_result.sources and comp_places and comp_places.sources and
                                    places_result.sources[0].name == comp_places.sources[0].name),
            "counts_by_category": comp_counts,
            "lower_bounds": lower_bounds,
            "nearest_by_category": comp_nearest_by_category,
            "nearest_healthcare_m": comp_nearest_by_category.get("healthcare"),
            "nearest_education_m": comp_nearest_by_category.get("education"),
            "nearest_transport_m": comp_nearest_by_category.get("transport"),
            "nearest_safety_m": comp_nearest_by_category.get("safety_infrastructure"),
            "aqi": comp_env.data.aqi if usable(comp_env) and comp_env.data.aqi_scale == "US AQI" else None,
            "pm25": comp_env.data.pm25 if usable(comp_env) else None,
            "temperature_c": comp_env.data.temperature_c if usable(comp_env) else None,
            "weather_desc": comp_env.data.weather_desc if usable(comp_env) else None,
            "water_category": comp_water.data.assessment_category if usable(comp_water) else None,
            "water_mandal": comp_water.data.mandal_name if usable(comp_water) else None,
            "water_district": comp_water.data.district_name if usable(comp_water) else None,
            "water_soe_pct": comp_water.data.district_stage_of_extraction_pct if usable(comp_water) else None,
            "safety_facilities_count": comp_counts.get("safety_infrastructure"),
            "water_category_year": comp_water.data.category_year if usable(comp_water) else None,
            "water_district_year": comp_water.data.district_year if usable(comp_water) else None,
        }

    # 4. Compute unique hash & metadata
    report_id = str(uuid.uuid4())
    now_str = datetime.utcnow().replace(microsecond=0).isoformat() + "+00:00"
    
    public_base_url = settings.get_public_base_url()
    verification_url = f"{public_base_url}/verify/{report_id}"
    pdf_filename = f"report_{report_id}.pdf"
    pdf_path = os.path.join(REPORTS_DIR, pdf_filename)

    # 5. Prepare the storable snapshot before touching the filesystem.
    prop_dict = req.property_context.model_dump() if req.property_context else {}
    raw_evidence = [it.model_dump(mode="json") for it in evidence_items]
    aggregated_metrics = {
        "findings_count": len(findings),
        "amenity_counts": counts,
        "env_aqi": env_data.get("aqi") if env_data else None,
        "water_category": water_data.get("assessment_category") if water_data else None,
        "sections_included": req.sections_included,
        "pdf_context": {
            "radius_m": req.radius_m,
            "findings": findings,
            "amenity_rows": amenity_rows,
            "map_extract_date": map_extract_date,
            "env_data": env_data,
            "water_data": water_data,
            "safety_data": safety_data,
            "checklist": checklist,
            "resolved_locality_name": resolved_locality_name,
            "postal_context": postal_context,
            "sections_included": req.sections_included,
            "comparison_data": comparison_data,
            "created_at": now_str
        }
    }
    provider_results = [places_result, env_result, water_result, safety_result]
    if comparison_data is not None:
        provider_results.extend([comp_places, comp_env, comp_water, comp_safety])
    providers_used = list({
        source.name: {"name": source.name, "license": source.license, "storage": "storable"}
        for result in provider_results if usable(result) or (result and result.module == "places" and surveyed(result))
        for source in result.sources
    }.values())
    manifest = {"id": report_id, "created_at": now_str, "request": req.model_dump(mode="json"),
                "evidence": raw_evidence, "context": aggregated_metrics, "providers": providers_used}
    verification_hash = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    title = f"Neighbourhood report · {resolved_locality_name}"
    # 6. Reserve only this request's server-generated file. Downloads always
    # require a committed, authorized row, so partial files cannot be served.
    created_report = None
    with open(pdf_path, "xb"):
        pass
    try:
        generate_report_pdf(
            output_path=pdf_path,
            report_id=report_id,
            locality_name=req.locality_name,
            verification_hash=verification_hash,
            verification_url=verification_url,
            findings=findings,
            amenity_rows=amenity_rows,
            map_extract_date=map_extract_date,
            env_data=env_data,
            water_data=water_data,
            safety_data=safety_data,
            property_context=prop_dict,
            checklist_questions=checklist,
            comparison_name=comparison_label,
            postal_context=postal_context,
            user_profile=req.user_profile,
            user_priorities=req.user_priorities,
            coords={"lat": req.lat, "lng": req.lng},
            resolved_locality_name=resolved_locality_name,
            radius_m=req.radius_m,
            sections_included=req.sections_included,
            comparison_data=comparison_data,
            created_at=now_str
        )
        # Preserve exact original bytes alongside the existing private snapshot.
        # Regenerating a ReportLab document can change its internal document ID.
        original = Path(pdf_path).read_bytes()
        if not original.startswith(b"%PDF-") or not original.rstrip().endswith(b"%%EOF"):
            raise HTTPException(status_code=500, detail="Incomplete PDF. No report was saved.")
        aggregated_metrics["pdf_sha256"] = hashlib.sha256(original).hexdigest()
        aggregated_metrics["private_pdf_base64"] = base64.b64encode(original).decode("ascii")
        # The report, snapshot, optional property data and charge commit together.
        created_report = Repository.create_report(
            user_id=user_id,
            title=title,
            locality_name=resolved_locality_name,
            lat=req.lat,
            lng=req.lng,
            comparison_locality_name=comparison_label,
            comparison_lat=req.comparison_lat,
            comparison_lng=req.comparison_lng,
            user_profile=req.user_profile,
            user_priorities=req.user_priorities,
            sections_included=req.sections_included,
            verification_hash=verification_hash,
            pdf_storage_path=pdf_path,
            qr_code_url=verification_url,
            raw_evidence=raw_evidence,
            aggregated_metrics=aggregated_metrics,
            providers_used=providers_used,
            property_context=prop_dict,
            report_id=report_id,
            created_at=now_str
        )
        if not created_report:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to save generated report. No credits were deducted."
            )
    except InsufficientReportCredits:
        raise HTTPException(status_code=402, detail="Insufficient report credits.") from None
    finally:
        if not created_report:
            try:
                Path(pdf_path).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not discard uncommitted report PDF.")

    return {
        "id": report_id,
        "title": title,
        "locality_name": resolved_locality_name,
        "created_at": now_str,
        "verification_hash": verification_hash,
        "verification_url": verification_url,
        "pdf_url": f"/api/reports/{report_id}/pdf",
        "credits_remaining": created_report["credits_remaining"]
    }

@router.get("")
def list_reports(user: dict = Depends(get_current_user)):
    reports = Repository.get_user_reports(user["id"])
    for r in reports:
        r.pop("pdf_storage_path", None)
        r.pop("qr_code_url", None)
        r["pdf_url"] = f"/api/reports/{r['id']}/pdf"
        r["verification_url"] = f"/verify/{r['id']}"
    return reports

def _authorized_report(report_id: str, user: dict) -> dict:
    report = Repository.get_report_by_id_for_user(
        report_id, user_id=user["id"], is_admin=bool(user.get("is_admin"))
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/{report_id}")
def get_report(report_id: str, user: dict = Depends(get_current_user)):
    report = _authorized_report(report_id, user)
    report.pop("pdf_storage_path", None)
    metrics = (report.get("snapshot") or {}).get("aggregated_metrics") or {}
    metrics.pop("private_pdf_base64", None)
    report["pdf_url"] = f"/api/reports/{report_id}/pdf"
    report["qr_code_url"] = f"{settings.get_public_base_url()}/verify/{report_id}"
    report["verification_url"] = f"/verify/{report_id}"
    return report

def _regenerate_pdf_from_snapshot(report: dict, report_id: str) -> str | None:
    """
    Dynamically restores report PDF from persistent snapshot when running on ephemeral filesystems.
    Strictly preserves authentic data without inventing or fabricating missing fields.
    """
    if not report.get("snapshot"):
        return None
    target = Path(REPORTS_DIR) / f"report_{report_id}.pdf"
    # Concurrent restores must never expose a half-written document.
    with TemporaryDirectory(dir=REPORTS_DIR) as staging:
        rendered = _render_snapshot(report, report_id, str(Path(staging) / "report.pdf"))
        if not rendered or not os.path.isfile(rendered):
            return None
        os.replace(rendered, target)
    return str(target)


def _render_snapshot(report: dict, report_id: str, pdf_path: str) -> str | None:
    snapshot = report["snapshot"]
    agg = snapshot.get("aggregated_metrics") or {}
    pdf_ctx = agg.get("pdf_context")

    public_base_url = settings.get_public_base_url()
    verification_url = f"{public_base_url}/verify/{report_id}"
    verification_hash = report.get("verification_hash", "")
    locality_name = report.get("locality_name", "Unknown Location")
    comparison_name = report.get("comparison_locality_name")
    user_profile = report.get("user_profile") or "family"
    user_priorities = report.get("user_priorities") or ["education", "healthcare", "transport", "daily_life"]
    prop_dict = report.get("property_context") or {}
    coords = {"lat": float(report.get("lat", 0.0)), "lng": float(report.get("lng", 0.0))}

    try:
        if pdf_ctx:
            sections_inc = report.get("sections_included") or pdf_ctx.get("sections_included")
            stored_created_at = pdf_ctx.get("created_at") or report.get("created_at")
            generate_report_pdf(
                output_path=pdf_path,
                report_id=report_id,
                locality_name=locality_name,
                verification_hash=verification_hash,
                verification_url=verification_url,
                findings=pdf_ctx.get("findings", []),
                amenity_rows=pdf_ctx.get("amenity_rows", []),
                map_extract_date=pdf_ctx.get("map_extract_date"),
                env_data=pdf_ctx.get("env_data"),
                water_data=pdf_ctx.get("water_data"),
                safety_data=pdf_ctx.get("safety_data"),
                property_context=prop_dict,
                checklist_questions=pdf_ctx.get("checklist", []),
                comparison_name=comparison_name,
                user_profile=user_profile,
                user_priorities=user_priorities,
                coords=coords,
                resolved_locality_name=pdf_ctx.get("resolved_locality_name", locality_name),
                postal_context=pdf_ctx.get("postal_context"),
                radius_m=pdf_ctx.get("radius_m", 1500),
                sections_included=sections_inc,
                comparison_data=pdf_ctx.get("comparison_data"),
                created_at=stored_created_at
            )
        else:
            raw_ev = snapshot.get("raw_evidence") or []
            evidence_items = []
            for it in raw_ev:
                try:
                    evidence_items.append(EvidenceItem.model_validate(it))
                except Exception:
                    pass

            findings_list, _, verify_on_site = PersonalizationEngine.evaluate(
                evidence_items=evidence_items,
                gaps=[],
                profile=user_profile,
                selected_priorities=user_priorities,
                distance_preferences=[]
            )
            findings = [f.model_dump() for f in findings_list]
            checklist = [q.question for q in verify_on_site]

            categories = ["healthcare", "education", "safety_infrastructure", "daily_life", "transport", "lifestyle"]
            amenity_rows = []
            for cat in categories:
                count_it = next((it for it in raw_ev if it.get("module") == cat and it.get("metric") == "count_within_radius"), None)
                dist_it = next((it for it in raw_ev if it.get("module") == cat and it.get("metric") == "nearest_distance_m"), None)
                cnt = count_it.get("value") if count_it else None
                dist = dist_it.get("value") if dist_it else None
                status = "available" if (cnt and cnt > 0) else "limited"
                amenity_rows.append({
                    "category": cat,
                    "count": cnt,
                    "nearest_m": dist,
                    "status": status
                })

            aqi_it = next((it for it in raw_ev if it.get("module") == "environment" and it.get("metric") == "aqi"), None)
            pm25_it = next((it for it in raw_ev if it.get("module") == "environment" and it.get("metric") == "pm25"), None)
            pm10_it = next((it for it in raw_ev if it.get("module") == "environment" and it.get("metric") == "pm10"), None)
            env_data = None
            if aqi_it:
                env_data = {
                    "aqi": aqi_it.get("value"),
                    "pm2_5": pm25_it.get("value") if pm25_it else None,
                    "pm10": pm10_it.get("value") if pm10_it else None
                }

            generate_report_pdf(
                output_path=pdf_path,
                report_id=report_id,
                locality_name=locality_name,
                verification_hash=verification_hash,
                verification_url=verification_url,
                findings=findings,
                amenity_rows=amenity_rows,
                env_data=env_data,
                water_data=None,
                safety_data=None,
                property_context=prop_dict,
                checklist_questions=checklist,
                comparison_name=comparison_name,
                user_profile=user_profile,
                user_priorities=user_priorities,
                coords=coords,
                resolved_locality_name=locality_name,
                radius_m=1500,
                sections_included=report.get("sections_included"),
                created_at=report.get("created_at")
            )
        return pdf_path
    except Exception as e:
        return None

@router.get("/{report_id}/pdf")
def download_pdf(report_id: str, inline: bool = False, user: dict = Depends(get_current_user)):
    report = _authorized_report(report_id, user)
    headers = {
        "Access-Control-Expose-Headers": "Content-Disposition",
        "Cache-Control": "private, no-store",
        "Vary": "Authorization",
        "X-Content-Type-Options": "nosniff",
    }
    metrics = (report.get("snapshot") or {}).get("aggregated_metrics") or {}
    if "pdf_sha256" in metrics or "private_pdf_base64" in metrics:
        try:
            content = base64.b64decode(metrics["private_pdf_base64"], validate=True)
        except (KeyError, ValueError, TypeError):
            raise HTTPException(503, "Report archive unavailable.") from None
        if hashlib.sha256(content).hexdigest() != metrics.get("pdf_sha256"):
            raise HTTPException(503, "Report integrity check failed.")
        disposition = "inline" if inline else "attachment"
        headers["Content-Disposition"] = f'{disposition}; filename="LocalLens_Report_{report_id[:8]}.pdf"'
        return Response(content, media_type="application/pdf", headers=headers)

    # Legacy reports can be restored from their evidence when the original is unavailable.
    pdf_path = Path(REPORTS_DIR) / f"report_{report_id}.pdf"
    if pdf_path.resolve().parent != Path(REPORTS_DIR).resolve() or pdf_path.is_symlink():
        raise HTTPException(status_code=404, detail="Report PDF unavailable")
    if not pdf_path.is_file():
        if not _regenerate_pdf_from_snapshot(report, report_id):
            raise HTTPException(status_code=404, detail="Failed to restore report PDF from snapshot")

    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename=f"LocalLens_Report_{report_id[:8]}.pdf",
        content_disposition_type="inline" if inline else "attachment",
        headers=headers
    )

@router.get("/verify/{report_id}")
def verify_report(report_id: str):
    data = Repository.get_public_verification(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="No verified report found matching this identifier")
    return {
        "status": "valid",
        "report_id": data["id"],
        "title": data["title"],
        "locality_name": data["locality_name"],
        "comparison_locality_name": data.get("comparison_locality_name"),
        "created_at": data["created_at"],
        "verification_hash": data["verification_hash"],
        "certified_by": "LocalLens report register",
        "pdf_sha256": data.get("pdf_sha256"),
        "integrity_status": "FILE_HASH_REGISTERED" if data.get("pdf_sha256") else "LEGACY_REGISTRATION"
    }
