'use client';
import React, { useState, Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ArrowRight, Loader2 } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { AuthShell, Divider, Field, FormAlert, GoogleButton, SubmitButton, startGoogleSignIn } from '@/components/auth/auth-shell';

function LoginForm() {
  const searchParams = useSearchParams();
  // Only same-site paths: blocks open redirects like ?redirect=//evil.example or /\evil.example
  const requested = searchParams.get('redirect') || '';
  const redirectPath = /^\/(?![\/\\])[^\s]*$/.test(requested) && !requested.startsWith('/login') ? requested : '/app/dashboard';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Incorrect email or password.');

      const role = data.user?.role;
      const target =
        role === 'SUPER_ADMIN'
          ? redirectPath.startsWith('/platform') ? redirectPath : '/platform/dashboard'
          : redirectPath.startsWith('/platform') ? '/app/dashboard' : redirectPath;
      // Full navigation so the route guard sees the new session cookie (a client-side push can
      // reuse a cached pre-login redirect and bounce the user back to /login).
      window.location.assign(target);
    } catch (err: any) {
      setError(err.message || 'Sign-in failed. Please try again.');
      setLoading(false);
    }
  };

  const handleGoogle = async () => {
    setGoogleLoading(true);
    setError(null);
    try {
      await startGoogleSignIn(API_BASE);
    } catch (err: any) {
      setError(err.message);
      setGoogleLoading(false);
    }
  };

  return (
    <AuthShell
      title="Welcome back"
      subtitle={<>New here? <Link href="/register" className="font-medium text-zinc-950 underline decoration-zinc-300 underline-offset-4 hover:decoration-zinc-950">Create an account</Link></>}
      footer={<>By continuing you agree to our <Link href="/terms" className="underline underline-offset-2">Terms</Link> and <Link href="/privacy" className="underline underline-offset-2">Privacy Policy</Link>.</>}
    >
      {error && <FormAlert>{error}</FormAlert>}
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
