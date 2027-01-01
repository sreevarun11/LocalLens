import {
  AutocompletePrediction,
  LocationDetails,
  ModuleResult,
  PlacesData,
  AirQualityData,
  WaterQualityData,
  SafetyAndCrimeData,
  CommuteData,
  Coordinates
} from '../types';

// Normalize API_BASE so both relative '/api' (via Vite proxy) and full host URLs work
const rawBase = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api';
const API_BASE = `${rawBase.replace(/\/+$/, '').replace(/\/api$/, '')}/api`;

const getAuthHeaders = (): Record<string, string> => {
  const token = localStorage.getItem('locallens_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
};

// In-memory short-lived cache for idempotent geospatial lookups (prevents repeated roundtrips)
const queryCache = new Map<string, { data: any; expiry: number }>();
const CACHE_TTL_MS = 60_000; // 1 minute

function getCached<T>(key: string): T | null {
  const cached = queryCache.get(key);
  if (cached && cached.expiry > Date.now()) {
    return cached.data as T;
  }
  return null;
}

function setCached(key: string, data: any): void {
  // Cap cache size
  if (queryCache.size > 100) {
    const oldestKey = queryCache.keys().next().value;
    if (oldestKey) queryCache.delete(oldestKey);
  }
  queryCache.set(key, { data, expiry: Date.now() + CACHE_TTL_MS });
}

async function fetchReportPdf(reportId: string, inline = false): Promise<Blob> {
  const url = `${API_BASE}/reports/${encodeURIComponent(reportId)}/pdf${inline ? '?inline=true' : ''}`;
  const res = await fetch(url, { headers: getAuthHeaders(), cache: 'no-store' });
  if (res.status === 401) throw new Error('Sign in again to access this report.');
  if (!res.ok || res.headers.get('content-type')?.split(';')[0] !== 'application/pdf') {
    throw new Error('This report is unavailable. Check your account and try again.');
  }
  return res.blob();
}

export const isPostalQuery = (query: string) => /^(?:PIN\s*)?[1-9]\d{5}$/i.test(query.trim());

export const api = {
  // --- Auth & Account ---
  async register(usernameOrEmail: string, password: string, displayName?: string, email?: string) {
    const isEmail = usernameOrEmail.includes('@');
    const username = isEmail ? (usernameOrEmail.split('@')[0]) : usernameOrEmail;
    const userEmail = email || (isEmail ? usernameOrEmail : undefined);

    const res = await fetch(`${API_BASE}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username,
        password,
        display_name: displayName || username,
        email: userEmail
      })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error?.message || err.detail || 'Registration failed');
    }
    return await res.json();
  },

  async loginWithGoogle(credential: string, currentPassword?: string) {
    const res = await fetch(`${API_BASE}/auth/google`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ credential, current_password: currentPassword, client_id: import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim() })
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const code = body?.error?.code;
      const known = ['GOOGLE_CONFIG', 'GOOGLE_KEYS', 'GOOGLE_TOKEN', 'GOOGLE_LINK',
        'GOOGLE_PROOF', 'GOOGLE_CONFLICT', 'GOOGLE_SCHEMA', 'GOOGLE_ACCOUNT', 'GOOGLE_SESSION'];
      const message = known.includes(code) && typeof body.error.message === 'string' ? body.error.message
        : res.status === 429 ? 'Too many attempts. Try again in a minute.'
        : res.status === 401 ? 'Google sign-in could not be verified. Start again with Google.'
        : res.status === 422 ? 'The sign-in response was incomplete. Start again with Google.'
        : res.status === 404 ? 'Google sign-in is missing on this server. Check the site configuration.'
        : 'The sign-in service is unavailable. Try again later.';
      throw Object.assign(new Error(message), {status: res.status, code});
    }
    const session = await res.json().catch(() => null);
    if (!session?.access_token || !session?.user?.id) {
      throw Object.assign(new Error('No LocalLens session was returned. Check the API connection.'), {status: 502});
    }
    return session;
  },

  async login(usernameOrEmail: string, password: string) {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: usernameOrEmail,
        email: usernameOrEmail,
        password
      })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error?.message || err.detail || 'Invalid username or password');
    }
    return await res.json();
  },

  async recoverPassword(username: string, recoveryCode: string, newPassword: string) {
    const res = await fetch(`${API_BASE}/auth/recover-password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username,
        recovery_code: recoveryCode,
        new_password: newPassword
      })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error?.message || err.detail || 'Password recovery failed');
    }
    return await res.json();
  },

  async regenerateRecoveryCodes(currentPassword: string) {
    const res = await fetch(`${API_BASE}/auth/regenerate-recovery-codes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ current_password: currentPassword })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error?.message || err.detail || 'Failed to regenerate recovery codes');
    }
    return await res.json();
  },

  async getMe() {
    const res = await fetch(`${API_BASE}/auth/me`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Not authenticated');
    return await res.json();
  },

  async verifyEmailSimulate() {
    const res = await fetch(`${API_BASE}/auth/verify-email-simulate`, {
      method: 'POST',
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to verify email');
    return await res.json();
  },

  async resendVerification() {
    const res = await fetch(`${API_BASE}/auth/resend-verification`, {
      method: 'POST',
      headers: { ...getAuthHeaders() }
    });
    return await res.json();
  },

  async logout() {
    try {
      await fetch(`${API_BASE}/auth/logout`, {
        method: 'POST',
        headers: { ...getAuthHeaders() }
      });
    } catch {
      // Offline fallback: non-blocking
    }
  },

  // --- Payments ---
  async getPaymentConfig() {
    const res = await fetch(`${API_BASE}/payments/config`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to load payment configuration');
    return await res.json();
  },

  async createPaymentOrder(idempotencyKey?: string) {
    const res = await fetch(`${API_BASE}/payments/create-order`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ idempotency_key: idempotencyKey })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw Object.assign(new Error(err.error?.message || err.detail || 'Failed to create payment order'), {status: res.status});
    }
    return await res.json();
  },

  async verifyPayment(orderId: string, paymentId: string, signature: string) {
    const res = await fetch(`${API_BASE}/payments/verify-payment`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({
        razorpay_order_id: orderId,
        razorpay_payment_id: paymentId,
        razorpay_signature: signature
      })
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error?.message || err.detail || 'Payment verification failed');
    }
    return await res.json();
  },

  // --- Admin Analytics ---
  async getAdminAnalytics() {
    const res = await fetch(`${API_BASE}/admin/analytics`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to load admin analytics');
    return await res.json();
  },

  async getAdminDiagnostics() {
    const res = await fetch(`${API_BASE}/admin/diagnostics`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to load admin diagnostics');
    return await res.json();
  },

  async getCredits() {
    const res = await fetch(`${API_BASE}/credits`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to fetch credits');
    return await res.json();
  },

  // --- User Preferences ---
  async getPreferences() {
    const res = await fetch(`${API_BASE}/preferences`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to fetch preferences');
    return await res.json();
  },

  async updatePreferences(defaultProfile: string, defaultPriorities: string[], distancePreferences: any[]) {
    const res = await fetch(`${API_BASE}/preferences`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({
        default_profile: defaultProfile,
        default_priorities: defaultPriorities,
        distance_preferences: distancePreferences
      })
    });
    if (!res.ok) throw new Error('Failed to update preferences');
    return await res.json();
  },

  // --- Search History ---
  async getSearchHistory() {
    const res = await fetch(`${API_BASE}/search-history`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Unable to load search history.');
    return await res.json();
  },

  async addSearchHistory(localityName: string, lat: number, lng: number, provider: string = 'OpenStreetMap / Photon') {
    const res = await fetch(`${API_BASE}/search-history`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ locality_name: localityName, lat, lng, provider })
    });
    return await res.json();
  },

  async clearSearchHistory() {
    const res = await fetch(`${API_BASE}/search-history`, {
      method: 'DELETE',
      headers: { ...getAuthHeaders() }
    });
    return await res.json();
  },

  // --- Saved Locations ---
  async getSavedLocations() {
    const res = await fetch(`${API_BASE}/saved-locations`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Unable to load saved locations.');
    return await res.json();
  },

  async addSavedLocation(localityName: string, lat: number, lng: number, label?: string, notes?: string, postal_place_id?: string, radius_m?: number) {
    const res = await fetch(`${API_BASE}/saved-locations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ locality_name: localityName, lat, lng, label, notes, postal_place_id, radius_m })
    });
    if (!res.ok) throw new Error('Failed to save location');
    return await res.json();
  },

  async updateSavedLocation(id: string, label?: string, notes?: string) {
    const res = await fetch(`${API_BASE}/saved-locations/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({ label, notes })
    });
    if (!res.ok) throw new Error('Failed to update saved location');
    return await res.json();
  },

  async updateVisit(id: string, completed: string[]) {
    const res = await fetch(`${API_BASE}/saved-locations/${id}/visit`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify({completed}),
    });
    if (!res.ok) throw new Error('Could not save your visit checklist.');
    return res.json();
  },

  async deleteSavedLocation(id: string) {
    const res = await fetch(`${API_BASE}/saved-locations/${id}`, {
      method: 'DELETE',
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Failed to delete saved location');
    return await res.json();
  },

  // --- Feedback ---
  async submitFeedback(payload: { report_id?: string; locality_name?: string; feedback_type: string; description: string }) {
    const res = await fetch(`${API_BASE}/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify(payload)
    });
    return await res.json();
  },

  // --- Reports (Slice 7) ---
  async generateReport(payload: any) {
    const res = await fetch(`${API_BASE}/reports/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error?.message || err.detail || 'Failed to generate report');
    }
    return await res.json();
  },

  async listReports() {
    const res = await fetch(`${API_BASE}/reports`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Unable to load report history.');
    return await res.json();
  },

  async getReport(reportId: string) {
    const res = await fetch(`${API_BASE}/reports/${reportId}`, {
      headers: { ...getAuthHeaders() }
    });
    if (!res.ok) throw new Error('Report not found');
    return await res.json();
  },

  async previewReportPdf(reportId: string): Promise<void> {
    // Reserve the tab during the click, before the authenticated request.
    const tab = window.open('about:blank', '_blank');
    if (!tab) throw new Error('Allow pop-ups to preview this report or choose Download PDF.');
    tab.opener = null;
    try {
      const blob = await fetchReportPdf(reportId, true);
      if (tab.closed) return;
      const url = URL.createObjectURL(blob);
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      tab.location.replace(url);
    } catch (error) {
      tab.close();
      throw error;
    }
  },

  async downloadReportPdf(reportId: string, filename?: string): Promise<void> {
    const blob = await fetchReportPdf(reportId);
    const downloadUrl = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = filename || `LocalLens_Report_${reportId.slice(0, 8)}.pdf`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => window.URL.revokeObjectURL(downloadUrl), 2000);
  },

  async getPublicVerification(reportId: string) {
    const res = await fetch(`${API_BASE}/reports/verify/${encodeURIComponent(reportId)}`);
    if (!res.ok) throw Object.assign(new Error('Report lookup failed.'), { status: res.status });
    return await res.json();
  },

  // --- Location & Search ---
  async resolveSearchLink(query: string, signal?: AbortSignal): Promise<LocationDetails | null> {
    const choices = await api.getAutocomplete(query, undefined, signal);
    if (!choices.length || (isPostalQuery(query) && choices.length > 1)) return null;
    return api.getLocationDetails(choices[0].place_id);
  },

  async getAutocomplete(query: string, sessionToken?: string, signal?: AbortSignal): Promise<AutocompletePrediction[]> {
    if (!query || query.trim().length < 2) return [];
    const params = new URLSearchParams({ query: query.trim() });
    if (sessionToken) params.append('session_token', sessionToken);
    
    const timeout = AbortSignal.timeout(10000);
    const res = await fetch(`${API_BASE}/location/autocomplete?${params}`, {
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
    if (!res.ok) throw new Error(res.status === 504 ? 'timeout' : 'unavailable');
    return res.json();
  },

  async districtPlaces(district: string, signal: AbortSignal): Promise<LocationDetails[]> {
    const res = await fetch(`${API_BASE}/location/district?${new URLSearchParams({district})}`, {signal});
    if (!res.ok) throw new Error('District listings unavailable.');
    return res.json();
  },

  async getLocationDetails(placeId: string, sessionToken?: string): Promise<LocationDetails> {
    const params = new URLSearchParams({ place_id: placeId });
    if (sessionToken) params.append('session_token', sessionToken);
    const res = await fetch(`${API_BASE}/location/details?${params.toString()}`);
    if (!res.ok) throw new Error(`Location details failed: HTTP ${res.status}`);
    const details = await res.json();
    // Guarantee canonical coordinates
    details.latitude = details.latitude ?? details.lat;
    details.longitude = details.longitude ?? details.lng;
    return details;
  },

  async reverseGeocode(lat: number, lng: number): Promise<LocationDetails> {
    const params = new URLSearchParams({ lat: lat.toString(), lng: lng.toString() });
    const res = await fetch(`${API_BASE}/location/reverse?${params.toString()}`);
    if (!res.ok) throw new Error(`Reverse geocode failed: HTTP ${res.status}`);
    const details = await res.json();
    // Guarantee canonical coordinates
    details.latitude = details.latitude ?? details.lat;
    details.longitude = details.longitude ?? details.lng;
    return details;
  },

  // Invalidate in-memory caches (e.g. after dataset refresh)
  clearCache(): void {
    queryCache.clear();
  },

  // --- Modules ---
  async getPlaces(
    lat: number,
    lng: number,
    radiusM: number = 1500,
    categories?: string[],
    signal?: AbortSignal,
    bypassCache?: boolean
  ): Promise<ModuleResult<PlacesData>> {
    const cacheKey = `places_${lat}_${lng}_${radiusM}_${(categories || []).sort().join(',')}`;
    if (!bypassCache) {
      const cached = getCached<ModuleResult<PlacesData>>(cacheKey);
      if (cached) return cached;
    }

    const params = new URLSearchParams({
      lat: lat.toString(),
      lng: lng.toString(),
      radius_m: radiusM.toString()
    });
    if (categories && categories.length > 0) {
      categories.forEach(c => params.append('categories', c));
    }
    const res = await fetch(`${API_BASE}/modules/places?${params.toString()}`, { signal });
    if (!res.ok) throw new Error(`Places fetch failed: HTTP ${res.status}`);
    const data = await res.json();
    setCached(cacheKey, data);
    return data;
  },

  async getEnvironment(lat: number, lng: number, signal?: AbortSignal): Promise<ModuleResult<AirQualityData>> {
    const cacheKey = `env_${lat}_${lng}`;
    const cached = getCached<ModuleResult<AirQualityData>>(cacheKey);
    if (cached) return cached;

    const params = new URLSearchParams({ lat: lat.toString(), lng: lng.toString() });
    const res = await fetch(`${API_BASE}/modules/environment?${params.toString()}`, { signal });
    if (!res.ok) throw new Error(`Environment fetch failed: HTTP ${res.status}`);
    const data = await res.json();
    setCached(cacheKey, data);
    return data;
  },

  async getWater(lat: number, lng: number, locality?: string | null, signal?: AbortSignal): Promise<ModuleResult<WaterQualityData>> {
    const params = new URLSearchParams({ lat: lat.toString(), lng: lng.toString() });
    if (locality) params.append('locality', locality);
    const res = await fetch(`${API_BASE}/modules/water?${params.toString()}`, { signal });
    if (!res.ok) throw new Error(`Water fetch failed: HTTP ${res.status}`);
    return await res.json();
  },

  async getCrime(lat: number, lng: number, radiusM: number = 3000, signal?: AbortSignal): Promise<ModuleResult<SafetyAndCrimeData>> {
    const params = new URLSearchParams({ lat: lat.toString(), lng: lng.toString(), radius_m: radiusM.toString() });
    const res = await fetch(`${API_BASE}/modules/crime?${params.toString()}`, { signal });
    if (!res.ok) throw new Error(`Crime & safety fetch failed: HTTP ${res.status}`);
    return await res.json();
  },

  async getCommute(origin: Coordinates, destCoords: Coordinates, destQuery?: string, signal?: AbortSignal): Promise<ModuleResult<CommuteData>> {
    const res = await fetch(`${API_BASE}/modules/commute`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        origin,
        destination_coords: destCoords,
        destination_query: destQuery
      }),
      signal
    });
    if (!res.ok) throw new Error(`Commute fetch failed: HTTP ${res.status}`);
    return await res.json();
  },

  async getInsights(payload: any, signal?: AbortSignal): Promise<any> {
    const res = await fetch(`${API_BASE}/insights`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal
    });
    if (!res.ok) throw new Error(`Insights fetch failed: HTTP ${res.status}`);
    return await res.json();
  },

  async getAISummary(payload: any, signal?: AbortSignal): Promise<any> {
    const res = await fetch(`${API_BASE}/ai/summarize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getAuthHeaders() },
      body: JSON.stringify(payload),
      signal
    });
    if (!res.ok) throw new Error(`AI summary fetch failed: HTTP ${res.status}`);
    return await res.json();
  },

  async compare(payload: any, signal?: AbortSignal): Promise<any> {
    const res = await fetch(`${API_BASE}/compare`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal
    });
    if (!res.ok) throw new Error(`Comparison fetch failed: HTTP ${res.status}`);
    return await res.json();
  },

  async getHealth() {
    const res = await fetch(`${API_BASE}/health`);
    return await res.json();
  },

  async getProviderHealth() {
    const res = await fetch(`${API_BASE}/health/providers`);
    if (!res.ok) throw new Error('Provider configuration unavailable.');
    return await res.json();
  }
};
