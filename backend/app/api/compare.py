import asyncio
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from backend.app.api.modules import get_environment, get_places, water_provider
from backend.app.providers.safety import TelanganaSafetyProvider
from backend.app.evidence.comparison import ComparisonEngine, LocalityComparisonSummary
from backend.app.evidence.personalization import PriorityKey
from backend.app.config import settings
from backend.app.providers.local_search import selected_postal_area

router = APIRouter(prefix="/compare", tags=["Locality Comparison"])

safety_provider = TelanganaSafetyProvider()

class CompareRequest(BaseModel):
    loc_a_postal_id: str | None = None
    loc_b_postal_id: str | None = None
    loc_a_name: str
    loc_a_lat: float = Field(ge=-90, le=90)
    loc_a_lng: float = Field(ge=-180, le=180)
    loc_b_name: str
    loc_b_lat: float = Field(ge=-90, le=90)
    loc_b_lng: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=1500, ge=300, le=5000)
    priorities: list[PriorityKey] | None = None
    load_water_crime: bool = False

@router.post("", response_model=LocalityComparisonSummary)
async def compare_localities(req: CompareRequest):
    try:
        a = selected_postal_area(req.loc_a_name, req.loc_a_postal_id, req.loc_a_lat, req.loc_a_lng)
        b = selected_postal_area(req.loc_b_name, req.loc_b_postal_id, req.loc_b_lat, req.loc_b_lng)
    except ValueError:
        raise HTTPException(422, "Please choose a locality again.") from None
    if a:
        req.loc_a_name, req.loc_a_lat, req.loc_a_lng = a.name, a.lat, a.lng
    if b:
        req.loc_b_name, req.loc_b_lat, req.loc_b_lng = b.name, b.lat, b.lng
    tasks = [
        get_places(req.loc_a_lat, req.loc_a_lng, req.radius_m, None),
        get_places(req.loc_b_lat, req.loc_b_lng, req.radius_m, None),
        get_environment(req.loc_a_lat, req.loc_a_lng),
        get_environment(req.loc_b_lat, req.loc_b_lng),
    ]

    should_load_water_crime = req.load_water_crime or settings.FEATURE_COMPARE_LOAD_ALL
    if should_load_water_crime:
        tasks.extend([
            water_provider.get_water_quality(req.loc_a_lat, req.loc_a_lng, locality=req.loc_a_name),
            water_provider.get_water_quality(req.loc_b_lat, req.loc_b_lng, locality=req.loc_b_name),
            safety_provider.get_safety_and_crime_data(req.loc_a_lat, req.loc_a_lng, radius_m=req.radius_m),
            safety_provider.get_safety_and_crime_data(req.loc_b_lat, req.loc_b_lng, radius_m=req.radius_m)
        ])

    results = await asyncio.gather(*tasks, return_exceptions=True)

    places_a = results[0] if not isinstance(results[0], Exception) else None
    places_b = results[1] if not isinstance(results[1], Exception) else None
    env_a = results[2] if not isinstance(results[2], Exception) else None
    env_b = results[3] if not isinstance(results[3], Exception) else None

    water_a = results[4] if should_load_water_crime and not isinstance(results[4], Exception) else None
    water_b = results[5] if should_load_water_crime and not isinstance(results[5], Exception) else None
    crime_a = results[6] if should_load_water_crime and not isinstance(results[6], Exception) else None
    crime_b = results[7] if should_load_water_crime and not isinstance(results[7], Exception) else None

    summary = ComparisonEngine.compare_localities(
        loc_a_name=f"{a.name} · {a.postal_code}" if a else req.loc_a_name,
        loc_b_name=f"{b.name} · {b.postal_code}" if b else req.loc_b_name,
        places_a=places_a,
        places_b=places_b,
        env_a=env_a,
        env_b=env_b,
        water_a=water_a,
        water_b=water_b,
        crime_a=crime_a,
        crime_b=crime_b,
        priorities=req.priorities,
        radius_m=req.radius_m
    )

    return summary
