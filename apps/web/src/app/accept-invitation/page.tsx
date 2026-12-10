'use client';
import React, { useState, Suspense } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { AuthShell, Field, FormAlert, FullPageSpinner, PasswordChecklist, SubmitButton, passwordMeetsPolicy } from '@/components/auth/auth-shell';

function AcceptInvitationForm() {
  const router = useRouter();
  const token = useSearchParams().get('token') || '';
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!token) return setError('This invitation link is missing its token. Please open the link from your email again.');
    if (!passwordMeetsPolicy(password)) return setError('Please choose a password that meets all the requirements.');
    if (password !== confirmPassword) return setError('The two passwords don’t match.');
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/accept-invitation`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ invitation_token: token, full_name: fullName, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'This invitation has expired or was already used.');
      router.push('/app/dashboard');
    } catch (err: any) {
      setError(err.message || 'Something went wrong.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthShell
      title="Join your team"
      subtitle="You’ve been invited to a workspace. Set up your account to get started."
      footer={<>Already have an account? <Link href="/login" className="underline underline-offset-2">Sign in</Link></>}
    >
      {error && <FormAlert>{error}</FormAlert>}
      <form onSubmit={handleSubmit} className="space-y-4">
        <Field id="full_name" label="Your name" autoComplete="name" required value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Alex Rivera" />
        <div>
          <Field id="password" label="Password" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          <PasswordChecklist password={password} />
        </div>
        <Field id="confirm_password" label="Confirm password" type="password" autoComplete="new-password" required value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} />
        <SubmitButton loading={loading} loadingText="Joining…">Join workspace <ArrowRight className="h-4 w-4" /></SubmitButton>
      </form>
    </AuthShell>
  );
}

export default function AcceptInvitationPage() {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <AcceptInvitationForm />
    </Suspense>
  );
}
