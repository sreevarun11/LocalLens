import type { ModuleResult, AirQualityData, WaterQualityData, SafetyAndCrimeData } from '../../types';
import { EnvironmentCard } from '../modules/EnvironmentCard';

export function airLabel(a?:AirQualityData|null) {
  const n=a?.aqi;
  if(!a || n==null || n<0) return 'Air quality unavailable';
  if(a.aqi_scale!=='US AQI') return a.aqi_scale+' '+n;
  const band=n<=50?'Good':n<=100?'Moderate':n<=150?'Unhealthy for sensitive groups':n<=200?'Unhealthy':n<=300?'Very unhealthy':'Hazardous';
  return band+' · US AQI '+n;
}

export function Environment({air,water,safety,failed}:{failed:boolean;air: ModuleResult<AirQualityData>|null;water:ModuleResult<WaterQualityData>|null;safety:ModuleResult<SafetyAndCrimeData>|null}) {
  const a=air?.data,w=water?.data;
  const stats=[
    ['District baseline', w?.district_year ?? w?.reporting_year],
    ['Assessment method',w?.assessment_methodology],
    ['District extraction', w?.district_stage_of_extraction_pct,'%'],
    ['Mandal extraction', w?.mandal_stage_of_extraction_pct,'%'],
    ['Annual extractable groundwater', w?.annual_extractable_ham,' ha·m'],
    ['Annual extraction',w?.annual_extraction_ham,' ha·m'],
    ['Depth before monsoon',w?.water_table_pre_monsoon_mbgl,' m below ground'],
    ['Depth after monsoon',w?.water_table_post_monsoon_mbgl,' m below ground'],
    ['Seasonal rise',w?.seasonal_water_table_rise_m,' m'],
    ['Regional TDS',w?.tds_range_mg_l ?? w?.tds_mg_l,' mg/l'],['Regional pH',w?.ph_range ?? w?.ph],
    ['Samples',w?.sample_count],['District summary',w?.mandals_summary],
  ];
  return <div className="space-y-4">
    <div className="grid gap-4 md:grid-cols-2">
      <section className="panel space-y-3">
        <p className="eyebrow text-clay">Air and weather</p>
        <h2 className="section-title">{air || failed?airLabel(a):'Checking air quality…'}</h2>
        <p>{[a?.temperature_c!=null&&a.temperature_c+'°C',a?.weather_desc,a?.humidity_pct!=null&&a.humidity_pct+'% humidity'].filter(Boolean).join(' · ')}</p>
        <p className="muted">{a?.model_grid_resolution_km ? 'Regional model on a '+a.model_grid_resolution_km+' km grid. ' : a?.station_name}
          Local conditions may differ. {air?.measured_at && new Date(air.measured_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST'}</p>
      </section>
      <section className="panel space-y-3">
        <p className="eyebrow text-clay">Groundwater extraction</p>
        <h2 className="section-title">{w?.assessment_category ? 'Classified “'+w.assessment_category+'”' : water || failed?'Assessment unavailable':'Checking assessment…'}</h2>
        <p>{[w?.mandal_name,w?.district_name,w?.data_level,w?.category_year].filter(Boolean).join(' · ')}</p>
        <p className="muted">This classification describes groundwater use. It cannot establish drinking water quality or daily supply. Ask for a water test and tanker records.</p>
      </section>
    </div>
    <details><summary>Weather and air measurements</summary>
      <EnvironmentCard result={air} isLoading={!air && !failed}/>
      <p className="muted">{air?.limitations.join(' ')}</p>
    </details>
    <details><summary>Groundwater measurements and sources</summary>
      <dl className="grid gap-3 sm:grid-cols-2">{stats.filter(([,v])=>v!=null).map(([k,v,u])=>
        <div key={k}><dt className="muted">{k}</dt><dd>{v}{u}</dd></div>)}</dl>
      <p className="my-3">{w?.disclaimer || water?.message}</p>
      {water?.sources.map(s=><a key={s.name} className="underline mr-3" href={s.url||undefined} target="_blank" rel="noreferrer">{s.name}</a>)}
      <p className="muted">{water?.limitations.join(' ')}</p>
    </details>
    <details><summary>Emergency contacts and police jurisdiction</summary>
      <p>{safety?.data?.jurisdiction?.jurisdiction_name || 'Jurisdiction unavailable'}</p>
      <p className="muted mb-3">Local crime statistics are unavailable. Mapped facilities cannot establish safety or response times.</p>
      {safety?.data?.emergency_contacts.map(c=><div className="flex gap-3 items-center py-2 border-t border-rule" key={c.service+c.number}>
        <div className="flex-1">{c.service}<p className="muted">{c.description}</p><a href={c.source_url} className="muted underline">{c.verified_authority} {c.last_verified_at}</a></div>
        <a className="quiet" href={'tel:'+c.number}>{c.number}</a></div>)}
      <p className="muted">{safety?.limitations.join(' ')}</p>
    </details>
  </div>;
}
