'use client';
import React, { useState, useEffect, useMemo } from 'react';
import { CheckCircle2, Plus, Search } from 'lucide-react';
import { authFetch, getCurrentSession } from '@/lib/api';
import { humanize, shortId, timeAgo } from '@/lib/format';
import { Modal } from '@/components/ui/modal';
import { useToasts } from '@/components/ui/toast';
import { SkeletonTable } from '@/components/ui/skeleton';

const STATUSES = ['OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'];
const CLOSED = new Set(['RESOLVED', 'CLOSED']);
const PRIORITY_STYLE: Record<string, string> = {
  CRITICAL: 'yc-badge-rose',
  URGENT: 'yc-badge-rose',
  HIGH: 'yc-badge-amber',
  NORMAL: 'yc-badge',
  MEDIUM: 'yc-badge',
  LOW: 'yc-badge',
};
const STATUS_DOT: Record<string, string> = { OPEN: 'bg-amber-400', IN_PROGRESS: 'bg-brand-500', RESOLVED: 'bg-emerald-500', CLOSED: 'bg-zinc-300' };

type Filter = 'open' | 'all' | 'closed';

export default function SupportTicketsPage() {
  const [requests, setRequests] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [session, setSession] = useState<any>(null);
  const [filter, setFilter] = useState<Filter>('open');
  const [query, setQuery] = useState('');
  const { toast, Toasts } = useToasts();

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [newRoom, setNewRoom] = useState('');
  const [newSummary, setNewSummary] = useState('');
  const [newCategory, setNewCategory] = useState('Maintenance');
  const [newPriority, setNewPriority] = useState('NORMAL');
  const [creating, setCreating] = useState(false);

  const fetchTickets = async () => {
    setLoading(true);
    try {
      const sess = await getCurrentSession();
      setSession(sess);
      if (!sess?.organization_id) return;
      const res = await authFetch(`/api/v1/support-tickets?organization_id=${sess.organization_id}`);
      if (!res.ok) throw new Error();
      const data = await res.json();
      setRequests(Array.isArray(data) ? data : []);
    } catch {
      toast('Couldn’t load tickets. Please refresh.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTickets();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const updateStatus = async (id: string, newStatus: string) => {
    const previous = requests.find((r) => r.id === id)?.status;
    setRequests((prev) => prev.map((r) => (r.id === id ? { ...r, status: newStatus } : r)));
    try {
      const res = await authFetch(`/api/v1/support-tickets/${id}`, { method: 'PUT', body: JSON.stringify({ status: newStatus }) });
      if (!res.ok) throw new Error();
      toast(`Ticket ${shortId(id)} marked ${humanize(newStatus).toLowerCase()}`);
    } catch {
      setRequests((prev) => prev.map((r) => (r.id === id ? { ...r, status: previous } : r)));
      toast('Couldn’t update the ticket. Please try again.', 'error');
    }
  };

  const handleCreateTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session?.organization_id) return;
    setCreating(true);
    try {
      const propRes = await authFetch(`/api/v1/properties?organization_id=${session.organization_id}`);
      const props = propRes.ok ? await propRes.json() : [];
      const propId = Array.isArray(props) && props.length > 0 ? props[0].id : null;
      if (!propId) throw new Error('Add a property first — tickets belong to a property.');

      const res = await authFetch('/api/v1/support-tickets', {
        method: 'POST',
        body: JSON.stringify({
          organization_id: session.organization_id,
          property_id: propId,
          room_number: newRoom || undefined,
          issue_summary: newSummary,
          category: newCategory,
          priority: newPriority,
        }),
      });
      if (!res.ok) throw new Error('Couldn’t create the ticket. Please try again.');
      setIsModalOpen(false);
      setNewRoom('');
      setNewSummary('');
      setNewPriority('NORMAL');
      toast('Ticket created');
      fetchTickets();
    } catch (err: any) {
      toast(err.message || 'Couldn’t create the ticket.', 'error');
    } finally {
      setCreating(false);
    }
  };

  const openCount = requests.filter((r) => !CLOSED.has((r.status || 'OPEN').toUpperCase())).length;
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return requests
      .filter((r) => {
        const closed = CLOSED.has((r.status || 'OPEN').toUpperCase());
        if (filter === 'open' && closed) return false;
        if (filter === 'closed' && !closed) return false;
        if (!q) return true;
        return `${r.id} ${r.issue_summary || ''} ${r.category || ''} ${r.room_number || ''}`.toLowerCase().includes(q);
      })
      .sort((a, b) => new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime());
  }, [requests, filter, query]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <Toasts />
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="yc-page-title">Support tickets</h1>
          <p className="yc-page-subtitle">Guest requests, complaints and handoffs from your AI concierge — assign and resolve them here.</p>
        </div>
        <button onClick={() => setIsModalOpen(true)} className="yc-btn-primary shrink-0">
          <Plus className="h-3.5 w-3.5" /> New ticket
        </button>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="inline-flex rounded-lg bg-zinc-100 p-0.5 text-[13px] font-medium" role="tablist">
          {([
            ['open', `Open · ${openCount}`],
            ['closed', 'Resolved'],
            ['all', 'All'],
          ] as [Filter, string][]).map(([key, label]) => (
            <button
              key={key}
              role="tab"
              aria-selected={filter === key}
              onClick={() => setFilter(key)}
              className={`rounded-md px-3 py-1.5 transition-all ${filter === key ? 'bg-white text-zinc-950 shadow-card' : 'text-zinc-500 hover:text-zinc-800'}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="relative sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search tickets…" aria-label="Search tickets" className="yc-input h-9 pl-9" />
        </div>
      </div>

      {loading ? (
        <SkeletonTable />
      ) : visible.length === 0 ? (
        <div className="yc-card-static flex flex-col items-center px-6 py-16 text-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-full bg-emerald-50 text-emerald-600 ring-1 ring-inset ring-emerald-600/15">
            <CheckCircle2 className="h-5 w-5" />
          </div>
          <h3 className="mt-4 text-sm font-semibold text-zinc-900">{filter === 'open' && !query ? 'All caught up' : 'No tickets found'}</h3>
          <p className="mt-1 max-w-sm text-sm text-zinc-500">
            {filter === 'open' && !query ? 'New requests from guests, the AI concierge or your staff will appear here.' : 'Try a different filter or search.'}
          </p>
        </div>
      ) : (
        <div className="yc-card-static overflow-hidden">
          <ul className="divide-y divide-zinc-100">
            {visible.map((r) => {
              const status = (r.status || 'OPEN').toUpperCase();
              const priority = (r.priority || 'NORMAL').toUpperCase();
              return (
                <li key={r.id} className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-zinc-50/60 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <p className={`text-sm font-medium ${CLOSED.has(status) ? 'text-zinc-500' : 'text-zinc-900'}`}>{r.issue_summary || r.description || 'Guest request'}</p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-zinc-500">
                      <span className="font-mono" title={r.id}>{shortId(r.id)}</span>
                      <span className="text-zinc-300">·</span>
                      <span>{humanize(r.category) || 'General'}</span>
                      {r.room_number && (
                        <>
                          <span className="text-zinc-300">·</span>
                          <span>Room {r.room_number}</span>
                        </>
                      )}
                      {r.created_at && (
                        <>
                          <span className="text-zinc-300">·</span>
                          <span>{timeAgo(r.created_at)}</span>
                        </>
                      )}
                      <span className={PRIORITY_STYLE[priority] || 'yc-badge'}>{humanize(priority)}</span>
                    </div>
                  </div>
                  <div className="relative shrink-0">
                    <span className={`pointer-events-none absolute left-2.5 top-1/2 h-2 w-2 -translate-y-1/2 rounded-full ${STATUS_DOT[status] || 'bg-zinc-300'}`} />
                    <select
                      value={status}
                      onChange={(e) => updateStatus(r.id, e.target.value)}
                      aria-label={`Status of ticket ${shortId(r.id)}`}
                      className="h-8 cursor-pointer appearance-none rounded-lg border border-zinc-200 bg-white pl-6 pr-8 text-[13px] font-medium text-zinc-800 shadow-2xs hover:border-zinc-300 focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/10"
                      style={{ backgroundImage: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 20' fill='%23a1a1aa'%3E%3Cpath d='M5.3 7.3a1 1 0 0 1 1.4 0L10 10.6l3.3-3.3a1 1 0 1 1 1.4 1.4l-4 4a1 1 0 0 1-1.4 0l-4-4a1 1 0 0 1 0-1.4z'/%3E%3C/svg%3E\")", backgroundRepeat: 'no-repeat', backgroundPosition: 'right 0.5rem center', backgroundSize: '1rem' }}
                    >
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>{humanize(s)}</option>
                      ))}
                    </select>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <Modal
        open={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="New ticket"
        description="Log a guest request or maintenance issue for your team."
        footer={
          <>
            <button type="button" onClick={() => setIsModalOpen(false)} className="yc-btn-secondary">Cancel</button>
            <button type="submit" form="new-ticket" disabled={creating || !session?.organization_id || !newSummary.trim()} className="yc-btn-primary">{creating ? 'Creating…' : 'Create ticket'}</button>
          </>
        }
      >
        <form id="new-ticket" onSubmit={handleCreateTicket} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="t-category" className="yc-label">Category</label>
              <select id="t-category" value={newCategory} onChange={(e) => setNewCategory(e.target.value)} className="yc-input">
                <option value="Maintenance">Maintenance</option>
                <option value="Housekeeping">Housekeeping</option>
                <option value="Plumbing">Plumbing</option>
                <option value="Electrical">Electrical</option>
                <option value="Dining">Room dining</option>
                <option value="General">Other</option>
              </select>
            </div>
            <div>
              <label htmlFor="t-priority" className="yc-label">Priority</label>
              <select id="t-priority" value={newPriority} onChange={(e) => setNewPriority(e.target.value)} className="yc-input">
                <option value="LOW">Low</option>
                <option value="NORMAL">Normal</option>
                <option value="HIGH">High</option>
                <option value="URGENT">Urgent</option>
              </select>
            </div>
          </div>
          <div>
            <label htmlFor="t-room" className="yc-label">Room <span className="font-normal text-zinc-400">(optional)</span></label>
            <input id="t-room" value={newRoom} onChange={(e) => setNewRoom(e.target.value)} placeholder="e.g. 204" className="yc-input" />
          </div>
          <div>
            <label htmlFor="t-summary" className="yc-label">What’s the issue?</label>
            <textarea id="t-summary" required rows={3} value={newSummary} onChange={(e) => setNewSummary(e.target.value)} placeholder="Describe the request…" className="yc-input resize-none" />
          </div>
        </form>
      </Modal>
    </div>
  );
}
