import React, { useEffect, useRef, useState } from 'react';
import {
  Map as MapLibreMap,
  Marker as MapLibreMarker,
  NavigationControl,
  GeoJSONSource,
  LngLatBounds,
  setWorkerUrl
} from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import maplibreglWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { Layers, Navigation, X, AlertCircle } from 'lucide-react';
import { PlaceItem, LocationDetails, CategoryKey } from '../../types';

// Explicitly configure worker URL for Vite bundler compatibility
setWorkerUrl(maplibreglWorkerUrl);

interface InteractiveMapViewProps {
  location: LocationDetails | null;
  places?: PlaceItem[];
  selectedPlace?: PlaceItem | null;
  onSelectPlace?: (place: PlaceItem | null) => void;
  radiusM?: number;
  activeCategories?: string[];
  routeGeometry?: [number, number][] | null;
  routeDestinationName?: string | null;
  className?: string;
}

const CATEGORY_COLORS: Record<CategoryKey, { bg: string; label: string }> = {
  healthcare: { bg: 'bg-fuchsia-800', label: 'Healthcare' },
  education: { bg: 'bg-blue-600', label: 'Education' },
  safety_infrastructure: { bg: 'bg-violet-700', label: 'Safety Infra' },
  daily_life: { bg: 'bg-clay', label: 'Daily Life' },
  transport: { bg: 'bg-sky-700', label: 'Transport' },
  lifestyle: { bg: 'bg-primary', label: 'Lifestyle' }
};

/**
 * Generates an accurate GeoJSON circle polygon (64 vertices)
 * using standard spherical geodesic formulas.
 */
function createGeoJSONCircle(
  center: [number, number],
  radiusInMeters: number,
  points = 64
): GeoJSON.Feature<GeoJSON.Polygon> {
  const coords: [number, number][] = [];
  const [lng, lat] = center;
  const earthRadius = 6371008.8; // meters
  const latRad = (lat * Math.PI) / 180;
  const lngRad = (lng * Math.PI) / 180;
  const dByR = radiusInMeters / earthRadius;

  for (let i = 0; i <= points; i++) {
    const bearing = (i * 2 * Math.PI) / points;
    const pointLatRad = Math.asin(
      Math.sin(latRad) * Math.cos(dByR) +
      Math.cos(latRad) * Math.sin(dByR) * Math.cos(bearing)
    );
    const pointLngRad = lngRad + Math.atan2(
      Math.sin(bearing) * Math.sin(dByR) * Math.cos(latRad),
      Math.cos(dByR) - Math.sin(latRad) * Math.sin(pointLatRad)
    );
    coords.push([(pointLngRad * 180) / Math.PI, (pointLatRad * 180) / Math.PI]);
  }

  return {
    type: 'Feature',
    properties: {},
    geometry: {
      type: 'Polygon',
      coordinates: [coords]
    }
  };
}

export const InteractiveMapView: React.FC<InteractiveMapViewProps> = ({
  location,
  places = [],
  selectedPlace = null,
  onSelectPlace,
  radiusM = 1500,
  activeCategories,
  routeGeometry = null,
  routeDestinationName = null,
  className = ''
}) => {
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<MapLibreMap | null>(null);
  const markersRef = useRef<MapLibreMarker[]>([]);
  const centerMarkerRef = useRef<MapLibreMarker | null>(null);
  const routeDestMarkerRef = useRef<MapLibreMarker | null>(null);
  const [mapLoaded, setMapLoaded] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const [tilted, setTilted] = useState(false);
  const motionDuration = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 750;
  const [activePopupPlace, setActivePopupPlace] = useState<PlaceItem | null>(null);

  const styleUrl = import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/liberty';

  // Filter places by active categories if specified
  const filteredPlaces = places.filter(
    (p) => !activeCategories || activeCategories.length === 0 || activeCategories.includes(p.category)
  );

  // Initialize MapLibre map instance
  useEffect(() => {
    if (!mapContainerRef.current || !location) return;

    setMapError(null);
    setMapLoaded(false);

    let map: MapLibreMap;
    try {
      map = new MapLibreMap({
        container: mapContainerRef.current,
        style: styleUrl,
        center: [location.lng, location.lat],
        zoom: 14,
        attributionControl: false
      });
    } catch (err: any) {
      setMapError('Unable to initialize WebGL map canvas. Please verify hardware acceleration is enabled.');
      return;
    }

    // Add navigation controls (zoom in/out)
    map.addControl(new NavigationControl({ showCompass: true }), 'top-right');
    map.on('pitchend', () => setTilted(map.getPitch() > 1));

    map.on('load', () => {
      const tokens = getComputedStyle(document.documentElement);
      const primary = tokens.getPropertyValue('--primary').trim();
      if (!map.getSource('survey-radius')) {
        map.addSource('survey-radius', {
          type: 'geojson',
          data: createGeoJSONCircle([location.lng, location.lat], radiusM)
        });

        map.addLayer({
          id: 'survey-radius-fill',
          type: 'fill',
          source: 'survey-radius',
          paint: {
            'fill-color': primary,
            'fill-opacity': 0.08
          }
        });

        map.addLayer({
          id: 'survey-radius-stroke',
          type: 'line',
          source: 'survey-radius',
          paint: {
            'line-color': primary,
            'line-width': 2,
            'line-opacity': 0.65
          }
        });

        // Commute Road Route GeoJSON Source and Layers
        map.addSource('commute-route', {
          type: 'geojson',
          data: {
            type: 'Feature',
            properties: {},
            geometry: {
              type: 'LineString',
              coordinates: []
            }
          }
        });

        map.addLayer({
          id: 'commute-route-casing',
          type: 'line',
          source: 'commute-route',
          layout: {
            'line-join': 'round',
            'line-cap': 'round'
          },
          paint: {
            'line-color': tokens.getPropertyValue('--ink').trim(),
            'line-width': 6,
            'line-opacity': 0.7
          }
        });

        map.addLayer({
          id: 'commute-route-line',
          type: 'line',
          source: 'commute-route',
          layout: {
            'line-join': 'round',
            'line-cap': 'round'
          },
          paint: {
            'line-color': tokens.getPropertyValue('--route').trim(),
            'line-width': 4,
            'line-opacity': 0.95
          }
        });
      }

      setMapLoaded(true);
    });

    map.on('error', (e: { error?: { message?: string } }) => {
      const msg = e.error?.message || '';
      if (msg.includes('WebGL')) {
        setMapError('WebGL rendering error. Your browser may have disabled hardware acceleration.');
      } else if (msg.includes('Worker failed to load')) {
        setMapError('Map rendering could not start. The list of nearby places is still available.');
      } else if (msg.toLowerCase().includes('style') && (msg.includes('fetch') || msg.includes('parse') || msg.includes('Failed'))) {
        setMapError('Map tiles are unavailable. You can still browse the survey below.');
      }
    });

    mapInstanceRef.current = map;

    return () => {
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      if (centerMarkerRef.current) {
        centerMarkerRef.current.remove();
        centerMarkerRef.current = null;
      }
      if (routeDestMarkerRef.current) {
        routeDestMarkerRef.current.remove();
        routeDestMarkerRef.current = null;
      }
      map.remove();
      mapInstanceRef.current = null;
      setMapLoaded(false);
    };
  }, [location?.place_id, styleUrl]);

  // Update center position and survey radius when location or radius changes
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map || !mapLoaded || !location) return;

    const centerCoords: [number, number] = [location.lng, location.lat];

    // Fly to updated coordinates
    map.flyTo({
      center: centerCoords,
      duration: motionDuration()
    });

    // Update survey radius GeoJSON polygon
    const circleSource = map.getSource('survey-radius') as GeoJSONSource | undefined;
    if (circleSource) {
      circleSource.setData(createGeoJSONCircle(centerCoords, radiusM));
    }

    // Update center beacon marker
    if (centerMarkerRef.current) {
      centerMarkerRef.current.remove();
      centerMarkerRef.current = null;
    }

    const beaconEl = document.createElement('div');
    beaconEl.className = 'relative flex items-center justify-center cursor-pointer';
    beaconEl.title = `Selected Location: ${location.name}`;
    beaconEl.innerHTML = `
      <span class="animate-ping absolute inline-flex h-8 w-8 rounded-full bg-teal-400 opacity-75"></span>
      <div class="relative z-10 w-6 h-6 rounded-full bg-teal-700 border-2 border-white shadow-lg flex items-center justify-center">
        <svg class="w-3.5 h-3.5 text-white" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z"/>
        </svg>
      </div>
    `;

    centerMarkerRef.current = new MapLibreMarker({ element: beaconEl, anchor: 'center' })
      .setLngLat(centerCoords)
      .addTo(map);
  }, [location, radiusM, mapLoaded]);

  const [camera, refreshCamera] = useState(0);
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!mapLoaded || !map) return;
    const refresh = () => refreshCamera(n => n + 1);
    map.on('moveend', refresh);
    return () => { map.off('moveend', refresh); };
  }, [mapLoaded]);

  // Update place markers when places, active categories, or selection changes
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map || !mapLoaded) return;

    // Clear old place markers
    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    // Recalculate screen-space groups after zooming. Leave a selected point independent.
    const groups = new Map<string, PlaceItem[]>();
    for (const place of filteredPlaces) {
      if (!Number.isFinite(place.lat) || !Number.isFinite(place.lng)) continue;
      const point = map.project([place.lng, place.lat]);
      const group = filteredPlaces.length > 20 && map.getZoom() < 16 && selectedPlace?.id !== place.id
        ? Math.floor(point.x / 36) + '/' + Math.floor(point.y / 36)
        : 'point-' + place.id;
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group)!.push(place);
    }

    groups.forEach(group => {
      const place = group[0];
      if (group.length > 1) {
        const cluster = document.createElement('button');
        cluster.type = 'button';
        cluster.className = 'bg-primary text-white border-2 border-white w-9 h-9 rounded-full font-bold shadow-sm';
        cluster.textContent = String(group.length);
        cluster.setAttribute('aria-label', 'Zoom to ' + group.length + ' facilities');
        cluster.onclick = event => {
          event.stopPropagation();
          map.easeTo({center:[place.lng,place.lat], zoom:map.getZoom()+2, duration:motionDuration()});
        };
        markersRef.current.push(new MapLibreMarker({element:cluster}).setLngLat([place.lng,place.lat]).addTo(map));
        return;
      }

      const isSelected = selectedPlace?.id === place.id;
      const catMeta = CATEGORY_COLORS[place.category];

      const markerEl = document.createElement('button');
      markerEl.type = 'button';
      markerEl.title = `${place.name} (${place.distance_m}m)`;
      markerEl.className = `group cursor-pointer transition-transform duration-150 hover:scale-125 focus:outline-none ${
        isSelected ? 'scale-125 z-20' : 'z-10'
      }`;

      const pinDot = document.createElement('div');
      pinDot.className = `w-4 h-4 rounded-full border-2 ${
        isSelected
          ? 'border-slate-900 shadow-md ring-2 ring-teal-400 scale-110'
          : 'border-white shadow-xs'
      }`;
      pinDot.classList.add(catMeta?.bg || 'bg-slate-600');
      markerEl.appendChild(pinDot);

      markerEl.addEventListener('click', (e) => {
        e.stopPropagation();
        setActivePopupPlace(place);
        if (onSelectPlace) onSelectPlace(place);
      });

      const marker = new MapLibreMarker({ element: markerEl, anchor: 'center' })
        .setLngLat([place.lng, place.lat])
        .addTo(map);

      markersRef.current.push(marker);
    });
  }, [camera, filteredPlaces, selectedPlace?.id, mapLoaded, onSelectPlace]);

  // Pan to externally selected place
  useEffect(() => {
    setActivePopupPlace(selectedPlace);
    if (selectedPlace) {
      const map = mapInstanceRef.current;
      if (map && mapLoaded && typeof selectedPlace.lng === 'number' && typeof selectedPlace.lat === 'number') {
        map.flyTo({
          center: [selectedPlace.lng, selectedPlace.lat],
          zoom: Math.max(map.getZoom(), 14.5),
          duration: motionDuration()
        });
      }
    }
  }, [selectedPlace, mapLoaded]);

  // Handle route geometry updates and bounds fitting
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map || !mapLoaded) return;

    const routeSource = map.getSource('commute-route') as GeoJSONSource | undefined;
    if (!routeSource) return;

    if (routeGeometry && routeGeometry.length > 1) {
      routeSource.setData({
        type: 'Feature',
        properties: {},
        geometry: {
          type: 'LineString',
          coordinates: routeGeometry
        }
      });

      // Fit bounds to encompass the entire route
      const bounds = routeGeometry.reduce(
        (b, coord) => b.extend(coord as [number, number]),
        new LngLatBounds(routeGeometry[0] as [number, number], routeGeometry[0] as [number, number])
      );
      map.fitBounds(bounds, { padding: 60, maxZoom: 15, duration: motionDuration() });

      // Add/update destination marker at the last coordinate
      if (routeDestMarkerRef.current) {
        routeDestMarkerRef.current.remove();
        routeDestMarkerRef.current = null;
      }
      const destCoord = routeGeometry[routeGeometry.length - 1];
      const destEl = document.createElement('div');
      destEl.className = 'w-6 h-6 rounded-full bg-rose-600 border-2 border-white shadow-lg flex items-center justify-center text-white text-[10px] font-bold';
      destEl.title = routeDestinationName || 'Route Destination';
      destEl.innerHTML = '★';

      const destMarker = new MapLibreMarker({ element: destEl, anchor: 'center' })
        .setLngLat(destCoord as [number, number])
        .addTo(map);
      routeDestMarkerRef.current = destMarker;

    } else {
      routeSource.setData({
        type: 'Feature',
        properties: {},
        geometry: {
          type: 'LineString',
          coordinates: []
        }
      });
      if (routeDestMarkerRef.current) {
        routeDestMarkerRef.current.remove();
        routeDestMarkerRef.current = null;
      }
    }
  }, [routeGeometry, routeDestinationName, mapLoaded]);

  // If no location has been selected yet
  if (!location) {
    return (
      <div className={`relative bg-slate-100 rounded-3xl border border-slate-200 flex flex-col items-center justify-center p-8 text-center min-h-[440px] ${className}`}>
        <div className="w-14 h-14 bg-teal-50 border border-teal-200 rounded-2xl flex items-center justify-center text-teal-600 mb-3 shadow-xs">
          <Navigation className="w-7 h-7" />
        </div>
        <h3 className="font-display font-semibold text-base text-slate-800">
          No Locality Selected
        </h3>
        <p className="text-xs text-slate-500 max-w-xs mt-1">
          Search for an area or PIN code above to view interactive map boundaries, amenities, and evidence data.
        </p>
      </div>
    );
  }

  return (
    <div className={`relative bg-slate-900 rounded-3xl border border-slate-200 overflow-hidden shadow-xs flex flex-col ${className}`}>
      {/* Map Header Status & Mode Info */}
      <div className="absolute top-3 left-3 right-14 z-20 flex flex-col items-start gap-2 pointer-events-none">
        <div className="pointer-events-auto max-w-full bg-white/95 backdrop-blur-xs px-3 py-1.5 rounded-xl border border-slate-200 shadow-xs flex items-center gap-2 text-xs">
          <span className="w-2.5 h-2.5 rounded-full bg-primary" />
          <span className="font-bold text-slate-900 truncate max-w-[24vw] sm:max-w-[180px]">
            {location.name}
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-600 font-medium">
            {(radiusM / 1000).toFixed(1)} km radius
          </span>
        </div>

        {mapLoaded && <button type="button" aria-pressed={tilted} aria-label="Tilt map"
          onClick={() => mapInstanceRef.current?.easeTo({pitch: tilted ? 0 : 48, bearing: tilted ? 0 : -15, duration: motionDuration()})}
          className="pointer-events-auto bg-white text-teal-800 px-3 py-2 rounded-lg border border-stone-200 shadow-xs flex items-center gap-2 text-xs">
          <Layers className="w-3.5 h-3.5 text-teal-600" />
          <span className="font-semibold">
            {tilted ? 'Flat view' : 'Tilt map'}
          </span>
        </button>}
      </div>

      {/* Map Canvas / Error State */}
      {mapError ? (
        <div className="w-full h-full min-h-[460px] bg-slate-100 flex flex-col items-center justify-center p-6 text-center">
          <AlertCircle className="w-8 h-8 text-amber-600 mb-2" />
          <p className="text-sm font-semibold text-slate-800">{mapError}</p>
          <p className="text-xs text-slate-500 max-w-xs mt-1">
            OpenStreetMap vector tiles require WebGL support.
          </p>
        </div>
      ) : (
        <div ref={mapContainerRef} className="w-full h-full min-h-[460px]" />
      )}

      {/* OpenFreeMap / OpenStreetMap Attribution */}
      <div className="absolute bottom-2 left-2 z-10 bg-white/90 backdrop-blur-xs px-2 py-1 rounded-md text-[10px] text-slate-600 border border-slate-200">
        Map tiles ©{' '}
        <a
          href="https://openfreemap.org"
          target="_blank"
          rel="noopener noreferrer"
          className="underline text-teal-700"
        >
          OpenFreeMap
        </a>{' '}
        | Data ©{' '}
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noopener noreferrer"
          className="underline text-teal-700"
        >
          OpenStreetMap contributors
        </a>
      </div>

      {/* Selected Marker Popup / Details Card */}
      {activePopupPlace && (
        <div className="absolute bottom-4 left-4 right-4 z-30 sm:left-auto sm:right-4 sm:max-w-xs bg-white p-4 rounded-2xl border border-slate-200 shadow-xl animate-in slide-in-from-bottom-2 duration-150">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span
                className={`text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full text-white ${
                  CATEGORY_COLORS[activePopupPlace.category]?.bg || 'bg-slate-600'
                }`}
              >
                {CATEGORY_COLORS[activePopupPlace.category]?.label || activePopupPlace.category}
              </span>
              <h4 className="font-display font-bold text-sm text-navy-900 mt-1 line-clamp-1">
                {activePopupPlace.name}
              </h4>
            </div>
            <button
              onClick={() => {
                setActivePopupPlace(null);
                if (onSelectPlace) onSelectPlace(null);
              }}
              className="p-1 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-100 cursor-pointer"
              title="Close popup"
              type="button"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="mt-2 text-xs text-slate-600 space-y-1">
            {activePopupPlace.address && (
              <p className="text-[11px] text-slate-500 line-clamp-1">
                {activePopupPlace.address}
              </p>
            )}
            <div className="flex items-center justify-between text-[11px] pt-1 border-t border-slate-100 mt-2">
              <span className="font-semibold text-navy-900">
                {activePopupPlace.distance_m} m straight-line
              </span>
              <span className="text-slate-400">
                Source: {activePopupPlace.source_name}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
