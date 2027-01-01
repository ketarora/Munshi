"use client";

import { useCallback, useEffect, useRef, useState } from "react";

interface RecognitionAlt {
  transcript: string;
  confidence?: number;
}

interface RecognitionEventLike {
  results: { 0: { 0: RecognitionAlt; length: number; [index: number]: RecognitionAlt }; length: number };
}

interface RecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((event: RecognitionEventLike) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type RecognitionCtor = new () => RecognitionLike;

let cachedVoices: SpeechSynthesisVoice[] = [];

function refreshVoices(): SpeechSynthesisVoice[] {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return [];
  const voices = window.speechSynthesis.getVoices();
  if (voices.length) cachedVoices = voices;
  return cachedVoices;
}

/**
 * Pick the most natural voice the device has. Edge ships online "Natural"
 * voices (Swara/Hemant); Chrome ships "Google हिन्दी". Old local SAPI voices
 * sound robotic, so they rank lower.
 */
export function pickVoice(voices: SpeechSynthesisVoice[], lang = "hi-IN"): SpeechSynthesisVoice | null {
  if (!voices.length) return null;
  const base = lang.toLowerCase().split("-")[0];
  const scored = voices.map((voice) => {
    const vlang = (voice.lang || "").toLowerCase();
    const name = (voice.name || "").toLowerCase();
    let score = 0;
    if (vlang === lang.toLowerCase()) score += 5;
    else if (vlang.startsWith(base + "-") || vlang === base) score += 4;
    else if (base === "hi" && vlang.includes("in")) score += 2;
    else if (base === "en" && vlang.startsWith("en")) score += 1;
    else return { voice, score: -100 };
    if (/natural|neural/.test(name)) score += 8;
    if (/online/.test(name)) score += 3;
    if (/google/.test(name)) score += 4;
    if (/swara|hemant|kalpana|madhur|neerja|prabhat/.test(name)) score += 3;
    if (/espeak|festival|compact/.test(name)) score -= 6;
    if (voice.localService === false) score += 1;
    if (voice.default) score -= 1;
    return { voice, score };
  });
  scored.sort((a, b) => b.score - a.score);
  return scored[0]?.score > -50 ? scored[0].voice : null;
}

function splitForSpeech(text: string): string[] {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return [];
  const parts = clean.match(/[^.!?।]+[.!?।]?/g) ?? [clean];
  const chunks: string[] = [];
  for (const part of parts) {
    const piece = part.trim();
    if (!piece) continue;
    if (piece.length > 180) {
      // Long turn: break at commas so Chrome does not cut it off.
      let buffer = "";
      for (const bit of piece.split(/(?<=,)\s+/)) {
        if ((buffer + " " + bit).length > 180 && buffer) {
          chunks.push(buffer.trim());
          buffer = bit;
        } else {
          buffer = buffer ? `${buffer} ${bit}` : bit;
        }
      }
      if (buffer.trim()) chunks.push(buffer.trim());
    } else {
      chunks.push(piece);
    }
  }
  return chunks;
}

function enqueue(text: string, lang: string, enabled: boolean): void {
  if (!enabled || typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const synth = window.speechSynthesis;
  const voices = refreshVoices();
  const voice = pickVoice(voices, lang);
  for (const chunk of splitForSpeech(text)) {
    const utterance = new SpeechSynthesisUtterance(chunk);
    utterance.lang = voice?.lang || lang;
    if (voice) utterance.voice = voice;
    // Slightly slower than normal, warm pitch: easier for an elder parent.
    utterance.rate = 0.94;
    utterance.pitch = 1.02;
    utterance.volume = 1;
    synth.speak(utterance);
  }
}

export function speak(text: string, enabled = true, lang = "hi-IN"): void {
  if (!enabled || typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const synth = window.speechSynthesis;
  synth.cancel();
  if (!cachedVoices.length) {
    refreshVoices();
    // Some browsers fill the voice list asynchronously.
    if (!cachedVoices.length) {
      let spoken = false;
      const once = () => {
        if (spoken) return;
        spoken = true;
        synth.removeEventListener?.("voiceschanged", once);
        enqueue(text, lang, enabled);
      };
      synth.addEventListener?.("voiceschanged", once);
      window.setTimeout(once, 350);
      return;
    }
  }
  enqueue(text, lang, enabled);
}

export function stopSpeaking(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

export function useRecognition(onResult: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [supported, setSupported] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recognition = useRef<RecognitionLike | null>(null);
  const callback = useRef(onResult);

  useEffect(() => {
    callback.current = onResult;
  }, [onResult]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const ctor = (window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor })
      .SpeechRecognition ??
      (window as unknown as { webkitSpeechRecognition?: RecognitionCtor }).webkitSpeechRecognition;
    if (!ctor) {
      setSupported(false);
      return;
    }
    const instance = new ctor();
    // hi-IN recognises Hindi, Hinglish and common English words in one model.
    instance.lang = "hi-IN";
    instance.interimResults = false;
    instance.continuous = false;
    instance.maxAlternatives = 3;
    instance.onresult = (event) => {
      const alternatives = event.results?.[0];
      if (!alternatives) return;
      let best = alternatives[0]?.transcript ?? "";
      let bestScore = alternatives[0]?.confidence ?? 0;
      for (let i = 1; i < (alternatives.length ?? 0); i += 1) {
        const alt = alternatives[i];
        const score = alt?.confidence ?? 0;
        if (alt?.transcript && score > bestScore) {
          best = alt.transcript;
          bestScore = score;
        }
      }
      if (best.trim()) callback.current(best.trim());
    };
    instance.onend = () => setListening(false);
    instance.onerror = () => {
      setListening(false);
      setError("Mic nahi chal raha — type karke bhejiye.");
    };
    recognition.current = instance;
    setSupported(true);
    return () => {
      instance.onend = null;
      instance.onresult = null;
      instance.onerror = null;
      instance.abort();
      recognition.current = null;
    };
  }, []);

  const start = useCallback(() => {
    setError(null);
    if (!recognition.current) {
      setError("Is browser mein speech recognition nahi hai. Chrome par kholiye.");
      return;
    }
    try {
      recognition.current.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  }, []);

  const stop = useCallback(() => {
    recognition.current?.stop();
    setListening(false);
  }, []);

  return { listening, supported, error, start, stop };
}
