import { api } from '../../services/api';
import { useEffect, useState } from 'react';
import type { DistancePreference, PriorityKey, ProfileKey } from '../../types';
import { DistanceControls } from '../personalization/DistanceControls';
import { distance, labels } from './places';
import { SlidersHorizontal } from 'lucide-react';

export const PROFILES: { key: ProfileKey; label: string; desc: string }[] = [
  { key: 'family', label: 'Family with Children', desc: 'Prioritizes schools, pediatric clinics, daily groceries, and parks.' },
  { key: 'student', label: 'Student', desc: 'Focuses on universities, transit halts, affordable eateries, and libraries.' },
  { key: 'commuter', label: 'Daily Commuter', desc: 'Prioritizes arterial transit, metro stops, and predictable commute routes.' },
  { key: 'home_buyer', label: 'Home Buyer', desc: 'Broad evaluation of long-term civic infrastructure and environmental depth.' },
  { key: 'first_time_renter', label: 'First-time Renter', desc: 'Convenience essentials, connectivity, and local lifestyle spots.' },
  { key: 'elderly', label: 'Elderly Household', desc: 'Immediate proximity to healthcare, emergency services, and quiet parks.' },
  { key: 'relocation', label: 'General Relocation', desc: 'Review daily essentials, routes and local conditions.' }
];
export const defaultsMap: Record<ProfileKey, PriorityKey[]> = {
      family: ['education', 'healthcare', 'transport', 'daily_life', 'parks'],
      commuter: ['transport', 'commute', 'daily_life', 'safety_infrastructure'],
      student: ['education', 'transport', 'daily_life', 'lifestyle'],
      elderly: ['healthcare', 'daily_life', 'parks', 'safety_infrastructure'],
      first_time_renter: ['transport', 'daily_life', 'lifestyle', 'commute'],
      home_buyer: ['education', 'healthcare', 'transport', 'environment', 'water', 'safety_infrastructure'],
      relocation: ['healthcare', 'education', 'transport', 'daily_life', 'environment', 'safety_infrastructure']
    };
export function Radius({radius, onChange}:{radius:number;onChange:(r:number)=>void}) {
  return <label className="flex items-center justify-between gap-3 text-xs font-medium text-slate-600">
    Radius
    <select className="control" aria-label="Search radius" value={radius} onChange={e=>onChange(Number(e.target.value))}>
      {[500,1000,1500,2000,3000].map(n=><option key={n} value={n}>{distance(n)}</option>)}
    </select>
  </label>;
}

interface Props {
  profile:ProfileKey; priorities:PriorityKey[]; onProfile:(p:ProfileKey)=>void;
  onPriorities:(p:PriorityKey[])=>void; distances:DistancePreference[]; onDistances:(d:DistancePreference[])=>void;
}
export function Preferences({profile,priorities,onProfile,onPriorities,distances,onDistances}:Props) {
  const [open,setOpen]=useState(false);
  return <section className="flex flex-wrap items-center gap-2 sm:gap-4 py-3 border-y border-rule">
    <label className="flex gap-3 items-center text-xs font-medium text-slate-600">
      <span className="hidden sm:inline">Profile</span>
      <select className="control" aria-label="Household profile" value={profile} onChange={e=>onProfile(e.target.value as ProfileKey)}>
        {PROFILES.map(p=><option key={p.key} value={p.key}>{p.label}</option>)}
      </select>
    </label>
    <button className="quiet ml-auto sm:order-last" aria-expanded={open} onClick={()=>setOpen(!open)}>
      <SlidersHorizontal size={15}/> Priorities <span className="text-slate-500">{priorities.length}</span>
    </button>
    {!open && <p className="min-w-0 flex-auto text-xs text-slate-600 leading-relaxed">{priorities.map(k=>labels[k]).join('  ·  ')}</p>}
    {open && <div className="w-full sm:order-last space-y-4">
      <p className="text-sm text-slate-600">Choose what matters most. Selected topics appear first.</p>
      <div className="flex flex-wrap gap-2">{(Object.keys(labels) as PriorityKey[]).map(k=>{
        const on=priorities.includes(k);
        return <button className="choice" key={k} aria-pressed={on}
          disabled={on && priorities.length===1}
          onClick={()=>onPriorities(on ? priorities.filter(x=>x!==k) : [...priorities,k])}>{labels[k]}</button>;
      })}</div>
      <details><summary className="text-sm">Preferred distances</summary>
        <div className="mt-3"><DistanceControls priorities={priorities} value={distances} onChange={onDistances}/></div>
      </details>
    </div>}
  </section>;
}

export function usePreferences(isAuthenticated:boolean, state?:Partial<Pick<Props,'profile'|'priorities'|'distances'>>) {
  const [currentProfile,setCurrentProfile]=useState<ProfileKey>(state?.profile || 'family');
  const [selectedPriorities,setSelectedPriorities]=useState<PriorityKey[]>(state?.priorities || defaultsMap[currentProfile]);
  const [distancePreferences,setDistancePreferences]=useState<DistancePreference[]>(state?.distances || []);
  const [edited,edit]=useState(!!state?.profile);

  // Load saved profile & priorities from user preferences when signed in
  useEffect(() => {
    if (edited || !isAuthenticated) return;
    let cancelled = false;
    api.getPreferences()
      .then((prefs) => {
        if (cancelled || !prefs) return;
        if (prefs.default_profile) {
          const normalizedProfile = (
            prefs.default_profile === 'general' ? 'relocation' : prefs.default_profile
          ) as ProfileKey;
          setCurrentProfile(normalizedProfile);
        }
        if (Array.isArray(prefs.default_priorities) && prefs.default_priorities.length > 0) {
          const normalizedPriorities = prefs.default_priorities.map((p: string) =>
            p === 'safety' ? 'safety_infrastructure' : p
          ) as PriorityKey[];
          setSelectedPriorities(normalizedPriorities);
        }
        if (Array.isArray(prefs.distance_preferences)) {
          setDistancePreferences(prefs.distance_preferences);
        }
      })
      .catch(() => {
        // Non-fatal: continue with default explore profile
      });
    return () => {
      cancelled = true;
    };
  }, [edited,isAuthenticated]);
  return {
    profile:currentProfile, priorities:selectedPriorities, distances:distancePreferences,
    onProfile:(p:ProfileKey)=>{edit(true);setCurrentProfile(p);setSelectedPriorities(defaultsMap[p]);},
    onPriorities:(p:PriorityKey[])=>{edit(true);setSelectedPriorities(p);},
    onDistances:(d:DistancePreference[])=>{edit(true);setDistancePreferences(d);}
  };
}
