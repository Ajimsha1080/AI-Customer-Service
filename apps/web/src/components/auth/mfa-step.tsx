'use client';
import React, { useEffect, useState } from 'react';
import { ArrowRight, Check, Copy, Download, KeyRound, Loader2, ShieldCheck } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { Field, FormAlert, SubmitButton } from '@/components/auth/auth-shell';

/** The part of a sign-in response that asks for a second factor. */
export type MfaChallenge = {
  mfa_required: true;
  mfa_ticket: string;
  mfa_enrollment_required?: boolean;
};

export function isMfaChallenge(data: any): data is MfaChallenge {
  return Boolean(data && data.mfa_required && data.mfa_ticket);
}

/** Where to land after sign-in: Super Admins go to /platform, everyone else to the app. */
export function postLoginTarget(role: string | undefined, redirectPath: string): string {
  if (role === 'SUPER_ADMIN') return redirectPath.startsWith('/platform') ? redirectPath : '/platform/dashboard';
  return redirectPath.startsWith('/platform') ? '/app/dashboard' : redirectPath;
}

/** Only same-site paths: blocks open redirects like //evil.example or /\evil.example. */
export function safeRedirectPath(requested: string | null | undefined): string {
  const value = requested || '';
  return /^\/(?![\/\\])[^\s]*$/.test(value) && !value.startsWith('/login') ? value : '/app/dashboard';
}

async function postJson(path: string, body: unknown) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : data.error?.message;
    throw new Error(detail || 'Something went wrong. Please try again.');
  }
  return data;
}

/** Splits a base32 secret into groups of four so it is easy to type into an authenticator. */
function groupSecret(secret: string) {
  return secret.replace(/(.{4})/g, '$1 ').trim();
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          /* clipboard blocked: the text stays visible to copy by hand */
        }
      }}
      className="yc-btn-secondary h-8 px-2.5 text-xs"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
      {copied ? 'Copied' : label}
    </button>
  );
}

/** Shows new recovery codes once, with copy and download, until the user confirms they saved them. */
export function RecoveryCodes({ codes, onDone, doneLabel }: { codes: string[]; onDone: () => void; doneLabel: string }) {
  const [saved, setSaved] = useState(false);
  const text = codes.join('\n');
  const download = () => {
    const blob = new Blob([`Recovery codes (each works once)\n\n${text}\n`], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'recovery-codes.txt';
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="space-y-4">
      <p className="text-sm text-zinc-600">
        Save these recovery codes somewhere safe. Each one signs you in once if you lose your authenticator. They won&apos;t be shown again.
      </p>
      <ul className="grid grid-cols-2 gap-2 rounded-lg bg-zinc-50 p-4 font-mono text-sm text-zinc-900 ring-1 ring-inset ring-zinc-200" aria-label="Recovery codes">
        {codes.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <div className="flex gap-2">
        <CopyButton text={text} label="Copy codes" />
        <button type="button" onClick={download} className="yc-btn-secondary h-8 px-2.5 text-xs">
          <Download className="h-3.5 w-3.5" /> Download
        </button>
      </div>
      <label className="flex items-center gap-2 text-sm text-zinc-700">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} className="h-4 w-4 rounded border-zinc-300" />
        I&apos;ve saved my recovery codes
      </label>
      <button type="button" disabled={!saved} onClick={onDone} className="yc-btn-primary h-10 w-full text-sm">
        {doneLabel} <ArrowRight className="h-4 w-4" />
      </button>
    </div>
  );
}

/**
 * The second sign-in step. With an enrolled authenticator it asks for a code (or a recovery code);
 * for a user who must use MFA but has not set it up, it walks through enrollment first.
 * Calls onSignedIn with the user once the server has set the session cookie.
 */
export function MfaStep({
  challenge, onSignedIn, onCancel,
}: {
  challenge: MfaChallenge;
  onSignedIn: (user: { role?: string }) => void;
  onCancel: () => void;
}) {
  return challenge.mfa_enrollment_required
    ? <MfaEnroll ticket={challenge.mfa_ticket} onSignedIn={onSignedIn} onCancel={onCancel} />
    : <MfaVerify ticket={challenge.mfa_ticket} onSignedIn={onSignedIn} onCancel={onCancel} />;
}

function MfaVerify({ ticket, onSignedIn, onCancel }: { ticket: string; onSignedIn: (u: any) => void; onCancel: () => void }) {
  const [code, setCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await postJson('/api/v1/auth/mfa/verify', { mfa_ticket: ticket, code: code.trim() });
      onSignedIn(data.user || {});
    } catch (err: any) {
      setError(err.message);
      setLoading(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="flex items-start gap-3 rounded-lg bg-zinc-50 p-3 text-sm text-zinc-600 ring-1 ring-inset ring-zinc-200">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-zinc-900" />
        {useRecovery
          ? 'Enter one of the recovery codes you saved when you set up two-factor authentication.'
          : 'Enter the 6-digit code from your authenticator app.'}
      </div>
      {error && <FormAlert>{error}</FormAlert>}
      <Field
        id="mfa-code"
        label={useRecovery ? 'Recovery code' : 'Authentication code'}
        autoComplete="one-time-code"
        inputMode={useRecovery ? 'text' : 'numeric'}
        autoFocus
        required
        value={code}
        onChange={(e) => setCode(e.target.value)}
        placeholder={useRecovery ? 'XXXX-XXXX-XXXX-XXXX-XXXX' : '123456'}
      />
      <SubmitButton loading={loading} loadingText="Verifying…">
        Verify and sign in <ArrowRight className="h-4 w-4" />
      </SubmitButton>
      <div className="flex justify-between text-xs">
        <button type="button" className="text-zinc-500 hover:text-zinc-900" onClick={() => { setUseRecovery(!useRecovery); setCode(''); setError(null); }}>
          {useRecovery ? 'Use authenticator code' : 'Use a recovery code'}
        </button>
        <button type="button" className="text-zinc-500 hover:text-zinc-900" onClick={onCancel}>Back to sign in</button>
      </div>
    </form>
  );
}

function MfaEnroll({ ticket, onSignedIn, onCancel }: { ticket: string; onSignedIn: (u: any) => void; onCancel: () => void }) {
  const [setup, setSetup] = useState<{ secret: string; otpauth_url: string } | null>(null);
  const [code, setCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ user: any; codes: string[] } | null>(null);

  useEffect(() => {
    let cancelled = false;
    postJson('/api/v1/auth/mfa/enroll/setup', { mfa_ticket: ticket })
      .then((data) => { if (!cancelled) setSetup(data); })
      .catch((err) => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, [ticket]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await postJson('/api/v1/auth/mfa/enroll/complete', { mfa_ticket: ticket, code: code.trim() });
      setDone({ user: data.user || {}, codes: data.recovery_codes || [] });
    } catch (err: any) {
      setError(err.message);
      setLoading(false);
    }
  };

  if (done) {
    return <RecoveryCodes codes={done.codes} onDone={() => onSignedIn(done.user)} doneLabel="Continue to your workspace" />;
  }

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-3 rounded-lg bg-zinc-50 p-3 text-sm text-zinc-600 ring-1 ring-inset ring-zinc-200">
        <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-zinc-900" />
        Your account requires two-factor authentication. Set up an authenticator app (such as Google Authenticator, Microsoft Authenticator or 1Password) to continue.
      </div>
      {error && <FormAlert>{error}</FormAlert>}
      {!setup && !error && (
        <div className="flex items-center gap-2 text-sm text-zinc-500"><Loader2 className="h-4 w-4 animate-spin" /> Preparing setup…</div>
      )}
      {setup && (
        <>
          <ol className="list-decimal space-y-3 pl-5 text-sm text-zinc-700">
            <li>
              In your authenticator app, add an account and choose to enter a setup key.{' '}
              <a href={setup.otpauth_url} className="font-medium text-zinc-950 underline underline-offset-2">Open in authenticator app</a> on this device.
            </li>
            <li>
              Enter this key:
              <div className="mt-2 flex items-center gap-2">
                <code className="flex-1 break-all rounded-md bg-zinc-50 px-3 py-2 font-mono text-sm tracking-wider text-zinc-900 ring-1 ring-inset ring-zinc-200">
                  {groupSecret(setup.secret)}
                </code>
                <CopyButton text={setup.secret} label="Copy" />
              </div>
            </li>
            <li>Enter the 6-digit code the app shows.</li>
          </ol>
          <form onSubmit={submit} className="space-y-4">
            <Field
              id="mfa-enroll-code"
              label="Authentication code"
              autoComplete="one-time-code"
              inputMode="numeric"
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="123456"
            />
            <SubmitButton loading={loading} loadingText="Verifying…">
              Turn on and sign in <ArrowRight className="h-4 w-4" />
            </SubmitButton>
          </form>
        </>
      )}
      <button type="button" className="text-xs text-zinc-500 hover:text-zinc-900" onClick={onCancel}>Back to sign in</button>
    </div>
  );
}
