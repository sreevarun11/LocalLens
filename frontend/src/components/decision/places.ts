import type { LocationDetails, ModuleResult, PlacesData, PriorityKey, PlaceItem, SafetyAndCrimeData } from '../../types';
import { api } from '../../services/api';
import { hasSurvey } from '../modules/SurveyCoverage';

export const labels: Record<PriorityKey,string> = {
  education: 'Education', healthcare: 'Healthcare', daily_life: 'Daily essentials', transport: 'Public transport',
  parks: 'Parks', lifestyle: 'Dining & recreation', safety_infrastructure: 'Emergency services',
  environment: 'Air & weather', water: 'Water supply', commute: 'Commute',
};
export const categories: PriorityKey[] = ['education','healthcare','daily_life','transport','parks','safety_infrastructure','lifestyle'];
export const distance = (m: number) => m >= 1000 ? Number((m/1000).toFixed(2)) + ' km' : Math.round(m) + ' m';
export const fits = (p: PlaceItem, key: PriorityKey) => key === 'parks' ? p.subcategory === 'park' : p.category === key;
export const placeLabel = (p: LocationDetails) => p.name + (p.approximate_postal && p.postal_code && !p.name.includes(p.postal_code) ? ' · '+p.postal_code : '');

export function facilities(places: ModuleResult<PlacesData> | null, safety: ModuleResult<SafetyAndCrimeData> | null) {
  const mapped = hasSurvey(places) ? places?.data?.places || [] : [];
  const emergency = safety && ['available','limited'].includes(safety.status) && safety.data?.nearby_facilities;
  if (!emergency || !emergency.length) return mapped;
  const services = emergency.map(p => ({...p, category:'safety_infrastructure' as const, subcategory:p.facility_type}));
  return [...mapped.filter(p=>p.category !== 'safety_infrastructure'), ...services];
}

export function measure(key: PriorityKey, result: ModuleResult<PlacesData> | null,
                        places: PlaceItem[], safety: ModuleResult<SafetyAndCrimeData> | null) {
  const matches = places.filter(p=>fits(p,key)).sort((a,b)=>a.distance_m-b.distance_m);
  const data = result?.data;
  const emergency = key === 'safety_infrastructure' && !!safety?.data?.nearby_facilities.length &&
    ['available','limited'].includes(safety.status);
  const surveyed = emergency || (hasSurvey(result) && (!data?.surveyed_categories?.length || data.surveyed_categories.includes(key)));
  const capped = emergency ? safety?.coverage.result_cap_reached : data?.cap_reached || result?.coverage.result_cap_reached;
  const known = emergency ? undefined : data?.counts_by_category[key];
  const lower = !!(capped && (emergency || !data?.counts_complete || known == null));
  const total = known ?? matches.length;
  const count = !surveyed || (lower && total === 0) ? null : total;
  const nearest = !surveyed || count===null ? undefined : (emergency ? undefined : data?.nearest_by_category?.[key]) ?? matches[0]?.distance_m;
  const name = matches.find(p=>p.distance_m === nearest)?.name;
  return {count, lower, nearest, name, matches};
}

export interface SavedPlace {
  id:string; locality_name:string; lat:number; lng:number; label?:string; notes?:string;
  visit_checks:string[]; radius_m:number; postal_place_id?:string; report_ids?:string[];
}
export const samePoint = (a:SavedPlace, b:LocationDetails) => a.lat === b.lat && a.lng === b.lng;
export const savePlace = (location:LocationDetails,radius:number):Promise<SavedPlace> =>
  api.addSavedLocation(location.name, location.lat, location.lng, undefined, undefined,
    /^(pin|post)_/.test(location.place_id) ? location.place_id : undefined, radius);

export async function reopen(p:SavedPlace):Promise<LocationDetails> {
  if (p.postal_place_id) {
    const indexed = await api.getLocationDetails(p.postal_place_id);
    if (samePoint(p,indexed)) return indexed;
  }
  return { lat:p.lat, lng:p.lng, latitude:p.lat, longitude:p.lng, name:p.locality_name,
    place_id:'saved_'+p.id, formatted_address:p.locality_name, provider:'Saved search point' };
}
