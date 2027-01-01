import type { DistancePreference, PriorityKey } from '../../types';

const labels: Partial<Record<PriorityKey, string>> = {
  healthcare: 'Healthcare', education: 'Education', transport: 'Transit',
  daily_life: 'Essentials', lifestyle: 'Lifestyle', parks: 'Parks',
  safety_infrastructure: 'Emergency services',
};

interface Props {
  priorities: string[];
  value: DistancePreference[];
  onChange: (next: DistancePreference[]) => void;
}

export function DistanceControls({ priorities, value, onChange }: Props) {
  const active = (Object.keys(labels) as PriorityKey[]).filter(key => priorities.includes(key));
  if (!active.length) return null;
  return <fieldset className="min-w-0 border-t border-stone-200 pt-4">
    <legend className="eyebrow pr-2">Preferred distances</legend>
    <p className="text-xs text-slate-600 mb-3">Straight-line distances to mapped facilities. Travel routes can be longer.</p>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {active.map(key => {
        const current = value.find(p => p.priority === key)?.preferred_distance_m;
        const options = [...new Set([300, 500, 800, 1000, 1500, 2000, 3000, 5000, ...(current ? [current] : [])])].sort((a,b) => a-b);
        return <label className="grid gap-1.5 text-xs font-semibold" key={key}>
          {labels[key]}
          <select className="rounded-lg bg-white border border-slate-300 p-2.5 text-sm font-mono" value={current ?? ''}
            onChange={event => {
              const meters = Number(event.target.value);
              const other = value.filter(p => p.priority !== key);
              onChange(meters ? [...other, {priority:key, preferred_distance_m:meters, label:`Within ${meters} m`}] : other);
            }}>
            <option value="">No limit</option>
            {options.map(m => <option value={m} key={m}>{m.toLocaleString()} m</option>)}
          </select>
        </label>;
      })}
    </div>
  </fieldset>;
}
