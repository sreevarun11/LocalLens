import { useEffect, useState } from 'react';
import { SearchBar } from '../search/SearchBar';
import { api } from '../../services/api';
import type { CommuteData, Coordinates, LocationDetails, ModuleResult } from '../../types';

const COMMUTE_PRESETS = [
  { id: 'hitec_city', name: 'HITEC City (Cyber Towers)', coords: { lat: 17.4504, lng: 78.3808 } },
  { id: 'secunderabad', name: 'Secunderabad Railway Station', coords: { lat: 17.4334, lng: 78.5015 } },
  { id: 'rgia_airport', name: "Rajiv Gandhi Int'l Airport (RGIA)", coords: { lat: 17.2403, lng: 78.4294 } },
  { id: 'gachibowli_fin', name: 'Gachibowli Financial District', coords: { lat: 17.4156, lng: 78.3429 } }
];

export type Destination = Coordinates & { name:string };
type RouteResult = ModuleResult<CommuteData>;
export function useRoute(from: LocationDetails | null, to: Destination | null) {
  const [route, set]=useState<{from:LocationDetails; to:Destination; result:RouteResult|null}>();
  useEffect(()=>{
    if(!from || !to) { set(undefined); return; }
    const controller = new AbortController();
    api.getCommute({lat:from.lat,lng:from.lng},{lat:to.lat,lng:to.lng},to.name, controller.signal)
      .then(result=>{ if(!controller.signal.aborted) set({from,to,result}); })
      .catch(()=>{ if(!controller.signal.aborted) set({from,to,result:null}); });
    return ()=>controller.abort();
  },[from,to]);
  return route && route.from===from && route.to===to ? route.result : undefined;
}
export function driving(route?:RouteResult|null) {
  const drive = route?.data?.modes.driving;
  return route && ['limited','available'].includes(route.status) && drive?.status==='available' &&
    drive.mode==='driving' && drive.distance_m!=null && drive.duration_min!=null ? drive : null;
}
export function Commute({from,second,destination,onDestination,route,other,onMap}:{
  from:LocationDetails;second?:LocationDetails; destination:Destination|null;onDestination:(to:Destination|null)=>void;
  route?:RouteResult|null;other?:RouteResult|null;onMap?:()=>void;
}) {
  const a=driving(route), b=driving(other);
  const show=(start:LocationDetails,result?:RouteResult|null)=>{
    const mode=driving(result);
    return <div className="min-w-0" key={start.place_id}>
      <p className="muted">From {start.name}</p>
      {result===undefined ? <p role="status">Looking up the route…</p> : mode ?
        <p className="text-primary font-semibold text-base">About {mode.duration_min} min · {Number((mode.distance_m! / 1000).toFixed(2))} km by road</p>
        : <p>Driving route unavailable. Try another destination.</p>}
    </div>;
  };
  return <section className="panel space-y-3">
    <h2 className="section-title">Your commute</h2>
    <SearchBar onLocationSelected={onDestination} onEdit={()=>onDestination(null)} initialValue={destination?.name} placeholder="Workplace, college or destination"/>
    {!destination && <details><summary>Common destinations</summary><div className="flex flex-wrap gap-2">
      {COMMUTE_PRESETS.map(p=><button type="button" className="quiet" key={p.id}
        onClick={()=>onDestination({...p.coords,name:p.name})}>{p.name}</button>)}
    </div></details>}
    {destination && <>
      <div className="flex justify-between items-center gap-3"><strong>Driving to {destination.name}</strong>
        <button className="underline" onClick={()=>onDestination(null)}>Clear destination</button></div>
      <div className="grid gap-3 sm:grid-cols-2" aria-live="polite">
        {show(from,route)}{second && show(second,other)}
      </div>
      {second && a && b && a.provider===b.provider && !!a.provider && a.data_kind===b.data_kind && a.duration_min!==b.duration_min &&
        <p>The estimated drive from {a.duration_min! < b.duration_min! ? from.name : second.name} is {Math.abs(a.duration_min!-b.duration_min!)} min shorter.</p>}
      {onMap && !!a?.route_geometry?.length && <button className="quiet" onClick={onMap}>View driving route on map</button>}
      <p className="muted">{[...new Set([a?.provider,b?.provider].filter(Boolean))].join(', ')} Road estimates exclude live traffic. Walking routes and transit schedules are unavailable.</p>
    </>}
  </section>;
}
