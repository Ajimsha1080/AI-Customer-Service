'use client';
import React, { useEffect, useState } from 'react';
import { Loader2, ShieldCheck, ShieldOff } from 'lucide-react';
import { authFetch, getCurrentSession } from '@/lib/api';
import { RecoveryCodes } from '@/components/auth/mfa-step';

async function readError(res: Response, fallback: string) {
  const data = await res.json().catch(() => ({}));
  return typeof data.detail === 'string' ? data.detail : data.error?.message || fallback;
}

/** Two-factor authentication status, with turning it on (authenticator + recovery codes) and off. */
export function MfaCard() {
  const [loading, setLoading] = useState(true);
  const [enabled, setEnabled] = useState(false);
  const [role, setRole] = useState<string | undefined>();
  const [mode, setMode] = useState<'idle' | 'enroll' | 'disable' | 'codes'>('idle');
  const [setup, setSetup] = useState<{ secret: string; otpauth_url: string } | null>(null);
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [codes, setCodes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    const me = await getCurrentSession();
    setEnabled(Boolean(me?.mfa_enabled));
    setRole(me?.role);
    setLoading(false);
  };

  useEffect(() => { refresh(); }, []);

  const reset = () => {
    setMode('idle');
    setSetup(null);
    setCode('');
    setPassword('');
    setError(null);
    setBusy(false);
  };

  const startEnroll = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch('/api/v1/auth/mfa/setup', { method: 'POST' });
      if (!res.ok) throw new Error(await readError(res, 'Could not start setup.'));
      setSetup(await res.json());
      setMode('enroll');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const confirmEnroll = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch('/api/v1/auth/mfa/enable', {
        method: 'POST',
        body: JSON.stringify({ code: code.trim(), password }),
      });
      if (!res.ok) throw new Error(await readError(res, 'Could not turn on two-factor authentication.'));
      const data = await res.json();
      setCodes(data.recovery_codes || []);
      setMode('codes');
      setEnabled(true);
      setBusy(false);
    } catch (err: any) {
      setError(err.message);
      setBusy(false);
    }
  };

  const confirmDisable = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch('/api/v1/auth/mfa/disable', {
        method: 'POST',
        body: JSON.stringify({ code: code.trim(), password }),
      });
      if (!res.ok) throw new Error(await readError(res, 'Could not turn off two-factor authentication.'));
      setEnabled(false);
      reset();
    } catch (err: any) {
      setError(err.message);
      setBusy(false);
    }
  };

  const isSuperAdmin = role === 'SUPER_ADMIN';

  return (
    <div className="yc-card p-6 space-y-4 text-xs">
      <h2 className="text-sm font-bold text-zinc-900 flex items-center gap-2 border-b border-zinc-200 pb-3">
        <ShieldCheck className="w-4 h-4 text-zinc-700" /> Two-factor authentication
      </h2>

      {loading ? (
        <div className="flex items-center gap-2 text-zinc-500"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</div>
      ) : (
        <>
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="font-semibold text-zinc-900">
                Authenticator app{' '}
                <span className={`ml-1 rounded px-1.5 py-0.5 font-mono text-[11px] font-bold ${enabled ? 'bg-emerald-50 text-emerald-700' : 'bg-zinc-100 text-zinc-600'}`}>
                  {enabled ? 'ON' : 'OFF'}
                </span>
              </p>
              <p className="mt-1 text-zinc-500">
                {enabled
                  ? isSuperAdmin ? 'Required for Super Admin accounts.' : 'A code from your authenticator app is needed each time you sign in.'
                  : 'Protect your account with a code from an authenticator app when you sign in.'}
              </p>
            </div>
            {mode === 'idle' && !enabled && (
              <button type="button" onClick={startEnroll} disabled={busy} className="yc-btn-primary shrink-0">
                {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ShieldCheck className="w-3.5 h-3.5" />} Turn on
              </button>
            )}
            {mode === 'idle' && enabled && !isSuperAdmin && (
              <button type="button" onClick={() => { setMode('disable'); setError(null); }} className="yc-btn-secondary shrink-0">
                <ShieldOff className="w-3.5 h-3.5" /> Turn off
              </button>
            )}
          </div>

          {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-rose-800 ring-1 ring-inset ring-rose-600/15">{error}</div>}

          {mode === 'enroll' && setup && (
            <form onSubmit={confirmEnroll} className="space-y-3 rounded-xl border border-zinc-200 p-4">
              <p className="text-zinc-700">
                1. In your authenticator app, add an account with this setup key, or{' '}
                <a href={setup.otpauth_url} className="font-medium text-zinc-950 underline underline-offset-2">open it in the app</a> on this device.
              </p>
              <code className="block break-all rounded-md bg-zinc-50 px-3 py-2 font-mono text-sm tracking-wider text-zinc-900 ring-1 ring-inset ring-zinc-200">
                {setup.secret.replace(/(.{4})/g, '$1 ').trim()}
              </code>
              <p className="text-zinc-700">2. Enter the 6-digit code it shows and your password.</p>
              <div className="grid gap-3 sm:grid-cols-2">
                <input className="yc-input" inputMode="numeric" autoComplete="one-time-code" placeholder="123456" required value={code} onChange={(e) => setCode(e.target.value)} aria-label="Authentication code" />
                <input className="yc-input" type="password" autoComplete="current-password" placeholder="Current password" required value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Current password" />
              </div>
              <div className="flex gap-2">
                <button type="submit" disabled={busy} className="yc-btn-primary">{busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />} Turn on</button>
                <button type="button" onClick={reset} className="yc-btn-secondary">Cancel</button>
              </div>
            </form>
          )}

          {mode === 'disable' && (
            <form onSubmit={confirmDisable} className="space-y-3 rounded-xl border border-zinc-200 p-4">
              <p className="text-zinc-700">Enter your password and a current code from your authenticator app.</p>
              <div className="grid gap-3 sm:grid-cols-2">
                <input className="yc-input" type="password" autoComplete="current-password" placeholder="Current password" required value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Current password" />
                <input className="yc-input" inputMode="numeric" autoComplete="one-time-code" placeholder="123456" required value={code} onChange={(e) => setCode(e.target.value)} aria-label="Authentication code" />
              </div>
              <div className="flex gap-2">
                <button type="submit" disabled={busy} className="yc-btn-primary">{busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />} Turn off</button>
                <button type="button" onClick={reset} className="yc-btn-secondary">Cancel</button>
              </div>
            </form>
          )}

          {mode === 'codes' && (
            <div className="rounded-xl border border-zinc-200 p-4">
              <RecoveryCodes codes={codes} onDone={reset} doneLabel="Done" />
            </div>
          )}
        </>
      )}
    </div>
  );
}
