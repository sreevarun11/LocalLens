import { useEffect, useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { api } from '../../services/api';
import type { LocationDetails } from '../../types';

interface Boundary { name: string; path: string }

export function DistrictAtlas({onSelect}: {onSelect: (place: LocationDetails) => void}) {
  const [districts, setDistricts] = useState<Boundary[]>([]);
  const [active, setActive] = useState('');
  const [hovered, setHovered] = useState('');
  const [places, setPlaces] = useState<LocationDetails[]>([]);
  const [notice, setNotice] = useState('Loading boundaries…');

  useEffect(() => {
    const controller = new AbortController();
    fetch('/districts.json', {signal: controller.signal}).then(r => {
      if (!r.ok) throw new Error();
      return r.json();
    }).then(data => {
      if (!controller.signal.aborted) { setDistricts(data); setNotice(''); }
    }).catch(() => { if (!controller.signal.aborted) setNotice('District boundaries unavailable. Use the locality search.'); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    api.districtPlaces(active, controller.signal).then(rows => {
      if (!controller.signal.aborted) {
        setPlaces(rows);
        setNotice(rows.length ? '' : 'No mapped centres found. Try searching by PIN.');
      }
    }).catch(() => { if (!controller.signal.aborted) setNotice('District listings unavailable. Try the search box.'); });
    return () => controller.abort();
  }, [active]);

  const choose = (name: string) => {
    if (active === name) return;
    setPlaces([]);
    setNotice(name ? 'Loading mapped places…' : '');
    setActive(name);
    setHovered('');
  };
  return <figure className="district-sheet min-w-0">
    <div className="flex items-center justify-between gap-3 border-b border-rule pb-3">
      <span className="eyebrow text-clay">Telangana districts</span>
      <span className="font-mono text-xs text-pine" aria-hidden="true">N ↑</span>
    </div>
    <div className="relative">
      <svg className="block w-full max-h-[375px]" viewBox="0 0 510 470" role="group"
        aria-label="Telangana district map" onPointerLeave={() => setHovered('')}>
        {districts.map(({name, path}) => (
          <path key={name} d={path} fillRule="evenodd" role="button" tabIndex={0}
            aria-label={name} aria-pressed={active === name}
            className="district-shape" onPointerEnter={() => setHovered(name)}
            onFocus={() => setHovered(name)} onBlur={() => setHovered('')} onClick={() => choose(name)}
            onKeyDown={e => {
              if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(name); }
            }}><title>{name}</title></path>
        ))}
      </svg>
      <span className="absolute bottom-2 right-0 text-xs font-mono text-pine pointer-events-none">{hovered || active}</span>
    </div>
    <figcaption className="border-t border-rule pt-3">
      <label className="flex items-center gap-2 justify-between text-xs text-slate-600">
        <span>Explore by district</span>
        <select className="max-w-[56%] border border-rule bg-white p-2 rounded text-sm text-ink"
          value={active} onChange={e => choose(e.target.value)} aria-label="Choose district">
          <option value="">Select district</option>
          {districts.map(d => <option key={d.name}>{d.name}</option>)}
        </select>
      </label>
      {notice && <p role="status" className="mt-2 text-sm">{notice}</p>}
      {places.length > 0 && <div className="grid grid-cols-2 mt-3 gap-x-3" aria-label="Mapped localities">
        {places.map(place => <button key={place.place_id} onClick={() => onSelect(place)}
          className="flex items-center justify-between border-t border-rule py-2 text-xs text-left text-pine hover:underline">
          {place.name}<ArrowUpRight size={14} className="shrink-0"/>
        </button>)}
      </div>}
    </figcaption>
  </figure>;
}
