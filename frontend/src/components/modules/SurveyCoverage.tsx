import type { AirQualityData, ModuleResult, PlacesData, SafetyAndCrimeData, WaterQualityData } from '../../types';

interface Props {
  places: ModuleResult<PlacesData> | null;
  environment: ModuleResult<AirQualityData> | null;
  water: ModuleResult<WaterQualityData> | null;
  safety: ModuleResult<SafetyAndCrimeData> | null;
}

export function hasSurvey(result: Props['places']) {
  return Boolean(result?.data && result.status !== 'error' && (result.status !== 'unavailable' || result.data.query_completed));
}

export function SurveyCoverage({places, environment, water, safety}: Props) {
  const mapped = places?.data;
  const air = environment?.data;
  const aquifer = water?.data;
  const facilities = safety && ['available','limited'].includes(safety.status) ? safety.data?.nearby_facilities : undefined;
  const limited = mapped?.cap_reached && !mapped.counts_complete;
  const rows = [
    ['Places', hasSurvey(places) && mapped ? `${limited ? '≥ ' : ''}${mapped.total_found ?? mapped.places.length} mapped` : 'Unavailable',
      places?.sources[0]?.name],
    ['Air & weather', [air?.temperature_c != null && `${air.temperature_c}°C`, air?.aqi != null && `AQI ${air.aqi}`].filter(Boolean).join(' · ') || 'Unavailable',
      environment?.provenance_kind === 'station_measurement' ? air?.station_name : environment?.sources[0]?.name],
    ['Groundwater extraction', aquifer?.assessment_category ? `Classified “${aquifer.assessment_category}”` : 'Unavailable',
      aquifer && [aquifer.mandal_name || aquifer.district_name, aquifer.category_year].filter(Boolean).join(' · ')],
    ['Emergency services', facilities && (!safety?.coverage.result_cap_reached || facilities.length) ? `${safety?.coverage.result_cap_reached?'≥ ':''}${facilities.length} mapped` : 'Unavailable',
      safety?.data?.jurisdiction?.jurisdiction_name || 'Crime rates unavailable'],
  ];
  return <section className="sheet p-5" aria-label="Data coverage">
    <h3 className="eyebrow mb-3">Survey coverage</h3>
    <dl className="grid grid-cols-2 sm:grid-cols-4 gap-4">
      {rows.map(([label, metric, source]) => <div key={label} className="min-w-0 border-l border-slate-200 pl-3">
        <dt className="text-xs text-slate-600">{label}</dt>
        <dd className="my-1 text-sm font-semibold">{metric}</dd>
        <dd className="text-xs text-slate-500 break-words">{source || 'Source unavailable'}</dd>
      </div>)}
    </dl>
  </section>;
}
