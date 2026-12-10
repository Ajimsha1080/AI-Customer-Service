import React from 'react';
import Link from 'next/link';
import {
  ArrowRight, BookOpenCheck, CalendarCheck, Languages, Mic, MessageCircle, Radio, ShieldCheck, Users, Check, Lock, FileSearch, KeyRound,
} from 'lucide-react';
import { Logo } from '@/components/ui/logo';

const DEMO_AGENT_ID = process.env.NEXT_PUBLIC_DEMO_AGENT_ID || 'agt_concierge_01';
const SALES_HREF = process.env.NEXT_PUBLIC_SALES_EMAIL ? `mailto:${process.env.NEXT_PUBLIC_SALES_EMAIL}` : '/register';

const FEATURES = [
  {
    icon: BookOpenCheck,
    title: 'Answers from your own documents',
    body: 'Upload policies, menus and FAQs. Every answer is grounded in your content and cites its source — no made-up check-in times.',
  },
  {
    icon: CalendarCheck,
    title: 'Books rooms, not just chats',
    body: 'Checks live availability and rates, creates the reservation and emails the confirmation. Duplicate confirmations are caught automatically.',
  },
  {
    icon: Languages,
    title: 'Speaks your guests’ language',
    body: 'Hindi, Malayalam, Tamil, Telugu and more via Sarvam AI, with English everywhere else. Guests just type the way they talk.',
  },
  {
    icon: Mic,
    title: 'Voice and WhatsApp',
    body: 'The same agent answers in the web widget, over WhatsApp and by voice — one knowledge base, one set of rules.',
  },
  {
    icon: Users,
    title: 'Hands off to your team',
    body: 'When a guest needs a human, the conversation lands in the staff inbox with full context. Your team takes over in one click.',
  },
  {
    icon: Radio,
    title: 'Live updates, instantly',
    body: 'Pool closed for maintenance? Publish it once and every agent knows within seconds — no retraining, no redeploy.',
  },
];

const TRUST = [
  { icon: Lock, title: 'Tenant isolation', body: 'Row-level security in the database keeps every hotel group’s data separate.' },
  { icon: KeyRound, title: 'SSO, SCIM & MFA', body: 'OIDC/SAML single sign-on, automatic user provisioning and enforced MFA.' },
  { icon: FileSearch, title: 'Tamper-evident audit log', body: 'Every admin action is recorded in a hash-chained, verifiable audit trail.' },
  { icon: ShieldCheck, title: 'Guardrails built in', body: 'Prompt-injection filtering, PII redaction and spend caps on every conversation.' },
];

const PLANS = [
  { name: 'Starter', price: 49, blurb: 'A single property getting started.', items: ['1 property', '2 AI agents', '1,000 conversations / mo', '10 knowledge documents'] },
  { name: 'Professional', price: 199, blurb: 'Growing hotels that want voice.', items: ['2 properties', '5 AI agents', '10,000 conversations / mo', 'Voice included'], featured: true },
  { name: 'Business', price: 499, blurb: 'Multi-property groups.', items: ['5 properties', '15 AI agents', '50,000 conversations / mo', '200 knowledge documents'] },
];

function ChatPreview() {
  return (
    <div className="relative mx-auto w-full max-w-md">
      <div className="absolute -inset-x-10 -inset-y-8 -z-10 rounded-[40px] bg-gradient-to-tr from-brand-200/50 via-white to-amber-100/60 blur-2xl" />
      <div className="overflow-hidden rounded-2xl bg-white shadow-pop">
        <div className="flex items-center gap-3 border-b border-zinc-100 px-4 py-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-zinc-950 text-xs font-semibold text-white">AP</div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-zinc-950">Azure Palm Concierge</p>
            <p className="flex items-center gap-1.5 text-xs text-zinc-500">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Replies instantly
            </p>
          </div>
        </div>
        <div className="space-y-3 bg-zinc-50/60 p-4 text-[13px] leading-relaxed">
          <div className="ml-auto w-fit max-w-[80%] rounded-2xl rounded-br-md bg-zinc-950 px-3.5 py-2 text-white">
            Is the pool open tonight? Also can I get a late checkout on Sunday?
          </div>
          <div className="w-fit max-w-[88%] rounded-2xl rounded-bl-md bg-white px-3.5 py-2.5 text-zinc-800 shadow-card">
            The rooftop pool is open until <strong>9:00 PM</strong> tonight. Late checkout until 2:00 PM on Sunday is available for $40 — shall I add it to your booking <span className="font-mono text-[12px]">RES-8F21A0</span>?
            <div className="mt-2 flex flex-wrap gap-1.5">
              <span className="yc-badge">Swimming Pool</span>
              <span className="yc-badge">Check-in & Check-out Policy</span>
            </div>
          </div>
          <div className="ml-auto w-fit rounded-2xl rounded-br-md bg-zinc-950 px-3.5 py-2 text-white">Yes please 🙏</div>
          <div className="flex w-fit items-center gap-2 rounded-2xl rounded-bl-md bg-white px-3.5 py-2.5 text-zinc-800 shadow-card">
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-50 text-emerald-600"><Check className="h-3 w-3" /></span>
            Done — late checkout added. Confirmation sent to your email.
          </div>
        </div>
        <div className="flex items-center gap-2 border-t border-zinc-100 px-3 py-2.5">
          <div className="flex-1 rounded-lg bg-zinc-100/80 px-3 py-2 text-[13px] text-zinc-400">Message the concierge…</div>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-zinc-950 text-white"><ArrowRight className="h-4 w-4" /></div>
        </div>
      </div>
    </div>
  );
}

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-white text-zinc-900">
      {/* Nav */}
      <header className="sticky top-0 z-50 border-b border-zinc-200/60 bg-white/75 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Logo />
          <nav className="hidden items-center gap-7 text-sm text-zinc-600 md:flex">
            <a href="#product" className="transition-colors hover:text-zinc-950">Product</a>
            <a href="#security" className="transition-colors hover:text-zinc-950">Security</a>
            <a href="#pricing" className="transition-colors hover:text-zinc-950">Pricing</a>
            <Link href="/status" className="transition-colors hover:text-zinc-950">Status</Link>
          </nav>
          <div className="flex items-center gap-2">
            <Link href="/login" className="yc-btn-ghost text-sm">Sign in</Link>
            <Link href="/register" className="yc-btn-primary px-4 text-sm">Get started</Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className="relative overflow-hidden">
          <div className="yc-grid-bg absolute inset-0 -z-10 [mask-image:radial-gradient(ellipse_70%_60%_at_50%_0%,#000_40%,transparent_100%)]" />
          <div className="mx-auto grid max-w-6xl items-center gap-16 px-6 pb-24 pt-20 lg:grid-cols-[1.1fr_1fr] lg:pt-28">
            <div className="animate-fade-up">
              <Link href={`/guest/${DEMO_AGENT_ID}`} className="group inline-flex items-center gap-2 rounded-full bg-white py-1 pl-1 pr-3 text-xs text-zinc-600 shadow-card transition-shadow hover:shadow-card-hover">
                <span className="rounded-full bg-brand-50 px-2 py-0.5 font-medium text-brand-700">New</span>
                Indic voice concierge is live
                <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <h1 className="mt-6 text-[44px] font-semibold leading-[1.05] tracking-tightest text-zinc-950 sm:text-6xl">
                The AI front desk that never clocks out.
              </h1>
              <p className="mt-6 max-w-xl text-lg leading-relaxed text-zinc-600">
                Answer every guest question from your own documents, take real bookings and hand off to staff when it matters — in your guests’ language, on web, WhatsApp and voice.
              </p>
              <div className="mt-9 flex flex-wrap items-center gap-3">
                <Link href="/register" className="yc-btn-primary h-11 px-5 text-sm">
                  Start free <ArrowRight className="h-4 w-4" />
                </Link>
                <Link href={`/guest/${DEMO_AGENT_ID}`} className="yc-btn-secondary h-11 px-5 text-sm">
                  <MessageCircle className="h-4 w-4" /> Talk to a live demo
                </Link>
              </div>
              <p className="mt-5 text-xs text-zinc-500">Set up in under 10 minutes · No credit card required</p>
            </div>
            <div className="animate-fade-up [animation-delay:120ms]">
              <ChatPreview />
            </div>
          </div>
        </section>

        {/* Features */}
        <section id="product" className="border-t border-zinc-100 bg-zinc-50/60 py-24">
          <div className="mx-auto max-w-6xl px-6">
            <div className="max-w-2xl">
              <p className="yc-eyebrow">Product</p>
              <h2 className="mt-3 text-3xl font-semibold tracking-tight text-zinc-950 sm:text-4xl">Everything a great front desk does, around the clock.</h2>
            </div>
            <div className="mt-14 grid gap-px overflow-hidden rounded-2xl bg-zinc-200/70 shadow-card sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f) => (
                <div key={f.title} className="bg-white p-7">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-zinc-950 text-white shadow-inner-top">
                    <f.icon className="h-4 w-4" />
                  </div>
                  <h3 className="mt-5 text-[15px] font-semibold text-zinc-950">{f.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-zinc-600">{f.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Security */}
        <section id="security" className="py-24">
          <div className="mx-auto grid max-w-6xl gap-14 px-6 lg:grid-cols-[1fr_1.4fr]">
            <div>
              <p className="yc-eyebrow">Security</p>
              <h2 className="mt-3 text-3xl font-semibold tracking-tight text-zinc-950 sm:text-4xl">Built for hotel groups with an IT department.</h2>
              <p className="mt-4 text-base leading-relaxed text-zinc-600">Guest data stays inside your tenant, every action is audited, and your identity provider stays in charge of who gets access.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              {TRUST.map((t) => (
                <div key={t.title} className="yc-card-static p-6">
                  <t.icon className="h-5 w-5 text-brand-600" />
                  <h3 className="mt-4 text-sm font-semibold text-zinc-950">{t.title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-zinc-600">{t.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Pricing */}
        <section id="pricing" className="border-t border-zinc-100 bg-zinc-50/60 py-24">
          <div className="mx-auto max-w-6xl px-6">
            <div className="mx-auto max-w-2xl text-center">
              <p className="yc-eyebrow">Pricing</p>
              <h2 className="mt-3 text-3xl font-semibold tracking-tight text-zinc-950 sm:text-4xl">Simple plans that grow with you.</h2>
              <p className="mt-4 text-base text-zinc-600">Start on the free plan. Upgrade when guests start talking.</p>
            </div>
            <div className="mx-auto mt-14 grid max-w-5xl gap-5 lg:grid-cols-3">
              {PLANS.map((p) => (
                <div key={p.name} className={`relative flex flex-col rounded-2xl p-7 ${p.featured ? 'bg-zinc-950 text-white shadow-pop' : 'bg-white shadow-card'}`}>
                  {p.featured && <span className="absolute right-5 top-5 rounded-full bg-white/10 px-2 py-0.5 text-[11px] font-medium text-white ring-1 ring-inset ring-white/20">Most popular</span>}
                  <h3 className={`text-sm font-semibold ${p.featured ? 'text-white' : 'text-zinc-950'}`}>{p.name}</h3>
                  <p className={`mt-1 text-sm ${p.featured ? 'text-zinc-400' : 'text-zinc-500'}`}>{p.blurb}</p>
                  <p className="mt-6 flex items-baseline gap-1">
                    <span className="text-4xl font-semibold tracking-tight">${p.price}</span>
                    <span className={`text-sm ${p.featured ? 'text-zinc-400' : 'text-zinc-500'}`}>/ month</span>
                  </p>
                  <ul className="mt-6 flex-1 space-y-2.5 text-sm">
                    {p.items.map((i) => (
                      <li key={i} className="flex items-center gap-2.5">
                        <Check className={`h-4 w-4 shrink-0 ${p.featured ? 'text-brand-300' : 'text-brand-600'}`} />
                        <span className={p.featured ? 'text-zinc-200' : 'text-zinc-700'}>{i}</span>
                      </li>
                    ))}
                  </ul>
                  <Link
                    href="/register"
                    className={`mt-8 inline-flex h-10 items-center justify-center rounded-lg text-sm font-semibold transition-colors ${
                      p.featured ? 'bg-white text-zinc-950 hover:bg-zinc-100' : 'bg-zinc-950 text-white hover:bg-zinc-800'
                    }`}
                  >
                    Get started
                  </Link>
                </div>
              ))}
            </div>
            <p className="mt-8 text-center text-sm text-zinc-500">
              Running more than five properties? <a href={SALES_HREF} className="font-medium text-zinc-900 underline decoration-zinc-300 underline-offset-4 hover:decoration-zinc-900">Talk to us about Enterprise</a>.
            </p>
          </div>
        </section>

        {/* CTA */}
        <section className="py-24">
          <div className="mx-auto max-w-6xl px-6">
            <div className="relative overflow-hidden rounded-3xl bg-zinc-950 px-8 py-16 text-center shadow-pop sm:px-16">
              <div className="absolute inset-0 bg-[radial-gradient(60%_80%_at_50%_0%,rgb(103_100_228/0.35),transparent)]" />
              <h2 className="relative text-3xl font-semibold tracking-tight text-white sm:text-4xl">Give every guest an instant answer.</h2>
              <p className="relative mx-auto mt-4 max-w-xl text-base text-zinc-400">Upload your documents, connect your rooms, and your concierge is live today.</p>
              <div className="relative mt-8 flex flex-wrap justify-center gap-3">
                <Link href="/register" className="inline-flex h-11 items-center gap-2 rounded-lg bg-white px-5 text-sm font-semibold text-zinc-950 transition-colors hover:bg-zinc-100">
                  Start free <ArrowRight className="h-4 w-4" />
                </Link>
                <Link href={`/guest/${DEMO_AGENT_ID}`} className="inline-flex h-11 items-center gap-2 rounded-lg px-5 text-sm font-semibold text-white ring-1 ring-inset ring-white/20 transition-colors hover:bg-white/10">
                  Try the demo
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-zinc-100">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-6 py-10 text-sm text-zinc-500 sm:flex-row">
          <div className="flex items-center gap-3">
            <Logo compact />
            <span>© {new Date().getFullYear()} Hospitality Agent Cloud</span>
          </div>
          <div className="flex gap-6">
            <Link href="/privacy" className="hover:text-zinc-900">Privacy</Link>
            <Link href="/terms" className="hover:text-zinc-900">Terms</Link>
            <Link href="/status" className="hover:text-zinc-900">Status</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
