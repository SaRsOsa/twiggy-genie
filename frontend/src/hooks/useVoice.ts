"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { TTS_STORAGE_KEY, VOICE_LANG_STORAGE_KEY } from "@/lib/constants";
import { stripMarkdownForSpeech } from "@/lib/format";
import type { VoiceLang } from "@/lib/types";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  readonly isFinal: boolean;
  readonly length: number;
  [index: number]: SpeechRecognitionAlternativeLike | undefined;
}

interface SpeechRecognitionResultListLike {
  readonly length: number;
  [index: number]: SpeechRecognitionResultLike | undefined;
}

interface SpeechRecognitionEventLike {
  readonly resultIndex: number;
  readonly results: SpeechRecognitionResultListLike;
}

interface SpeechRecognitionErrorEventLike {
  readonly error: string;
}

interface SpeechRecognitionInstance {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstance;

interface BrowserSpeechWindow extends Window {
  SpeechRecognition?: SpeechRecognitionCtor;
  webkitSpeechRecognition?: SpeechRecognitionCtor;
}

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as BrowserSpeechWindow;
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

function hasSpeechSynthesis(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

const noopSubscribe = () => () => {};
const voicePrefListeners = new Set<() => void>();

function subscribeVoicePrefs(listener: () => void): () => void {
  voicePrefListeners.add(listener);
  return () => {
    voicePrefListeners.delete(listener);
  };
}

function notifyVoicePrefs(): void {
  voicePrefListeners.forEach((fn) => fn());
}

function readVoiceLangSnapshot(): VoiceLang {
  if (typeof window === "undefined") return "en-IN";
  try {
    const saved = window.localStorage.getItem(VOICE_LANG_STORAGE_KEY);
    if (saved === "en-IN" || saved === "hi-IN") return saved;
  } catch {
    // Ignore storage access errors.
  }
  return "en-IN";
}

function readTtsEnabledSnapshot(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(TTS_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

export function useVoice(onTranscript: (text: string, isFinal: boolean) => void) {
  const sttSupported = useSyncExternalStore(
    noopSubscribe,
    () => getSpeechRecognitionCtor() !== null,
    () => false,
  );
  const ttsSupported = useSyncExternalStore(
    noopSubscribe,
    () => hasSpeechSynthesis(),
    () => false,
  );
  const voiceLang = useSyncExternalStore<VoiceLang>(
    subscribeVoicePrefs,
    readVoiceLangSnapshot,
    () => "en-IN",
  );
  const ttsEnabled = useSyncExternalStore<boolean>(
    subscribeVoicePrefs,
    readTtsEnabledSnapshot,
    () => false,
  );
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const onTranscriptRef = useRef(onTranscript);
  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  useEffect(() => {
    return () => {
      recognitionRef.current?.abort();
      if (hasSpeechSynthesis()) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const setVoiceLang = useCallback((lang: VoiceLang) => {
    try {
      window.localStorage.setItem(VOICE_LANG_STORAGE_KEY, lang);
    } catch {
      // Ignore.
    }
    notifyVoicePrefs();
  }, []);

  const toggleTts = useCallback(() => {
    const next = !readTtsEnabledSnapshot();
    if (!next && hasSpeechSynthesis()) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
    }
    try {
      window.localStorage.setItem(TTS_STORAGE_KEY, String(next));
    } catch {
      // Ignore.
    }
    notifyVoicePrefs();
  }, []);

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore if already stopped.
      }
    }
    setIsListening(false);
  }, []);

  const startListening = useCallback(() => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceError("Voice input isn't supported in this browser.");
      return;
    }

    setVoiceError(null);
    if (hasSpeechSynthesis()) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
    }

    recognitionRef.current?.abort();
    const recognition = new Ctor();
    recognition.lang = voiceLang;
    recognition.continuous = false;
    recognition.interimResults = true;

    recognition.onresult = (event: SpeechRecognitionEventLike) => {
      let interim = "";
      let finalText = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const phrase = result?.[0]?.transcript ?? "";
        if (!phrase) continue;
        if (result?.isFinal) {
          finalText += phrase;
        } else {
          interim += phrase;
        }
      }
      if (finalText.trim()) {
        onTranscriptRef.current(finalText.trim(), true);
      } else if (interim.trim()) {
        onTranscriptRef.current(interim.trim(), false);
      }
    };

    recognition.onerror = (event: SpeechRecognitionErrorEventLike) => {
      if (event.error === "aborted" || event.error === "no-speech") {
        setIsListening(false);
        return;
      }
      setVoiceError(
        event.error === "not-allowed"
          ? "Microphone permission denied. Allow mic access to dictate."
          : `Voice error: ${event.error}`,
      );
      setIsListening(false);
    };

    recognition.onend = () => {
      setIsListening(false);
    };

    recognitionRef.current = recognition;
    try {
      recognition.start();
      setIsListening(true);
    } catch {
      setVoiceError("Could not start microphone recognition.");
      setIsListening(false);
    }
  }, [voiceLang]);

  const toggleListening = useCallback(() => {
    if (isListening) {
      stopListening();
    } else {
      startListening();
    }
  }, [isListening, startListening, stopListening]);

  const speak = useCallback(
    (rawText: string, force = false) => {
      if (!hasSpeechSynthesis()) return;
      if (!force && !ttsEnabled) return;
      const cleaned = stripMarkdownForSpeech(rawText);
      if (!cleaned) return;

      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(cleaned);
      utterance.lang = voiceLang;
      utterance.rate = 1.02;

      const voices = window.speechSynthesis.getVoices();
      const preferred =
        voices.find((v) => v.lang.toLowerCase() === voiceLang.toLowerCase()) ??
        voices.find((v) =>
          v.lang.toLowerCase().startsWith(voiceLang.slice(0, 2).toLowerCase()),
        );
      if (preferred) {
        utterance.voice = preferred;
      }

      utterance.onstart = () => setIsSpeaking(true);
      utterance.onend = () => setIsSpeaking(false);
      utterance.onerror = () => setIsSpeaking(false);
      window.speechSynthesis.speak(utterance);
    },
    [ttsEnabled, voiceLang],
  );

  const stopSpeaking = useCallback(() => {
    if (!hasSpeechSynthesis()) return;
    window.speechSynthesis.cancel();
    setIsSpeaking(false);
  }, []);

  return {
    sttSupported,
    ttsSupported,
    isListening,
    isSpeaking,
    voiceError,
    voiceLang,
    ttsEnabled,
    setVoiceLang,
    toggleTts,
    toggleListening,
    stopListening,
    speak,
    stopSpeaking,
    clearVoiceError: () => setVoiceError(null),
  };
}
