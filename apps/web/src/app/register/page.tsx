'use client';
import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import {
  AuthShell, Divider, Field, FormAlert, GoogleButton, PasswordChecklist, SubmitButton, passwordMeetsPolicy, startGoogleSignIn,
} from '@/components/auth/auth-shell';

export default function RegisterPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState('');
  const [orgName, setOrgName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touchedPassword, setTouchedPassword] = useState(false);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!passwordMeetsPolicy(password)) {
      setTouchedPassword(true);
      setError('Please choose a password that meets all the requirements below.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ full_name: fullName, email, password, organization_name: orgName || undefined }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Registration failed. Please try again.');
      router.push('/app/onboarding');
    } catch (err: any) {
      setError(err.message || 'Something went wrong. Please try again.');
    } finally {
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
      title="Create your workspace"
      subtitle={<>Already have an account? <Link href="/login" className="font-medium text-zinc-950 underline decoration-zinc-300 underline-offset-4 hover:decoration-zinc-950">Sign in</Link></>}
      footer={<>By creating an account you agree to our <Link href="/terms" className="underline underline-offset-2">Terms</Link> and <Link href="/privacy" className="underline underline-offset-2">Privacy Policy</Link>.</>}
    >
      {error && <FormAlert>{error}</FormAlert>}
      <GoogleButton loading={googleLoading} onClick={handleGoogle} label="Sign up with Google" />
      <Divider label="or with email" />
      <form onSubmit={handleRegister} className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field id="full_name" label="Your name" autoComplete="name" required value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Jane Doe" />
          <Field id="organization_name" label="Hotel or group" autoComplete="organization" value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="Azure Palm Resorts" />
        </div>
        <Field id="email" label="Work email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@hotel.com" />
        <div>
          <Field
            id="password"
            label="Password"
            type="password"
            autoComplete="new-password"
            required
            value={password}
            onFocus={() => setTouchedPassword(true)}
            onChange={(e) => setPassword(e.target.value)}
          />
          {(touchedPassword || password) && <PasswordChecklist password={password} />}
        </div>
        <SubmitButton loading={loading} loadingText="Creating workspace…">
          Create workspace <ArrowRight className="h-4 w-4" />
        </SubmitButton>
      </form>
    </AuthShell>
  );
}
