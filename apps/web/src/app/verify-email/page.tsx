'use client';
import React, { useState, useEffect, Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { AuthShell, FullPageSpinner, StatusPanel } from '@/components/auth/auth-shell';

function VerifyEmailForm() {
  const token = useSearchParams().get('token') || '';
  const [state, setState] = useState<'loading' | 'success' | 'error'>('loading');
  const [error, setError] = useState<string>('');

  useEffect(() => {
    if (!token) {
      setState('error');
      setError('This link is missing its verification token. Please open the link from your email again.');
      return;
    }
    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/v1/auth/verify-email`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || 'This verification link has expired or was already used.');
        setState('success');
      } catch (err: any) {
        setError(err.message || 'Verification failed.');
        setState('error');
      }
    })();
  }, [token]);

  return (
    <AuthShell title="Email verification">
      {state === 'loading' && <StatusPanel tone="loading" title="Verifying your email…" />}
      {state === 'success' && (
        <StatusPanel tone="success" title="Email verified" action={<Link href="/login" className="yc-btn-primary h-10 w-full text-sm">Continue <ArrowRight className="h-4 w-4" /></Link>}>
          Your account is fully active.
        </StatusPanel>
      )}
      {state === 'error' && (
        <StatusPanel tone="error" title="We couldn’t verify your email" action={<Link href="/login" className="yc-btn-secondary h-10 w-full text-sm">Back to sign in</Link>}>
          {error}
        </StatusPanel>
      )}
    </AuthShell>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <VerifyEmailForm />
    </Suspense>
  );
}
