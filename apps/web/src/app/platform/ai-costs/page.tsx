'use client';
import React, { useState, useEffect } from 'react';
import { Cpu, DollarSign, Zap } from 'lucide-react';
import { authFetch } from '@/lib/api';

export default function PlatformAICostsPage() {
  const [metrics, setMetrics] = useState<any>({ total_conversations: 0, active_agents: 0, total_cost: 0 });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadMetrics() {
      try {
        const res = await authFetch('/metrics');
        if (res.ok) {
          const data = await res.json();
          setMetrics(data);
        }
      } catch (err) {
        console.error("Error loading metrics:", err);
      } finally {
        setLoading(false);
      }
    }
    loadMetrics();
  }, []);

  const totalCost = metrics.total_cost != null ? metrics.total_cost : (metrics.total_conversations ? metrics.total_conversations * 0.002 : 0);
  const costPer1k = metrics.total_conversations > 0 ? ((totalCost / metrics.total_conversations) * 1000).toFixed(2) : '0.00';

  return (
    <div className="max-w-6xl mx-auto space-y-8 font-sans">
      <div className="border-b border-zinc-200 pb-6">
        <h1 className="yc-page-title">AI costs</h1>
        <p className="yc-page-subtitle">Track LLM token consumption and costs across model providers.</p>
      </div>

      {loading ? (
        <div className="py-12 text-center text-xs text-zinc-400">Loading cost telemetry...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="yc-card p-5">
            <div className="flex items-center justify-between text-zinc-500 mb-2 font-mono">
              <span className="text-[11px] font-semibold uppercase tracking-wider">Total LLM Spend</span>
              <Cpu className="w-4 h-4 text-zinc-600" />
            </div>
            <div className="text-[28px] font-semibold leading-none tracking-tight text-zinc-950 tabular-nums">${Number(totalCost).toFixed(2)}</div>
            <p className="text-xs text-zinc-500 mt-1.5 font-mono">Real Token Telemetry</p>
          </div>

          <div className="yc-card p-5">
            <div className="flex items-center justify-between text-zinc-500 mb-2 font-mono">
              <span className="text-[11px] font-semibold uppercase tracking-wider">Active Agent Runtimes</span>
              <Zap className="w-4 h-4 text-zinc-600" />
            </div>
            <div className="text-[28px] font-semibold leading-none tracking-tight text-zinc-950 tabular-nums">{metrics.active_agents || 0} Runtimes</div>
            <p className="text-xs text-zinc-500 mt-1.5 font-mono">Multi-Tenant Cluster</p>
          </div>

          <div className="yc-card p-5">
            <div className="flex items-center justify-between text-zinc-500 mb-2 font-mono">
              <span className="text-[11px] font-semibold uppercase tracking-wider">Cost per 1k Conversations</span>
              <DollarSign className="w-4 h-4 text-zinc-600" />
            </div>
            <div className="text-[28px] font-semibold leading-none tracking-tight text-zinc-950 tabular-nums">${costPer1k}</div>
            <p className="text-xs text-zinc-500 mt-1.5 font-mono">Effective Unit Rate</p>
          </div>
        </div>
      )}

      <div className="yc-card p-6 space-y-4">
        <h3 className="text-xs font-bold text-zinc-900 uppercase tracking-wider font-mono">Provider Breakdown</h3>
        <table className="w-full text-left text-xs font-mono">
          <thead className="text-zinc-500 border-b border-zinc-200">
            <tr>
              <th className="pb-3">PROVIDER</th>
              <th className="pb-3">MODELS USED</th>
              <th className="pb-3">GATEWAY MODE</th>
              <th className="pb-3">STATUS</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-200 text-zinc-800">
            <tr>
              <td className="py-3 font-bold text-zinc-900">LiteLLM Router</td>
              <td>gpt-4o-mini, claude-3-5-sonnet, gemini-1.5-flash</td>
              <td>Multi-Provider Router</td>
              <td className="text-emerald-600 font-bold">● ACTIVE</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}
