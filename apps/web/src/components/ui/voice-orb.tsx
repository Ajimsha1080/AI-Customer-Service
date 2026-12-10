'use client';
import React from 'react';
import { Mic, Volume2, Loader2 } from 'lucide-react';

interface VoiceOrbProps {
  state: 'idle' | 'listening' | 'thinking' | 'speaking' | 'error';
  onToggleRecord?: () => void;
}

export function VoiceOrb({ state, onToggleRecord }: VoiceOrbProps) {
  const active = state === 'listening' || state === 'speaking';
  return (
    <button
      type="button"
      onClick={onToggleRecord}
      disabled={state === 'thinking' || state === 'speaking'}
      aria-label={state === 'idle' ? 'Start speaking' : state}
      className="group relative flex h-36 w-36 items-center justify-center rounded-full"
    >
      {/* Ambient rings */}
      <span className={`absolute inset-0 rounded-full bg-brand-400/20 transition-opacity ${active ? 'animate-ping opacity-100' : 'opacity-0'}`} />
      <span className={`absolute -inset-3 rounded-full bg-gradient-to-tr from-brand-200/60 via-white to-amber-100/60 blur-xl transition-opacity ${state === 'idle' ? 'opacity-60' : 'opacity-100'}`} />
      <span
        className={`relative flex h-32 w-32 items-center justify-center rounded-full shadow-pop transition-all duration-300 ${
          state === 'listening'
            ? 'scale-105 bg-gradient-to-br from-brand-500 to-brand-700 text-white'
            : state === 'thinking'
            ? 'bg-zinc-950 text-white'
            : state === 'speaking'
            ? 'scale-105 bg-gradient-to-br from-emerald-500 to-teal-600 text-white'
            : 'bg-white text-zinc-700 group-hover:scale-[1.03] group-hover:text-brand-600'
        }`}
      >
        {state === 'thinking' ? (
          <Loader2 className="h-9 w-9 animate-spin" />
        ) : state === 'speaking' ? (
          <Volume2 className="h-9 w-9" />
        ) : (
          <Mic className={`h-9 w-9 ${state === 'listening' ? 'animate-pulse' : ''}`} />
        )}
      </span>
    </button>
  );
}
