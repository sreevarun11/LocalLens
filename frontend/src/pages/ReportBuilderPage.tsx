import React, { useState, useEffect } from 'react';
import { useLocation, Link } from 'react-router-dom';
import {
  FileText,
  ShieldCheck,
  Zap,
  Download,
  ExternalLink,
  AlertTriangle,
  CheckCircle2,
  Scale,
  Info,
  ChevronDown,
  ChevronUp
} from 'lucide-react';
import { SearchBar } from '../components/search/SearchBar';
import { ReportFeedbackModal } from '../components/reports/ReportFeedbackModal';
import { useAuth } from '../context/AuthContext';
import { api, isPostalQuery } from '../services/api';
import { useReportPdf } from '../components/reports/useReportPdf';
import { LocationDetails, ProfileKey, PriorityKey, DistancePreference } from '../types';
import { DistanceControls } from '../components/personalization/DistanceControls';

export const ReportBuilderPage: React.FC = () => {
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  const nameParam = params.get('name') || params.get('q') || '';
  const { credits, isAuthenticated, isEmailVerified, canSimulateVerification, verifyEmailSimulate, refreshCredits } = useAuth();

  // 1. Locality State
  const [selectedLocality, setSelectedLocality] = useState<LocationDetails | null>(null);

  // 2. Profile & Priorities State
  const [profile, setProfile] = useState<ProfileKey>(location.state?.profile || 'family');
  const [distances, setDistances] = useState<DistancePreference[]>(location.state?.distances || []);
  const [priorities, setPriorities] = useState<PriorityKey[]>(location.state?.priorities || [
    'education',
    'healthcare',
    'transport',
    'daily_life'
  ]);

  // 3. Property Details (Optional Context)
  const [address, setAddress] = useState('');
  const [floorLevel, setFloorLevel] = useState('');
  const [facing, setFacing] = useState('');
  const [waterSource, setWaterSource] = useState('');
  const [powerBackup, setPowerBackup] = useState('');
  const [rentPrice, setRentPrice] = useState('');
  const [notes, setNotes] = useState('');
  const [showPropertyDetails, setShowPropertyDetails] = useState(false);

  // 4. Comparison locality (Optional)
  const [compareLocality, setCompareLocality] = useState<LocationDetails | null>(location.state?.comparison || null);
  const [includeComparison, setIncludeComparison] = useState(Boolean(location.state?.comparison));

  // 5. Sections to Include
  const [sections, setSections] = useState<string[]>([
    'summary',
    'amenities',
    'environment',
    'checklist',
    'sources'
  ]);

  // Generation status
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatedReport, setGeneratedReport] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [showFeedbackModal, setShowFeedbackModal] = useState(false);

  const { downloadingId, downloadError, handleDownloadPdf, handlePreviewPdf } = useReportPdf();

  // Default selection from query params or geocoding
  useEffect(() => {
    const latParam = params.get('lat');
    const lngParam = params.get('lng');
    const profileParam = params.get('profile');

    if (profileParam) {
      setProfile(profileParam as ProfileKey);
    }

    const selected = location.state?.location as LocationDetails | undefined;
    const postal = params.get('postal');
    if (selected) {
      setSelectedLocality(selected);
      return;
    }
    if (postal || isPostalQuery(nameParam)) {
      let cancelled = false;
      const lookup = postal ? api.getLocationDetails(postal) : api.resolveSearchLink(nameParam);
      lookup.then(loc => {
        if (!cancelled) setSelectedLocality(current => current ?? loc);
      }).catch(() => {
        if (!cancelled) setError('Please choose the postal locality again.');
      });
      return () => { cancelled = true; };
    }
    if (nameParam && latParam && lngParam) {
      const lat = parseFloat(latParam);
      const lng = parseFloat(lngParam);
      setSelectedLocality({
        place_id: `canonical_${lat.toFixed(4)}_${lng.toFixed(4)}`,
        name: nameParam,
        formatted_address: nameParam,
        latitude: lat,
        longitude: lng,
        lat,
        lng,
        provider: 'Geocoded Selection'
      });
    } else if (nameParam) {
      api.getAutocomplete(nameParam).then((preds) => {
        if (preds && preds.length > 0) {
          api.getLocationDetails(preds[0].place_id).then((loc) => {
            setSelectedLocality(loc);
          });
        }
      }).catch(console.error);
    }
  }, [location.search]);

  const handleGenerate = async () => {
    if (!selectedLocality) {
      setError('Please select a target locality before generating report');
      return;
    }

    if (includeComparison && !compareLocality) {
      setError('Choose the second locality or turn off comparison.');
      return;
    }
    setError(null);
    setIsGenerating(true);

    try {
      const hasAnyPropertyField =
        showPropertyDetails &&
        Boolean(
          address.trim() ||
          floorLevel.trim() ||
          facing.trim() ||
          waterSource.trim() ||
          powerBackup.trim() ||
          rentPrice.trim() ||
          notes.trim()
        );

      const payload = {
        locality_name: selectedLocality.name,
        radius_m: location.state?.radius || 1500,
        postal_place_id: selectedLocality.approximate_postal ? selectedLocality.place_id : null,
        exact_location: !selectedLocality.approximate_postal,
        comparison_postal_place_id: includeComparison && compareLocality?.approximate_postal ? compareLocality.place_id : null,
        lat: selectedLocality.lat,
        lng: selectedLocality.lng,
        comparison_locality_name: includeComparison && compareLocality ? compareLocality.name : null,
        comparison_lat: includeComparison && compareLocality ? compareLocality.lat : null,
        comparison_lng: includeComparison && compareLocality ? compareLocality.lng : null,
        user_profile: profile,
        user_priorities: priorities,
        distance_preferences: distances,
        sections_included: sections,
        property_context: hasAnyPropertyField
          ? {
              property_address: address.trim() || null,
              floor_level: floorLevel.trim() || null,
              unit_facing: facing.trim() || null,
              water_source_declared: waterSource.trim() || null,
              power_backup_declared: powerBackup.trim() || null,
              rent_or_price: rentPrice.trim() || null,
              user_notes: notes.trim() || null
            }
          : null
      };

      const result = await api.generateReport(payload);
      setGeneratedReport(result);
      await refreshCredits();
      setShowFeedbackModal(true);
    } catch (err: any) {
      console.error('Report generation error:', err);
      setError(err.message || 'Failed to generate report. Please try again.');
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Feedback Modal */}
      <ReportFeedbackModal
        isOpen={showFeedbackModal}
        onClose={() => setShowFeedbackModal(false)}
        reportId={generatedReport?.id}
        localityName={selectedLocality?.name}
      />

      {/* Header */}
      <div className="bg-white p-6 sm:p-8 rounded-3xl border border-slate-200 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 px-3 py-1 bg-teal-50 text-teal-800 rounded-full text-xs font-semibold mb-2">
            <ShieldCheck className="w-4 h-4 text-teal-600" />
            <span>Independent Locality Decision Report</span>
          </div>
          <h1 className="font-display text-4xl sm:text-5xl text-ink">
            Decision Report Builder
          </h1>
          <p className="text-xs text-slate-500 mt-1 max-w-xl">
            Choose what to include in your PDF. Each section uses available sources, with dates and gaps shown alongside the findings.
          </p>
        </div>

        <div className="flex items-center gap-2 bg-slate-50 border border-slate-200 p-3 rounded-2xl">
          <Zap className="w-5 h-5 text-teal-600 fill-teal-600" />
          <div>
            <p className="text-[10px] uppercase font-bold text-slate-400">Your Balance</p>
            <p className="text-xs font-bold text-slate-900">
              {credits?.credits_remaining ?? '—'} Credits
            </p>
          </div>
        </div>
      </div>

      {/* Success View if Report is Generated */}
      {generatedReport && (
        <div className="p-6 bg-white rounded-3xl border border-teal-300 shadow-sm space-y-5 animate-in fade-in zoom-in-95 duration-200">
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-emerald-600 text-white rounded-2xl shadow-xs">
                <CheckCircle2 className="w-6 h-6" />
              </div>
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-800 bg-emerald-100/80 px-2 py-0.5 rounded-full">
                  Report Generated Successfully
                </span>
                <h3 className="font-display font-bold text-lg text-navy-900 mt-1">
                  {generatedReport.title}
                </h3>
                <p className="text-xs text-slate-500 font-mono mt-0.5">
                  ID: {generatedReport.id}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => handleDownloadPdf(generatedReport.id)}
                disabled={downloadingId === generatedReport.id}
                className="flex items-center gap-2 px-4 py-2.5 bg-teal-600 hover:bg-teal-700 text-white rounded-xl text-xs font-bold shadow-xs transition-colors cursor-pointer disabled:opacity-50"
              >
                <Download className="w-4 h-4" />
                <span>{downloadingId === generatedReport.id ? 'Downloading...' : 'Download PDF'}</span>
              </button>

              <button
                type="button"
                onClick={() => handlePreviewPdf(generatedReport.id)}
                className="flex items-center gap-1.5 px-3.5 py-2.5 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 rounded-xl text-xs font-semibold transition-colors"
              >
                <ExternalLink className="w-4 h-4 text-slate-400" />
                <span>Open in Tab</span>
              </button>

              <Link
                to={`/verify/${generatedReport.id}`}
                target="_blank"
                className="flex items-center gap-1.5 px-3.5 py-2.5 bg-white border border-slate-200 hover:bg-slate-50 text-teal-800 rounded-xl text-xs font-semibold transition-colors"
              >
                <ShieldCheck className="w-4 h-4 text-teal-600" />
                <span>Public Verification</span>
              </Link>
            </div>
          </div>

          {downloadError && (
            <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
              <span>{downloadError}</span>
            </div>
          )}

          <div className="p-4 bg-white/80 rounded-2xl border border-teal-200/60 text-xs text-slate-600 flex items-center justify-between">
            <span className="font-mono text-[11px] text-slate-500">
              Register reference: {generatedReport.verification_hash.slice(0, 24)}...
            </span>
            <button
              onClick={() => setShowFeedbackModal(true)}
              className="text-xs font-semibold text-teal-800 hover:underline cursor-pointer"
            >
              Give Report Feedback
            </button>
          </div>
        </div>
      )}

      {/* Main Form */}
      <div className="bg-white p-6 sm:p-8 rounded-3xl border border-slate-200 shadow-xs space-y-6">
        {error && (
          <div className="p-3 bg-rose-50 border border-rose-200 rounded-2xl text-xs text-rose-800 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* 1. Locality Selection */}
        <div className="space-y-2">
          <label className="block text-xs font-bold text-navy-900 uppercase tracking-wider">
            1. Target Locality
          </label>
          <SearchBar
            onLocationSelected={setSelectedLocality} onEdit={()=>setSelectedLocality(null)}
            initialValue={selectedLocality?.name || (isPostalQuery(nameParam) ? nameParam : '')}
          />
          {selectedLocality && (
            <p className="text-[11px] text-slate-500">
              <span className="font-semibold text-slate-800">{selectedLocality.formatted_address}</span>
              {' · '}{location.state?.radius || 1500} m radius
              {selectedLocality.approximate_postal && ' · Approximate postal centre'}
            </p>
          )}
        </div>

        {/* 2. Profile & Priorities */}
        <div className="space-y-4 pt-4 border-t border-slate-100">
          <label className="block text-xs font-bold text-navy-900 uppercase tracking-wider">
            2. Decision Profile & Priorities
          </label>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {[
              { id: 'family', label: 'Family with Kids' },
              { id: 'commuter', label: 'Daily Commuter' },
              { id: 'student', label: 'Student' },
              { id: 'elderly', label: 'Retiree / Elderly' },
              { id: 'first_time_renter', label: 'First-time Renter' },
              { id: 'home_buyer', label: 'Home Buyer' },
              { id: 'relocation', label: 'City Relocation' }
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setProfile(p.id as ProfileKey)}
                className={`py-2 px-3 rounded-xl text-xs font-semibold border transition-all text-left ${
                  profile === p.id
                    ? 'bg-navy-900 text-white border-navy-900 shadow-xs'
                    : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div>
            <span className="text-[11px] font-semibold text-slate-500 block mb-1.5">
              Included Priority Focus Areas:
            </span>
            <div className="flex flex-wrap gap-2">
              {[
                { id: 'education', label: 'Education & Schools' },
                { id: 'healthcare', label: 'Hospitals & Clinics' },
                { id: 'transport', label: 'Transit & Metro' },
                { id: 'daily_life', label: 'Groceries & Daily' },
                { id: 'parks', label: 'Parks & Open Green' },
                { id: 'lifestyle', label: 'Cafes & Dining' },
                { id: 'environment', label: 'Air & Environment' },
                { id: 'water', label: 'Groundwater' },
                { id: 'safety_infrastructure', label: 'Safety Infrastructure' }
              ].map((cat) => {
                const isChecked = priorities.includes(cat.id as PriorityKey);
                return (
                  <button
                    key={cat.id}
                    type="button"
                    aria-pressed={isChecked}
                    onClick={() => {
                      if (isChecked) {
                        setPriorities(priorities.filter((p) => p !== cat.id));
                      } else {
                        setPriorities([...priorities, cat.id as PriorityKey]);
                      }
                    }}
                    className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition-colors ${
                      isChecked
                        ? 'bg-teal-50 text-teal-800 border-teal-600 font-semibold'
                        : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    {isChecked ? '✓ ' : '+ '}
                    {cat.label}
                  </button>
                );
              })}
            </div>
          </div>
          <DistanceControls priorities={priorities} value={distances} onChange={setDistances}/>
        </div>

        {/* 3. Optional Property Details (Collapsed by default) */}
        <div className="space-y-4 pt-4 border-t border-slate-100">
          <div className="flex items-center justify-between">
            <div>
              <label className="block text-xs font-bold text-navy-900 uppercase tracking-wider">
                3. Property Specifics (Optional Context)
              </label>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Add optional property-specific details to include in your personalized report.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowPropertyDetails(!showPropertyDetails)}
              className={`text-xs font-semibold px-3 py-1.5 rounded-xl border transition-colors flex items-center gap-1.5 ${
                showPropertyDetails
                  ? 'bg-teal-50 text-teal-800 border-teal-300'
                  : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
              }`}
            >
              <span>{showPropertyDetails ? 'Hide property details' : 'Add property details (optional)'}</span>
              {showPropertyDetails ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          </div>

          {showPropertyDetails && (
            <div className="space-y-4 animate-in fade-in duration-150">
              <div className="p-3 bg-slate-50 rounded-2xl border border-slate-200 text-[11px] text-slate-600 flex items-start gap-2">
                <Info className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
                <span>
                  <b>Legal Notice:</b> Any property details entered below are printed in the report with the explicit disclosure: <span className="italic">"Information provided by report creator — not independently verified by LocalLens."</span>
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Address / Project Name
                  </label>
                  <input
                    type="text"
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder="e.g. Prestige Greenwoods, Flat 402"
                    className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Floor Level
                  </label>
                  <input
                    type="text"
                    value={floorLevel}
                    onChange={(e) => setFloorLevel(e.target.value)}
                    placeholder="e.g. 4th Floor of 14"
                    className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Unit Facing
                  </label>
                  <input
                    type="text"
                    value={facing}
                    onChange={(e) => setFacing(e.target.value)}
                    placeholder="e.g. East facing balcony"
                    className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Water Source (Declared)
                  </label>
                  <select
                    value={waterSource}
                    onChange={(e) => setWaterSource(e.target.value)}
                    className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500 bg-white"
                  >
                    <option value="">Select water source (optional)</option>
                    <option value="Municipal piped">Municipal piped</option>
                    <option value="Municipal + Borewell">Municipal + Borewell</option>
                    <option value="Borewell only">Borewell only</option>
                    <option value="Tanker dependent">Tanker dependent</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Power Backup (Declared)
                  </label>
                  <select
                    value={powerBackup}
                    onChange={(e) => setPowerBackup(e.target.value)}
                    className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500 bg-white"
                  >
                    <option value="">Select power backup (optional)</option>
                    <option value="Full Backup (incl AC)">Full Backup (incl AC)</option>
                    <option value="Partial (Lights & Fans only)">Partial (Lights & Fans only)</option>
                    <option value="None">None</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                    Quoted Rent / Price
                  </label>
                  <input
                    type="text"
                    value={rentPrice}
                    onChange={(e) => setRentPrice(e.target.value)}
                    placeholder="e.g. 45,000 / month"
                    className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                  Personal Property Notes
                </label>
                <textarea
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Notes on maintenance charges, landlord terms, physical inspection notes..."
                  rows={2}
                  className="w-full text-xs p-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-1 focus:ring-teal-500"
                />
              </div>
            </div>
          )}
        </div>

        {/* 4. Optional Comparison Locality */}
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="flex items-center justify-between">
            <label className="text-xs font-bold text-navy-900 uppercase tracking-wider flex items-center gap-2">
              <Scale className="w-4 h-4 text-teal-600" />
              <span>4. Dual Comparison Locality (Optional)</span>
            </label>
            <button
              type="button"
              onClick={() => setIncludeComparison(!includeComparison)}
              className={`text-xs font-semibold px-3 py-1 rounded-lg border transition-colors ${
                includeComparison
                  ? 'bg-teal-50 text-teal-800 border-teal-300'
                  : 'bg-white text-slate-600 border-slate-200 hover:bg-slate-50'
              }`}
            >
              {includeComparison ? '✓ Included' : '+ Add Comparison'}
            </button>
          </div>

          {includeComparison && (
            <div className="p-4 bg-slate-50 rounded-2xl border border-slate-200 space-y-2 animate-in fade-in duration-150">
              <span className="text-[11px] text-slate-500 font-semibold block">Select comparison neighborhood:</span>
              <SearchBar
                onLocationSelected={setCompareLocality} onEdit={()=>setCompareLocality(null)}
                initialValue={compareLocality?.name}
                placeholder="Search second locality to compare..."
              />
              {compareLocality && (
                <p className="text-[11px] text-slate-600 font-medium">
                  Comparing with <b>{compareLocality.formatted_address}</b>
                  {compareLocality.approximate_postal && ' · Approximate postal centre'}
                </p>
              )}
            </div>
          )}
        </div>

        {/* 5. Sections to Include */}
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <label className="block text-xs font-bold text-navy-900 uppercase tracking-wider">
            5. Sections Included in Archival PDF
          </label>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
            {[
              { id: 'summary', label: 'Executive Summary & Findings' },
              { id: 'amenities', label: 'Priority Amenities Breakdown' },
              { id: 'environment', label: 'Air Quality & Environment' },
              { id: 'checklist', label: 'Physical Site Checklist' },
              { id: 'sources', label: 'Licence & Data Provenance' }
            ].map((sec) => {
              const checked = sections.includes(sec.id);
              return (
                <label key={sec.id} className="flex items-center gap-2 p-2 bg-slate-50 rounded-xl cursor-pointer hover:bg-slate-100 transition-colors">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => {
                      if (checked) {
                        setSections(sections.filter((s) => s !== sec.id));
                      } else {
                        setSections([...sections, sec.id]);
                      }
                    }}
                    className="h-4 w-4 rounded text-teal-600 border-slate-300 focus:ring-teal-500"
                  />
                  <span className="text-slate-700 font-medium text-[11px]">{sec.label}</span>
                </label>
              );
            })}
          </div>
        </div>

        {/* 6. Generation Authorization & CTA */}
        <div className="pt-6 border-t border-slate-100 space-y-4">
          {!isAuthenticated ? (
            <div className="p-4 bg-slate-50 border border-slate-200 rounded-2xl flex flex-col sm:flex-row items-center justify-between gap-3">
              <div>
                <p className="text-xs font-bold text-navy-900">Sign in to generate report</p>
                <p className="text-[11px] text-slate-500">Every new account receives 3 free decision report credits.</p>
              </div>
              <Link
                to="/register"
                className="px-4 py-2 bg-navy-900 text-white rounded-xl text-xs font-semibold hover:bg-navy-800 transition-colors whitespace-nowrap"
              >
                Create Account (3 Free Credits)
              </Link>
            </div>
          ) : !isEmailVerified && canSimulateVerification ? (
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-2xl flex flex-col sm:flex-row items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0" />
                <div>
                  <p className="text-xs font-bold text-amber-900">Email Verification Required</p>
                  <p className="text-[11px] text-amber-800">
                    To maintain report register authenticity, please verify your email before generating.
                  </p>
                </div>
              </div>
              <button
                onClick={() => verifyEmailSimulate()}
                className="px-4 py-2 bg-amber-800 text-white rounded-xl text-xs font-semibold hover:bg-amber-900 transition-colors whitespace-nowrap"
              >
                Simulate Verification
              </button>
            </div>
          ) : credits?.credits_remaining == null ? (
            <div role="status" className="sheet flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
              <span>Credit balance unavailable.</span>
              <button type="button" onClick={() => refreshCredits()} className="text-pine font-semibold">Refresh balance</button>
            </div>
          ) : credits.credits_remaining <= 0 ? (
            <div className="p-4 bg-rose-50 border border-rose-200 rounded-2xl flex flex-col sm:flex-row items-center justify-between gap-3">
              <div>
                <p className="text-xs font-bold text-rose-900">Zero Credits Remaining</p>
                <p className="text-[11px] text-rose-700">
                  Check current pricing and purchase options before creating another report.
                </p>
              </div>
              <Link
                to="/payments"
                className="px-4 py-2 bg-navy-900 hover:bg-navy-800 text-white rounded-xl text-xs font-semibold transition-colors whitespace-nowrap"
              >
                View credits
              </Link>
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row items-center justify-between gap-4">
              <div className="text-xs text-slate-500">
                <span>Cost: <b className="text-navy-900">1 Credit</b></span>
                <span className="mx-2">·</span>
                <span>Remaining after generation: <b className="text-teal-700">{credits.credits_remaining - 1}</b></span>
              </div>

              <button
                onClick={handleGenerate}
                disabled={isGenerating || !selectedLocality}
                className="w-full sm:w-auto px-6 py-3 bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold rounded-xl shadow-xs transition-all flex items-center justify-center gap-2 disabled:opacity-50"
              >
                <FileText className="w-4 h-4" />
                <span>{isGenerating ? 'Generating Decision Document...' : 'Generate Decision Report (1 Credit)'}</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
