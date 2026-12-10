'use client';
import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { Bot, Users, BookOpen, MessageSquare, Radio, ArrowUpRight, ChevronRight, Check, Wrench, Bell, Plus } from 'lucide-react';
import { authFetch, getCurrentSession } from '@/lib/api';
import { SkeletonCard } from '@/components/ui/skeleton';

type Counts = { agents: number; residents: number; documents: number; openTickets: number; liveUpdates: number };

const CLOSED_STATUSES = new Set(['RESOLVED', 'CLOSED', 'DONE', 'CANCELLED']);

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
}

function statusBadge(status?: string) {
  const s = (status || 'OPEN').toUpperCase();
  if (CLOSED_STATUSES.has(s)) return <span className="yc-badge-emerald">{s.toLowerCase()}</span>;
  if (s === 'IN_PROGRESS' || s === 'ASSIGNED') return <span className="yc-badge-brand">{s.replace('_', ' ').toLowerCase()}</span>;
  return <span className="yc-badge-amber">{s.replace('_', ' ').toLowerCase()}</span>;
}

function priorityDot(priority?: string) {
  const p = (priority || 'NORMAL').toUpperCase();
  const color = p === 'URGENT' || p === 'HIGH' || p === 'CRITICAL' ? 'bg-rose-500' : p === 'LOW' ? 'bg-zinc-300' : 'bg-amber-400';
  return <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${color}`} title={`${p.toLowerCase()} priority`} />;
}

function Metric({ label, value, hint, href, icon: Icon }: { label: string; value: number; hint: string; href: string; icon: React.ComponentType<{ className?: string }> }) {
  return (
    <Link href={href} className="yc-card group block p-5">
      <div className="flex items-center justify-between">
        <span className="text-[13px] font-medium text-zinc-500">{label}</span>
        <Icon className="h-4 w-4 text-zinc-400 transition-colors group-hover:text-brand-600" />
      </div>
      <p className="mt-3 text-[28px] font-semibold leading-none tracking-tight text-zinc-950 tabular-nums">{value.toLocaleString()}</p>
      <p className="mt-2 flex items-center gap-1 text-xs text-zinc-500">
        {hint}
        <ArrowUpRight className="h-3 w-3 opacity-0 transition-opacity group-hover:opacity-100" />
      </p>
    </Link>
  );
}

function SetupChecklist({ counts }: { counts: Counts }) {
  const steps = [
    { done: counts.documents > 0, title: 'Upload your hotel knowledge', body: 'Policies, FAQs, menus — the concierge answers from these.', href: '/app/knowledge' },
    { done: counts.agents > 0, title: 'Create your AI concierge', body: 'Pick a template, name it and choose what it can do.', href: '/app/agents' },
    { done: counts.liveUpdates > 0, title: 'Publish a live update', body: 'Let guests know about today’s events or closures.', href: '/app/live-updates' },
  ];
  const completed = steps.filter((s) => s.done).length;
  if (completed === steps.length) return null;

  return (
    <div className="yc-card-gradient p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[15px] font-semibold text-zinc-950">Get your concierge live</h2>
          <p className="mt-0.5 text-sm text-zinc-500">{completed} of {steps.length} steps complete</p>
        </div>
        <div className="h-1.5 w-40 overflow-hidden rounded-full bg-zinc-200">
          <div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${(completed / steps.length) * 100}%` }} />
        </div>
      </div>
      <ol className="mt-5 grid gap-3 md:grid-cols-3">
        {steps.map((s, i) => (
          <li key={s.title}>
            <Link
              href={s.href}
              className={`group flex h-full gap-3 rounded-xl p-4 ring-1 ring-inset transition-all ${
                s.done ? 'bg-white/50 ring-zinc-200/70' : 'bg-white ring-zinc-200 hover:ring-brand-300 hover:shadow-card'
              }`}
            >
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                  s.done ? 'bg-emerald-500 text-white' : 'bg-zinc-100 text-zinc-600 ring-1 ring-zinc-200'
                }`}
              >
                {s.done ? <Check className="h-3.5 w-3.5" /> : i + 1}
              </span>
              <div>
                <p className={`text-sm font-medium ${s.done ? 'text-zinc-400 line-through' : 'text-zinc-900'}`}>{s.title}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-zinc-500">{s.body}</p>
              </div>
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}

function ListCard({ title, icon: Icon, href, linkLabel, empty, children }: { title: string; icon: React.ComponentType<{ className?: string }>; href: string; linkLabel: string; empty: React.ReactNode; children?: React.ReactNode[] }) {
  return (
    <div className="yc-card-static flex flex-col">
      <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-3.5">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-zinc-900">
          <Icon className="h-4 w-4 text-zinc-400" /> {title}
        </h2>
        <Link href={href} className="flex items-center gap-0.5 text-xs font-medium text-zinc-500 hover:text-zinc-900">
          {linkLabel} <ChevronRight className="h-3.5 w-3.5" />
        </Link>
      </div>
      {children && children.length > 0 ? <ul className="divide-y divide-zinc-100">{children}</ul> : <div className="flex flex-1 items-center justify-center px-5 py-12 text-center text-sm text-zinc-500">{empty}</div>}
    </div>
  );
}

export default function SaaSUserDashboard() {
  const [loading, setLoading] = useState(true);
  const [session, setSession] = useState<any>(null);
  const [counts, setCounts] = useState<Counts>({ agents: 0, residents: 0, documents: 0, openTickets: 0, liveUpdates: 0 });
  const [recentTickets, setRecentTickets] = useState<any[]>([]);
  const [recentNotices, setRecentNotices] = useState<any[]>([]);

  useEffect(() => {
    async function loadDashboard() {
      setLoading(true);
      try {
        const sess = await getCurrentSession();
        setSession(sess);
        const orgId = sess?.organization_id;
        if (!orgId) return;
        const get = (url: string) => authFetch(url).then((r) => (r.ok ? r.json() : [])).catch(() => []);
        const [agents, docs, tickets, notices, residents] = await Promise.all([
          get(`/api/v1/agents?organization_id=${orgId}`),
          get(`/api/v1/knowledge/documents?organization_id=${orgId}`),
          get(`/api/v1/support-tickets?organization_id=${orgId}`),
          get(`/api/v1/live-updates?organization_id=${orgId}`),
          get(`/api/v1/residents?organization_id=${orgId}`),
        ]);
        const arr = (x: any) => (Array.isArray(x) ? x : []);
        const openTickets = arr(tickets).filter((t: any) => !CLOSED_STATUSES.has((t.status || 'OPEN').toUpperCase()));
        setCounts({
          agents: arr(agents).length,
          documents: arr(docs).length,
          openTickets: openTickets.length,
          liveUpdates: arr(notices).length,
          residents: arr(residents).length,
        });
        setRecentTickets(openTickets.slice(0, 5));
        setRecentNotices(arr(notices).slice(0, 5));
      } finally {
        setLoading(false);
      }
    }
    loadDashboard();
  }, []);

  const firstName = (session?.full_name || '').split(' ')[0];

  return (
    <div className="space-y-8">
      <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
        <div>
          <h1 className="yc-page-title">
            {greeting()}
            {firstName ? `, ${firstName}` : ''}
          </h1>
          <p className="yc-page-subtitle">Here’s what’s happening across your properties today.</p>
        </div>
        <div className="flex items-center gap-2">
          <Link href="/app/live-updates" className="yc-btn-secondary">
            <Radio className="h-3.5 w-3.5" /> Post update
          </Link>
          <Link href="/app/agents" className="yc-btn-primary">
            <Plus className="h-3.5 w-3.5" /> New agent
          </Link>
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => <SkeletonCard key={i} />)}
        </div>
      ) : (
        <>
          <SetupChecklist counts={counts} />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Metric label="Open tickets" value={counts.openTickets} hint={counts.openTickets ? 'Waiting on your team' : 'All caught up'} href="/app/requests" icon={MessageSquare} />
            <Metric label="AI agents" value={counts.agents} hint={counts.agents ? 'Answering guests' : 'None yet'} href="/app/agents" icon={Bot} />
            <Metric label="Knowledge documents" value={counts.documents} hint="Used to ground answers" href="/app/knowledge" icon={BookOpen} />
            <Metric label="Guests & residents" value={counts.residents} hint="In your directory" href="/app/residents" icon={Users} />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ListCard title="Open requests" icon={Wrench} href="/app/requests" linkLabel="View all" empty="No open requests — nice work.">
              {recentTickets.map((t) => (
                <li key={t.id} className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-zinc-50/70">
                  {priorityDot(t.priority)}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-zinc-900">{t.issue_summary || t.category || 'Guest request'}</p>
                    <p className="mt-0.5 truncate text-xs text-zinc-500">
                      {t.room_number ? `Room ${t.room_number}` : 'General'} · <span className="font-mono">{t.id}</span>
                    </p>
                  </div>
                  {statusBadge(t.status)}
                </li>
              ))}
            </ListCard>

            <ListCard
              title="Live updates"
              icon={Bell}
              href="/app/live-updates"
              linkLabel="Manage"
              empty={
                <span>
                  Nothing posted yet. <Link href="/app/live-updates" className="font-medium text-zinc-900 underline underline-offset-4">Post your first update</Link>
                </span>
              }
            >
              {recentNotices.map((n) => (
                <li key={n.id} className="px-5 py-3 transition-colors hover:bg-zinc-50/70">
                  <div className="flex items-center justify-between gap-3">
                    <p className="truncate text-sm font-medium text-zinc-900">{n.title}</p>
                    {n.priority && <span className="yc-badge shrink-0 lowercase">{n.priority}</span>}
                  </div>
                  {n.content && <p className="mt-0.5 line-clamp-1 text-xs text-zinc-500">{n.content}</p>}
                </li>
              ))}
            </ListCard>
          </div>
        </>
      )}
    </div>
  );
}
