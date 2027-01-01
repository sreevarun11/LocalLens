import React, { useState, useEffect } from 'react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { CreditCard, CheckCircle2, ShieldCheck, Zap, AlertTriangle, ArrowRight } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';

declare global {
  interface Window {
    Razorpay?: any;
  }
}

// Keep the third-party checkout script off authentication and private report pages.
let checkoutLoad: Promise<boolean> | undefined;
function loadCheckout(): Promise<boolean> {
  if (window.Razorpay) return Promise.resolve(true);
  if (!checkoutLoad) {
    checkoutLoad = new Promise<boolean>(resolve => {
      const script = document.createElement('script');
      script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      const timer = window.setTimeout(() => finish(false), 15000);
      const finish = (loaded: boolean) => {
        window.clearTimeout(timer);
        script.onload = script.onerror = null;
        if (!loaded) script.remove();
        resolve(loaded);
      };
      script.onload = () => finish(Boolean(window.Razorpay));
      script.onerror = () => finish(false);
      document.head.appendChild(script);
    }).finally(() => { checkoutLoad = undefined; });
  }
  return checkoutLoad;
}

export const PaymentsPage: React.FC = () => {
  const navigate = useNavigate();
  const { user, token, refreshCredits } = useAuth();
  const [credits, setCredits] = useState<{ credits_remaining: number | null; credits_used: number | null } | null>(null);
  const [loading, setLoading] = useState(false);
  const [purchasing, setPurchasing] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pending, setPending] = useState<{ order: string; payment: string; signature: string } | null>(null);
  const [config, setConfig] = useState<{amount_inr:number; feature_payments:boolean} | null>(null);
  const attemptKey = user ? `locallens_order_${user.id}` : null;

  const confirm = async (receipt: NonNullable<typeof pending>) => {
    setPurchasing(true);
    setErrorMsg(null);
    try {
      await api.verifyPayment(receipt.order, receipt.payment, receipt.signature);
      setPending(null);
      if (attemptKey) sessionStorage.removeItem(attemptKey);
      setSuccessMsg('Payment confirmed. Your balance has been updated.');
      await Promise.all([loadCredits(), refreshCredits()]);
    } catch {
      setPending(receipt);
      setErrorMsg('Confirmation is pending. Retry verification here without paying again.');
    } finally {
      setPurchasing(false);
    }
  };
  useEffect(() => {
    setPending(null);
    setConfig(null);
    setCredits(null);
    if (token) {
      loadCredits();
      api.getPaymentConfig().then(setConfig).catch(() => setErrorMsg('Payment settings are unavailable.'));
    }
  }, [token]);

  const loadCredits = async () => {
    try {
      setLoading(true);
      const data = await api.getCredits();
      setCredits(data);
    } catch (err: any) {
      console.warn('Could not load credits:', err);
    } finally {
      setLoading(false);
    }
  };

  const handlePurchase = async () => {
    if (!token) {
      navigate('/login');
      return;
    }
    setPurchasing(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    let opened = false;
    try {
      if (!attemptKey) return;
      const key = sessionStorage.getItem(attemptKey) || crypto.randomUUID();
      sessionStorage.setItem(attemptKey, key);
      const order = await api.createPaymentOrder(key);

      if (order.is_free_allowance) {
        sessionStorage.removeItem(attemptKey);
        setSuccessMsg(`You have ${order.credits_remaining} report credit(s) available.`);
        await loadCredits();
        setPurchasing(false);
        return;
      }

      if (order.key_id && !order.key_id.includes('test_LocalLensDevKey') && await loadCheckout()) {
        const options = {
          key: order.key_id,
          amount: order.amount,
          currency: order.currency,
          name: 'LocalLens Neighborhood Intelligence',
          description: 'Single Locality Decision Report Credit',
          order_id: order.order_id,
          handler: (response: {razorpay_payment_id:string; razorpay_signature:string}) =>
            confirm({order:order.order_id, payment:response.razorpay_payment_id, signature:response.razorpay_signature}),
          modal: { ondismiss: () => setPurchasing(false) },
          prefill: {
            name: user?.display_name || user?.username,
            email: user?.email
          },
          theme: {
            color: getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()
          }
        };
        const rzp = new window.Razorpay(options);
        rzp.open();
        opened = true;
      } else {
        setErrorMsg('Razorpay checkout is unavailable or payment configuration is incomplete. No payment was made. Please try again later.');
      }
    } catch (err: any) {
      if (attemptKey && err.status === 409) {
        sessionStorage.removeItem(attemptKey);
        await loadCredits();
        await refreshCredits();
      }
      setErrorMsg(err.message || 'Payment request failed. Please try again.');
    } finally {
      if (!opened) setPurchasing(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-10 space-y-8">
      {/* Header */}
      <div className="bg-white p-6 sm:p-8 rounded-3xl border border-slate-200 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-teal-50 text-teal-800 text-xs font-semibold mb-2">
            <CreditCard className="w-4 h-4 text-teal-600" />
            <span>Honest & Transparent Pricing</span>
          </div>
          <h1 className="font-display font-bold text-2xl text-navy-900">
            Report Credits & Payments
          </h1>
          <p className="text-xs text-slate-500 mt-1 max-w-xl">
            Use your included report credits first. Each additional credit covers one report, with no subscription.
          </p>
        </div>

        <div className="flex items-center gap-3 bg-slate-50 border border-slate-200 p-4 rounded-2xl">
          <Zap className="w-6 h-6 text-teal-600 fill-teal-600 shrink-0" />
          <div>
            <p className="text-[10px] uppercase font-bold text-slate-400">Available Balance</p>
            <p className="text-sm font-bold text-slate-900">
              {!token ? 'Sign in to see your credits' : loading ? 'Loading…' : credits?.credits_remaining != null ? `${credits.credits_remaining} Report Credits` : 'Balance unavailable'}
            </p>
            {token && credits?.credits_used != null && <p className="text-[10px] text-slate-500">{credits.credits_used} reports generated</p>}
          </div>
        </div>
      </div>

      {successMsg && (
        <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-2xl flex items-center gap-2.5 text-xs text-emerald-800 font-semibold animate-in fade-in duration-150">
          <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-2xl flex items-center gap-2.5 text-xs text-rose-800 font-semibold">
          <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Pricing Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Tier 1: Free Allowance */}
        <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-xs flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            <span className="text-[11px] font-bold text-teal-800 bg-teal-50 px-2.5 py-0.5 rounded-full border border-teal-200 uppercase tracking-wider inline-block">
              Free Allowance
            </span>
            <h3 className="font-display font-bold text-lg text-navy-900">3 Free Decision Reports</h3>
            <div className="text-3xl font-display font-bold text-navy-900">
              ₹0 <span className="text-xs text-slate-400 font-normal">/ included on sign up</span>
            </div>
            <p className="text-xs text-slate-600">
              Every newly registered account automatically receives 3 full decision report credits with zero payment details required.
            </p>
            <ul className="text-xs text-slate-700 space-y-2 pt-2 border-t border-slate-100">
              <li className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Full comprehensive PDF dossier</span>
              </li>
              <li className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>SHA-256 Public QR verification registry</span>
              </li>
              <li className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Real spatial, weather, groundwater, and safety data</span>
              </li>
            </ul>
          </div>

          <Link
            to="/reports/create"
            className="w-full py-2.5 px-4 bg-slate-100 hover:bg-slate-200 text-slate-800 rounded-xl text-xs font-bold transition-colors text-center block"
          >
            Create Report Now
          </Link>
        </div>

        {/* Tier 2: Single Report Purchase */}
        <div className="bg-white p-6 rounded-3xl border-2 border-teal-500 shadow-xs flex flex-col justify-between space-y-4 relative">
          <div className="absolute top-4 right-4">
            <span className="text-[10px] font-bold text-teal-700 bg-teal-50 px-2.5 py-0.5 rounded-full border border-teal-200 uppercase tracking-wider">
              Pay As You Go
            </span>
          </div>

          <div className="space-y-3">
            <span className="text-[11px] font-bold text-slate-500 uppercase tracking-wider inline-block">
              Additional Report
            </span>
            <h3 className="font-display font-bold text-lg text-navy-900">Single Decision Report</h3>
            <div className="text-3xl font-display font-bold text-navy-900">
              {config ? `₹${config.amount_inr}` : '—'} <span className="text-xs text-slate-500">per report credit</span>
            </div>
            <p className="text-xs text-slate-600">
              Get one credit after Razorpay confirms payment. No subscription is required.
            </p>
            <ul className="text-xs text-slate-700 space-y-2 pt-2 border-t border-slate-100">
              <li className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>1 Additional Decision Report credit</span>
              </li>
              <li className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>One-time payment</span>
              </li>
              <li className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Payment options appear at checkout</span>
              </li>
            </ul>
          </div>

          {!pending && !purchasing && credits?.credits_remaining != null && credits.credits_remaining > 0 ? (
            <Link className="action w-full" to="/reports/create">Use an available credit <ArrowRight size={16}/></Link>
          ) : <button
            type="button"
            onClick={() => pending ? confirm(pending) : handlePurchase()}
            disabled={purchasing || (!pending && !!token && (!config?.feature_payments || credits?.credits_remaining == null))}
            className="w-full py-2.5 px-4 bg-navy-900 hover:bg-navy-800 text-white rounded-xl text-xs font-bold transition-colors shadow-xs flex items-center justify-center gap-2 disabled:opacity-50 cursor-pointer"
          >
            <span>{purchasing ? 'Awaiting confirmation…' : pending ? 'Retry verification' : !token ? 'Sign in to purchase' : (!config?.feature_payments || credits?.credits_remaining == null) ? 'Purchases unavailable' : `Pay ₹${config.amount_inr} for one credit`}</span>
            <ArrowRight className="w-4 h-4" />
          </button>}
        </div>
      </div>

      {/* Security & Guarantee Banner */}
      <div className="p-4 bg-slate-50 rounded-2xl border border-slate-200 flex items-start gap-3 text-xs text-slate-600">
        <ShieldCheck className="w-5 h-5 text-teal-600 shrink-0 mt-0.5" />
        <p className="leading-relaxed">
          Razorpay handles checkout. If confirmation is delayed, retry verification before starting another purchase.
        </p>
      </div>
    </div>
  );
};
