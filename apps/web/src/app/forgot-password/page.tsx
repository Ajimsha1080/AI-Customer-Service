'use client';
import React, { useState } from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { AuthShell, Field, FormAlert, StatusPanel, SubmitButton } from '@/components/auth/auth-shell';

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/forgot-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Could not send the reset link. Please try again.');
      setSubmitted(true);
    } catch (err: any) {
      setError(err.message || 'Something went wrong.');
    } finally {
      setLoading(false);
    }
  };

  const back = (
    <Link href="/login" className="inline-flex items-center gap-1.5 text-sm font-medium text-zinc-600 hover:text-zinc-950">
      <ArrowLeft className="h-4 w-4" /> Back to sign in
    </Link>
  );

  if (submitted) {
    return (
      <AuthShell title="Check your inbox">
        <StatusPanel tone="success" title="Reset link sent" action={back}>
          If an account exists for <span className="font-medium text-zinc-900">{email}</span>, you’ll get an email with a link to reset your password. It may take a minute to arrive.
        </StatusPanel>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Reset your password" subtitle="Enter your email and we’ll send you a link to choose a new password.">
      {error && <FormAlert>{error}</FormAlert>}
      <form onSubmit={handleSubmit} className="space-y-4">
        <Field id="email" label="Work email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@hotel.com" />
        <SubmitButton loading={loading} loadingText="Sending…">Send reset link</SubmitButton>
      </form>
      <div className="mt-6">{back}</div>
    </AuthShell>
  );
}
