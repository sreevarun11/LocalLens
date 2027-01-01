import { useEffect, useRef, useState } from 'react';
import { GoogleLogin, GoogleOAuthProvider } from '@react-oauth/google';
import { useAuth } from '../../context/AuthContext';

const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim();

export function GoogleSignIn({ onSignedIn, disabled }: { onSignedIn: () => void; disabled: boolean }) {
  const { loginWithGoogle } = useAuth();
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  // Held in memory only while the user confirms ownership of a password account.
  const [pending, setPending] = useState('');
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);

  useEffect(() => {
    if (!clientId || !container.current) return;
    // GIS lays out its own iframe. Ask it to render at the available form width.
    const observer = new ResizeObserver(([entry]) => {
      setWidth(Math.min(400, Math.floor(entry.contentRect.width)));
    });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!pending) return;
    const timer = window.setTimeout(() => {
      setPending('');
      setError('The link request expired. Sign in with Google again.');
    }, 120000);
    return () => window.clearTimeout(timer);
  }, [pending]);

  if (!clientId) return null;
  const submit = async (credential: string, password?: string) => {
    if (busy || disabled) return;
    setBusy(true);
    setError('');
    try {
      await loginWithGoogle(credential, password);
      setPending('');
      onSignedIn();
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 409) setPending(credential);
      else {
        if (status === 422 || (e as { code?: string }).code === 'GOOGLE_TOKEN') setPending('');
        setError(status && e instanceof Error ? e.message : 'Could not reach LocalLens. Check your connection and try again.');
      }
    } finally {
      setBusy(false);
    }
  };

  return <div ref={container} className="space-y-3">
    <GoogleOAuthProvider clientId={clientId}
      onScriptLoadSuccess={() => setReady(true)}
      onScriptLoadError={() => setError('Google sign-in could not load. You can still use your password.')}>
      {pending ? (
        <form className="space-y-3 border border-rule bg-white p-4 text-sm" onSubmit={event => {
          event.preventDefault();
          const pwd = new FormData(event.currentTarget).get('linkPassword');
          if (typeof pwd === 'string') void submit(pending, pwd);
        }}>
          <p>This email already has an account. Confirm your LocalLens password to link Google and keep your reports and credits.</p>
          <label htmlFor="link-password" className="block text-xs font-semibold">LocalLens password</label>
          <input id="link-password" name="linkPassword" type="password" autoComplete="current-password"
            className="w-full border border-rule p-3" required />
          <div className="flex items-center gap-4">
            <button type="submit" className="action" disabled={busy || disabled}>Link account</button>
            <button type="button" disabled={busy} onClick={() => { setPending(''); setError(''); }}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className={busy || disabled ? 'hidden' : 'flex justify-center'}>
          {width > 0 && <GoogleLogin key={width} width={width} theme="outline"
            text="continue_with" shape="rectangular" size="large"
            onSuccess={({ credential }) => credential ? void submit(credential) : setError('Google sign-in was incomplete.')}
            onError={() => setError('Google sign-in was cancelled or interrupted.')} />}
        </div>
      )}
    </GoogleOAuthProvider>
    {(!ready || busy) && !error && <p role="status" className="text-center text-xs text-slate-600">
      {busy ? 'Signing in…' : 'Loading Google sign-in…'}
    </p>}
    {error && <p role="alert" className="text-sm text-rose-800">{error}</p>}
    <div className="flex items-center gap-3 text-xs text-slate-600">
      <span className="flex-1 border-t border-rule"/>or use a password<span className="flex-1 border-t border-rule"/>
    </div>
  </div>;
}
