'use client';
import React, { Suspense, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { API_BASE } from '@/lib/api';
import { AuthShell, FullPageSpinner, StatusPanel } from '@/components/auth/auth-shell';
import { MfaStep, isMfaChallenge, postLoginTarget, safeRedirectPath, type MfaChallenge } from '@/components/auth/mfa-step';

/** Google redirects here (FRONTEND_BASE_URL/auth/callback/google) with ?code&state after consent. */
function GoogleCallback() {
  const searchParams = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const [mfa, setMfa] = useState<MfaChallenge | null>(null);
  // An authorization code works once; guard against the effect running twice in development.
  const started = useRef(false);

  const redirectPath = () => {
    let saved: string | null = null;
    try {
      saved = sessionStorage.getItem('post_login_redirect');
      sessionStorage.removeItem('post_login_redirect');
    } catch {
      /* storage unavailable: use the default */
    }
    return safeRedirectPath(saved);
  };

  const finish = (user: { role?: string }) => window.location.assign(postLoginTarget(user.role, redirectPath()));

  useEffect(() => {
    if (started.current) return;
    started.current = true;

    const code = searchParams.get('code');
    const state = searchParams.get('state');
    if (searchParams.get('error') || !code || !state) {
      setError(searchParams.get('error') === 'access_denied' ? 'Google sign-in was cancelled.' : 'Google did not return a sign-in code.');
      return;
    }

    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/v1/auth/google/callback`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ code, state }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Google sign-in failed.');
        if (isMfaChallenge(data)) {
          setMfa(data);
          return;
        }
        finish(data.user || {});
      } catch (err: any) {
        setError(err.message || 'Google sign-in failed.');
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  if (mfa) {
    return (
      <AuthShell
        title={mfa.mfa_enrollment_required ? 'Set up two-factor authentication' : 'Two-factor authentication'}
        subtitle={mfa.mfa_enrollment_required ? 'One more step to secure your account.' : 'Confirm it\'s you to finish signing in.'}
      >
        <MfaStep challenge={mfa} onSignedIn={finish} onCancel={() => window.location.assign('/login')} />
      </AuthShell>
    );
  }

  if (error) {
    return (
      <AuthShell title="Sign in with Google">
        <StatusPanel
          tone="error"
          title="We couldn't sign you in"
          action={<Link href="/login" className="yc-btn-primary h-10 w-full text-sm">Back to sign in</Link>}
        >
          {error}
        </StatusPanel>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Sign in with Google">
      <StatusPanel tone="loading" title="Signing you in…" />
    </AuthShell>
  );
}

export default function GoogleCallbackPage() {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <GoogleCallback />
    </Suspense>
  );
}
