import React from 'react';

function Bar({ className }: { className: string }) {
  return (
    <div className={`relative overflow-hidden rounded-md bg-zinc-100 ${className}`}>
      <div className="absolute inset-0 -translate-x-full animate-shimmer bg-gradient-to-r from-transparent via-white/70 to-transparent" />
    </div>
  );
}

export function SkeletonCard() {
  return (
    <div className="yc-card-static space-y-4 p-6" aria-busy="true" aria-label="Loading">
      <Bar className="h-3 w-1/3" />
      <Bar className="h-7 w-2/3" />
      <Bar className="h-3 w-1/2" />
    </div>
  );
}

export function SkeletonTable() {
  return (
    <div className="yc-card-static space-y-3 p-6" aria-busy="true" aria-label="Loading">
      <Bar className="mb-4 h-4 w-full" />
      <Bar className="h-4 w-full" />
      <Bar className="h-4 w-full" />
      <Bar className="h-4 w-5/6" />
    </div>
  );
}
