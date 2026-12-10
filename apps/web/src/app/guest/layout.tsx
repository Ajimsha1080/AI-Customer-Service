import React from 'react';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'AI Concierge',
  description: 'Instant 24/7 guest support for room bookings, amenities, dining, and local activities.',
};

// The root layout owns <html>/<body>; nested layouts must only wrap content.
export default function GuestLayout({ children }: { children: React.ReactNode }) {
  return <div className="min-h-screen bg-zinc-50 text-zinc-900">{children}</div>;
}
