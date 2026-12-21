"use client";

import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  Loader2,
  Mic,
  MicOff,
  Send,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { STARTER_PROMPTS } from "@/lib/constants";
import { formatTimestamp } from "@/lib/format";
import { useVoice } from "@/hooks/useVoice";
import type {
  ChatMessageItem,
  OrderPreview,
  PendingConfirmation,
  VoiceLang,
} from "@/lib/types";
import { MessageText } from "./MessageText";
import { OrderPreviewCard } from "./OrderPreviewCard";
import { ToolTracePanel } from "./ToolTracePanel";

interface ChatPanelProps {
  messages: ChatMessageItem[];
  isStreaming: boolean;
  pendingConfirmation: PendingConfirmation | null;
  latestPreview: OrderPreview | null;
  error: string | null;
  onSend: (text: string, opts?: { confirmAction?: boolean }) => void;
  onStop: () => void;
  onClearError: () => void;
  lastAssistantReplyKey: string | null;
}

export function ChatPanel({
  messages,
  isStreaming,
  pendingConfirmation,
  latestPreview,
  error,
  onSend,
  onStop,
  onClearError,
  lastAssistantReplyKey,
}: ChatPanelProps) {
  const [draft, setDraft] = useState("");
  const draftBeforeVoiceRef = useRef("");
  const scrollEndRef = useRef<HTMLDivElement | null>(null);
  const spokenKeyRef = useRef<string | null>(null);

  const voice = useVoice((transcript, isFinal) => {
    const prefix = draftBeforeVoiceRef.current;
    const joined = prefix ? `${prefix} ${transcript}` : transcript;
    setDraft(joined);
    if (isFinal) {
      draftBeforeVoiceRef.current = joined;
    }
  });

  // Auto-scroll when messages or streaming state update.
  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingConfirmation, isStreaming]);

  // Read aloud latest completed assistant reply when TTS toggle is enabled.
  useEffect(() => {
    if (!lastAssistantReplyKey || lastAssistantReplyKey === spokenKeyRef.current) {
      return;
    }
    const latest = [...messages].reverse().find((m) => m.role === "assistant" && !m.streaming);
    if (latest && latest.content) {
      spokenKeyRef.current = lastAssistantReplyKey;
      voice.speak(latest.content);
    }
  }, [lastAssistantReplyKey, messages, voice]);

  const handleSubmit = (event?: FormEvent) => {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || isStreaming) return;
    if (voice.isListening) {
      voice.stopListening();
    }
    setDraft("");
    draftBeforeVoiceRef.current = "";
    onSend(text);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSubmit();
    }
  };

  const handleMicToggle = () => {
    if (!voice.isListening) {
      draftBeforeVoiceRef.current = draft.trim();
    }
    voice.toggleListening();
  };

  const matchingPreview =
    latestPreview &&
    pendingConfirmation &&
    latestPreview.confirmation_id === pendingConfirmation.confirmation_id
      ? latestPreview
      : null;

  return (
    <section className="flex h-full min-h-[540px] flex-col overflow-hidden rounded-3xl border border-[var(--color-border-subtle)] bg-white shadow-[0_1px_3px_rgba(28,25,23,0.04)]">
      {/* Chat Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border-subtle)] px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-100 text-orange-600">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-extrabold text-stone-900">
              Genie Assistant
            </h2>
            <p className="text-[11px] text-stone-500">
              Streaming SSE · Live MCP tool trace · English &amp; Hinglish
            </p>
          </div>
        </div>

        {/* Voice Controls */}
        <div className="flex items-center gap-1.5">
          <div
            className="inline-flex rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-surface-muted)] p-0.5 text-[10px] font-bold"
            role="group"
            aria-label="Voice language"
          >
            {(["en-IN", "hi-IN"] as VoiceLang[]).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => voice.setVoiceLang(lang)}
                className={`rounded-md px-2 py-1 transition ${
                  voice.voiceLang === lang
                    ? "bg-white text-stone-900 shadow-xs"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                {lang}
              </button>
            ))}
          </div>

          <button
            type="button"
            disabled={!voice.ttsSupported}
            onClick={voice.toggleTts}
            title={
              voice.ttsSupported
                ? voice.ttsEnabled
                  ? "Disable read-aloud replies"
                  : "Enable read-aloud replies (TTS)"
                : "Speech synthesis not supported in this browser"
            }
            className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1.5 text-[11px] font-semibold transition disabled:cursor-not-allowed disabled:opacity-45 ${
              voice.ttsEnabled
                ? "border-orange-300 bg-orange-50 text-orange-700"
                : "border-[var(--color-border-subtle)] bg-white text-stone-500 hover:text-stone-800"
            }`}
          >
            {voice.ttsEnabled ? (
              <Volume2 className={`h-3.5 w-3.5 ${voice.isSpeaking ? "animate-pulse" : ""}`} />
            ) : (
              <VolumeX className="h-3.5 w-3.5" />
            )}
            <span className="hidden sm:inline">TTS</span>
          </button>
        </div>
      </div>

      {/* Message Feed */}
      <div className="nice-scroll flex-1 space-y-4 overflow-y-auto px-5 py-5">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center py-6 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-orange-50 text-orange-600">
              <Sparkles className="h-6 w-6" />
            </div>
            <h3 className="text-base font-extrabold text-stone-900">
              What are you craving today?
            </h3>
            <p className="mt-1 max-w-md text-xs leading-relaxed text-stone-500">
              Try asking in English or Hinglish. Genie searches real menus, checks
              your diet &amp; allergens, calculates all-in ₹ totals, and stops for
              explicit confirmation before placing any order.
            </p>

            <div className="mt-6 grid w-full max-w-xl gap-2.5 sm:grid-cols-2">
              {STARTER_PROMPTS.map((chip) => (
                <button
                  key={chip.text}
                  type="button"
                  disabled={isStreaming}
                  onClick={() => onSend(chip.text)}
                  className="group flex flex-col items-start rounded-2xl border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] px-3.5 py-3 text-left transition hover:border-orange-300 hover:bg-orange-50/60"
                >
                  <div className="mb-1 flex w-full items-center justify-between gap-2">
                    <span className="text-[10px] font-bold tracking-wide text-stone-400 uppercase group-hover:text-orange-600">
                      {chip.tag}
                    </span>
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[9px] font-bold ${
                        chip.lang === "HI"
                          ? "bg-amber-100 text-amber-800"
                          : "bg-stone-200/80 text-stone-600"
                      }`}
                    >
                      {chip.lang === "HI" ? "Hinglish" : "EN"}
                    </span>
                  </div>
                  <span className="text-xs font-semibold text-stone-800">
                    &ldquo;{chip.text}&rdquo;
                  </span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === "user";
            return (
              <div
                key={msg.id}
                className={`flex ${isUser ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[90%] sm:max-w-[82%] ${
                    isUser
                      ? "rounded-2xl rounded-br-md bg-stone-900 px-4 py-2.5 text-sm text-white shadow-xs"
                      : "w-full rounded-2xl rounded-bl-md border border-[var(--color-border-subtle)] bg-white px-4 py-3 shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
                  }`}
                >
                  {isUser ? (
                    <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
                  ) : (
                    <>
                      {msg.content ? (
                        <MessageText text={msg.content} />
                      ) : msg.streaming ? (
                        <div className="flex items-center gap-2 py-1 text-xs font-medium text-stone-500">
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-orange-500" />
                          <span>Genie is thinking &amp; calling MCP tools…</span>
                        </div>
                      ) : null}

                      <ToolTracePanel calls={msg.tool_calls} streaming={msg.streaming} />

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-stone-400">
                        <div className="flex flex-wrap items-center gap-2">
                          {msg.created_at && (
                            <span>{formatTimestamp(msg.created_at)}</span>
                          )}
                          {msg.telemetry?.latency_ms !== undefined && (
                            <span className="font-mono">
                              {(msg.telemetry.latency_ms / 1000).toFixed(1)}s
                            </span>
                          )}
                          {msg.telemetry?.model && (
                            <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[9px] text-stone-500">
                              {msg.telemetry.model}
                            </span>
                          )}
                        </div>
                        {voice.ttsSupported && msg.content && !msg.streaming && (
                          <button
                            type="button"
                            onClick={() => voice.speak(msg.content, true)}
                            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-semibold text-stone-400 transition hover:bg-stone-100 hover:text-orange-600"
                            title="Read this reply aloud"
                          >
                            <Volume2 className="h-3 w-3" />
                            Listen
                          </button>
                        )}
                      </div>
                    </>
                  )}
                </div>
              </div>
            );
          })
        )}

        {/* Inline Active Order Preview / Confirmation Card */}
        {pendingConfirmation && !isStreaming && (
          <div className="pt-1">
            <OrderPreviewCard
              pending={pendingConfirmation}
              preview={matchingPreview}
              disabled={isStreaming}
              onConfirm={(isSecondStep) =>
                onSend(
                  isSecondStep
                    ? `Yes, I confirm placing this high-value order for ₹${pendingConfirmation.total}.`
                    : "Yes, confirm and place the order.",
                  { confirmAction: true },
                )
              }
              onCancel={() => setDraft("Actually, please modify my order: ")}
            />
          </div>
        )}

        <div ref={scrollEndRef} />
      </div>

      {/* Inline Errors */}
      {(error || voice.voiceError) && (
        <div className="mx-5 mb-2 flex items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <span>{error ?? voice.voiceError}</span>
          <button
            type="button"
            onClick={() => {
              onClearError();
              voice.clearVoiceError();
            }}
            className="text-[11px] font-bold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Composer */}
      <form
        onSubmit={handleSubmit}
        className="border-t border-[var(--color-border-subtle)] bg-[var(--color-canvas)]/70 p-3.5"
      >
        {/* Quick compact starter chips while chatting */}
        {messages.length > 0 && !pendingConfirmation && (
          <div className="mb-2 flex gap-1.5 overflow-x-auto pb-1">
            {STARTER_PROMPTS.slice(0, 3).map((chip) => (
              <button
                key={chip.text}
                type="button"
                disabled={isStreaming}
                onClick={() => onSend(chip.text)}
                className="shrink-0 rounded-full border border-[var(--color-border-subtle)] bg-white px-2.5 py-1 text-[11px] font-medium text-stone-600 transition hover:border-orange-300 hover:text-orange-700 disabled:opacity-50"
              >
                {chip.text}
              </button>
            ))}
          </div>
        )}

        <div className="flex items-end gap-2 rounded-2xl border border-[var(--color-border-subtle)] bg-white p-2 shadow-xs focus-within:border-orange-400 focus-within:ring-2 focus-within:ring-orange-500/15">
          <button
            type="button"
            disabled={!voice.sttSupported || isStreaming}
            onClick={handleMicToggle}
            title={
              voice.sttSupported
                ? voice.isListening
                  ? `Stop listening (${voice.voiceLang})`
                  : `Speak into chat (${voice.voiceLang})`
                : "Speech recognition isn't supported in this browser"
            }
            aria-label={voice.isListening ? "Stop voice input" : "Start voice input"}
            className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition disabled:cursor-not-allowed disabled:opacity-40 ${
              voice.isListening
                ? "animate-pulse bg-rose-600 text-white"
                : "bg-[var(--color-surface-muted)] text-stone-600 hover:bg-orange-100 hover:text-orange-700"
            }`}
          >
            {voice.isListening ? (
              <MicOff className="h-4 w-4" />
            ) : (
              <Mic className="h-4 w-4" />
            )}
          </button>

          <textarea
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              voice.isListening
                ? `Listening in ${voice.voiceLang}…`
                : "Ask in English or Hinglish… (e.g. spicy veg under 300)"
            }
            disabled={isStreaming}
            className="max-h-28 min-h-[36px] flex-1 resize-none bg-transparent py-2 text-sm text-stone-900 placeholder:text-stone-400 outline-none"
          />

          {isStreaming ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop streaming"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-stone-800 text-white transition hover:bg-stone-950"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!draft.trim()}
              aria-label="Send message"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-orange-600 text-white shadow-xs transition hover:bg-orange-700 disabled:bg-stone-200 disabled:text-stone-400"
            >
              <Send className="h-4 w-4" />
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
