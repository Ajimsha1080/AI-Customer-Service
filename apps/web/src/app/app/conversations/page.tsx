'use client';
import React, { useState, useEffect, useRef, useCallback } from 'react';
import { ArrowLeft, Bot, Inbox, Loader2, Send, UserCheck } from 'lucide-react';
import { API_BASE, authFetch } from '@/lib/api';
import { initialsOf, shortId, timeAgo } from '@/lib/format';
import { useToasts } from '@/components/ui/toast';

type Sender = 'guest' | 'agent' | 'staff';

function senderOf(m: any): Sender {
  const t = String(m.sender_type || '').toLowerCase();
  if (t === 'staff') return 'staff';
  if (t === 'agent' || t === 'ai' || t === 'assistant') return 'agent';
  return 'guest';
}

const isTakenOver = (c: any) => !!c && (c.status === 'HUMAN_STAFF_TAKEN_OVER' || c.is_human_takeover);

export default function StaffInboxPage() {
  const [conversations, setConversations] = useState<any[]>([]);
  const [messages, setMessages] = useState<any[]>([]);
  const [selectedConv, setSelectedConv] = useState<string>('');
  const [chatInput, setChatInput] = useState('');
  const [loading, setLoading] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [sending, setSending] = useState(false);
  const [takingOver, setTakingOver] = useState(false);
  const [mobileView, setMobileView] = useState<'list' | 'chat'>('list');
  const eventSourceRef = useRef<EventSource | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const { toast, Toasts } = useToasts();

  const loadConversations = useCallback(async () => {
    try {
      const res = await authFetch('/api/v1/conversations');
      if (!res.ok) throw new Error();
      const data = await res.json();
      if (Array.isArray(data)) {
        data.sort((a, b) => new Date(b.time || 0).getTime() - new Date(a.time || 0).getTime());
        setConversations(data);
        setSelectedConv((prev) => prev || (data[0]?.id ?? ''));
      }
    } catch {
      toast('Couldn’t load conversations. Please refresh.', 'error');
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    if (!selectedConv) return;
    setLoadingMessages(true);
    authFetch(`/api/v1/conversations/${selectedConv}/messages`)
      .then((r) => (r.ok ? r.json() : []))
      .then((data) => setMessages(Array.isArray(data) ? data : []))
      .catch(() => setMessages([]))
      .finally(() => setLoadingMessages(false));
  }, [selectedConv]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' });
  }, [messages]);

  // Realtime: new guest/agent/staff messages and new conversations
  useEffect(() => {
    let closed = false;
    (async () => {
      try {
        const ticketRes = await authFetch('/api/v1/realtime/ticket', { method: 'POST' });
        if (!ticketRes.ok || closed) return;
        const { ticket } = await ticketRes.json();
        const es = new EventSource(`${API_BASE}/api/v1/live-updates/events?ticket=${ticket}`);
        eventSourceRef.current = es;
        es.onmessage = (e) => {
          try {
            const parsed = JSON.parse(e.data);
            const data = parsed.data || parsed;
            if (data.conversation_id === selectedConv && ['STAFF_REPLY', 'GUEST_MESSAGE', 'MESSAGE'].includes(parsed.type)) {
              setMessages((prev) =>
                prev.some((m) => m.id === data.message_id || m.id === data.id)
                  ? prev
                  : [...prev, { id: data.message_id || data.id || `msg_${Date.now()}`, conversation_id: data.conversation_id, sender_type: data.sender_type || 'guest', content: data.content, created_at: new Date().toISOString() }]
              );
            }
            if (parsed.type === 'CONVERSATION_CREATED' || parsed.type === 'GUEST_MESSAGE') loadConversations();
          } catch {}
        };
      } catch {}
    })();
    return () => {
      closed = true;
      eventSourceRef.current?.close();
    };
  }, [selectedConv, loadConversations]);

  const activeConv = conversations.find((c) => c.id === selectedConv) || null;
  const takenOver = isTakenOver(activeConv);

  const handleTakeover = async () => {
    if (!activeConv || takenOver) return;
    setTakingOver(true);
    try {
      const res = await authFetch(`/api/v1/conversations/${activeConv.id}/takeover`, { method: 'POST', body: JSON.stringify({ reason: 'Staff takeover' }) });
      if (!res.ok) throw new Error();
      setConversations((prev) => prev.map((c) => (c.id === activeConv.id ? { ...c, status: 'HUMAN_STAFF_TAKEN_OVER', is_human_takeover: true } : c)));
      toast('You’re now replying — the AI is paused for this guest');
    } catch {
      toast('Couldn’t take over this conversation.', 'error');
    } finally {
      setTakingOver(false);
    }
  };

  const handleSendMessage = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!chatInput.trim() || !activeConv || !takenOver) return;
    const text = chatInput;
    setSending(true);
    try {
      const res = await authFetch(`/api/v1/conversations/${activeConv.id}/messages`, { method: 'POST', body: JSON.stringify({ content: text }) });
      if (!res.ok) throw new Error();
      const newMsg = await res.json();
      setChatInput('');
      setMessages((prev) => (prev.some((m) => m.id === newMsg.id) ? prev : [...prev, newMsg]));
    } catch {
      toast('Message not sent. Please try again.', 'error');
    } finally {
      setSending(false);
    }
  };

  const select = (id: string) => {
    setSelectedConv(id);
    setMobileView('chat');
  };

  return (
    <div className="-mx-4 -my-6 flex h-[calc(100dvh-56px)] sm:-mx-6 lg:-mx-8 lg:-my-8">
      <Toasts />

      {/* Conversation list */}
      <aside className={`${mobileView === 'chat' ? 'hidden' : 'flex'} w-full flex-col border-r border-zinc-200/70 bg-white md:flex md:w-80 md:shrink-0`}>
        <div className="flex h-14 items-center justify-between border-b border-zinc-100 px-4">
          <h2 className="text-sm font-semibold text-zinc-950">Conversations</h2>
          <span className="text-xs text-zinc-500">{conversations.length}</span>
        </div>
        <div className="flex-1 overflow-y-auto">
          {loading ? (
            <div className="flex justify-center p-8"><Loader2 className="h-5 w-5 animate-spin text-zinc-400" /></div>
          ) : conversations.length === 0 ? (
            <div className="flex flex-col items-center px-6 py-16 text-center">
              <Inbox className="h-6 w-6 text-zinc-300" />
              <p className="mt-3 text-sm font-medium text-zinc-900">No conversations yet</p>
              <p className="mt-1 text-sm text-zinc-500">Guest chats appear here in real time.</p>
            </div>
          ) : (
            <ul className="divide-y divide-zinc-100" aria-label="Conversation list">
              {conversations.map((c) => {
                const selected = c.id === selectedConv;
                return (
                  <li key={c.id}>
                    <button
                      onClick={() => select(c.id)}
                      aria-current={selected}
                      className={`relative flex w-full items-center gap-3 px-4 py-3 text-left transition-colors ${selected ? 'bg-brand-50/60' : 'hover:bg-zinc-50'}`}
                    >
                      {selected && <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-brand-600" />}
                      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-zinc-100 text-xs font-semibold text-zinc-600 ring-1 ring-zinc-200">
                        {initialsOf(c.guest)}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center justify-between gap-2">
                          <span className="truncate text-sm font-medium text-zinc-900">{c.guest || 'Guest'}</span>
                          <span className="shrink-0 text-[11px] text-zinc-400">{timeAgo(c.time)}</span>
                        </span>
                        <span className="mt-0.5 flex items-center gap-1.5 text-xs text-zinc-500">
                          {isTakenOver(c) ? (
                            <><UserCheck className="h-3 w-3 text-amber-600" /> Staff replying</>
                          ) : (
                            <><Bot className="h-3 w-3 text-brand-600" /> AI handling</>
                          )}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </aside>

      {/* Chat */}
      <section className={`${mobileView === 'list' ? 'hidden' : 'flex'} min-w-0 flex-1 flex-col bg-zinc-50 md:flex`}>
        {activeConv ? (
          <>
            <div className="flex h-14 items-center gap-3 border-b border-zinc-200/70 bg-white px-4">
              <button onClick={() => setMobileView('list')} className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100 md:hidden" aria-label="Back to conversations">
                <ArrowLeft className="h-4 w-4" />
              </button>
              <div className="min-w-0 flex-1">
                <h3 className="truncate text-sm font-semibold text-zinc-950">{activeConv.guest || 'Guest'}</h3>
                <p className="truncate text-xs text-zinc-500">Conversation {shortId(activeConv.id)} · started {timeAgo(activeConv.time)}</p>
              </div>
              {takenOver ? (
                <span className="yc-badge-amber"><UserCheck className="h-3 w-3" /> You’re replying</span>
              ) : (
                <button onClick={handleTakeover} disabled={takingOver} className="yc-btn-primary">
                  {takingOver ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UserCheck className="h-3.5 w-3.5" />} Take over
                </button>
              )}
            </div>

            <div className="flex-1 overflow-y-auto">
              <div className="mx-auto max-w-3xl space-y-3 px-4 py-6">
                {loadingMessages ? (
                  <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-zinc-400" /></div>
                ) : messages.length === 0 ? (
                  <p className="py-10 text-center text-sm text-zinc-500">No messages yet.</p>
                ) : (
                  messages.map((m: any) => {
                    const who = senderOf(m);
                    const right = who !== 'guest';
                    return (
                      <div key={m.id} className={`flex flex-col ${right ? 'items-end' : 'items-start'}`}>
                        <span className="mb-1 px-1 text-[11px] text-zinc-400">
                          {who === 'staff' ? 'Staff' : who === 'agent' ? 'AI concierge' : activeConv.guest || 'Guest'}
                          {m.created_at ? ` · ${timeAgo(m.created_at)}` : ''}
                        </span>
                        <div
                          className={`max-w-[80%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                            who === 'guest'
                              ? 'rounded-tl-md bg-white text-zinc-800 shadow-card'
                              : who === 'agent'
                              ? 'rounded-tr-md bg-brand-50 text-brand-950 ring-1 ring-inset ring-brand-100'
                              : 'rounded-tr-md bg-zinc-950 text-white'
                          }`}
                        >
                          {m.content}
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={endRef} />
              </div>
            </div>

            <form onSubmit={handleSendMessage} className="border-t border-zinc-200/70 bg-white p-3">
              {takenOver ? (
                <div className="mx-auto flex max-w-3xl items-center gap-2">
                  <label htmlFor="staff-reply" className="sr-only">Reply</label>
                  <input
                    id="staff-reply"
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    placeholder="Reply to the guest…"
                    className="yc-input h-10 flex-1"
                    autoComplete="off"
                  />
                  <button type="submit" disabled={sending || !chatInput.trim()} className="yc-btn-primary h-10 w-10 p-0" aria-label="Send reply">
                    {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                  </button>
                </div>
              ) : (
                <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 rounded-lg bg-zinc-50 px-4 py-2.5 text-sm text-zinc-600 ring-1 ring-inset ring-zinc-200/70">
                  <span className="flex items-center gap-2"><Bot className="h-4 w-4 text-brand-600" /> The AI concierge is handling this conversation.</span>
                  <button type="button" onClick={handleTakeover} disabled={takingOver} className="shrink-0 text-sm font-medium text-zinc-950 underline decoration-zinc-300 underline-offset-4 hover:decoration-zinc-950">
                    Take over to reply
                  </button>
                </div>
              )}
            </form>
          </>
        ) : (
          <div className="flex flex-1 items-center justify-center text-sm text-zinc-500">{loading ? '' : 'Select a conversation'}</div>
        )}
      </section>
    </div>
  );
}
