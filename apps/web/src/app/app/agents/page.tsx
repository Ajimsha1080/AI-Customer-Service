'use client';
import React, { useState, useEffect, useCallback } from 'react';
import Link from 'next/link';
import { Bot, Code, Copy, Check, Plus, ExternalLink } from 'lucide-react';
import { humanize, initialsOf } from '@/lib/format';
import { Modal } from '@/components/ui/modal';
import { SkeletonCard } from '@/components/ui/skeleton';
import { authFetch, getCurrentSession, API_BASE } from '@/lib/api';

export default function AppAgentsPage() {
  const [agents, setAgents] = useState<any[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [copiedCode, setCopiedCode] = useState(false);
  const [session, setSession] = useState<any>(null);

  // Create agent modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [agentName, setAgentName] = useState('Front Desk AI Concierge');
  const [creating, setCreating] = useState(false);

  const loadAgents = useCallback(async () => {
    setLoading(true);
    try {
      const sess = await getCurrentSession();
      setSession(sess);
      if (sess?.organization_id) {
        const res = await authFetch(`/api/v1/agents?organization_id=${sess.organization_id}`);
        if (res.ok) {
          const data = await res.json();
          const list = Array.isArray(data) ? data : [];
          setAgents(list);
          if (list.length > 0) {
            setSelectedAgent((prev: any) => prev || list[0]);
          }
        }
      }
    } catch (err) {
      console.error('Failed to load agents:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAgents();
  }, [loadAgents]);

  const handleCreateAgent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session?.organization_id) return;
    setCreating(true);

    try {
      const propRes = await authFetch(`/api/v1/properties?organization_id=${session.organization_id}`);
      let propId = 'prop_default';
      if (propRes.ok) {
        const props = await propRes.json();
        if (Array.isArray(props) && props.length > 0) {
          propId = props[0].id;
        }
      }

      const res = await authFetch('/api/v1/agents', {
        method: 'POST',
        body: JSON.stringify({
          organization_id: session.organization_id,
          property_id: propId,
          name: agentName,
          agent_type: 'CONCIERGE',
          tone: 'Friendly, Professional'
        })
      });

      if (res.ok) {
        setIsModalOpen(false);
        setAgentName('');
        await loadAgents();
      }
    } finally {
      setCreating(false);
    }
  };

  const widgetUrl = typeof window !== 'undefined' ? `${window.location.origin}/widget.js` : 'http://localhost:3000/widget.js';
  const embedSnippet = selectedAgent ? `<script 
  src="${widgetUrl}" 
  data-agent-key="${selectedAgent.id}"
  data-api-base="${API_BASE}">
</script>` : '';

  const copyEmbedCode = () => {
    if (!embedSnippet) return;
    navigator.clipboard.writeText(embedSnippet);
    setCopiedCode(true);
    setTimeout(() => setCopiedCode(false), 3000);
  };

  const statusOf = (a: any) => (a?.status || 'ACTIVE').toUpperCase();
  const statusBadge = (a: any) => {
    const st = statusOf(a);
    const live = st === 'ACTIVE' || st === 'DEPLOYED' || st === 'LIVE';
    return <span className={live ? 'yc-badge-emerald' : st === 'PAUSED' || st === 'DRAFT' ? 'yc-badge-amber' : 'yc-badge'}>{live ? 'Live' : humanize(st)}</span>;
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="yc-page-title">AI agents</h1>
          <p className="yc-page-subtitle">Your guest-facing assistants, what they can do, and how to add them to your website.</p>
        </div>
        <button onClick={() => setIsModalOpen(true)} className="yc-btn-primary shrink-0">
          <Plus className="h-3.5 w-3.5" /> Create agent
        </button>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">{[0, 1, 2].map((i) => <SkeletonCard key={i} />)}</div>
      ) : agents.length === 0 ? (
        <div className="yc-card-static flex flex-col items-center px-6 py-16 text-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-white text-zinc-500 shadow-card"><Bot className="h-5 w-5" /></div>
          <h3 className="mt-4 text-sm font-semibold text-zinc-900">Create your first AI concierge</h3>
          <p className="mt-1 max-w-sm text-sm text-zinc-500">It answers guest questions from your knowledge base, takes bookings and hands off to staff when needed.</p>
          <button onClick={() => setIsModalOpen(true)} className="yc-btn-primary mt-5"><Plus className="h-3.5 w-3.5" /> Create agent</button>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
          <ul className="space-y-2" aria-label="Agents">
            {agents.map((a) => {
              const selected = selectedAgent?.id === a.id;
              return (
                <li key={a.id}>
                  <button
                    onClick={() => setSelectedAgent(a)}
                    aria-current={selected}
                    className={`flex w-full items-center gap-3 rounded-xl p-3 text-left transition-all ${selected ? 'bg-white shadow-card ring-2 ring-brand-600' : 'bg-white/60 shadow-card hover:bg-white'}`}
                  >
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-zinc-950 text-xs font-semibold text-white shadow-inner-top">{initialsOf(a.name)}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-zinc-950">{a.name}</span>
                      <span className="block truncate text-xs text-zinc-500">{humanize(a.agent_type) || 'Concierge'}</span>
                    </span>
                    {statusBadge(a)}
                  </button>
                </li>
              );
            })}
          </ul>

          {selectedAgent && (
            <div className="space-y-6">
              <section className="yc-card-static p-6">
                <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                  <div className="flex items-center gap-4">
                    <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-gradient-to-br from-zinc-800 to-zinc-950 text-sm font-semibold text-white shadow-inner-top">
                      {initialsOf(selectedAgent.name)}
                    </span>
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-lg font-semibold tracking-tight text-zinc-950">{selectedAgent.name}</h2>
                        {statusBadge(selectedAgent)}
                      </div>
                      <p className="mt-0.5 text-sm text-zinc-500">{humanize(selectedAgent.agent_type) || 'Concierge'} · <span className="font-mono text-xs">{selectedAgent.id}</span></p>
                    </div>
                  </div>
                  <Link href={`/guest/${selectedAgent.id}`} target="_blank" className="yc-btn-secondary self-start sm:self-auto">
                    Open guest view <ExternalLink className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </section>

              <section className="yc-card-static overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-3 px-6 pt-5">
                  <div>
                    <h2 className="flex items-center gap-2 text-sm font-semibold text-zinc-950"><Code className="h-4 w-4 text-zinc-400" /> Add to your website</h2>
                    <p className="mt-1 text-sm text-zinc-500">
                      Paste this just before the closing <code className="rounded bg-zinc-100 px-1 py-0.5 font-mono text-xs text-zinc-800">&lt;/body&gt;</code> tag of your site.
                    </p>
                  </div>
                  <button onClick={copyEmbedCode} className="yc-btn-secondary">
                    {copiedCode ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                    {copiedCode ? 'Copied' : 'Copy code'}
                  </button>
                </div>
                <pre className="m-6 mt-4 overflow-x-auto rounded-xl bg-zinc-950 p-4 font-mono text-[13px] leading-relaxed text-zinc-100 shadow-inner-top">{embedSnippet}</pre>
              </section>
            </div>
          )}
        </div>
      )}

      <Modal
        open={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="Create an AI agent"
        description="You can change its name, tools and personality later."
        footer={
          <>
            <button type="button" onClick={() => setIsModalOpen(false)} className="yc-btn-secondary">Cancel</button>
            <button type="submit" form="new-agent" disabled={creating || !agentName.trim()} className="yc-btn-primary">{creating ? 'Creating…' : 'Create agent'}</button>
          </>
        }
      >
        <form id="new-agent" onSubmit={handleCreateAgent}>
          <label htmlFor="agent-name" className="yc-label">Agent name</label>
          <input id="agent-name" type="text" required value={agentName} onChange={(e) => setAgentName(e.target.value)} placeholder="e.g. Front Desk Concierge" className="yc-input" />
          <p className="mt-1.5 text-xs text-zinc-500">Guests see this name in the chat window.</p>
        </form>
      </Modal>
    </div>
  );
}
