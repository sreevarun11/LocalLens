import React, { useState, useEffect, useRef } from 'react';
import { Search, MapPin, Navigation, Loader2, X, AlertCircle } from 'lucide-react';
import { api, isPostalQuery } from '../../services/api';
import { AutocompletePrediction, LocationDetails } from '../../types';

interface SearchBarProps {
  onLocationSelected: (location: LocationDetails) => void;
  onEdit?: () => void;
  placeholder?: string;
  initialValue?: string;
  className?: string;
  autoFocus?: boolean;
}

export const SearchBar: React.FC<SearchBarProps> = ({
  onLocationSelected,
  onEdit,
  placeholder = 'Search a locality, landmark or PIN code…',
  initialValue = '',
  className = '',
  autoFocus = false,
}) => {
  const listId = React.useId();
  const [query, setQuery] = useState(initialValue);
  const [predictions, setPredictions] = useState<AutocompletePrediction[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [geoError, setGeoError] = useState<string | null>(null);
  const [isLocating, setIsLocating] = useState(false);

  const [searchText, setSearchText] = useState('');
  const [feedback, setFeedback] = useState('');
  const revision = useRef(0);
  useEffect(() => () => { revision.current++; }, []);
  const changeQuery = (value: string, search = false) => {
    setQuery(value);
    setSearchText(search ? value : '');
    setIsLoading(false);
    ++revision.current;
    setFeedback('');
    setIsLocating(false);
    setPredictions([]);
    setIsOpen(false);
    setActiveIndex(-1);
    setGeoError(null);
  };
  const sessionTokenRef = useRef<string>(Math.random().toString(36).substring(2, 15));
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Sync external initialValue changes (e.g. URL param preload)
  useEffect(() => {
    // Clearing the parent selection while editing must not erase the search in progress.
    if (onEdit && !initialValue && searchText) return;
    changeQuery(initialValue, isPostalQuery(initialValue));
  }, [initialValue]);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  useEffect(() => {
    const term = searchText.trim();
    if (/^\d+$/.test(term) && !/^[1-9]\d{5}$/.test(term)) {
      setFeedback('Enter a six-digit Indian PIN code.');
      return;
    }
    if (term.length < 2) return;
    const current = revision.current;
    const controller = new AbortController();
    setIsLoading(true);
    const timeoutId = setTimeout(async () => {
      try {
        const results = await api.getAutocomplete(searchText, sessionTokenRef.current, controller.signal);
        if (controller.signal.aborted || current !== revision.current) return;
        setPredictions(results);
        setIsOpen(results.length > 0 && document.activeElement === inputRef.current);
        if (results.length > 1 && isPostalQuery(term)) {
          setFeedback('This PIN covers several localities. Choose one from the list.');
        }
        if (!results.length) setFeedback('No matching places. Check the spelling or try a nearby locality.');
      } catch (error) {
        if (controller.signal.aborted || current !== revision.current) return;
        setFeedback(error instanceof Error && (error.message === 'timeout' || error.name === 'TimeoutError')
          ? 'Search timed out. Try again in a moment.'
          : 'Search service unavailable. Check your connection or try again later.');
      } finally {
        if (!controller.signal.aborted && current === revision.current) setIsLoading(false);
      }
    }, 350);
    return () => {
      clearTimeout(timeoutId);
      controller.abort();
    };
  }, [searchText]);

  const handleSelectPrediction = async (pred: AutocompletePrediction) => {
    changeQuery(pred.description);
    const current = revision.current;
    setIsOpen(false);
    setIsLoading(true);
    setGeoError(null);

    try {
      const details = await api.getLocationDetails(pred.place_id, sessionTokenRef.current);
      if (current !== revision.current) return;
      // Reset session token after successful selection
      sessionTokenRef.current = Math.random().toString(36).substring(2, 15);
      onLocationSelected(details);
    } catch (err: any) {
      if (current === revision.current) setGeoError('Could not load details for this location. Please try another.');
    } finally {
      if (current === revision.current) setIsLoading(false);
    }
  };

  const handleUseCurrentLocation = () => {
    setGeoError(null);

    // Browser restriction check (Geolocation requires HTTPS or localhost)
    if (typeof window !== 'undefined' && window.isSecureContext === false && window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
      setGeoError('Location access requires a secure connection (HTTPS) or localhost. Search for a location manually instead.');
      return;
    }

    if (!navigator.geolocation) {
      setGeoError('Geolocation is not supported by your browser. Search for a location manually instead.');
      return;
    }

    changeQuery(query);
    const current = revision.current;
    setIsLocating(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const lat = pos.coords.latitude;
          const lng = pos.coords.longitude;
          const details = await api.reverseGeocode(lat, lng);
          if (current !== revision.current) return;
          changeQuery(details.formatted_address || details.name);
          setGeoError(null);
          onLocationSelected(details);
        } catch (err) {
          if (current === revision.current) setGeoError('Unable to identify your locality from current coordinates. Search for a location manually instead.');
        } finally {
          setIsLocating(false);
        }
      },
      (err) => {
        if (current !== revision.current) return;
        setIsLocating(false);
        if (err.code === err.PERMISSION_DENIED) {
          setGeoError('Location access was denied. Search for a location manually instead.');
        } else if (err.code === err.TIMEOUT) {
          setGeoError('Location signal timed out. Search for a location manually instead.');
        } else if (err.code === err.POSITION_UNAVAILABLE) {
          setGeoError('Location information is unavailable. Search for a location manually instead.');
        } else {
          setGeoError('Unable to detect your current location. Search for a location manually instead.');
        }
      },
      { timeout: 10000, enableHighAccuracy: true, maximumAge: 0 }
    );
  };

  const handleManualSearchFocus = () => {
    setGeoError(null);
    inputRef.current?.focus();
  };

  useEffect(() => {
    if (isOpen && activeIndex >= 0) document.getElementById(`${listId}-${activeIndex}`)?.scrollIntoView({ block: 'nearest' });
  }, [isOpen, activeIndex, listId]);

  // Keyboard navigation for ARIA combobox
  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (predictions.length && e.key === 'ArrowDown') setIsOpen(true);
    if (!predictions.length || (!isOpen && e.key !== 'ArrowDown')) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (prev < predictions.length - 1 ? prev + 1 : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (prev > 0 ? prev - 1 : predictions.length - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (activeIndex < 0 && predictions.length > 1 && isPostalQuery(query)) return;
      handleSelectPrediction(predictions[activeIndex >= 0 ? activeIndex : 0]);
    } else if (e.key === 'Escape') {
      setIsOpen(false);
    }
  };

  return (
    <div ref={containerRef} className={`relative w-full ${className}`}>
      {/* Input container */}
      <div className="relative flex items-center">
        <div className="absolute left-4 pointer-events-none text-slate-400">
          {isLoading ? (
            <Loader2 className="w-5 h-5 animate-spin text-teal-600" />
          ) : (
            <Search className="w-5 h-5 text-teal-600" />
          )}
        </div>

        <input
          ref={inputRef}
          type="text"
          role="combobox" autoComplete="off" maxLength={100} aria-busy={isLoading}
          aria-expanded={isOpen}
          aria-autocomplete="list"
          aria-label={placeholder}
          aria-controls={listId}
          aria-activedescendant={isOpen && activeIndex >= 0 ? `${listId}-${activeIndex}` : undefined}
          autoFocus={autoFocus}
          value={query}
          onChange={(e) => { changeQuery(e.target.value, true); onEdit?.(); }}
          onFocus={() => predictions.length > 0 && setIsOpen(true)}
          onBlur={() => setIsOpen(false)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className="w-full pl-12 pr-20 sm:pr-28 py-3.5 bg-white text-slate-900 placeholder-slate-400 text-base rounded-2xl border border-slate-300 shadow-sm focus:border-teal-500 focus:ring-4 focus:ring-teal-500/10 outline-none transition-all"
        />

        {/* Clear and GPS buttons */}
        <div className="absolute right-3 flex items-center gap-1.5">
          {query && (
            <button
              onClick={() => {
                changeQuery('');
                onEdit?.();
              }}
              className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg"
              title="Clear search"
              type="button"
            >
              <X className="w-4 h-4" />
            </button>
          )}

          <button
            onClick={handleUseCurrentLocation}
            disabled={isLocating}
            className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-xl transition-colors disabled:opacity-50"
            title="Use current location"
            type="button"
          >
            {isLocating ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-teal-600" />
            ) : (
              <Navigation className="w-3.5 h-3.5 text-teal-600" />
            )}
            <span className="hidden sm:inline">GPS</span>
          </button>
        </div>
      </div>

      <div role="status" aria-live="polite" className="text-xs text-slate-600">
        {isLoading ? <span className="sr-only">Searching…</span> : feedback ? <p className="pt-2">{feedback}</p>
          : isOpen ? <span className="sr-only">{predictions.length} suggestions. Use arrow keys to choose.</span> : null}
      </div>
      {geoError && (
        <div className="mt-2 p-2.5 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900 flex flex-col sm:flex-row sm:items-center justify-between gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
            <span className="font-medium">{geoError}</span>
          </div>
          <button
            type="button"
            onClick={handleManualSearchFocus}
            className="px-3 py-1 bg-amber-800 hover:bg-amber-900 text-white rounded-lg text-[11px] font-semibold transition-colors shrink-0 self-start sm:self-auto cursor-pointer"
          >
            Search manually
          </button>
        </div>
      )}

      {/* Autocomplete Dropdown */}
      {isOpen && predictions.length > 0 && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-50 left-0 right-0 mt-2 bg-white rounded-2xl border border-slate-200 shadow-xl max-h-72 overflow-y-auto divide-y divide-slate-100 animate-in fade-in-50 duration-150"
        >
          {predictions.map((pred, idx) => (
            <li
              key={pred.place_id}
              id={`${listId}-${idx}`}
              role="option"
              aria-selected={idx === activeIndex}
              onPointerDown={event => event.preventDefault()}
              onClick={() => handleSelectPrediction(pred)}
              onMouseEnter={() => setActiveIndex(idx)}
              className={`p-3.5 grid grid-cols-[1rem_minmax(0,1fr)] sm:grid-cols-[1rem_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 cursor-pointer transition-colors ${
                idx === activeIndex ? 'bg-teal-50/80 text-teal-950' : 'hover:bg-slate-50 text-slate-800'
              }`}
            >
              <MapPin className="w-4 h-4 text-teal-600 shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <p className="text-sm font-semibold break-words text-slate-900">
                  {pred.main_text}
                </p>
                {pred.secondary_text && (
                  <p className="text-xs text-slate-600 break-words mt-0.5">
                    {pred.secondary_text}
                  </p>
                )}
              </div>
              <span className="col-start-2 sm:col-start-3 text-[10px] text-slate-600 sm:text-right sm:max-w-36 leading-4">
                {pred.provider}
              </span>
            </li>
          ))}
        </ul>
      )}

    </div>
  );
};
