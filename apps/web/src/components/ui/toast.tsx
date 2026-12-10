'use client';
import React, { useCallback, useState } from 'react';
import { AlertCircle, CheckCircle2 } from 'lucide-react';

type Toast = { id: number; tone: 'success' | 'error'; text: string };

/** Minimal toast hook: const { toast, Toasts } = useToasts(); toast('Saved'); render <Toasts /> once. */
export function useToasts() {
  const [items, setItems] = useState<Toast[]>([]);
  const toast = useCallback((text: string, tone: Toast['tone'] = 'success') => {
    const id = Date.now() + Math.random();
    setItems((t) => [...t, { id, tone, text }]);
    setTimeout(() => setItems((t) => t.filter((x) => x.id !== id)), 4000);
  }, []);
  const Toasts = useCallback(
    () => (
      <div className="pointer-events-none fixed bottom-5 right-5 z-[95] flex flex-col gap-2" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className="pointer-events-auto flex animate-fade-up items-center gap-2.5 rounded-xl bg-zinc-950 px-4 py-3 text-sm text-white shadow-pop">
            {t.tone === 'success' ? <CheckCircle2 className="h-4 w-4 text-emerald-400" /> : <AlertCircle className="h-4 w-4 text-rose-400" />}
            {t.text}
          </div>
        ))}
      </div>
    ),
    [items]
  );
  return { toast, Toasts };
}
