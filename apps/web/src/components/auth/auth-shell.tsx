'use client';
import React from 'react';
import { AlertCircle, CheckCircle2, Loader2, Quote } from 'lucide-react';
import { Logo } from '@/components/ui/logo';

export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle?: React.ReactNode; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="grid min-h-screen bg-white lg:grid-cols-[1fr_1.05fr]">
      <div className="flex flex-col px-6 py-8 sm:px-12">
        <Logo />
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-12 animate-fade-up">
          <h1 className="text-2xl font-semibold tracking-tight text-zinc-950">{title}</h1>
          {subtitle && <p className="mt-2 text-sm text-zinc-500">{subtitle}</p>}
          <div className="mt-8">{children}</div>
        </div>
        {footer && <div className="text-center text-xs text-zinc-500">{footer}</div>}
      </div>

      <div className="relative hidden overflow-hidden bg-zinc-950 lg:block">
        <div className="absolute inset-0 bg-[radial-gradient(70%_60%_at_70%_20%,rgb(103_100_228/0.35),transparent),radial-gradient(50%_50%_at_10%_90%,rgb(245_158_11/0.12),transparent)]" />
        <div className="yc-grid-bg absolute inset-0 opacity-[0.15] invert" />
        <div className="relative flex h-full flex-col justify-end p-14">
          <Quote className="h-7 w-7 text-brand-300" />
          <p className="mt-5 max-w-md text-2xl font-medium leading-snug tracking-tight text-white">
            Every guest question answered in seconds — from your own policies, in their own language.
          </p>
          <div className="mt-10 grid max-w-md grid-cols-3 gap-6 border-t border-white/10 pt-8">
            {[
              ['24/7', 'Instant replies'],
              ['Cited', 'Grounded answers'],
              ['1 click', 'Staff handoff'],
            ].map(([v, l]) => (
              <div key={l}>
                <p className="text-xl font-semibold text-white">{v}</p>
                <p className="mt-1 text-xs text-zinc-400">{l}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function FormAlert({ tone = 'error', children }: { tone?: 'error' | 'success'; children: React.ReactNode }) {
  const isError = tone === 'error';
  return (
    <div
      role={isError ? 'alert' : 'status'}
      className={`mb-5 flex items-start gap-2.5 rounded-lg px-3 py-2.5 text-sm ring-1 ring-inset ${
        isError ? 'bg-rose-50 text-rose-800 ring-rose-600/15' : 'bg-emerald-50 text-emerald-800 ring-emerald-600/15'
      }`}
    >
      {isError ? <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /> : <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />}
      <div>{children}</div>
    </div>
  );
}

export function Field({
  label, id, hint, right, ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { label: string; id: string; hint?: string; right?: React.ReactNode }) {
  return (
    <div>
      <div className="flex items-center justify-between">
        <label htmlFor={id} className="yc-label">{label}</label>
        {right}
      </div>
      <input id={id} name={id} className="yc-input h-10" {...props} />
      {hint && <p className="mt-1.5 text-xs text-zinc-500">{hint}</p>}
    </div>
  );
}

export function SubmitButton({ loading, children, loadingText }: { loading: boolean; children: React.ReactNode; loadingText: string }) {
  return (
    <button type="submit" disabled={loading} className="yc-btn-primary h-10 w-full text-sm">
      {loading ? (
        <>
          <Loader2 className="h-4 w-4 animate-spin" /> {loadingText}
        </>
      ) : (
        children
      )}
    </button>
  );
}

export function Divider({ label }: { label: string }) {
  return (
    <div className="my-6 flex items-center gap-3 text-xs text-zinc-400">
      <span className="h-px flex-1 bg-zinc-200" />
      {label}
      <span className="h-px flex-1 bg-zinc-200" />
    </div>
  );
}

export function GoogleButton({ loading, onClick, label }: { loading: boolean; onClick: () => void; label: string }) {
  return (
    <button type="button" onClick={onClick} disabled={loading} className="yc-btn-secondary h-10 w-full text-sm">
      {loading ? (
        <Loader2 className="h-4 w-4 animate-spin text-zinc-500" />
      ) : (
        <svg className="h-4 w-4" viewBox="0 0 24 24" aria-hidden>
          <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
          <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
          <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
          <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
        </svg>
      )}
      {label}
    </button>
  );
}

/** Starts Google sign-in. The API returns { auth_url }. */
export async function startGoogleSignIn(apiBase: string): Promise<void> {
  const res = await fetch(`${apiBase}/api/v1/auth/google/url`);
  const data = await res.json().catch(() => ({}));
  const url = data.auth_url || data.authorization_url;
  if (!res.ok || !url) throw new Error('Google sign-in is not configured for this workspace.');
  window.location.href = url;
}

/** Mirrors services/security/password_policy.py so users see the rules before submitting. */
export const PASSWORD_RULES: { label: string; test: (p: string) => boolean }[] = [
  { label: '12+ characters', test: (p) => p.length >= 12 },
  { label: 'Upper & lower case', test: (p) => /[A-Z]/.test(p) && /[a-z]/.test(p) },
  { label: 'A number', test: (p) => /[0-9]/.test(p) },
  { label: 'A symbol', test: (p) => /[!@#$%^&*(),.?":{}|<>]/.test(p) },
];

export function passwordMeetsPolicy(p: string) {
  return PASSWORD_RULES.every((r) => r.test(p));
}

export function PasswordChecklist({ password }: { password: string }) {
  return (
    <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1" aria-label="Password requirements">
      {PASSWORD_RULES.map((r) => {
        const ok = r.test(password);
        return (
          <li key={r.label} className={`flex items-center gap-1.5 text-xs transition-colors ${ok ? 'text-emerald-700' : 'text-zinc-500'}`}>
            <span className={`flex h-3.5 w-3.5 items-center justify-center rounded-full ${ok ? 'bg-emerald-500 text-white' : 'bg-zinc-200'}`}>
              {ok && (
                <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" fill="none" stroke="currentColor" strokeWidth="2"><path d="M2.5 6.5l2.5 2 4.5-5" /></svg>
              )}
            </span>
            {r.label}
          </li>
        );
      })}
    </ul>
  );
}

export function StatusPanel({ tone, title, children, action }: { tone: 'success' | 'error' | 'loading'; title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  const icon =
    tone === 'loading' ? <Loader2 className="h-5 w-5 animate-spin" /> : tone === 'success' ? <CheckCircle2 className="h-5 w-5" /> : <AlertCircle className="h-5 w-5" />;
  const color = tone === 'success' ? 'bg-emerald-50 text-emerald-600 ring-emerald-600/15' : tone === 'error' ? 'bg-rose-50 text-rose-600 ring-rose-600/15' : 'bg-zinc-100 text-zinc-500 ring-zinc-200';
  return (
    <div className="animate-fade-up" role={tone === 'error' ? 'alert' : 'status'}>
      <div className={`flex h-10 w-10 items-center justify-center rounded-full ring-1 ring-inset ${color}`}>{icon}</div>
      <h2 className="mt-5 text-base font-semibold text-zinc-950">{title}</h2>
      {children && <div className="mt-1.5 text-sm leading-relaxed text-zinc-600">{children}</div>}
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}

export function FullPageSpinner() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-white">
      <Loader2 className="h-6 w-6 animate-spin text-zinc-400" />
    </div>
  );
}
