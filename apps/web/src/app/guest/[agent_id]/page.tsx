'use client';
import React, { useState, useRef, useEffect } from 'react';
import { Mic, Send, Radio, MessageSquare } from 'lucide-react';
import { useParams } from 'next/navigation';
import { API_BASE } from '@/lib/api';
import { VoiceOrb } from '../../../components/ui/voice-orb';

const WELCOME_GREETINGS: Record<string, string> = {
  English: 'Hi! I’m your digital concierge. Ask me anything about your stay — dining, amenities, timings, bookings or requests.',
  Malayalam: 'സ്വാഗതം! ഞാൻ നിങ്ങളുടെ ഡിജിറ്റൽ കൺസിയർജ് അസിസ്റ്റന്റ് ആണ്.',
  Hindi: 'स्वागत है! मैं आपका डिजिटल कंसीयर्ज सहायक हूँ।',
  Tamil: 'நல்வரவு! நான் உங்கள் டிஜிட்டல் உதவியாளர்.',
  Telugu: 'స్వాగతం! నేను మీ డిజిటల్ అసిస్టెంట్‌ని.',
  Kannada: 'ಸುಸ್ವಾಗತ! ನಾನು ನಿಮ್ಮ ಡಿಜಿಟಲ್ ಸಹಾಯಕ.'
};

const THINKING_TEXTS: Record<string, string> = {
  English: 'Concierge is typing…',
  Malayalam: 'ഹോസ്റ്റൽ AI ചിന്തിക്കുന്നു...',
  Hindi: 'हॉस्टल AI सोच रहा है...',
  Tamil: 'ஹாஸ்டல் AI யோசிக்கிறது...',
  Telugu: 'హాస్టల్ AI ఆలోచిస్తోంది...',
  Kannada: 'ಹಾಸ್ಟೆಲ್ AI ಯೋಚಿಸುತ್ತಿದೆ...'
};

const VOICE_STATUS_TEXTS: Record<string, { idle: string; listening: string; thinking: string; speaking: string }> = {
  English: {
    idle: 'Tap the microphone and start speaking',
    listening: 'Listening…',
    thinking: 'Thinking…',
    speaking: 'Speaking…'
  },
  Malayalam: {
    idle: 'ഓർബ് ടാപ്പ് ചെയ്ത് ഹോസ്റ്റൽ AI-യോട് സംസാരിക്കുക',
    listening: 'ശ്രദ്ധിക്കുന്നു...',
    thinking: 'ഹോസ്റ്റൽ AI ചിന്തിക്കുന്നു...',
    speaking: 'മറുപടി നൽകുന്നു...'
  },
  Hindi: {
    idle: 'ऑर्ब टैप करें और हॉस्टल AI से बात करें',
    listening: 'सुन रहा है...',
    thinking: 'हॉस्टल AI सोच रहा है...',
    speaking: 'उत्तर दे रहा है...'
  },
  Tamil: {
    idle: 'ஆர்பைத் தட்டி ஹாஸ்டல் AI-யிடம் பேசவும்',
    listening: 'கேட்கிறது...',
    thinking: 'ஹாஸ்டல் AI யோசிக்கிறது...',
    speaking: 'பதிலளிக்கிறது...'
  },
  Telugu: {
    idle: 'ఆర్బ్‌ని నొక్కి హాస్టల్ AIతో మాట్లాడండి',
    listening: 'వింటోంది...',
    thinking: 'హాస్టల్ AI ఆలోచిస్తోంది...',
    speaking: 'సమాధానం ఇస్తోంది...'
  },
  Kannada: {
    idle: 'ಆರ್ಬ್ ತಟ್ಟಿ ಹಾಸ್ಟೆಲ್ AI ಜೊತೆ ಮಾತನಾಡಿ',
    listening: 'ಕೇಳಿಸಿಕೊಳ್ಳುತ್ತಿದೆ...',
    thinking: 'ಹಾಸ್ಟೆಲ್ AI ಯೋಚಿಸುತ್ತಿದೆ...',
    speaking: 'ಉತ್ತರಿಸುತ್ತಿದೆ...'
  }
};

// Suggestions are sent as-is; the agent replies in the guest's selected language.
const SUGGESTIONS = [
  'What time is check-in and check-out?',
  'What are the breakfast hours?',
  'Is the pool open today?',
  'I’d like to book a room',
  'Can I get a late checkout?',
  'What’s happening at the hotel today?',
];

const PLACEHOLDERS: Record<string, string> = {
  English: 'Ask about your stay…',
  Malayalam: 'നിങ്ങളുടെ താമസത്തെക്കുറിച്ച് ചോദിക്കൂ…',
  Hindi: 'अपने ठहरने के बारे में पूछें…',
  Tamil: 'உங்கள் தங்குதல் பற்றி கேளுங்கள்…',
  Telugu: 'మీ బస గురించి అడగండి…',
  Kannada: 'ನಿಮ್ಮ ವಾಸ್ತವ್ಯದ ಬಗ್ಗೆ ಕೇಳಿ…',
};

const LANGUAGES = ['English', 'Hindi', 'Malayalam', 'Tamil', 'Telugu', 'Kannada'];

const FRIENDLY_ERROR = 'Sorry — I couldn’t reach the concierge just now. Please try again in a moment, or contact the front desk.';

export default function GuestConciergePage() {
  // Next 15 passes route params to pages as a Promise; the hook reads them synchronously.
  const params = useParams<{ agent_id: string }>();
  const agentId = params?.agent_id || '';
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [guestToken, setGuestToken] = useState<string | null>(null);
  const [mode, setMode] = useState<'chat' | 'voice'>('chat');
  const [voiceState, setVoiceState] = useState<'idle' | 'listening' | 'thinking' | 'speaking'>('idle');
  const [language, setLanguage] = useState('English');
  const languageRef = useRef('English');

  const [messages, setMessages] = useState<{ sender: string; text: string; sources?: string[] }[]>([
    { sender: 'agent', text: WELCOME_GREETINGS.English }
  ]);
  const [propertyTitle, setPropertyTitle] = useState('AI Concierge Assistant');
  const [inputText, setInputText] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, isLoading]);

  // Restore guest session from sessionStorage
  useEffect(() => {
    if (typeof window !== 'undefined' && agentId) {
      const savedConv = sessionStorage.getItem(`guest_conv_${agentId}`);
      const savedToken = sessionStorage.getItem(`guest_token_${agentId}`);
      if (savedConv) setConversationId(savedConv);
      if (savedToken) setGuestToken(savedToken);
    }
  }, [agentId]);

  // Load public agent details
  useEffect(() => {
    async function loadAgentDetails() {
      if (!agentId) return;
      try {
        const res = await fetch(`${API_BASE}/api/v1/public/agents/${agentId}`);
        if (res.ok) {
          const data = await res.json();
          setPropertyTitle(data.display_name || data.name || 'AI Concierge');
          if (data.greeting) {
            setMessages([{ sender: 'agent', text: data.greeting }]);
          }
        }
      } catch (err) {
        console.warn("Public agent info lookup failed:", err);
      }
    }
    loadAgentDetails();
  }, [agentId]);

  // Real-Time Server-Sent Events (SSE) Stream Listener for Resident Chat
  React.useEffect(() => {
    try {
      const eventSource = new EventSource(`${API_BASE}/api/v1/live-updates/events?agent_id=${agentId}`);
      eventSource.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === 'LIVE_UPDATE_CHANGED') {
            setStatusNotice(data.title || 'New update from the hotel');
            setTimeout(() => setStatusNotice(null), 6000);
          }
        } catch (e) {
          console.warn('SSE parse error:', e);
        }
      };
      return () => eventSource.close();
    } catch (e) {
      console.warn('SSE stream fallback:', e);
    }
  }, [agentId]);

  const getLanguageTag = (lang: string) => {
    switch (lang) {
      case 'Malayalam': return 'ml-IN';
      case 'Hindi': return 'hi-IN';
      case 'Tamil': return 'ta-IN';
      case 'Telugu': return 'te-IN';
      case 'Kannada': return 'kn-IN';
      default: return 'en-US';
    }
  };

  const getApiEndpoint = () => {
    return `${API_BASE}/api/v1/agents/${agentId}/chat`;
  };

  const sendVoiceMessage = async (queryText: string): Promise<string | null> => {
    const activeLang = languageRef.current || language;
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (guestToken) {
        headers['x-guest-token'] = guestToken;
      }
      const res = await fetch(getApiEndpoint(), {
        method: 'POST',
        headers: headers,
        body: JSON.stringify({
          message: activeLang !== 'English' ? `[Language: ${activeLang}] ${queryText}` : queryText,
          channel: 'voice_session',
          language: activeLang,
          conversation_id: conversationId || undefined,
          guest_token: guestToken || undefined
        })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        console.warn('Concierge request failed', res.status, data.detail || data.error);
        setMessages(prev => [...prev, { sender: 'user', text: queryText }, { sender: 'agent', text: FRIENDLY_ERROR }]);
        return FRIENDLY_ERROR;
      }
      if (data.conversation_id) {
        setConversationId(data.conversation_id);
        if (typeof sessionStorage !== 'undefined') {
          sessionStorage.setItem(`guest_conv_${agentId}`, data.conversation_id);
        }
      }
      if (data.guest_token) {
        setGuestToken(data.guest_token);
        if (typeof sessionStorage !== 'undefined') {
          sessionStorage.setItem(`guest_token_${agentId}`, data.guest_token);
        }
      }
      setMessages(prev => [...prev, { sender: 'user', text: queryText }, { sender: 'agent', text: data.response || 'Message received.', sources: Array.isArray(data.sources) ? data.sources : [] }]);
      return data.response;
    } catch (e: any) {
      console.error("Voice execution error:", e);
      const errMsg = FRIENDLY_ERROR;
      setMessages(prev => [...prev, { sender: 'user', text: queryText }, { sender: 'agent', text: errMsg }]);
      return errMsg;
    }
  };

  const speakResponse = async (text: string) => {
    const activeLang = languageRef.current || language;
    setVoiceState('speaking');
    try {
      // The token state may not have updated yet right after the first reply; sessionStorage has it.
      const token = (typeof sessionStorage !== 'undefined' && sessionStorage.getItem(`guest_token_${agentId}`)) || guestToken;
      if (!token) {
        fallbackBrowserSpeech(text, activeLang);
        return;
      }
      const res = await fetch(`${API_BASE}/api/v1/voice/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
        body: JSON.stringify({ text, language: activeLang })
      });
      if (!res.ok) {
        fallbackBrowserSpeech(text, activeLang);
        return;
      }
      const data = await res.json();
      if (data && data.audio_base64) {
        const mimeType = data.format || 'audio/mp3';
        const audio = new Audio(`data:${mimeType};base64,${data.audio_base64}`);
        audio.onended = () => setVoiceState('idle');
        audio.onerror = () => fallbackBrowserSpeech(text, activeLang);
        try {
          const playPromise = audio.play();
          if (playPromise !== undefined) {
            await playPromise;
          }
        } catch (playErr) {
          console.warn('Audio play promise blocked:', playErr);
          fallbackBrowserSpeech(text, activeLang);
        }
      } else {
        fallbackBrowserSpeech(text, activeLang);
      }
    } catch (e) {
      fallbackBrowserSpeech(text, activeLang);
    }
  };

  const loadBrowserVoices = (): Promise<SpeechSynthesisVoice[]> => {
    // Chrome fills the voice list asynchronously: the first getVoices() call is often empty.
    const voices = window.speechSynthesis.getVoices();
    if (voices.length > 0) return Promise.resolve(voices);
    return new Promise(resolve => {
      const done = () => resolve(window.speechSynthesis.getVoices());
      window.speechSynthesis.addEventListener('voiceschanged', done, { once: true });
      setTimeout(done, 1000);
    });
  };

  const fallbackBrowserSpeech = async (text: string, lang: string) => {
    setVoiceState('speaking');
    // Safety net only: reset the orb if the browser never reports the end of speech.
    // Sized to the text (about 12 characters per second) instead of a fixed 4.5 s.
    const timer = setTimeout(() => setVoiceState('idle'), Math.max(5000, (text.length / 12) * 1000 + 3000));

    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      clearTimeout(timer);
      setVoiceState('idle');
      return;
    }
    {
      try {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        const tag = getLanguageTag(lang);
        utterance.lang = tag;

        const voices = await loadBrowserVoices();
        const matchingVoice = voices.find(v => v.lang.toLowerCase().startsWith(tag.split('-')[0].toLowerCase()));
        if (matchingVoice) {
          utterance.voice = matchingVoice;
        } else if (lang !== 'English') {
          setVoiceError(`This browser has no ${lang} voice, so the reply is shown as text.`);
          clearTimeout(timer);
          setVoiceState('idle');
          return;
        }

        utterance.onend = () => {
          clearTimeout(timer);
          setVoiceState('idle');
        };
        utterance.onerror = () => {
          clearTimeout(timer);
          setVoiceState('idle');
        };
        window.speechSynthesis.speak(utterance);
      } catch (err) {
        console.warn('SpeechSynthesis error:', err);
      }
    }
  };

  const startVoiceInput = () => {
    const activeLang = languageRef.current || language;

    // Gesture unlock audio playback context
    try {
      const unlockAudio = new Audio('data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=');
      unlockAudio.play().catch(() => {});
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.resume();
      }
    } catch (e) {}

    if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
      setVoiceError('Voice input isn’t supported in this browser. Try Chrome or Edge, or switch to chat.');
      return;
    }
    setVoiceError(null);

    try {
      const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      const recognition = new SpeechRecognition();
      recognition.lang = getLanguageTag(activeLang);
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      setVoiceState('listening');

      recognition.onresult = async (event: any) => {
        const transcript = event.results[0][0].transcript;
        setVoiceState('thinking');
        const reply = await sendVoiceMessage(transcript);
        if (reply) {
          speakResponse(reply);
        } else {
          setVoiceState('idle');
        }
      };

      recognition.onerror = (event: any) => {
        setVoiceState('idle');
        setVoiceError(
          event?.error === 'not-allowed' || event?.error === 'service-not-allowed'
            ? 'Microphone access was blocked. Allow it in your browser settings and try again.'
            : event?.error === 'no-speech'
            ? 'I didn’t catch that. Tap the microphone and try again.'
            : 'Voice input stopped unexpectedly. Please try again.'
        );
      };

      recognition.onend = () => {
        if (voiceState === 'listening') {
          setVoiceState('idle');
        }
      };

      recognition.start();
    } catch (e) {
      setVoiceState('idle');
      setVoiceError('Voice input couldn’t start. Please try again or switch to chat.');
    }
  };

  const handleSendMessage = async (customMsg?: string) => {
    const activeLang = languageRef.current || language;
    const msgToSend = customMsg || inputText;
    if (!msgToSend.trim() || isLoading) return;

    setInputText('');
    setMessages(prev => [...prev, { sender: 'user', text: msgToSend }]);
    setIsLoading(true);

    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (guestToken) {
        headers['x-guest-token'] = guestToken;
      }
      const res = await fetch(getApiEndpoint(), {
        method: 'POST',
        headers: headers,
        body: JSON.stringify({
          message: activeLang !== 'English' ? `[Language: ${activeLang}] ${msgToSend}` : msgToSend,
          channel: 'web_widget',
          language: activeLang,
          conversation_id: conversationId || undefined,
          guest_token: guestToken || undefined
        })
      });

      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        if (data.conversation_id) {
          setConversationId(data.conversation_id);
          if (typeof sessionStorage !== 'undefined') {
            sessionStorage.setItem(`guest_conv_${agentId}`, data.conversation_id);
          }
        }
        if (data.guest_token) {
          setGuestToken(data.guest_token);
          if (typeof sessionStorage !== 'undefined') {
            sessionStorage.setItem(`guest_token_${agentId}`, data.guest_token);
          }
        }
        setMessages(prev => [...prev, { sender: 'agent', text: data.response || 'Message received.', sources: Array.isArray(data.sources) ? data.sources : [] }]);
      } else {
        console.warn('Concierge request failed', res.status, data.detail || data.error);
        setMessages(prev => [...prev, { sender: 'agent', text: FRIENDLY_ERROR }]);
      }
    } catch (err: any) {
      console.warn('Concierge network error', err);
      setMessages(prev => [...prev, { sender: 'agent', text: FRIENDLY_ERROR }]);
    } finally {
      setIsLoading(false);
    }
  };

  const currentPlaceholder = PLACEHOLDERS[language] || PLACEHOLDERS.English;
  const onlyGreeting = messages.length <= 1;

  const changeLanguage = (newLang: string) => {
    languageRef.current = newLang;
    setLanguage(newLang);
    setMessages((prev) => {
      const newGreeting = WELCOME_GREETINGS[newLang] || WELCOME_GREETINGS.English;
      if (prev.length === 0) return [{ sender: 'agent', text: newGreeting }];
      if (prev.length === 1 && prev[0].sender === 'agent') return [{ sender: 'agent', text: newGreeting }];
      return prev;
    });
  };

  const initials = propertyTitle
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="flex h-[100dvh] flex-col bg-zinc-50">
      {/* Header */}
      <header className="z-20 border-b border-zinc-200/70 bg-white/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-3xl items-center gap-3 px-4">
          <div className="relative">
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-zinc-950 text-xs font-semibold text-white shadow-inner-top">{initials || 'AI'}</div>
            <span className="absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full border-2 border-white bg-emerald-500" />
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-sm font-semibold text-zinc-950">{propertyTitle}</h1>
            <p className="text-xs text-zinc-500">Typically replies instantly</p>
          </div>

          <label className="sr-only" htmlFor="guest-language">Language</label>
          <select
            id="guest-language"
            value={language}
            onChange={(e) => changeLanguage(e.target.value)}
            className="h-8 cursor-pointer rounded-lg border border-zinc-200 bg-white px-2 text-xs font-medium text-zinc-700 shadow-2xs focus:border-brand-500 focus:outline-none"
          >
            {LANGUAGES.map((lang) => (
              <option key={lang} value={lang}>{lang}</option>
            ))}
          </select>

          <div className="flex rounded-lg bg-zinc-100 p-0.5 text-xs font-medium" role="tablist" aria-label="Mode">
            {(['chat', 'voice'] as const).map((m) => (
              <button
                key={m}
                role="tab"
                aria-selected={mode === m}
                onClick={() => setMode(m)}
                className={`flex items-center gap-1 rounded-md px-2.5 py-1.5 transition-all ${mode === m ? 'bg-white text-zinc-950 shadow-card' : 'text-zinc-500 hover:text-zinc-800'}`}
              >
                {m === 'chat' ? <MessageSquare className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
                <span className="hidden sm:inline">{m === 'chat' ? 'Chat' : 'Voice'}</span>
              </button>
            ))}
          </div>
        </div>
        {statusNotice && (
          <div className="animate-fade-in border-t border-brand-100 bg-brand-50 px-4 py-2 text-center text-xs font-medium text-brand-800" role="status">
            <Radio className="mr-1.5 inline h-3.5 w-3.5" /> {statusNotice}
          </div>
        )}
      </header>

      {mode === 'voice' ? (
        <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col items-center overflow-hidden px-4">
          <div className="flex flex-1 flex-col items-center justify-center gap-6 py-8">
            <VoiceOrb state={voiceState} onToggleRecord={startVoiceInput} />
            <div className="text-center" aria-live="polite">
              <p className="text-base font-semibold text-zinc-950">{(VOICE_STATUS_TEXTS[language] || VOICE_STATUS_TEXTS.English)[voiceState]}</p>
              {voiceError ? (
                <p className="mt-1.5 max-w-sm text-sm text-rose-600">{voiceError}</p>
              ) : (
                <p className="mt-1.5 max-w-sm text-sm text-zinc-500">Speak in {language}. The concierge will answer out loud.</p>
              )}
            </div>
          </div>
          {messages.length > 1 && (
            <div className="mb-4 max-h-[30vh] w-full space-y-2 overflow-y-auto rounded-2xl bg-white p-4 shadow-card">
              {messages.slice(1).map((m, idx) => (
                <div key={idx} className={`flex ${m.sender === 'user' ? 'justify-end' : 'justify-start'}`}>
                  <div className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm ${m.sender === 'user' ? 'rounded-br-md bg-zinc-950 text-white' : 'rounded-bl-md bg-zinc-100 text-zinc-800'}`}>{m.text}</div>
                </div>
              ))}
            </div>
          )}
        </main>
      ) : (
        <>
          <main className="flex-1 overflow-y-auto" aria-live="polite">
            <div className="mx-auto max-w-3xl space-y-4 px-4 py-6">
              {messages.map((m, idx) =>
                m.sender === 'user' ? (
                  <div key={idx} className="flex animate-fade-up justify-end">
                    <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-zinc-950 px-4 py-2.5 text-[15px] leading-relaxed text-white shadow-xs">{m.text}</div>
                  </div>
                ) : (
                  <div key={idx} className="flex animate-fade-up items-end gap-2.5">
                    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zinc-950 text-[10px] font-semibold text-white">{initials || 'AI'}</div>
                    <div className="max-w-[80%]">
                      <div className="whitespace-pre-wrap rounded-2xl rounded-bl-md bg-white px-4 py-2.5 text-[15px] leading-relaxed text-zinc-800 shadow-card">{m.text}</div>
                      {m.sources && m.sources.length > 0 && (
                        <p className="mt-1 px-1 text-[11px] text-zinc-400">Source: {m.sources.slice(0, 3).join(' · ')}</p>
                      )}
                    </div>
                  </div>
                )
              )}

              {isLoading && (
                <div className="flex items-end gap-2.5" aria-label={THINKING_TEXTS[language] || THINKING_TEXTS.English}>
                  <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zinc-950 text-[10px] font-semibold text-white">{initials || 'AI'}</div>
                  <div className="flex items-center gap-1 rounded-2xl rounded-bl-md bg-white px-4 py-3.5 shadow-card">
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-400 [animation-delay:-0.3s]" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-400 [animation-delay:-0.15s]" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-zinc-400" />
                  </div>
                </div>
              )}

              {onlyGreeting && !isLoading && (
                <div className="grid gap-2 pt-2 sm:grid-cols-2">
                  {SUGGESTIONS.map((q) => (
                    <button
                      key={q}
                      onClick={() => handleSendMessage(q)}
                      className="rounded-xl bg-white px-4 py-3 text-left text-sm text-zinc-700 shadow-card transition-all hover:-translate-y-px hover:text-zinc-950 hover:shadow-card-hover"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              )}
              <div ref={endRef} />
            </div>
          </main>

          <footer className="border-t border-zinc-200/70 bg-white/80 backdrop-blur-xl">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSendMessage();
              }}
              className="mx-auto flex max-w-3xl items-center gap-2 px-4 py-3"
            >
              <label htmlFor="guest-message" className="sr-only">Message</label>
              <input
                id="guest-message"
                type="text"
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                placeholder={currentPlaceholder}
                autoComplete="off"
                maxLength={2000}
                className="yc-input h-11 flex-1 rounded-xl text-[15px]"
              />
              <button
                type="submit"
                disabled={isLoading || !inputText.trim()}
                aria-label="Send message"
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-zinc-950 text-white shadow-xs shadow-inner-top transition-all hover:bg-zinc-800 active:scale-95 disabled:bg-zinc-200 disabled:text-zinc-400"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>
            <p className="pb-3 text-center text-[11px] text-zinc-400">AI concierge · answers are based on the hotel’s information</p>
          </footer>
        </>
      )}
    </div>
  );
}
