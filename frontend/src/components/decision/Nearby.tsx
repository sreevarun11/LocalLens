import { lazy, Suspense, useState } from 'react';
import { MapPin, Navigation } from 'lucide-react';
import { categories, distance, labels, measure } from './places';
import type { ModuleResult, LocationDetails, PlacesData, PlaceItem, PriorityKey, SafetyAndCrimeData } from '../../types';
import { hasSurvey } from '../modules/SurveyCoverage';

const InteractiveMapView = lazy(() => import('../map/InteractiveMapView')
  .then(module => ({ default: module.InteractiveMapView })));

interface Props {
  failed:boolean;map:boolean; place:LocationDetails; survey:ModuleResult<PlacesData>|null; safety:ModuleResult<SafetyAndCrimeData>|null;
  items:PlaceItem[]; filter:PriorityKey|null; setFilter:(key:PriorityKey|null)=>void;
  selection:PlaceItem|null; select:(p:PlaceItem|null)=>void;
  radius:number; geometry?:[number,number][]|null; destination?:string;
}
export function Nearby({failed,map, place, survey, safety, items, filter, setFilter, selection, select, radius, geometry, destination}:Props) {
  const [query,setQuery]=useState('');
  const subset=filter ? measure(filter,survey,items,safety) : null;
  const list=(subset?.matches ?? [...items].sort((a,b)=>a.distance_m-b.distance_m)).filter(p=>
    map || [p.name,p.address,p.subcategory,labels[p.category]].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  const limited=survey?.data?.cap_reached || survey?.coverage.result_cap_reached;
  const unavailable=subset ? subset.count==null : !hasSurvey(survey);
  return <section className="space-y-3">
    <div className="flex flex-wrap items-center gap-2">
      <button className="choice" aria-pressed={!filter} onClick={()=>setFilter(null)}>All places</button>
      {categories.map(k=><button className="choice" aria-pressed={filter===k} key={k}
        onClick={()=>setFilter(filter===k?null:k)}>{labels[k]}</button>)}
    </div>
    {limited && <p className="text-xs text-amber-900">Only part of the map result is displayed. Searching this list covers displayed records only.</p>}
    {map ? <Suspense fallback={<div role="status" className="skeleton">Loading the map…</div>}>
        <InteractiveMapView location={place} places={list} selectedPlace={selection} radiusM={radius}
          onSelectPlace={select} routeGeometry={geometry} routeDestinationName={destination} className="h-[min(60vh,550px)] min-h-[320px] w-full"/>
      </Suspense> :
      <div className="flex flex-wrap items-center gap-3 justify-between">
        <input type="search" aria-label="Search mapped results" placeholder="Find a place in these results" className="control w-full sm:w-80 font-normal"
          value={query} onChange={e=>setQuery(e.target.value)}/>
        <span className="muted">{list.length} displayed · Straight-line distances</span>
      </div>}
    {!survey && !failed ? <div aria-label="Loading listings" className="skeleton"/> : !list.length ?
      <p className="panel">{unavailable?'Map coverage is unavailable for this search.':!map && query?'No matching name in the displayed results.':
        limited && subset?.count!==0?'No matching places in the displayed portion of the map.':'No listings mapped in this radius.'}</p> :
    !map && <ul className="panel divide-y divide-rule">
      {list.map(p=><li key={p.category+p.id} className="py-3 flex items-center flex-wrap gap-3">
        <div className="min-w-0 flex-1 basis-44"><strong>{p.name}</strong>
          <p className="muted">{(p.subcategory||labels[p.category]).replace(/_/g,' ')}{p.address && ' · '+p.address}</p>
          {p.rating!=null && <p className="muted">Rating {p.rating}</p>}
        </div>
        <span className="tabular-nums font-semibold">{distance(p.distance_m)}</span>
        <div className="flex gap-2">
          <button className="quiet" onClick={()=>select(p)} aria-label={'Show '+p.name+' on map'}><MapPin size={15}/>Map</button>
          <a className="quiet" target="_blank" rel="noreferrer" aria-label={'Directions to '+p.name}
             href={'https://www.google.com/maps/dir/?api=1&origin='+place.lat+','+place.lng+'&destination='+p.lat+','+p.lng}>
            <Navigation size={15}/>Directions</a>
        </div>
      </li>)}
    </ul>}
    {!map && list.length>0 && <p className="muted">
      {[...new Map(list.map(p=>[p.source_name,p.source_attribution])).entries()].map(([name,url])=>
        url && /^https?:\/\//i.test(url) ? <a key={name} href={url} target="_blank" rel="noreferrer"
          className="underline mr-3">{name}</a> : <span className="mr-3" key={name}>{url||name}</span>)}
    </p>}
    {filter==='parks' && <p className="muted">Parks are a subset of recreation listings. Counts across categories may overlap.</p>}
  </section>;
}
