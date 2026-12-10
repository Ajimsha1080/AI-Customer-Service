'use client';
import React, { useState, useEffect } from 'react';
import {
  Bot, BookOpen, Radio, BarChart3, CreditCard, Home, MessageSquare, Users, LogOut, Inbox, BedDouble, Settings, ExternalLink, ShieldCheck,
} from 'lucide-react';
import { AppShell, NavSection, ShellLink } from '@/components/shell/app-shell';
import { getCurrentSession, logout, authFetch } from '@/lib/api';

const SECTIONS: NavSection[] = [
  {
    items: [
      { name: 'Dashboard', href: '/app/dashboard', icon: Home },
      { name: 'Staff inbox', href: '/app/conversations', icon: Inbox },
      { name: 'Support tickets', href: '/app/requests', icon: MessageSquare },
    ],
  },
  {
    label: 'Hotel',
    items: [
      { name: 'Properties & rooms', href: '/app/properties', icon: BedDouble },
      { name: 'Guests & residents', href: '/app/residents', icon: Users },
      { name: 'Live updates', href: '/app/live-updates', icon: Radio },
    ],
  },
  {
    label: 'AI',
    items: [
      { name: 'AI agents', href: '/app/agents', icon: Bot },
      { name: 'Knowledge base', href: '/app/knowledge', icon: BookOpen },
    ],
  },
  {
    label: 'Workspace',
    items: [
      { name: 'Analytics', href: '/app/analytics', icon: BarChart3 },
      { name: 'Billing & plan', href: '/app/billing', icon: CreditCard },
      { name: 'Settings', href: '/app/settings', icon: Settings },
    ],
  },
];

export default function OrganizationAppLayout({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<any>(null);
  const [org, setOrg] = useState<any>(null);
  const [activeAgentId, setActiveAgentId] = useState<string | null>(null);

  useEffect(() => {
    async function loadSession() {
      const session = await getCurrentSession();
      if (!session) return;
      setUser(session);
      if (!session.organization_id) return;
      try {
        const orgRes = await authFetch(`/api/v1/organizations/${session.organization_id}`);
        if (orgRes.ok) setOrg(await orgRes.json());
      } catch {}
      try {
        const agentRes = await authFetch(`/api/v1/agents?organization_id=${session.organization_id}`);
        if (agentRes.ok) {
          const agents = await agentRes.json();
          if (Array.isArray(agents) && agents.length > 0) setActiveAgentId(agents[0].id);
        }
      } catch {}
    }
    loadSession();
  }, []);

  const orgName = org?.name || user?.organization_name || 'Your workspace';
  const userName = user?.full_name || user?.email || 'Signed in';
  const initials = (user?.full_name || user?.email || '?')
    .split(/[\s@.]+/)
    .filter(Boolean)
    .map((n: string) => n[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <AppShell
      sections={SECTIONS}
      workspace={{ initial: orgName.charAt(0).toUpperCase(), name: orgName, subtitle: (user?.role || '').toLowerCase().replace('_', ' ') }}
      user={user ? { initials, name: userName, email: user.email || '' } : undefined}
      userAction={
        <button onClick={() => logout()} title="Sign out" aria-label="Sign out" className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-rose-50 hover:text-rose-600">
          <LogOut className="h-4 w-4" />
        </button>
      }
      headerRight={
        <>
          {user?.role === 'SUPER_ADMIN' && (
            <ShellLink href="/platform/dashboard">
              <ShieldCheck className="h-3.5 w-3.5" /> <span className="hidden sm:inline">Platform</span>
            </ShellLink>
          )}
          <ShellLink href={activeAgentId ? `/guest/${activeAgentId}` : '/app/agents'} external={!!activeAgentId}>
            <ExternalLink className="h-3.5 w-3.5" /> <span className="hidden sm:inline">Guest view</span>
          </ShellLink>
        </>
      }
    >
      {children}
    </AppShell>
  );
}
