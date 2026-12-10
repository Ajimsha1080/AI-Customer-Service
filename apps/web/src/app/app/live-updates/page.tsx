'use client';
import React, { useCallback, useEffect, useState } from 'react';
import { Bell, BedDouble, Building2, Database, Loader2, Pencil, Plus, RefreshCw, ShieldCheck, Trash2, Utensils } from 'lucide-react';
import { API_BASE, authFetch, getCurrentSession } from '@/lib/api';
import { humanize, timeAgo } from '@/lib/format';
import { Modal } from '@/components/ui/modal';
import { useToasts } from '@/components/ui/toast';

type Tab = 'notices' | 'dining' | 'facilities' | 'rooms' | 'systems';

const TABS: { key: Tab; label: string; icon: React.ElementType }[] = [
  { key: 'notices', label: 'Notices', icon: Bell },
  { key: 'dining', label: 'Dining', icon: Utensils },
  { key: 'facilities', label: 'Facilities', icon: Building2 },
  { key: 'rooms', label: 'Rooms', icon: BedDouble },
  { key: 'systems', label: 'Connected systems', icon: Database },
];

const FACILITY_STATUSES = ['Open', 'Closed', 'Maintenance'];
const SCOPES: { value: string; label: string }[] = [
  { value: 'nobody', label: 'No access' },
  { value: 'admin_only', label: 'Admins only' },
  { value: 'staff_only', label: 'Staff only' },
  { value: 'own_data', label: 'Guest’s own data' },
  { value: 'all_residents', label: 'All signed-in guests' },
];

async function readError(res: Response, fallback: string) {
  const data = await res.json().catch(() => ({}));
  return typeof data.detail === 'string' ? data.detail : fallback;
}

function asList(data: any): any[] {
  return Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : [];
}

function menuToText(menu: any): string {
  if (Array.isArray(menu)) return menu.map((m) => (typeof m === 'string' ? m : m?.name || JSON.stringify(m))).join('\n');
  if (menu && typeof menu === 'object') return Object.entries(menu).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join('\n');
  return '';
}

function EmptyRow({ icon: Icon, title, text }: { icon: React.ElementType; title: string; text: string }) {
  return (
    <div className="yc-card-static flex flex-col items-center px-6 py-14 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-white text-zinc-500 shadow-card"><Icon className="h-5 w-5" /></div>
      <h3 className="mt-4 text-sm font-semibold text-zinc-900">{title}</h3>
      <p className="mt-1 max-w-sm text-sm text-zinc-500">{text}</p>
    </div>
  );
}

export default function LiveUpdatesPage() {
  const { toast, Toasts } = useToasts();
  const [tab, setTab] = useState<Tab>('notices');
  const [orgId, setOrgId] = useState('');
  const [properties, setProperties] = useState<any[]>([]);
  const [propertyId, setPropertyId] = useState('');
  const [loading, setLoading] = useState(true);

  const [notices, setNotices] = useState<any[]>([]);
  const [restaurants, setRestaurants] = useState<any[]>([]);
  const [facilities, setFacilities] = useState<any[]>([]);
  const [rooms, setRooms] = useState<any[]>([]);
  const [integrations, setIntegrations] = useState<any[]>([]);

  // Notice editor
  const [noticeOpen, setNoticeOpen] = useState(false);
  const [noticeEditing, setNoticeEditing] = useState<any | null>(null);
  const [noticeTitle, setNoticeTitle] = useState('');
  const [noticeContent, setNoticeContent] = useState('');
  const [noticeImportant, setNoticeImportant] = useState(false);
  const [saving, setSaving] = useState(false);

  // Restaurant editor
  const [diningEditing, setDiningEditing] = useState<any | null>(null);
  const [diningHours, setDiningHours] = useState('');
  const [diningMenu, setDiningMenu] = useState('');

  // Data access
  const [accessSource, setAccessSource] = useState<any | null>(null);
  const [accessCategories, setAccessCategories] = useState<any[] | null>(null);
  const [busyId, setBusyId] = useState('');

  const q = (extra = '') => `organization_id=${orgId}${propertyId ? `&property_id=${propertyId}` : ''}${extra}`;

  // Session + properties
  useEffect(() => {
    (async () => {
      const sess = await getCurrentSession().catch(() => null);
      if (!sess?.organization_id) {
        setLoading(false);
        return;
      }
      setOrgId(sess.organization_id);
      const res = await authFetch(`/api/v1/properties?organization_id=${sess.organization_id}`).catch(() => null);
      const list = res?.ok ? asList(await res.json()) : [];
      setProperties(list);
      setPropertyId(list[0]?.id || '');
      if (!list.length) setLoading(false);
    })();
  }, []);

  const loadAll = useCallback(async () => {
    if (!orgId || !propertyId) return;
    setLoading(true);
    const get = async (url: string) => {
      try {
        const r = await authFetch(url);
        return r.ok ? asList(await r.json()) : [];
      } catch {
        return [];
      }
    };
    const [n, r, f, rm, ig] = await Promise.all([
      get(`/api/v1/live-updates?${q()}`),
      get(`/api/v1/restaurants?${q()}`),
      get(`/api/v1/facilities?${q()}`),
      get(`/api/v1/rooms?${q('&limit=200')}`),
      get(`/api/v1/live-updates/integrations?organization_id=${orgId}`),
    ]);
    n.sort((a, b) => new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime());
    rm.sort((a, b) => String(a.room_number).localeCompare(String(b.room_number), undefined, { numeric: true }));
    setNotices(n);
    setRestaurants(r);
    setFacilities(f);
    setRooms(rm);
    setIntegrations(ig);
    setLoading(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, propertyId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Other staff changing notices shows up here live
  useEffect(() => {
    let es: EventSource | null = null;
    let closed = false;
    (async () => {
      try {
        const t = await authFetch('/api/v1/realtime/ticket', { method: 'POST' });
        if (!t.ok || closed) return;
        const { ticket } = await t.json();
        es = new EventSource(`${API_BASE}/api/v1/live-updates/events?ticket=${ticket}`);
        es.onmessage = (e) => {
          try {
            const evt = JSON.parse(e.data);
            if (evt.type === 'LIVE_UPDATE_CREATED' || evt.type === 'LIVE_UPDATE_CHANGED') loadAll();
          } catch {}
        };
      } catch {}
    })();
    return () => {
      closed = true;
      es?.close();
    };
  }, [loadAll]);

  // ---------- Notices ----------
  const openNotice = (n?: any) => {
    setNoticeEditing(n || null);
    setNoticeTitle(n?.title || '');
    setNoticeContent(n?.content || '');
    setNoticeImportant((n?.priority || '').toUpperCase() === 'HIGH');
    setNoticeOpen(true);
  };

  const saveNotice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noticeTitle.trim() || !noticeContent.trim()) return;
    setSaving(true);
    try {
      const priority = noticeImportant ? 'HIGH' : 'NORMAL';
      const res = noticeEditing
        ? await authFetch(`/api/v1/live-updates/${noticeEditing.id}`, { method: 'PATCH', body: JSON.stringify({ title: noticeTitle, content: noticeContent, priority }) })
        : await authFetch('/api/v1/live-updates', {
            method: 'POST',
            body: JSON.stringify({ organization_id: orgId, property_id: propertyId, title: noticeTitle.trim(), content: noticeContent.trim(), type: 'ANNOUNCEMENT', priority }),
          });
      if (!res.ok) throw new Error(await readError(res, 'Couldn’t save the notice.'));
      toast(noticeEditing ? 'Notice updated' : 'Notice published — the AI will mention it to guests');
      setNoticeOpen(false);
      await loadAll();
    } catch (err: any) {
      toast(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const setNoticeActive = async (n: any, active: boolean) => {
    setBusyId(n.id);
    try {
      const res = await authFetch(`/api/v1/live-updates/${n.id}`, { method: 'PATCH', body: JSON.stringify({ is_active: active }) });
      if (!res.ok) throw new Error(await readError(res, 'Couldn’t update the notice.'));
      setNotices((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_active: active } : x)));
      toast(active ? 'Notice is live again' : 'Notice ended — the AI will stop mentioning it');
    } catch (err: any) {
      toast(err.message, 'error');
    } finally {
      setBusyId('');
    }
  };

  const deleteNotice = async (n: any) => {
    setBusyId(n.id);
    try {
      const res = await authFetch(`/api/v1/live-updates/${n.id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(await readError(res, 'Couldn’t delete the notice.'));
      setNotices((prev) => prev.filter((x) => x.id !== n.id));
      toast('Notice deleted');
    } catch (err: any) {
      toast(err.message, 'error');
    } finally {
      setBusyId('');
    }
  };

  // ---------- Dining ----------
  const openDining = (r: any) => {
    setDiningEditing(r);
    setDiningHours(r.operating_hours || '');
    setDiningMenu(menuToText(r.menu_json));
  };

  const saveDining = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!diningEditing) return;
    setSaving(true);
    try {
      const menu = diningMenu.split('\n').map((l) => l.trim()).filter(Boolean);
      const res = await authFetch(`/api/v1/restaurants/${diningEditing.id}`, { method: 'PUT', body: JSON.stringify({ operating_hours: diningHours.trim(), menu_json: menu }) });
      if (!res.ok) throw new Error(await readError(res, 'Couldn’t save.'));
      setRestaurants((prev) => prev.map((x) => (x.id === diningEditing.id ? { ...x, operating_hours: diningHours.trim(), menu_json: menu } : x)));
      toast(`${diningEditing.name} updated`);
      setDiningEditing(null);
    } catch (err: any) {
      toast(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const setRestaurantStatus = async (r: any, value: string) => {
    const prev = r.status;
    setRestaurants((list) => list.map((x) => (x.id === r.id ? { ...x, status: value } : x)));
    const res = await authFetch(`/api/v1/restaurants/${r.id}`, { method: 'PUT', body: JSON.stringify({ status: value }) }).catch(() => null);
    if (!res?.ok) {
      setRestaurants((list) => list.map((x) => (x.id === r.id ? { ...x, status: prev } : x)));
      toast(res ? await readError(res, 'Couldn’t change the status.') : 'Couldn’t change the status.', 'error');
    } else toast(`${r.name} is now ${value.toLowerCase()}`);
  };

  // ---------- Facilities ----------
  const setFacilityStatus = async (f: any, value: string) => {
    const prev = f.status;
    setFacilities((list) => list.map((x) => (x.id === f.id ? { ...x, status: value } : x)));
    const res = await authFetch(`/api/v1/facilities/${f.id}`, { method: 'PUT', body: JSON.stringify({ status: value }) }).catch(() => null);
    if (!res?.ok) {
      setFacilities((list) => list.map((x) => (x.id === f.id ? { ...x, status: prev } : x)));
      toast(res ? await readError(res, 'Couldn’t change the status.') : 'Couldn’t change the status.', 'error');
    } else toast(`${f.name} is now ${value.toLowerCase()}`);
  };

  // ---------- Rooms ----------
  const setRoomAvailable = async (r: any, available: boolean) => {
    setRooms((list) => list.map((x) => (x.id === r.id ? { ...x, is_available: available } : x)));
    const res = await authFetch(`/api/v1/rooms/${r.id}`, { method: 'PUT', body: JSON.stringify({ is_available: available }) }).catch(() => null);
    if (!res?.ok) {
      setRooms((list) => list.map((x) => (x.id === r.id ? { ...x, is_available: !available } : x)));
      toast(res ? await readError(res, 'Couldn’t update the room.') : 'Couldn’t update the room.', 'error');
    } else toast(`Room ${r.room_number} ${available ? 'can be booked' : 'is blocked from booking'}`);
  };

  // ---------- Connected systems ----------
  const runSourceAction = async (src: any, action: 'test' | 'sync') => {
    setBusyId(`${src.id}:${action}`);
    try {
      const res = await authFetch(`/api/v1/live-updates/integrations/${src.id}/${action}?organization_id=${orgId}`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.success === false) throw new Error(data.message || data.detail || (action === 'test' ? 'Connection failed.' : 'Sync failed.'));
      if (action === 'sync') {
        setIntegrations((prev) => prev.map((s) => (s.id === src.id ? { ...s, last_synced_at: data.last_synced_at || new Date().toISOString(), status: data.status || s.status } : s)));
        toast(`${src.name} synced`);
      } else toast(`${src.name} is reachable${data.latency_ms ? ` (${data.latency_ms} ms)` : ''}`);
    } catch (err: any) {
      toast(typeof err.message === 'string' ? err.message : 'Something went wrong.', 'error');
    } finally {
      setBusyId('');
    }
  };

  const openAccess = async (src: any) => {
    setAccessSource(src);
    setAccessCategories(null);
    const pid = src.property_id || propertyId;
    const res = await authFetch(`/api/v1/live-updates/integrations/${src.id}/data-access?organization_id=${orgId}&property_id=${pid}`).catch(() => null);
    if (!res?.ok) {
      setAccessSource(null);
      toast('Couldn’t load data access settings.', 'error');
      return;
    }
    const data = await res.json();
    setAccessCategories(Array.isArray(data.categories) ? data.categories : []);
  };

  const saveAccess = async () => {
    if (!accessSource || !accessCategories) return;
    setSaving(true);
    try {
      const res = await authFetch(`/api/v1/live-updates/integrations/${accessSource.id}/data-access`, {
        method: 'POST',
        body: JSON.stringify({ organization_id: orgId, property_id: accessSource.property_id || propertyId, categories: accessCategories }),
      });
      if (!res.ok) throw new Error(await readError(res, 'Couldn’t save data access settings.'));
      toast('Data access saved');
      setAccessSource(null);
    } catch (err: any) {
      toast(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const counts: Record<Tab, number> = {
    notices: notices.filter((n) => n.is_active !== false).length,
    dining: restaurants.length,
    facilities: facilities.length,
    rooms: rooms.length,
    systems: integrations.length,
  };

  const statusBadge = (value?: string) => {
    const v = (value || '').toLowerCase();
    return <span className={v === 'open' ? 'yc-badge-emerald' : v === 'closed' ? 'yc-badge-rose' : 'yc-badge-amber'}>{humanize(value) || 'Unknown'}</span>;
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <Toasts />
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="yc-page-title">Live updates</h1>
          <p className="yc-page-subtitle">What’s happening at your property right now. The AI concierge uses this the moment you save.</p>
        </div>
        {properties.length > 1 && (
          <select aria-label="Property" value={propertyId} onChange={(e) => setPropertyId(e.target.value)} className="yc-input h-9 w-full sm:w-56">
            {properties.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        )}
      </div>

      <div className="-mx-1 overflow-x-auto px-1">
        <div role="tablist" className="inline-flex gap-1 rounded-xl bg-zinc-100 p-1">
          {TABS.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium transition-all ${tab === key ? 'bg-white text-zinc-950 shadow-card' : 'text-zinc-500 hover:text-zinc-900'}`}
            >
              <Icon className="h-3.5 w-3.5" /> {label}
              {!loading && <span className="text-xs text-zinc-400">{counts[key]}</span>}
            </button>
          ))}
        </div>
      </div>

      {!loading && !properties.length ? (
        <EmptyRow icon={Building2} title="Add a property first" text="Live updates belong to a property. Create one under Properties, then come back here." />
      ) : loading ? (
        <div className="flex justify-center py-16"><Loader2 className="h-5 w-5 animate-spin text-zinc-400" /></div>
      ) : (
        <>
          {tab === 'notices' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <p className="text-sm text-zinc-500">Announcements the AI shares with guests, like a pool closure or tonight’s event.</p>
                <button onClick={() => openNotice()} className="yc-btn-primary shrink-0"><Plus className="h-3.5 w-3.5" /> New notice</button>
              </div>
              {notices.length === 0 ? (
                <EmptyRow icon={Bell} title="No notices yet" text="Post a notice and the AI concierge will tell guests about it when it’s relevant." />
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {notices.map((n) => {
                    const active = n.is_active !== false;
                    return (
                      <div key={n.id} className={`yc-card-static p-5 ${active ? '' : 'opacity-60'}`}>
                        <div className="flex items-start justify-between gap-3">
                          <h3 className="text-sm font-semibold text-zinc-950">{n.title}</h3>
                          <div className="flex shrink-0 gap-1.5">
                            {(n.priority || '').toUpperCase() === 'HIGH' && <span className="yc-badge-amber">Important</span>}
                            <span className={active ? 'yc-badge-emerald' : 'yc-badge'}>{active ? 'Live' : 'Ended'}</span>
                          </div>
                        </div>
                        <p className="mt-2 line-clamp-3 whitespace-pre-wrap text-sm leading-relaxed text-zinc-600">{n.content}</p>
                        <div className="mt-4 flex items-center justify-between border-t border-zinc-100 pt-3 text-xs text-zinc-500">
                          <span>{timeAgo(n.created_at)}</span>
                          <div className="flex items-center gap-1">
                            <button onClick={() => openNotice(n)} className="yc-btn-ghost h-8 px-2.5"><Pencil className="h-3.5 w-3.5" /> Edit</button>
                            <button onClick={() => setNoticeActive(n, !active)} disabled={busyId === n.id} className="yc-btn-ghost h-8 px-2.5">{active ? 'End now' : 'Make live'}</button>
                            {!active && (
                              <button onClick={() => deleteNotice(n)} disabled={busyId === n.id} className="rounded-md p-2 text-zinc-400 hover:bg-rose-50 hover:text-rose-600" aria-label={`Delete ${n.title}`}>
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {tab === 'dining' && (
            restaurants.length === 0 ? (
              <EmptyRow icon={Utensils} title="No restaurants set up" text="Add restaurants to this property to share meal times and menus with guests." />
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {restaurants.map((r) => {
                  const menu = menuToText(r.menu_json);
                  return (
                    <div key={r.id} className="yc-card-static p-5">
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <h3 className="text-sm font-semibold text-zinc-950">{r.name}</h3>
                          <p className="mt-0.5 text-sm text-zinc-500">{r.cuisine} · {r.operating_hours || 'No hours set'}</p>
                        </div>
                        <select aria-label={`${r.name} status`} value={FACILITY_STATUSES.find((s) => s.toLowerCase() === String(r.status).toLowerCase()) || r.status} onChange={(e) => setRestaurantStatus(r, e.target.value)} className="yc-input h-8 w-auto py-0 text-xs">
                          {Array.from(new Set([...FACILITY_STATUSES, r.status].filter(Boolean))).map((s) => <option key={s} value={s}>{s}</option>)}
                        </select>
                      </div>
                      <p className="mt-3 line-clamp-3 whitespace-pre-line text-sm text-zinc-600">{menu || <span className="italic text-zinc-400">No menu added</span>}</p>
                      <div className="mt-4 border-t border-zinc-100 pt-3">
                        <button onClick={() => openDining(r)} className="yc-btn-secondary h-8"><Pencil className="h-3.5 w-3.5" /> Edit hours & menu</button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )
          )}

          {tab === 'facilities' && (
            facilities.length === 0 ? (
              <EmptyRow icon={Building2} title="No facilities set up" text="Add facilities like the pool, gym or spa so guests can ask whether they’re open." />
            ) : (
              <div className="yc-card-static divide-y divide-zinc-100">
                {facilities.map((f) => (
                  <div key={f.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2"><h3 className="text-sm font-medium text-zinc-950">{f.name}</h3>{statusBadge(f.status)}</div>
                      <p className="mt-0.5 text-sm text-zinc-500">{f.opening_time} – {f.closing_time}{f.description ? ` · ${f.description}` : ''}</p>
                    </div>
                    <select aria-label={`${f.name} status`} value={FACILITY_STATUSES.find((s) => s.toLowerCase() === String(f.status).toLowerCase()) || f.status} onChange={(e) => setFacilityStatus(f, e.target.value)} className="yc-input h-9 w-full sm:w-40">
                      {Array.from(new Set([...FACILITY_STATUSES, f.status].filter(Boolean))).map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </div>
                ))}
              </div>
            )
          )}

          {tab === 'rooms' && (
            rooms.length === 0 ? (
              <EmptyRow icon={BedDouble} title="No rooms yet" text="Add rooms under Properties. Blocked rooms can’t be booked by the AI." />
            ) : (
              <div className="yc-card-static overflow-x-auto">
                <table className="yc-table">
                  <thead>
                    <tr><th>Room</th><th>Type</th><th>Guests</th><th>Price / night</th><th className="text-right">Can be booked</th></tr>
                  </thead>
                  <tbody>
                    {rooms.map((r) => (
                      <tr key={r.id}>
                        <td className="font-medium text-zinc-950">{r.room_number}</td>
                        <td>{r.room_type}</td>
                        <td>{r.max_occupancy}</td>
                        <td>{typeof r.price_per_night === 'number' ? r.price_per_night.toLocaleString(undefined, { maximumFractionDigits: 2 }) : r.price_per_night}</td>
                        <td className="text-right">
                          <button
                            role="switch"
                            aria-checked={!!r.is_available}
                            aria-label={`Room ${r.room_number} can be booked`}
                            onClick={() => setRoomAvailable(r, !r.is_available)}
                            className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${r.is_available ? 'bg-emerald-500' : 'bg-zinc-300'}`}
                          >
                            <span className={`inline-block h-4 w-4 rounded-full bg-white shadow transition-transform ${r.is_available ? 'translate-x-4' : 'translate-x-0.5'}`} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {tab === 'systems' && (
            integrations.length === 0 ? (
              <EmptyRow icon={Database} title="No connected systems" text="Connect your PMS or ERP under Integrations to keep rooms, menus and notices in sync automatically." />
            ) : (
              <div className="space-y-3">
                {integrations.map((src) => {
                  const ok = ['CONNECTED', 'ACTIVE', 'SYNCED'].includes(String(src.status).toUpperCase());
                  return (
                    <div key={src.id} className="yc-card-static p-5">
                      <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
                        <div className="flex min-w-0 items-center gap-3">
                          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-zinc-100 text-zinc-500 ring-1 ring-inset ring-zinc-200/70"><Database className="h-5 w-5" /></span>
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <h3 className="truncate text-sm font-semibold text-zinc-950">{src.name}</h3>
                              <span className={ok ? 'yc-badge-emerald' : 'yc-badge-amber'}>{humanize(src.status) || 'Unknown'}</span>
                            </div>
                            <p className="mt-0.5 truncate text-sm text-zinc-500">
                              {humanize(src.source_type)} · {src.last_synced_at ? `synced ${timeAgo(src.last_synced_at)}` : 'never synced'}
                            </p>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button onClick={() => runSourceAction(src, 'test')} disabled={!!busyId} className="yc-btn-secondary h-8">
                            {busyId === `${src.id}:test` && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Test connection
                          </button>
                          <button onClick={() => runSourceAction(src, 'sync')} disabled={!!busyId} className="yc-btn-secondary h-8">
                            <RefreshCw className={`h-3.5 w-3.5 ${busyId === `${src.id}:sync` ? 'animate-spin' : ''}`} /> Sync now
                          </button>
                          <button onClick={() => openAccess(src)} className="yc-btn-primary h-8"><ShieldCheck className="h-3.5 w-3.5" /> AI data access</button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )
          )}
        </>
      )}

      <Modal
        open={noticeOpen}
        onClose={() => setNoticeOpen(false)}
        title={noticeEditing ? 'Edit notice' : 'New notice'}
        description="Guests hear about this from the AI concierge while it’s live."
        footer={
          <>
            <button type="button" onClick={() => setNoticeOpen(false)} className="yc-btn-secondary">Cancel</button>
            <button type="submit" form="notice-form" disabled={saving || !noticeTitle.trim() || !noticeContent.trim()} className="yc-btn-primary">{saving ? 'Saving…' : noticeEditing ? 'Save changes' : 'Publish'}</button>
          </>
        }
      >
        <form id="notice-form" onSubmit={saveNotice} className="space-y-4">
          <div>
            <label htmlFor="n-title" className="yc-label">Title</label>
            <input id="n-title" value={noticeTitle} onChange={(e) => setNoticeTitle(e.target.value)} placeholder="e.g. Pool closed for cleaning" className="yc-input" required />
          </div>
          <div>
            <label htmlFor="n-content" className="yc-label">Details</label>
            <textarea id="n-content" rows={4} value={noticeContent} onChange={(e) => setNoticeContent(e.target.value)} placeholder="When, where, and what guests should do instead." className="yc-input resize-y" required />
          </div>
          <label className="flex items-center gap-2 text-sm text-zinc-700">
            <input type="checkbox" checked={noticeImportant} onChange={(e) => setNoticeImportant(e.target.checked)} className="h-4 w-4 rounded border-zinc-300 text-brand-600 focus:ring-brand-500" />
            Mark as important
          </label>
        </form>
      </Modal>

      <Modal
        open={!!diningEditing}
        onClose={() => setDiningEditing(null)}
        title={diningEditing ? `Edit ${diningEditing.name}` : ''}
        footer={
          <>
            <button type="button" onClick={() => setDiningEditing(null)} className="yc-btn-secondary">Cancel</button>
            <button type="submit" form="dining-form" disabled={saving} className="yc-btn-primary">{saving ? 'Saving…' : 'Save'}</button>
          </>
        }
      >
        <form id="dining-form" onSubmit={saveDining} className="space-y-4">
          <div>
            <label htmlFor="d-hours" className="yc-label">Opening hours</label>
            <input id="d-hours" value={diningHours} onChange={(e) => setDiningHours(e.target.value)} placeholder="e.g. Breakfast 7–10 AM, Dinner 7–11 PM" className="yc-input" />
          </div>
          <div>
            <label htmlFor="d-menu" className="yc-label">Today’s menu</label>
            <textarea id="d-menu" rows={6} value={diningMenu} onChange={(e) => setDiningMenu(e.target.value)} placeholder={'One dish per line\nPaneer butter masala\nDal tadka'} className="yc-input resize-y" />
            <p className="mt-1.5 text-xs text-zinc-500">One item per line.</p>
          </div>
        </form>
      </Modal>

      <Modal
        open={!!accessSource}
        onClose={() => setAccessSource(null)}
        title="What can the AI read?"
        description={accessSource ? `Choose which ${accessSource.name} data the AI concierge may use, and for whom.` : undefined}
        footer={
          <>
            <button type="button" onClick={() => setAccessSource(null)} className="yc-btn-secondary">Cancel</button>
            <button type="button" onClick={saveAccess} disabled={saving || !accessCategories} className="yc-btn-primary">{saving ? 'Saving…' : 'Save'}</button>
          </>
        }
      >
        {!accessCategories ? (
          <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-zinc-400" /></div>
        ) : (
          <ul className="max-h-[55vh] divide-y divide-zinc-100 overflow-y-auto">
            {accessCategories.map((cat) => {
              const scope = cat.enabled ? cat.user_scope : 'nobody';
              return (
                <li key={cat.category_key} className="flex items-center justify-between gap-3 py-3">
                  <span className="text-sm text-zinc-800">{cat.category_name}</span>
                  <select
                    aria-label={`${cat.category_name} access`}
                    value={scope}
                    onChange={(e) => {
                      const v = e.target.value;
                      setAccessCategories((prev) => prev && prev.map((c) => (c.category_key === cat.category_key ? { ...c, user_scope: v, enabled: v !== 'nobody' } : c)));
                    }}
                    className={`yc-input h-9 w-48 ${scope === 'nobody' ? 'text-zinc-400' : ''}`}
                  >
                    {SCOPES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                  </select>
                </li>
              );
            })}
          </ul>
        )}
      </Modal>
    </div>
  );
}
