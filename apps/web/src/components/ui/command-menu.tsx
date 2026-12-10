'use client';
import React, { useState, useEffect, useMemo, useRef } from 'react';
import { useRouter } from 'next/navigation';
import {
  Search, Bot, Building2, BookOpen, Radio, MessageSquare, BarChart3, CreditCard, CornerDownLeft, ShieldCheck, Sparkles, Inbox, Users, BedDouble, Settings,
} from 'lucide-react';

export const OPEN_COMMAND_MENU_EVENT = 'hac:open-command-menu';

export function openCommandMenu() {
  window.dispatchEvent(new Event(OPEN_COMMAND_MENU_EVENT));
}

type Action = { label: string; href: string; icon: React.ComponentType<{ className?: string }>; category: string; keywords?: string };

const ACTIONS: Action[] = [
  { label: 'Set up a new property', href: '/app/onboarding', icon: Sparkles, category: 'Quick actions', keywords: 'onboarding wizard create' },
  { label: 'Upload knowledge documents', href: '/app/knowledge', icon: BookOpen, category: 'Quick actions', keywords: 'rag docs faq' },
  { label: 'Publish a live update', href: '/app/live-updates', icon: Radio, category: 'Quick actions', keywords: 'announcement pool status' },
  { label: 'Create an AI agent', href: '/app/agents', icon: Bot, category: 'Quick actions', keywords: 'concierge new' },
  { label: 'Dashboard', href: '/app/dashboard', icon: Building2, category: 'Go to' },
  { label: 'Staff inbox', href: '/app/conversations', icon: Inbox, category: 'Go to', keywords: 'conversations chats' },
  { label: 'Support tickets', href: '/app/requests', icon: MessageSquare, category: 'Go to', keywords: 'requests' },
  { label: 'Properties & rooms', href: '/app/properties', icon: BedDouble, category: 'Go to' },
  { label: 'Guests & residents', href: '/app/residents', icon: Users, category: 'Go to' },
  { label: 'AI agents', href: '/app/agents', icon: Bot, category: 'Go to' },
  { label: 'Analytics', href: '/app/analytics', icon: BarChart3, category: 'Go to', keywords: 'usage metrics' },
  { label: 'Billing & plan', href: '/app/billing', icon: CreditCard, category: 'Go to', keywords: 'subscription invoice' },
  { label: 'Settings', href: '/app/settings', icon: Settings, category: 'Go to' },
  { label: 'Platform control plane', href: '/platform/dashboard', icon: ShieldCheck, category: 'Operator', keywords: 'super admin' },
];

export function CommandMenu() {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [active, setActive] = useState(0);
  const router = useRouter();
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setIsOpen((prev) => !prev);
      }
    };
    const onOpen = () => setIsOpen(true);
    window.addEventListener('keydown', onKey);
    window.addEventListener(OPEN_COMMAND_MENU_EVENT, onOpen);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener(OPEN_COMMAND_MENU_EVENT, onOpen);
    };
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return ACTIONS;
    return ACTIONS.filter((a) => `${a.label} ${a.keywords || ''} ${a.category}`.toLowerCase().includes(q));
  }, [search]);

  useEffect(() => setActive(0), [search, isOpen]);

  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  if (!isOpen) return null;

  const close = () => {
    setIsOpen(false);
    setSearch('');
  };

  const select = (href: string) => {
    close();
    router.push(href);
  };

  const onInputKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, filtered.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && filtered[active]) {
      e.preventDefault();
      select(filtered[active].href);
    } else if (e.key === 'Escape') {
      close();
    }
  };

  let lastCategory = '';

  return (
    <div className="fixed inset-0 z-[100] flex items-start justify-center px-4 pt-[14vh]" role="dialog" aria-modal="true" aria-label="Command menu">
      <div className="absolute inset-0 animate-fade-in bg-zinc-950/30 backdrop-blur-[2px]" onClick={close} />
      <div className="relative w-full max-w-lg animate-fade-up overflow-hidden rounded-2xl bg-white shadow-pop">
        <div className="flex items-center gap-3 border-b border-zinc-100 px-4">
          <Search className="h-4 w-4 shrink-0 text-zinc-400" />
          <input
            autoFocus
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={onInputKey}
            placeholder="Search pages and actions…"
            aria-label="Search commands"
            className="h-12 w-full bg-transparent text-sm text-zinc-900 placeholder:text-zinc-400 focus:outline-none"
          />
          <kbd className="yc-kbd">Esc</kbd>
        </div>

        <div ref={listRef} className="max-h-[360px] overflow-y-auto p-1.5" role="listbox">
          {filtered.length === 0 ? (
            <div className="px-4 py-10 text-center text-sm text-zinc-500">No results for “{search}”</div>
          ) : (
            filtered.map((action, idx) => {
              const Icon = action.icon;
              const showHeader = action.category !== lastCategory;
              lastCategory = action.category;
              const isActive = idx === active;
              return (
                <React.Fragment key={action.href + action.label}>
                  {showHeader && <div className="px-2.5 pb-1 pt-2.5 text-[11px] font-medium text-zinc-400">{action.category}</div>}
                  <button
                    type="button"
                    data-index={idx}
                    role="option"
                    aria-selected={isActive}
                    onMouseMove={() => setActive(idx)}
                    onClick={() => select(action.href)}
                    className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
                      isActive ? 'bg-zinc-100 text-zinc-950' : 'text-zinc-700'
                    }`}
                  >
                    <Icon className={`h-4 w-4 shrink-0 ${isActive ? 'text-zinc-900' : 'text-zinc-400'}`} />
                    <span className="flex-1 truncate">{action.label}</span>
                    {isActive && <CornerDownLeft className="h-3.5 w-3.5 text-zinc-400" />}
                  </button>
                </React.Fragment>
              );
            })
          )}
        </div>

        <div className="flex items-center gap-4 border-t border-zinc-100 bg-zinc-50/70 px-4 py-2 text-[11px] text-zinc-500">
          <span className="flex items-center gap-1"><kbd className="yc-kbd">↑</kbd><kbd className="yc-kbd">↓</kbd> navigate</span>
          <span className="flex items-center gap-1"><kbd className="yc-kbd">↵</kbd> open</span>
        </div>
      </div>
    </div>
  );
}
