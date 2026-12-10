'use client';
import React, { useEffect, useState } from 'react';
import { Building2, Bot, ShieldCheck, DollarSign, Cpu, Activity, Settings, ArrowLeftRight, LogOut } from 'lucide-react';
import { AppShell, NavSection, ShellLink } from '@/components/shell/app-shell';
import { getCurrentSession, logout } from '@/lib/api';

const SECTIONS: NavSection[] = [
  {
    items: [{ name: 'Overview', href: '/platform/dashboard', icon: Activity }],
  },
  {
    label: 'Tenants',
    items: [
      { name: 'Organizations', href: '/platform/organizations', icon: Building2 },
      { name: 'Properties', href: '/platform/properties', icon: Building2 },
      { name: 'Agents', href: '/platform/agents', icon: Bot },
    ],
  },
  {
    label: 'Business',
    items: [
      { name: 'Subscriptions', href: '/platform/subscriptions', icon: DollarSign },
      { name: 'AI costs', href: '/platform/ai-costs', icon: Cpu },
    ],
  },
  {
    label: 'Operations',
    items: [
      { name: 'System health', href: '/platform/system-health', icon: ShieldCheck },
      { name: 'Settings', href: '/platform/settings', icon: Settings },
    ],
  },
];

export default function PlatformAdminLayout({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<any>(null);

  useEffect(() => {
    getCurrentSession().then((s) => s && setUser(s)).catch(() => {});
  }, []);

  const name = user?.full_name || 'Super admin';
  const initials = name.split(/\s+/).map((n: string) => n[0]).join('').slice(0, 2).toUpperCase();

  return (
    <AppShell
      sections={SECTIONS}
      workspace={{ initial: 'P', name: 'Platform', subtitle: 'Operator console', tone: 'brand' }}
      user={{ initials, name, email: user?.email || '' }}
      userAction={
        <button onClick={() => logout()} title="Sign out" aria-label="Sign out" className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-rose-50 hover:text-rose-600">
          <LogOut className="h-4 w-4" />
        </button>
      }
      headerRight={
        <ShellLink href="/app/dashboard">
          <ArrowLeftRight className="h-3.5 w-3.5" /> <span className="hidden sm:inline">Hotel workspace</span>
        </ShellLink>
      }
    >
      {children}
    </AppShell>
  );
}
