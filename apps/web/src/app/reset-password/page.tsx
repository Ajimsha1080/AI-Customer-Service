'use client';
import React, { useState, Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { API_BASE } from '@/lib/api';
import { AuthShell, Field, FormAlert, FullPageSpinner, PasswordChecklist, StatusPanel, SubmitButton, passwordMeetsPolicy } from '@/components/auth/auth-shell';

function ResetPasswordForm() {
  const token = useSearchParams().get('token') || '';
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!token) return setError('This reset link is missing its token. Please request a new one.');
    if (!passwordMeetsPolicy(password)) return setError('Please choose a password that meets all the requirements.');
    if (password !== confirmPassword) return setError('The two passwords don’t match.');
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/reset-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, new_password: password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'This reset link has expired or was already used.');
      setSuccess(true);
    } catch (err: any) {
      setError(err.message || 'Something went wrong.');
    } finally {
      setLoading(false);
    }
  };

  if (success) {
    return (
      <AuthShell title="All set">
        <StatusPanel
          tone="success"
          title="Password updated"
          action={<Link href="/login" className="yc-btn-primary h-10 w-full text-sm">Sign in <ArrowRight className="h-4 w-4" /></Link>}
        >
          For your security, you’ve been signed out of all other devices.
        </StatusPanel>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Choose a new password" subtitle="Pick something you don’t use anywhere else.">
      {error && <FormAlert>{error}</FormAlert>}
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <Field id="password" label="New password" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          <PasswordChecklist password={password} />
        </div>
        <Field id="confirm_password" label="Confirm password" type="password" autoComplete="new-password" required value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} />
        <SubmitButton loading={loading} loadingText="Updating…">Update password</SubmitButton>
      </form>
    </AuthShell>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <ResetPasswordForm />
    </Suspense>
  );
}
