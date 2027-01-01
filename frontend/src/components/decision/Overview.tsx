import { useState } from 'react';
import { ArrowUpRight, CalendarCheck, CheckCircle2, Search, CircleAlert } from 'lucide-react';
import type { AirQualityData, WaterQualityData, FindingItem, ModuleResult, PlaceItem, PlacesData, PriorityGapCallout, PriorityKey, SafetyAndCrimeData, VerifyOnSiteQuestion } from '../../types';
import { categories, labels, measure, distance } from './places';
import { airLabel } from './Environment';

export interface Insights {
  findings:FindingItem[];
  gap_callouts:PriorityGapCallout[];
  verify_on_site:VerifyOnSiteQuestion[];
}

interface Props {
  priorities:PriorityKey[];
  insights:Insights|null;
  places:PlaceItem[];
  survey:ModuleResult<PlacesData>|null;
  safety:ModuleResult<SafetyAndCrimeData>|null;
  water:ModuleResult<WaterQualityData>|null;
  air:ModuleResult<AirQualityData>|null;
  onBrowse:(category:PriorityKey)=>void;
  onEnvironment:()=>void;
}

export function Overview({priorities,insights,places,survey,safety,water,air,onBrowse,onEnvironment}:Props) {
  const keys=priorities.filter(k=>categories.includes(k));
  const cards=(keys.length?keys:['education','healthcare','daily_life','transport'] as PriorityKey[])
    .map(key=>({key,...measure(key,survey,places,safety)}));
  const strengths:string[]=[], concerns:string[]=[], verify:string[]=[];
  const group=(keys:PriorityKey[])=>keys.map(k=>labels[k].toLowerCase()).join(', ');
  const within:PriorityKey[]=[], beyond:PriorityKey[]=[], mapped:PriorityKey[]=[], missing:PriorityKey[]=[], unknown:PriorityKey[]=[];
  for (const c of cards) {
    const finding=insights?.findings.find(f=>f.priority===c.key);
    if(c.count==null) unknown.push(c.key);
    else if(c.count===0) missing.push(c.key);
    else if(c.lower || finding?.within_preference==='unknown') verify.push('Coverage is limited for '+labels[c.key].toLowerCase()+'. Check for closer options.');
    else if(finding?.within_preference==='no') beyond.push(c.key);
    else if(finding?.within_preference==='yes') within.push(c.key);
    else if(keys.includes(c.key)) mapped.push(c.key);
  }
  if(within.length) strengths.push('Within your preferred distance for '+group(within)+'.');
  if(mapped.length) strengths.push('The map shows options for '+group(mapped)+' in this area.');
  if(beyond.length) concerns.push('The closest listings for '+group(beyond)+' are beyond your preferred distance.');
  if(missing.length) concerns.push('No listings mapped for '+group(missing)+' in this radius. Check locally.');
  if(unknown.length) verify.push('Coverage unavailable for '+group(unknown)+'.');
  if(priorities.includes('environment') && air) {
    const a=air.data;
    if(a?.aqi!=null && a.aqi_scale==='US AQI' && a.aqi<=50 && a.aqi>=0) strengths.push(airLabel(a)+' at the time of the estimate.');
    else concerns.push(airLabel(a)+'. Check conditions at street level.');
  }
  if(priorities.includes('water') && water) {
    const w=water.data;
    concerns.push(w?.assessment_category ? 'Groundwater extraction was classified “'+w.assessment_category+'” ('+[w.data_level,w.category_year].filter(Boolean).join(', ')+'). This does not establish drinking water quality.' : 'The groundwater assessment is unavailable.');
  }
  for(const gap of insights?.gap_callouts || []) {
    const note = gap.priority==='healthcare' ? 'Check which clinic provides emergency care after hours.'
      : gap.priority==='water' ? 'Ask about tap water quality and daily supply.'
      : gap.priority==='safety_infrastructure' ? 'Confirm emergency access. Nearby services cannot establish neighbourhood safety.'
      : gap.priority==='commute' ? 'Try the route at the time you usually travel.'
      : gap.priority==='environment' ? 'Check traffic noise and dust at the property.' : '';
    if(note && !verify.includes(note)) verify.push(note);
  }
  if(!verify.length) verify.push('Confirm opening hours and the actual route from the property.');
  return <>
    <section aria-label="Nearby essentials">
      <div className="flex items-baseline justify-between flex-wrap gap-2 mb-3">
        <h2 className="section-title">Everyday essentials</h2>
        <span className="muted">Mapped listings · Straight-line distances</span>
      </div>
      {!survey ? <div className="skeleton" role="status" aria-label="Checking nearby places"/> :
        <div className="flex flex-wrap overflow-hidden rounded-md border-l border-t border-rule">
          {cards.map(c=><button key={c.key} onClick={()=>onBrowse(c.key)}
            className="min-w-0 flex-1 basis-1/2 lg:basis-[19%] border-r border-b border-rule bg-white hover:bg-navy-50 px-3 sm:px-4 py-3 text-left flex flex-col gap-1.5 focus-visible:-outline-offset-4">
            <span className="w-full break-words flex justify-between gap-1 font-semibold text-primary">{labels[c.key]} <ArrowUpRight size={15} className="shrink-0 text-clay"/></span>
            <span className="text-xl font-semibold tabular-nums">{c.count===null ? <span className="text-sm font-medium">Unavailable</span> :
              <>{c.count} <span className="muted font-normal">{c.lower?'or more mapped':'mapped'}</span></>}</span>
            <span className="muted">{c.nearest!=null ? <><strong className="text-primary">{distance(c.nearest)}</strong> · {c.name||'Name unavailable'}</> :
              c.count===0?'No mapped listing':c.count===null?'Check locally':'Nearest unavailable'}</span>
          </button>)}
        </div>}
      {cards.some(c=>c.lower) && <p className="muted mt-2">Some results were limited by the map provider. More places may be available.</p>}
    </section>
    <section>
      <div className="flex justify-between items-center mb-3 gap-3">
        <h2 className="section-title">What matters for you</h2>
        <button className="text-xs font-semibold text-primary underline underline-offset-4" onClick={onEnvironment}>Water & air</button>
      </div>
      {!survey ? <div className="skeleton"/> :
        <div className="panel grid md:grid-cols-3 gap-5 leading-relaxed">
          {[{name:'Advantages',icon:CheckCircle2,list:strengths,empty:'No clear match confirmed yet.'},
            {name:'Things to consider',icon:CircleAlert,list:concerns,empty:'Map coverage varies. Listings alone cannot show service quality.'},
            {name:'Check on your visit',icon:Search,list:verify,empty:''}].map(({name,icon:Icon,list,empty})=>
            <div key={name} className="space-y-2"><h3 className="flex gap-2 items-center text-primary font-semibold"><Icon size={17}/>{name}</h3>
              {(list.length?list:[empty]).map(t=><p key={t} className="text-slate-700">{t}</p>)}</div>)}
        </div>}
    </section>
  </>;
}

export function Visit({questions,progress,onCheck,signedIn,saved}:{
  questions:VerifyOnSiteQuestion[]; progress:string[]; onCheck:(ids:string[])=>Promise<void>; signedIn:boolean; saved:boolean;
}) {
  const [working,setWorking]=useState(false);
  const [failed,setFailed]=useState(false);
  async function toggle(id:string) {
    if(working) return;
    setWorking(true);setFailed(false);
    try { await onCheck(progress.includes(id)?progress.filter(s=>s!==id):[...progress,id]); }
    catch { setFailed(true); }
    finally { setWorking(false); }
  }
  if(!questions.length) return null;
  return <details className="panel">
    <summary className="cursor-pointer"><CalendarCheck className="inline mr-2" size={18}/>Property visit checklist{' '}
      <span className="ml-3 font-normal text-slate-600">{questions.filter(q=>progress.includes(q.id)).length} of {questions.length} checked</span>
    </summary>
    <p className="muted">{!signedIn?'Sign in to keep progress. Until then, checks last only on this page.':saved?'Private progress saved to your shortlist.':'Checking an item saves this location and your progress to My Shortlist.'} Your checks do not certify the property.</p>
    {failed && <p role="alert" className="text-rose-800">Could not save progress. Please try again.</p>}
    <div className="mt-3 grid sm:grid-cols-2 gap-x-6">{questions.map(q=>
      <label key={q.id} className="flex items-start gap-3 border-t border-rule py-3 cursor-pointer">
        <input type="checkbox" disabled={working} className="mt-0.5 w-4 h-4 shrink-0 accent-primary" checked={progress.includes(q.id)} onChange={()=>toggle(q.id)}/>
        <span className={progress.includes(q.id)?'text-slate-500 line-through':''}>{q.question}</span>
      </label>)}</div>
  </details>;
}
