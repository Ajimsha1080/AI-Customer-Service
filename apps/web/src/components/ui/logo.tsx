import React from 'react';
import Link from 'next/link';

export function LogoMark({ className = 'w-7 h-7' }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={`${className} relative inline-flex shrink-0 items-center justify-center rounded-lg bg-zinc-950 text-white shadow-xs shadow-inner-top`}
    >
      <svg viewBox="0 0 24 24" className="h-[58%] w-[58%]" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M6 4v16M18 4v16M6 12h12" />
        <circle cx="18" cy="4.5" r="1.6" fill="#8482ee" stroke="none" />
      </svg>
    </span>
  );
}

export function Logo({ href = '/', compact = false }: { href?: string; compact?: boolean }) {
  return (
    <Link href={href} className="inline-flex items-center gap-2.5 rounded-lg">
      <LogoMark />
      {!compact && (
        <span className="text-[15px] font-semibold tracking-tight text-zinc-950">
          Hospitality<span className="text-zinc-400"> Agent Cloud</span>
        </span>
      )}
    </Link>
  );
}
