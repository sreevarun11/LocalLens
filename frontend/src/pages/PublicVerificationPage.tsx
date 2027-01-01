import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { ShieldCheck, CheckCircle2, AlertTriangle, Compass, ArrowRight, Hash, Clock, MapPin } from 'lucide-react';
import { api } from '../services/api';

export const PublicVerificationPage: React.FC = () => {
  const { reportId } = useParams<{ reportId: string }>();
  const [verification, setVerification] = useState<any>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [comparison, setComparison] = useState('');
  const attempt = React.useRef(0);

  const compareFile = async (file?: File) => {
    const run = ++attempt.current;
    setComparison('');
    if (!file) return;
    if (file.size > 32 * 1024 * 1024) {
      setComparison('Select a report smaller than 32 MB.');
      return;
    }
    setComparison('Checking the selected file…');
    try {
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const hex = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
      if (run === attempt.current) setComparison(hex === verification.pdf_sha256
        ? 'Exact match. This file matches the original registered PDF.'
        : 'No match. This file differs from the registered PDF.');
    } catch {
      if (run === attempt.current) setComparison('Unable to check this file. Use a browser with secure Web Crypto support.');
    }
  };

  useEffect(() => {
    let current = true;
    if (!reportId) return;
    setVerification(null);
    setIsLoading(true);
    setComparison('');
    setError(null);
    api.getPublicVerification(reportId)
      .then(data => { if (current) setVerification(data); })
      .catch(err => { if (current) setError(err.status === 404
        ? 'No registry entry was found for this report ID. Check the link or scan the QR code again.'
        : 'The registry is unavailable. Check your connection and try again.'); })
      .finally(() => { if (current) setIsLoading(false); });
    return () => { current = false; attempt.current++; };
  }, [reportId]);

  return (
    <div className="min-h-[80vh] flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-2xl mx-auto w-full space-y-6">
        {/* Top Header */}
        <div className="text-center space-y-2">
          <div className="eyebrow text-pine flex gap-2 justify-center items-center"><ShieldCheck size={18}/> Public register</div>
          <h1 className="font-display text-4xl sm:text-5xl text-ink">Verify a decision report</h1>
          <p className="text-xs text-slate-500 max-w-md mx-auto">
            Look up a LocalLens report and check a copy against its registered file digest.
          </p>
        </div>

        {/* Verification Card */}
        {isLoading ? (
          <div className="bg-white p-8 rounded-3xl border border-slate-200 shadow-sm animate-pulse space-y-4">
            <div className="h-6 bg-slate-200 rounded w-1/3 mx-auto" />
            <div className="h-24 bg-slate-100 rounded-2xl" />
          </div>
        ) : error ? (
          <div role="alert" className="sheet p-8 text-center space-y-4">
            <div className="w-12 h-12 rounded-full bg-rose-50 text-rose-600 flex items-center justify-center mx-auto">
              <AlertTriangle className="w-6 h-6" />
            </div>
            <h3 className="font-display font-bold text-base text-rose-900">
              Report unconfirmed
            </h3>
            <p className="text-xs text-slate-500 max-w-sm mx-auto">
              {error}
            </p>
            <div className="pt-2">
              <Link
                to="/explore"
                className="inline-flex items-center gap-2 px-4 py-2 bg-navy-900 text-white rounded-xl text-xs font-semibold hover:bg-navy-800 transition-colors"
              >
                <span>Search Neighborhoods</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>
        ) : (
          <div className="bg-white rounded-3xl border border-teal-200/80 shadow-sm overflow-hidden divide-y divide-slate-100">
            {/* Authenticity Banner */}
            <div className="p-6 bg-paper flex items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-emerald-100 text-emerald-700 rounded-2xl">
                  <CheckCircle2 className="w-6 h-6" />
                </div>
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                    Registry entry found
                  </span>
                  <h3 className="font-display font-bold text-base text-navy-900 mt-1">
                    {verification.title}
                  </h3>
                </div>
              </div>
              <span className="text-[10px] text-slate-400 font-mono hidden sm:inline">
                ID: {verification.report_id.slice(0, 8)}...
              </span>
            </div>

            {/* Details Table */}
            <div className="p-6 space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="p-3 bg-slate-50 rounded-2xl border border-slate-100 space-y-1">
                  <div className="flex items-center gap-1.5 text-slate-500 font-semibold text-[11px]">
                    <MapPin className="w-3.5 h-3.5 text-teal-600" />
                    <span>Target Locality</span>
                  </div>
                  <p className="font-bold text-slate-900 text-sm">{verification.locality_name}</p>
                </div>

                <div className="p-3 bg-slate-50 rounded-2xl border border-slate-100 space-y-1">
                  <div className="flex items-center gap-1.5 text-slate-500 font-semibold text-[11px]">
                    <Clock className="w-3.5 h-3.5 text-teal-600" />
                    <span>Generation Date</span>
                  </div>
                  <p className="font-bold text-slate-900 text-sm">
                    {new Date(verification.created_at).toLocaleString()}
                  </p>
                </div>
              </div>

              {verification.comparison_locality_name && (
                <div className="p-3 bg-slate-50 rounded-2xl border border-slate-100 space-y-1">
                  <span className="text-slate-500 font-semibold text-[11px]">Comparison Locality</span>
                  <p className="font-bold text-slate-900">{verification.comparison_locality_name}</p>
                </div>
              )}

              {/* SHA-256 Fingerprint */}
              <div className="p-3 bg-slate-50 rounded-2xl border border-slate-100 space-y-1.5">
                <div className="flex items-center gap-1.5 text-slate-500 font-semibold text-[11px]">
                  <Hash className="w-3.5 h-3.5 text-teal-600" />
                  <span>Register reference (SHA-256)</span>
                </div>
                <p className="font-mono text-[11px] text-teal-900 break-all bg-white p-2 rounded-xl border border-slate-200">
                  {verification.verification_hash}
                </p>
                <p className="text-xs text-slate-600">
                  This identifies the registered report. It cannot establish whether a PDF has changed.
                </p>
              </div>

              {verification.pdf_sha256 ? (
                <section className="space-y-3">
                  <h3 className="font-semibold">Check your PDF</h3>
                  <p className="text-slate-600">The file stays on this device. Your browser compares its SHA-256 digest with the original.</p>
                  <p className="font-mono break-all text-xs">{verification.pdf_sha256}</p>
                  <input type="file" aria-label="Select PDF to check" accept="application/pdf,.pdf" className="w-full"
                    onChange={event => compareFile(event.target.files?.[0])}/>
                  <p role="status" className={comparison.startsWith('No match') ? 'text-rose-700 font-bold' : 'font-semibold'}>
                    {comparison || 'No file checked yet.'}
                  </p>
                </section>
              ) : <p>Legacy report. The registry confirms the entry only. No original file digest is available.</p>}
            </div>

            {/* Actions */}
            <div className="p-4 bg-slate-50 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
              <span className="text-[11px] text-slate-400">
                Public register · Private report contents are withheld
              </span>
              <Link
                to={`/explore?q=${encodeURIComponent(verification.locality_name)}`}
                className="flex items-center gap-1.5 px-4 py-2 bg-navy-900 text-white rounded-xl font-semibold hover:bg-navy-800 transition-colors shadow-xs"
              >
                <Compass className="w-4 h-4" />
                <span>Explore {verification.locality_name} Live</span>
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
