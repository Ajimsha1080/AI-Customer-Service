'use client';
import React, { useState, Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ArrowRight, Loader2, Sparkles } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { AuthShell, Divider, Field, FormAlert, GoogleButton, SubmitButton, startGoogleSignIn } from '@/components/auth/auth-shell';
import { MfaStep, isMfaChallenge, postLoginTarget, safeRedirectPath, type MfaChallenge } from '@/components/auth/mfa-step';

// One-click demo sign-in. Shown only when both values are set at build time, so production
// builds (which leave them unset) keep the normal sign-in form only.
const DEMO_EMAIL = process.env.NEXT_PUBLIC_DEMO_EMAIL || '';
const DEMO_PASSWORD = process.env.NEXT_PUBLIC_DEMO_PASSWORD || '';

function LoginForm() {
  const searchParams = useSearchParams();
  const redirectPath = safeRedirectPath(searchParams.get('redirect'));

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mfa, setMfa] = useState<MfaChallenge | null>(null);

  // Full navigation so the route guard sees the new session cookie (a client-side push can
  // reuse a cached pre-login redirect and bounce the user back to /login).
  const finishSignIn = (user: { role?: string }) => window.location.assign(postLoginTarget(user.role, redirectPath));

  const signIn = async (loginEmail: string, loginPassword: string, setBusy: (v: boolean) => void) => {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email: loginEmail, password: loginPassword }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Incorrect email or password.');

      if (isMfaChallenge(data)) {
        setMfa(data);
        setBusy(false);
        return;
      }
      finishSignIn(data.user || {});
    } catch (err: any) {
      setError(err.message || 'Sign-in failed. Please try again.');
      setBusy(false);
    }
  };

  const handleLogin = (e: React.FormEvent) => {
    e.preventDefault();
    signIn(email, password, setLoading);
  };

  const handleGoogle = async () => {
    setGoogleLoading(true);
    setError(null);
    try {
      sessionStorage.setItem('post_login_redirect', redirectPath);
      await startGoogleSignIn(API_BASE);
    } catch (err: any) {
      setError(err.message);
      setGoogleLoading(false);
    }
  };

  if (mfa) {
    return (
      <AuthShell
        title={mfa.mfa_enrollment_required ? 'Set up two-factor authentication' : 'Two-factor authentication'}
        subtitle={mfa.mfa_enrollment_required ? 'One more step to secure your account.' : 'Confirm it\'s you to finish signing in.'}
      >
        <MfaStep challenge={mfa} onSignedIn={finishSignIn} onCancel={() => { setMfa(null); setPassword(''); }} />
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Welcome back"
      subtitle={<>New here? <Link href="/register" className="font-medium text-zinc-950 underline decoration-zinc-300 underline-offset-4 hover:decoration-zinc-950">Create an account</Link></>}
      footer={<>By continuing you agree to our <Link href="/terms" className="underline underline-offset-2">Terms</Link> and <Link href="/privacy" className="underline underline-offset-2">Privacy Policy</Link>.</>}
    >
      {error && <FormAlert>{error}</FormAlert>}
      {DEMO_EMAIL && DEMO_PASSWORD && (
        <>
          <button
            type="button"
            onClick={() => signIn(DEMO_EMAIL, DEMO_PASSWORD, setDemoLoading)}
            disabled={demoLoading || loading}
            className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-zinc-950 text-sm font-medium text-white transition hover:bg-zinc-800 disabled:opacity-60"
          >
            {demoLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {demoLoading ? 'Opening demo…' : 'Enter demo — no sign-in needed'}
          </button>
          <Divider label="or sign in" />
        </>
      )}
      <GoogleButton loading={googleLoading} onClick={handleGoogle} label="Continue with Google" />
      <Divider label="or with email" />
      <form onSubmit={handleLogin} className="space-y-4">
        <Field id="email" label="Work email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@hotel.com" />
        <Field
          id="password"
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          right={<Link href="/forgot-password" className="mb-1.5 text-xs text-zinc-500 hover:text-zinc-900">Forgot password?</Link>}
        />
        <SubmitButton loading={loading} loadingText="Signing in…">
          Sign in <ArrowRight className="h-4 w-4" />
        </SubmitButton>
      </form>
    </AuthShell>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-white">
          <Loader2 className="h-6 w-6 animate-spin text-zinc-400" />
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
