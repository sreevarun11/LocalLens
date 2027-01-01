import { useState, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { SearchBar } from '../components/search/SearchBar';
import { useAuth } from '../context/AuthContext';
import { api, isPostalQuery } from '../services/api';
import {
  LocationDetails,
  PriorityKey
} from '../types';
import { FileText } from 'lucide-react';
import { categories, distance, labels, placeLabel, savePlace } from '../components/decision/places';
import { Preferences, Radius, usePreferences } from '../components/decision/Preferences';
import { Commute, useRoute, type Destination } from '../components/decision/Commute';

interface ComparisonRow {
  category: string;
  priority: string;
  metric: string;
  label: string;
  val_a: string | number | null;
  val_b: string | number | null;
  unit: string | null;
  comparability: 'comparable' | 'partly_comparable' | 'not_comparable';
  comparability_reason: string | null;
  difference_statement: string | null;
  source_a: string;
  source_b: string;
  caveat: string | null;
}

interface ComparisonSummary {
  locality_a_name: string;
  locality_b_name: string;
  key_differences: string[];
  data_gaps: string[];
  coverage_differences: string[];
  rows: ComparisonRow[];
}

function useSelector(initial:LocationDetails|undefined, query:string) {
  const [location,setLocation]=useState<LocationDetails|null>(initial || null);
  const [edited,setEdited]=useState(false);
  useEffect(()=>{
    if(edited || initial || !query || location) return;
    const controller=new AbortController();
    api.resolveSearchLink(query,controller.signal).then(point=>{
      if(!controller.signal.aborted && point) setLocation(point);
    }).catch(()=>{});
    return ()=>controller.abort();
  },[edited,query,initial,location]);
  return {location,select:setLocation,query:edited?'':query,edit:()=>{setEdited(true);setLocation(null);}};

}

function difference(rows:ComparisonRow[],a:string,b:string) {
  for(const row of rows) {
    const {val_a:x,val_b:y,metric}=row;
    if(row.comparability!=='comparable' || x==null || y==null || x===y) continue;
    if(metric==='assessment_category') return 'Extraction classifications differ. '+a+' has '+x+' and '+b+' has '+y+'.';
    if(typeof x!=='number'||typeof y!=='number') continue;
    if(metric==='aqi') return 'US AQI was '+x+' in '+a+' and '+y+' in '+b+'.';
    if(metric==='count_within_radius') {
      const countNote=(x>y?a:b)+' has '+Math.abs(x-y)+' more mapped '+(Math.abs(x-y)===1?'listing.':'listings.');
      const near=rows.find(r=>r.metric==='nearest_distance_m' && r.comparability==='comparable');
      if(near && typeof near.val_a==='number' && typeof near.val_b==='number' &&
        (near.val_a-near.val_b)*(x-y)>0) {
        return countNote+' The nearest is '+distance(Math.abs(near.val_a-near.val_b))+' closer in '+(x>y?b:a)+'.';
      }
      return countNote;
    }
    if(Math.round(Math.abs(x-y))>0) return 'The nearest listing is '+distance(Math.abs(x-y))+' closer in '+(x<y?a:b)+'.';
  }
}

function Results({data,a,b,priorities}:{data:ComparisonSummary;a:string;b:string;priorities:PriorityKey[]}) {
  const keys=[...new Set([...priorities,...categories,'water','environment'] as PriorityKey[])];
  const groups=keys.map(key=>{
    const rows=data.rows.filter(row=>row.category===key);
    const count=rows.find(r=>r.metric==='count_within_radius');
    const nearest=rows.find(r=>r.metric==='nearest_distance_m');
    const emergency=rows.find(r=>r.metric==='nearest_emergency_m');
    const main=emergency && (emergency.val_a!=null || emergency.val_b!=null) ? emergency : nearest || rows[0];
    const title=key==='water'?'Groundwater extraction':key==='environment'?'Air quality':labels[key];
    return {key,rows,count,main,title,note:difference([count,main].filter((r):r is ComparisonRow=>!!r),a,b)};
  }).filter(g=>g.rows.length);
  const highlights=groups.filter(g=>g.note).slice(0,3);
  return <>
    <section>
      <h2 className="section-title mb-3">Key differences</h2>
      {highlights.length ? <div className="panel grid sm:grid-cols-3 gap-5">
        {highlights.map(g=><div key={g.key} className="space-y-1"><strong className="text-primary">{g.title}</strong>
          <p className="leading-relaxed">{g.note}</p></div>)}
      </div> : <p>There isn’t enough comparable evidence to highlight a difference. Check coverage below.</p>}
    </section>
    <section className="space-y-3">
      <div className="flex justify-between items-baseline flex-wrap gap-1">
        <h2 className="section-title">Side by side</h2><span className="muted">Straight-line distances · ≥ means at least</span>
      </div>
      <div className="rounded-lg border border-rule bg-white divide-y divide-rule">
        <div className="grid grid-cols-2 sm:grid-cols-3 p-4 gap-3 font-semibold text-primary bg-navy-50 rounded-t-lg">
          <span className="hidden sm:block">Category</span><span>{a}</span><span>{b}</span>
        </div>
        {groups.map(({key,title,main,count})=>{
          const max=main.comparability==='comparable' && count?.comparability==='comparable' && typeof count.val_a==='number' && typeof count.val_b==='number'
            ? Math.max(count.val_a,count.val_b) : 0;
          const caution=main.comparability!=='comparable'||(count && count.comparability!=='comparable');
          return <div key={key} className="grid grid-cols-2 sm:grid-cols-3 p-4 gap-3">
            <h3 className="font-semibold col-span-2 sm:col-span-1">{title}
              {caution && <span className="block muted font-normal">Limited comparison</span>}</h3>
            {(['val_a','val_b'] as const).map((side,i)=>{
              const total=count?.[side], value=main[side];
              return <div key={side} className="space-y-1 tabular-nums">
                <span className="sr-only">{i===0?a:b}</span>
                {count && <p>{total==null?'Count unavailable':total+' mapped'}</p>}
                {max>0 && typeof total==='number' && <div aria-hidden="true" className="h-1 bg-stone-100 rounded">
                  <div className={i===0?'bg-primary h-full rounded':'bg-clay h-full rounded'} style={{width:(total/max*100)+'%'}}/>
                </div>}
                {main.metric==='aqi'?<p>{value==null?'Unavailable':'US AQI '+value}</p>:
                  main.metric==='assessment_category'?<p>{value??'Unavailable'}</p>:
                  <p className="muted">{typeof value==='number'?'Nearest · '+distance(value):total===0?'No mapped listing':'Nearest unavailable'}</p>}
              </div>;
            })}
          </div>;
        })}
      </div>
      <p className="muted">More listings do not establish quality. Unmapped places may exist. Emergency access does not establish safety or response times. Check drinking water and daily supply on site.</p>
      <details className="panel"><summary>Sources, coverage and comparison limits</summary>
        {data.coverage_differences.map(t=><p key={t}>{t}</p>)}
        {groups.map(g=><div key={g.key} className="py-2 border-t border-rule">
          <strong>{g.title}</strong>
          {[...new Set(g.rows.map(r=>[r.source_a+' / '+r.source_b,r.comparability_reason,r.caveat].filter(Boolean).join(' · ')))]
            .map(t=><p className="muted" key={t}>{t}</p>)}
        </div>)}
      </details>
    </section>
  </>;
}

export function ComparePage() {
  const {search,state}=useLocation();
  const navigate=useNavigate();
  const {isAuthenticated}=useAuth();
  const params=new URLSearchParams(search);
  const first=useSelector(state?.locationA,params.get('loc1')?.trim()||'');
  const second=useSelector(state?.locationB,params.get('loc2')?.trim()||'');
  const a=first.location,b=second.location;
  const [radius,setRadius]=useState<number>(state?.radius || 1500);
  const prefs=usePreferences(isAuthenticated,state);
  const {priorities,profile,distances}=prefs;
  const [destination,setDestination]=useState<Destination|null>(state?.destination || null);
  const route=useRoute(a,destination),other=useRoute(b,destination);
  const [summary,setSummary]=useState<ComparisonSummary|null>(null);
  const [failed,setFailed]=useState(false);
  const [attempt,retry]=useState(0);
  const [saved,setSaved]=useState<string[]>([]);
  const [saveFailed,setSaveFailed]=useState(false);
  const same=!!a && !!b && a.lat===b.lat && a.lng===b.lng;
  useEffect(()=>{
    setFailed(false);setSummary(null);
    if(!a||!b||same) return;
    const controller=new AbortController();
    const {signal}=controller;
    api.compare({
      loc_a_name:a.name,loc_a_lat:a.lat,loc_a_lng:a.lng,loc_a_postal_id:a.approximate_postal?a.place_id:null,
      loc_b_name:b.name,loc_b_lat:b.lat,loc_b_lng:b.lng,loc_b_postal_id:b.approximate_postal?b.place_id:null,
      radius_m:radius,priorities:[...categories,'environment','water'],load_water_crime:true,
    },signal).then(data=>{if(!signal.aborted)setSummary(data);})
      .catch(()=>{if(!signal.aborted)setFailed(true);});
    return ()=>controller.abort();
  },[a,b,same,radius,attempt]);

  function login(){
    navigate('/login',{state:{from:{pathname:'/compare',state:{locationA:a,locationB:b,priorities,profile,distances,radius,destination}}}});
  }
  async function save(place:LocationDetails){
    if(!isAuthenticated) return login();
    setSaveFailed(false);
    try {await savePlace(place,radius);setSaved(ids=>[...ids,place.place_id]);}
    catch {setSaveFailed(true);}
  }
  const commutePanel=a && b && <Commute from={a} second={b} destination={destination} onDestination={setDestination} route={route} other={other}/>;
  const commuteFirst=priorities.includes('commute');
  return <div className="decision-page space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="font-display">Compare neighbourhoods</h1>
      <Radius radius={radius} onChange={setRadius}/>
    </header>
    <div className="grid gap-3 sm:grid-cols-2">
      {[first,second].map(({location,select,query,edit},i)=><div key={i} className="min-w-0 space-y-1">
        <span className="eyebrow text-clay">{i===0?'First neighbourhood':'Second neighbourhood'}</span>
        <SearchBar placeholder={i===0?'First locality or PIN code':'Second locality or PIN code'}
          initialValue={location?placeLabel(location):isPostalQuery(query)?query:''} onLocationSelected={select} onEdit={edit}/>
        {location && <p className="muted">{[location.district,location.approximate_postal?'Approximate postal centre':location.provider].filter(Boolean).join(' · ')}</p>}
      </div>)}
    </div>
    <Preferences {...prefs}/>
    {same?<p role="alert">Choose two different points to compare.</p>:!a||!b?
      <p className="panel">Choose two localities from the suggestions to compare nearby places, travel and local conditions within the same radius.</p>:
    <>
      {commuteFirst && commutePanel}
      {failed?<p role="alert">Couldn’t load this comparison. <button className="underline" onClick={()=>retry(attempt+1)}>Try again</button></p>:
        !summary?<div className="skeleton p-4" role="status">Checking both neighbourhoods…</div>:
        <Results data={summary} a={a.name} b={b.name} priorities={priorities}/>}
      {!commuteFirst && commutePanel}
      <div className="flex gap-2 flex-wrap">
        {[a,b].map(p=><button key={p.place_id} className="quiet" disabled={saved.includes(p.place_id)}
          onClick={()=>save(p)}>{saved.includes(p.place_id)?'Saved ':'Save '}{p.name}</button>)}
        <button className="action" onClick={()=>isAuthenticated?navigate('/reports/create',{state:{
          location:a,comparison:b,priorities,profile,distances,radius}}):login()}><FileText size={16}/>Comparison report</button>
      </div>
      {saveFailed && <p role="alert">Could not save. Please retry.</p>}
    </>}
  </div>;
}
