import { useState, useEffect, useMemo, useRef } from 'react';
import { SurveyCoverage } from '../components/modules/SurveyCoverage';
import { useNavigate, useLocation } from 'react-router-dom';
import { DistrictAtlas } from '../components/map/DistrictAtlas';
import { SearchBar } from '../components/search/SearchBar';
import { DataSourceDrawer } from '../components/common/DataSourceDrawer';
import { AISynthesisCard, AISummaryData } from '../components/ai/AISynthesisCard';
import { api, isPostalQuery } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Bookmark, ArrowRightLeft, FileText } from 'lucide-react';
import type { LocationDetails, ModuleResult, PlacesData, PlaceItem, ProfileKey, PriorityKey,
  AirQualityData, WaterQualityData, SafetyAndCrimeData } from '../types';
import { PROFILES, Preferences, Radius, usePreferences } from '../components/decision/Preferences';
import { Overview, Visit, type Insights } from '../components/decision/Overview';
import { Nearby } from '../components/decision/Nearby';
import { Environment } from '../components/decision/Environment';
import { Commute, driving, useRoute, type Destination } from '../components/decision/Commute';
import { facilities, placeLabel, samePoint, savePlace, type SavedPlace } from '../components/decision/places';

const views = ['Overview','Nearby','Environment','Map'] as const;

export function ExplorePage() {
  const routeLocation = useLocation();
  const queryName = new URLSearchParams(routeLocation.search).get('q')?.trim() || '';
  const { isAuthenticated } = useAuth();

  const initialRouteLocation = (routeLocation.state as { location?: LocationDetails } | null)?.location || null;
  const [selectedLocation,setSelectedLocation]=useState<LocationDetails|null>(initialRouteLocation);
  const [surveyRadius,setSurveyRadius] = useState<number>(routeLocation.state?.radius || 1500);
  const [destination,setDestination]=useState<Destination|null>(routeLocation.state?.destination || null);
  const prefs = usePreferences(isAuthenticated,routeLocation.state);
  const {profile:currentProfile,onProfile:handleProfileSelect} = prefs;

  // Preload location from query parameter or router state if provided
  useEffect(() => {
    const stateLoc = (routeLocation.state as { location?: LocationDetails } | null)?.location;
    if (stateLoc && (!selectedLocation || selectedLocation.place_id !== stateLoc.place_id)) {
      setSelectedLocation(stateLoc);
      return;
    }

    if (queryName && !selectedLocation) {
      const controller = new AbortController();
      api.resolveSearchLink(queryName, controller.signal)
        .then(details => {
          if (details && !controller.signal.aborted) setSelectedLocation(prev => prev ?? details);
        }).catch(() => {});
      return () => controller.abort();
    }
  }, [routeLocation.search, routeLocation.state]);

  useEffect(()=>{
    if (isAuthenticated && selectedLocation) {
      const {name,lat,lng,provider}=selectedLocation;
      api.addSearchHistory(name,lat,lng,provider).catch(()=>{});
    }
  },[isAuthenticated,selectedLocation]);

  if (!selectedLocation) return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
        <section className="grid items-center gap-9 py-4 lg:grid-cols-[1.08fr_1fr] lg:gap-14">
          <div className="min-w-0">
            <span className="eyebrow text-clay">Telangana / Locality search</span>
            <h1 className="font-display text-ink mt-4">Explore a neighbourhood</h1>
            <p className="text-sm leading-6 my-4 max-w-md text-slate-600">
              Start with a locality or six-digit PIN. Pick a district on the map to browse its towns and villages.
            </p>
            <SearchBar initialValue={isPostalQuery(queryName) ? queryName : ''}
              onLocationSelected={setSelectedLocation} placeholder="Locality or PIN code" />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 my-6">
              <label className="text-sm font-semibold">Your priorities
                <select className="block mt-2 w-full bg-white border border-rule p-2.5 rounded font-normal" value={currentProfile}
                  onChange={e => handleProfileSelect(e.target.value as ProfileKey)}>
                  {PROFILES.map(p => <option value={p.key} key={p.key}>{p.label}</option>)}
                </select>
              </label>
              <label className="text-sm font-semibold">Search radius
                <select className="block mt-2 w-full bg-white border border-rule p-2.5 rounded font-normal" value={surveyRadius}
                  onChange={e => setSurveyRadius(Number(e.target.value))}>
                  {[500,1000,1500,2000,3000].map(m => <option key={m} value={m}>{m < 1000 ? m + ' m' : m/1000 + ' km'}</option>)}
                </select>
              </label>
            </div>
            <dl className="text-sm leading-6">
              {[
                ['Everyday needs', 'Schools, clinics, groceries and their distance from the search point.'],
                ['Getting around', 'Nearby stops and road routes to a destination you choose.'],
                ['Water and air', 'Groundwater assessments, regional air quality and gaps to check on site.']
              ].map(([label, copy]) => <div key={label} className="grid sm:grid-cols-[9rem_1fr] gap-1 border-t border-rule py-3">
                <dt className="font-semibold text-pine">{label}</dt><dd className="text-slate-600">{copy}</dd>
              </div>)}
            </dl>
          </div>
          <DistrictAtlas onSelect={setSelectedLocation}/>
        </section>
    </div>
  );
  return <div className="decision-page space-y-4">
    <header className="grid items-center gap-3 sm:grid-cols-[1fr_auto] lg:grid-cols-[1fr_22rem_auto]">
      <div className="min-w-0 sm:col-span-2 lg:col-span-1">
        <h1 className="font-display">{placeLabel(selectedLocation)}</h1>
        <p className="muted">{[selectedLocation.district,selectedLocation.provider,
          selectedLocation.approximate_postal && !/postal centre/i.test(selectedLocation.provider)?'Approximate postal centre':''].filter(Boolean).join(' · ')}</p>
      </div>
      <SearchBar onLocationSelected={setSelectedLocation} placeholder="Locality or PIN code"/>
      <Radius radius={surveyRadius} onChange={setSurveyRadius}/>
    </header>
    <Preferences {...prefs}/>
    <Research key={[selectedLocation.lat,selectedLocation.lng,surveyRadius,isAuthenticated].join('/')}
      location={selectedLocation} radius={surveyRadius} prefs={prefs} destination={destination} setDestination={setDestination}/>
  </div>;
}

function Research({location,radius,prefs,destination,setDestination}:{
  destination:Destination|null; setDestination:(d:Destination|null)=>void;
  location:LocationDetails; radius:number; prefs:ReturnType<typeof usePreferences>;
}) {
  const navigate=useNavigate();
  const {isAuthenticated}=useAuth();
  const {profile,priorities,distances}=prefs;
  const [view,setView]=useState<typeof views[number]>('Overview');
  const [filter,setFilter]=useState<PriorityKey|null>(null);
  const [selection,select]=useState<PlaceItem|null>(null);
  const [activeDrawer,setActiveDrawer]=useState(false);
  const [saved,setSaved]=useState<SavedPlace>();
  const [saveState,setSaveState]=useState<'checking'|'saving'|'error'|'ready'>('checking');
  const [checked,setChecked]=useState<string[]>([]);
  const [failure,setFailure]=useState(false);
  const [attempt,retry]=useState(0);
  const [placesResult, setPlacesResult] = useState<ModuleResult<PlacesData> | null>(null);
  const [envResult, setEnvResult] = useState<ModuleResult<AirQualityData> | null>(null);
  const [waterResult, setWaterResult] = useState<ModuleResult<WaterQualityData> | null>(null);
  const [crimeResult, setCrimeResult] = useState<ModuleResult<SafetyAndCrimeData> | null>(null);
  const commute=useRoute(location,destination);

  useEffect(()=>{
    let active=true;
    if(isAuthenticated) api.getSavedLocations().then((saved:SavedPlace[])=>{
      if(active) setSaved(saved.find(p=>samePoint(p,location)));
      if(active) setSaveState('ready');
    }).catch(()=>{ if(active) setSaveState('error'); });
    else setSaveState('ready');
    return ()=>{ active=false; };
  },[isAuthenticated,location]);

  useEffect(()=>{
    const controller=new AbortController();
    const {signal}=controller;
    const {lat,lng,locality,name}=location;
    setFailure(false);
    function load<T>(request:Promise<T>, update:(next:T)=>void) {
      request.then(data=>{ if(!signal.aborted) update(data); })
        .catch(()=>{ if(!signal.aborted) setFailure(true); });
    }
    load(api.getPlaces(lat,lng,radius,undefined,signal),setPlacesResult);
    load(api.getEnvironment(lat,lng,signal),setEnvResult);
    load(api.getWater(lat,lng,locality||name,signal),setWaterResult);
    load(api.getCrime(lat,lng,radius,signal),setCrimeResult);
    return ()=>controller.abort();
  },[location,radius,attempt]);

  const payload=useMemo(()=>({
    locality_key:location.place_id||location.name,profile,priorities,distance_preferences:distances,
    places:placesResult || undefined,environment:envResult || undefined,water:waterResult || undefined,
    crime:crimeResult || undefined,commute:commute || undefined,
  }),[location,profile,priorities,distances,placesResult,envResult,waterResult,crimeResult,commute]);
  const [insights,setInsights]=useState<Insights|null>(null);
  const [ai,setAI]=useState<AISummaryData|null>(null);
  const [aiLoading,setAILoading]=useState(false);
  const [aiFailed,setAIFailed]=useState(false);
  const request=useRef<AbortController>();
  useEffect(()=>{
    const controller=new AbortController();
    const {signal}=controller;
    setInsights(null);setAI(null);setAILoading(false);setAIFailed(false);
    const timer=setTimeout(()=>{
      if(payload.places) api.getInsights(payload,signal).then(result=>{
        if(!signal.aborted) setInsights(result);
      }).catch(()=>{ if(!signal.aborted) setFailure(true); });
    },180);
    return ()=>{clearTimeout(timer);controller.abort();request.current?.abort();};
  },[payload,attempt]);

  async function summarize(){
    request.current?.abort();
    request.current=new AbortController();
    const {signal}=request.current;
    setAILoading(true);setAIFailed(false);
    try {
      const summary=await api.getAISummary({...payload,locality_name:location.name},signal);
      if(!signal.aborted) setAI(summary);
    } catch { if(!signal.aborted) setAIFailed(true); }
    finally { if(!signal.aborted) setAILoading(false); }
  }
  const options={location,profile,priorities,distances,radius};
  function requireLogin(){
    navigate('/login',{state:{from:{pathname:'/explore',state:{...options,destination}}}});
  }
  async function save(){
    if(!isAuthenticated) return requireLogin();
    setSaveState('saving');
    try {setSaved(await savePlace(location,radius));setSaveState('ready');}
    catch {setSaveState('error');}
  }
  const items=useMemo(()=>facilities(placesResult,crimeResult),[placesResult,crimeResult]);
  const commutePanel=<Commute from={location} destination={destination} onDestination={setDestination}
    route={commute} onMap={()=>setView('Map')}/>;
  // Editing the destination must keep the same input mounted and focused.
  const earlyRoute=priorities.includes('commute');
  return <div className="space-y-5">
    <nav aria-label="Explore views" className="grid grid-cols-4 sm:flex sm:gap-2 text-xs sm:text-sm">
      {views.map(v=><button key={v} aria-pressed={view===v} onClick={()=>setView(v)}
        className="font-semibold text-primary py-2 sm:px-5 border-b-2 border-transparent aria-pressed:border-primary hover:bg-white">{v}</button>)}
    </nav>
    {failure && <div role="alert">Some information could not load. <button className="underline" onClick={()=>retry(attempt+1)}>Try again</button></div>}
    {view==='Overview' && <>
      {earlyRoute && commutePanel}
      {(!failure||placesResult) && <Overview priorities={priorities} insights={insights} places={items} survey={placesResult}
        safety={crimeResult} water={waterResult} air={envResult} onEnvironment={()=>setView('Environment')}
        onBrowse={key=>{setFilter(key);select(null);setView('Nearby');}}/>}
    </>}
    {view==='Environment' && <Environment failed={failure} air={envResult} water={waterResult} safety={crimeResult}/>}
    {(view==='Nearby'||view==='Map') && <Nearby map={view==='Map'} place={location} survey={placesResult}
      failed={failure} safety={crimeResult} items={items} filter={filter} setFilter={k=>{setFilter(k);select(null);}}
      selection={selection} select={p=>{select(p);if(p)setView('Map');}} radius={radius}
      geometry={driving(commute)?.route_geometry} destination={destination?.name}/>}
    <div className="flex flex-wrap gap-2 items-center">
      <button className="action" disabled={!!saved||saveState==='checking'||saveState==='saving'} onClick={save}>
        <Bookmark size={16}/>{saved?'Shortlisted':saveState==='saving'?'Saving…':'Save'}</button>
      <button className="quiet" onClick={()=>navigate('/compare',{state:{...options,locationA:location,destination}})}>
        <ArrowRightLeft size={16}/>Compare</button>
      <button className="quiet" onClick={()=>isAuthenticated?navigate('/reports/create',{state:options}):requireLogin()}>
        <FileText size={16}/>Generate report</button>
      {saveState==='error' && <span role="alert">Could not access your shortlist. Try saving again.</span>}
    </div>
    {view==='Overview' && <>
      {saveState!=='checking' && saveState!=='error' && <Visit questions={insights?.verify_on_site||[]} saved={!!saved} signedIn={isAuthenticated}
        progress={saved?.visit_checks || checked} onCheck={async ids=>{
          if(!isAuthenticated) return setChecked(ids);
          const item=saved || await savePlace(location,radius);
          const result=await api.updateVisit(item.id,ids);
          setSaved({...item,visit_checks:result.completed});
        }}/>}
      {!earlyRoute && commutePanel}
    </>}
    {view==='Map' && commutePanel}
    <details className="panel">
      <summary>Sources and supporting evidence</summary>
      <SurveyCoverage places={placesResult} environment={envResult} water={waterResult} safety={crimeResult}/>
      {placesResult && <button className="quiet my-3" onClick={()=>setActiveDrawer(true)}>Map sources and limitations</button>}
      {insights?.findings.map(f=><div key={f.id} className="border-t border-rule py-3">
        <strong>{f.headline}</strong><p>{f.detail}</p>
        <span className="muted break-all">{f.evidence_ids.join(' · ')}</span>
      </div>)}
      {aiFailed && <p role="alert">The extra summary is unavailable. Refer to the findings above.</p>}
      {ai||aiLoading ? <AISynthesisCard summary={ai} isLoading={aiLoading} onRefresh={summarize} localityName={location.name}/>
        : placesResult && <button className="quiet" onClick={summarize}>Summarize the evidence</button>}
    </details>
      {/* Data Source Drawer */}
      {placesResult && (
        <DataSourceDrawer
          isOpen={activeDrawer}
          onClose={() => setActiveDrawer(false)}
          title="Data Provenance & Source Attributions"
          status={placesResult.status}
          provenanceKind={placesResult.provenance_kind}
          sources={placesResult.sources}
          coverage={placesResult.coverage}
          fetchedAt={placesResult.fetched_at}
          sourceUpdatedAt={placesResult.source_updated_at}
          measuredAt={placesResult.measured_at}
          limitations={placesResult.limitations}
          absenceCaveat="Notice: Missing records in an external map database do not establish physical non-existence. OpenStreetMap and third-party listings are subject to mapping coverage density."
        />
      )}
  </div>;
}
