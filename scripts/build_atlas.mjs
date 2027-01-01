// Equal longitude and latitude scales at the middle parallel of the state.
import { readFileSync, writeFileSync } from 'node:fs';
import config from '../frontend/tailwind.config.js';
const { navy, paper } = config.theme.extend.colors;

const file = p => new URL(p, import.meta.url);
const { features } = JSON.parse(readFileSync(file('../backend/data/telangana_districts.geojson'), 'utf8'));
const polygons = features.map(({geometry, properties}) => ({
  name: properties.district,
  rings: geometry.type === 'Polygon' ? geometry.coordinates : geometry.coordinates.flat()
}));
const points = polygons.flatMap(p => p.rings.flat());
const extent = (i, op) => points.reduce((v, p) => op(v, p[i]), points[0][i]);
const x0 = extent(0, Math.min), y1 = extent(1, Math.max);
const parallel = (y1 + extent(1, Math.min)) / 2;
const width = (extent(0, Math.max) - x0) * Math.cos(parallel * Math.PI / 180);
const height = y1 - extent(1, Math.min);
const scale = Math.min(450 / width, 422 / height);
const project = ([x, y]) => [
  255 + scale * ((x - x0) * Math.cos(parallel * Math.PI / 180) - width / 2),
  235 + scale * (y1 - y - height / 2)
].map(v => +v.toFixed(2));
if (polygons.length !== 33 || new Set(polygons.map(p => p.name)).size !== 33) throw Error('Check district features');
const map = polygons.map(({name, rings}) => ({
  name, path: rings.map(r => 'M'+r.map(p => project(p).join(',')).join('L')+'Z').join('')
})).sort((a,b) => a.name.localeCompare(b.name, 'en'));
writeFileSync(file('../frontend/public/districts.json'), JSON.stringify(map)+'\n');
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 510 470" fill="${navy[600]}" stroke="${paper}" stroke-width="1" fill-rule="evenodd">
${map.map(d => `<path d="${d.path}"/>`).join('\n')}
</svg>`;
writeFileSync(file('../frontend/public/telangana.svg'), svg+'\n');
console.log('Projected district features:', map.length);
