'use client';
import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Menu, PanelLeftClose, PanelLeftOpen, Search, X } from 'lucide-react';
import { CommandMenu, openCommandMenu } from '@/components/ui/command-menu';

export type NavItem = { name: string; href: string; icon: React.ComponentType<{ className?: string }> };
export type NavSection = { label?: string; items: NavItem[] };

interface AppShellProps {
  sections: NavSection[];
  /** Workspace switcher block at the top of the sidebar */
  workspace: { initial: string; name: string; subtitle?: string; tone?: 'dark' | 'brand' };
  user?: { initials: string; name: string; email: string };
  userAction?: React.ReactNode;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
}

function isActivePath(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(href + '/');
}

function pageTitle(pathname: string, sections: NavSection[]) {
  for (const s of sections) for (const i of s.items) if (isActivePath(pathname, i.href)) return i.name;
  return '';
}

function SidebarContent({
  sections, workspace, user, userAction, collapsed, pathname, onNavigate,
}: Omit<AppShellProps, 'children' | 'headerRight'> & { collapsed: boolean; pathname: string; onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <div className={`flex h-14 items-center gap-2.5 border-b border-zinc-200/70 ${collapsed ? 'justify-center px-2' : 'px-4'}`}>
        <div
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-xs font-semibold text-white shadow-xs shadow-inner-top ${
            workspace.tone === 'brand' ? 'bg-brand-600' : 'bg-zinc-950'
          }`}
        >
          {workspace.initial}
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <p className="truncate text-[13px] font-semibold leading-tight text-zinc-950">{workspace.name}</p>
            {workspace.subtitle && <p className="truncate text-[11px] capitalize leading-tight text-zinc-500">{workspace.subtitle}</p>}
          </div>
        )}
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4" aria-label="Main">
        {sections.map((section, si) => (
          <div key={si}>
            {section.label && !collapsed && (
              <p className="mb-1.5 px-2.5 text-[11px] font-medium text-zinc-400">{section.label}</p>
            )}
            <ul className="space-y-0.5">
              {section.items.map((item) => {
                const Icon = item.icon;
                const active = isActivePath(pathname, item.href);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      title={collapsed ? item.name : undefined}
                      aria-current={active ? 'page' : undefined}
                      className={`group relative flex items-center gap-2.5 rounded-lg py-1.5 text-[13px] transition-colors ${
                        collapsed ? 'justify-center px-0' : 'px-2.5'
                      } ${
                        active
                          ? 'bg-white font-medium text-zinc-950 shadow-card'
                          : 'text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-950'
                      }`}
                    >
                      <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-brand-600' : 'text-zinc-400 group-hover:text-zinc-600'}`} />
                      {!collapsed && <span className="truncate">{item.name}</span>}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      {user && (
        <div className={`flex items-center gap-2.5 border-t border-zinc-200/70 p-3 ${collapsed ? 'justify-center' : ''}`}>
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-zinc-100 to-zinc-200 text-[11px] font-semibold text-zinc-700 ring-1 ring-zinc-200">
            {user.initials}
          </div>
          {!collapsed && (
            <>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium leading-tight text-zinc-900">{user.name}</p>
                <p className="truncate text-[11px] leading-tight text-zinc-500">{user.email}</p>
              </div>
              {userAction}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function AppShell({ sections, workspace, user, userAction, headerRight, children }: AppShellProps) {
  const pathname = usePathname() || '';
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const title = pageTitle(pathname, sections);

  useEffect(() => {
    setCollapsed(localStorage.getItem('hac:sidebar-collapsed') === '1');
  }, []);

  useEffect(() => setMobileOpen(false), [pathname]);

  const toggleCollapsed = () => {
    setCollapsed((c) => {
      localStorage.setItem('hac:sidebar-collapsed', c ? '0' : '1');
      return !c;
    });
  };

  const sidebarProps = { sections, workspace, user, userAction, pathname };

  return (
    <div className="flex min-h-screen bg-zinc-50 text-zinc-900">
      <CommandMenu />

      {/* Desktop sidebar */}
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 border-r border-zinc-200/70 bg-zinc-100/40 transition-[width] duration-200 lg:block ${
          collapsed ? 'w-[60px]' : 'w-60'
        }`}
      >
        <SidebarContent {...sidebarProps} collapsed={collapsed} />
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true">
          <div className="absolute inset-0 animate-fade-in bg-zinc-950/30" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 animate-fade-up bg-zinc-50 shadow-pop">
            <button
              onClick={() => setMobileOpen(false)}
              className="absolute right-3 top-3.5 rounded-md p-1.5 text-zinc-500 hover:bg-zinc-200/60"
              aria-label="Close menu"
            >
              <X className="h-4 w-4" />
            </button>
            <SidebarContent {...sidebarProps} collapsed={false} onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-40 flex h-14 items-center gap-3 border-b border-zinc-200/70 bg-white/80 px-4 backdrop-blur-xl sm:px-6">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100 lg:hidden"
            aria-label="Open menu"
          >
            <Menu className="h-4 w-4" />
          </button>
          <button
            onClick={toggleCollapsed}
            className="hidden rounded-md p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 lg:inline-flex"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
          </button>
          {title && (
            <>
              <span className="hidden h-4 w-px bg-zinc-200 sm:block" />
              <h1 className="truncate text-sm font-medium text-zinc-900">{title}</h1>
            </>
          )}

          <div className="ml-auto flex items-center gap-2">
            <button
              onClick={openCommandMenu}
              className="hidden h-8 w-56 items-center gap-2 rounded-lg border border-zinc-200 bg-white px-2.5 text-[13px] text-zinc-400 shadow-2xs transition-colors hover:border-zinc-300 hover:text-zinc-600 md:flex"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="flex-1 text-left">Search…</span>
              <kbd className="yc-kbd">⌘K</kbd>
            </button>
            <button onClick={openCommandMenu} className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100 md:hidden" aria-label="Search">
              <Search className="h-4 w-4" />
            </button>
            {headerRight}
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1400px] flex-1 animate-fade-in px-4 py-6 sm:px-6 lg:px-8 lg:py-8">{children}</main>
      </div>
    </div>
  );
}

export function ShellLink({ href, children, external }: { href: string; children: React.ReactNode; external?: boolean }) {
  return (
    <Link href={href} target={external ? '_blank' : undefined} className="yc-btn-secondary h-8 py-0">
      {children}
    </Link>
  );
}
