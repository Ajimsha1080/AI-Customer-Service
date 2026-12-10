'use client';
import React, { useState, useEffect } from 'react';
import { AlertCircle, Check, Loader2 } from 'lucide-react';
import { authFetch } from '@/lib/api';
import { SkeletonCard } from '@/components/ui/skeleton';

// Must match UsageMeteringService.PLAN_LIMITS in services/billing/metering.py.
const PLANS = [
  { name: 'STARTER', label: 'Starter', price: 49, convs: 1000, agents: 2, properties: 1, extra: '10 knowledge documents' },
  { name: 'PROFESSIONAL', label: 'Professional', price: 199, convs: 10000, agents: 5, properties: 2, extra: 'Voice concierge included' },
  { name: 'BUSINESS', label: 'Business', price: 499, convs: 50000, agents: 15, properties: 5, extra: '200 knowledge documents' },
];
const PLAN_RANK: Record<string, number> = { FREE: 0, STARTER: 1, PROFESSIONAL: 2, BUSINESS: 3, ENTERPRISE: 4 };

function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const unlimited = limit >= 999999;
  const pct = unlimited ? 0 : Math.min(100, Math.round((used / Math.max(1, limit)) * 100));
  const color = pct >= 90 ? 'bg-rose-500' : pct >= 75 ? 'bg-amber-500' : 'bg-brand-600';
  return (
    <div>
      <div className="flex items-baseline justify-between text-sm">
        <span className="text-zinc-600">{label}</span>
        <span className="font-medium tabular-nums text-zinc-900">
          {used.toLocaleString()} <span className="text-zinc-400">/ {unlimited ? 'Unlimited' : limit.toLocaleString()}</span>
        </span>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-zinc-100">
        <div className={`h-full rounded-full transition-all ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function AppBillingPage() {
  const [loading, setLoading] = useState(true);
  const [checkoutPlan, setCheckoutPlan] = useState<string | null>(null);
  const [subscription, setSubscription] = useState<any>(null);
  const [usage, setUsage] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const res = await authFetch('/api/v1/billing/subscription');
        if (!res.ok) throw new Error('We couldn’t load your subscription. Please refresh the page.');
        const data = await res.json();
        setSubscription(data.subscription || null);
        setUsage(data.usage_summary || null);
      } catch (err: any) {
        setError(err.message || 'Billing is temporarily unavailable.');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const startCheckout = async (plan: string) => {
    setCheckoutPlan(plan);
    setError(null);
    try {
      const res = await authFetch('/api/v1/billing/checkout-session', { method: 'POST', body: JSON.stringify({ plan_name: plan }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.checkout_url) throw new Error(data.detail || 'Checkout couldn’t be started. Please try again or contact support.');
      window.location.href = data.checkout_url;
    } catch (err: any) {
      setError(err.message);
      setCheckoutPlan(null);
    }
  };

  const planName = (subscription?.plan_name || 'FREE').toUpperCase();
  const currentRank = PLAN_RANK[planName] ?? 0;
  const monthlyPrice = subscription?.monthly_price ?? 0;
  const status = (subscription?.status || 'ACTIVE').toUpperCase();

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <div>
        <h1 className="yc-page-title">Billing & plan</h1>
        <p className="yc-page-subtitle">Your current plan, this month’s usage and upgrade options.</p>
      </div>

      {error && (
        <div role="alert" className="flex items-start gap-2.5 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800 ring-1 ring-inset ring-rose-600/15">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /> {error}
        </div>
      )}

      {loading ? (
        <SkeletonCard />
      ) : (
        <>
          <section className="yc-card-static overflow-hidden">
            <div className="flex flex-wrap items-start justify-between gap-4 p-6">
              <div>
                <p className="yc-eyebrow">Current plan</p>
                <div className="mt-2 flex items-center gap-2.5">
                  <h2 className="text-xl font-semibold capitalize tracking-tight text-zinc-950">{planName.toLowerCase()}</h2>
                  <span className={status === 'ACTIVE' ? 'yc-badge-emerald' : 'yc-badge-amber'}>{status.toLowerCase().replace('_', ' ')}</span>
                </div>
              </div>
              <p className="text-right">
                <span className="text-3xl font-semibold tracking-tight tabular-nums text-zinc-950">${monthlyPrice}</span>
                <span className="text-sm text-zinc-500"> / month</span>
              </p>
            </div>
            <div className="grid gap-6 border-t border-zinc-100 bg-zinc-50/50 p-6 sm:grid-cols-2">
              <Meter label="Conversations this month" used={usage?.total_conversations || 0} limit={subscription?.max_conversations_per_month || 100} />
              <Meter label="AI agents" used={usage?.active_agents || 0} limit={subscription?.max_agents || 1} />
            </div>
          </section>

          <section>
            <h2 className="yc-section-title">Plans</h2>
            <div className="mt-4 grid gap-4 md:grid-cols-3">
              {PLANS.map((p) => {
                const rank = PLAN_RANK[p.name];
                const isCurrent = planName === p.name;
                const isUpgrade = rank > currentRank;
                return (
                  <div key={p.name} className={`flex flex-col rounded-xl bg-white p-6 ${isCurrent ? 'shadow-card ring-2 ring-brand-600' : 'shadow-card'}`}>
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold text-zinc-950">{p.label}</h3>
                      {isCurrent && <span className="yc-badge-brand">Current</span>}
                    </div>
                    <p className="mt-3">
                      <span className="text-3xl font-semibold tracking-tight text-zinc-950">${p.price}</span>
                      <span className="text-sm text-zinc-500"> / month</span>
                    </p>
                    <ul className="mt-5 flex-1 space-y-2 text-sm text-zinc-700">
                      {[`${p.convs.toLocaleString()} conversations / mo`, `${p.agents} AI agents`, `${p.properties} ${p.properties === 1 ? 'property' : 'properties'}`, p.extra].map((f) => (
                        <li key={f} className="flex items-center gap-2">
                          <Check className="h-4 w-4 shrink-0 text-brand-600" /> {f}
                        </li>
                      ))}
                    </ul>
                    <button
                      disabled={isCurrent || checkoutPlan !== null}
                      onClick={() => startCheckout(p.name)}
                      className={`mt-6 h-9 ${isCurrent ? 'yc-btn-secondary' : isUpgrade ? 'yc-btn-primary' : 'yc-btn-secondary'}`}
                    >
                      {checkoutPlan === p.name ? (
                        <>
                          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Opening checkout…
                        </>
                      ) : isCurrent ? (
                        'Current plan'
                      ) : isUpgrade ? (
                        `Upgrade to ${p.label}`
                      ) : (
                        `Switch to ${p.label}`
                      )}
                    </button>
                  </div>
                );
              })}
            </div>
            <p className="mt-4 text-sm text-zinc-500">Payments are processed securely by Stripe.</p>
          </section>
        </>
      )}
    </div>
  );
}
