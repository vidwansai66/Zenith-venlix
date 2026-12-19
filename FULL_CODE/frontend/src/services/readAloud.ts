import { Capacitor, registerPlugin } from '@capacitor/core';
import type { QuizLanguage } from '../features/quiz/quizEngine';

export interface ReadAloudAvailabilityResult {
  available: boolean;
  lang: string;
}

export interface ReadAloudSpeakResult {
  spoken: boolean;
  available: boolean;
  lang: string;
  unavailableMessage?: string;
}

interface NativeReadAloudPlugin {
  speak(options: { text: string; lang: string }): Promise<{ spoken: boolean; available: boolean; lang: string }>;
  stop(): Promise<{ stopped: boolean }>;
  isLanguageAvailable(options: { lang: string }): Promise<{ available: boolean; lang: string }>;
}

const NativeReadAloud = registerPlugin<NativeReadAloudPlugin>('ReadAloud');

const LANGUAGE_DISPLAY_NAMES: Record<string, string> = {
  en: 'English',
  'en-IN': 'English (India)',
  hi: 'Hindi',
  'hi-IN': 'Hindi',
  hinglish: 'Hinglish (en-IN)',
  te: 'Telugu',
  'te-IN': 'Telugu',
  tenglish: 'Tenglish (en-IN)',
};

export function voiceLocaleForQuizLanguage(lang: QuizLanguage | 'en' | 'hi' | 'te'): string {
  switch (lang) {
    case 'hi':
      return 'hi-IN';
    case 'te':
      return 'te-IN';
    case 'hinglish':
    case 'tenglish':
    case 'en':
    default:
      // Indian-English TTS reads Roman Hindi/Telugu far better than hi-IN/te-IN script voices.
      return 'en-IN';
  }
}

export function cleanTextForSpeech(raw: string): string {
  return String(raw ?? '')
    .replace(/\*\*/g, '')
    .replace(/__/g, '')
    .replace(/\|/g, ', ')
    .replace(/^[-*]\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
}

export function formatVoiceUnavailableMessage(languageLabel: string): string {
  return `Voice not installed for ${languageLabel} – showing text`;
}

function getWebSpeechSynthesis(): SpeechSynthesis | null {
  try {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window && window.speechSynthesis) {
      return window.speechSynthesis;
    }
  } catch {
    return null;
  }
  return null;
}

function checkWebVoiceAvailable(synth: SpeechSynthesis, langTag: string): boolean {
  try {
    const voices = typeof synth.getVoices === 'function' ? synth.getVoices() : [];
    if (!voices || voices.length === 0) {
      // Browser may report an empty voice list before async voiceschanged; treat as unavailable cleanly if no match when populated.
      return true;
    }
    const targetPrefix = langTag.toLowerCase().split('-')[0];
    return voices.some((v) => String(v.lang ?? '').toLowerCase().startsWith(targetPrefix));
  } catch {
    return false;
  }
}

export const readAloudService = {
  async isLanguageAvailable(options: { lang: string }): Promise<ReadAloudAvailabilityResult> {
    const lang = options.lang || 'en-IN';
    if (Capacitor.isNativePlatform()) {
      try {
        return await NativeReadAloud.isLanguageAvailable({ lang });
      } catch {
        return { available: false, lang };
      }
    }
    const synth = getWebSpeechSynthesis();
    if (!synth) {
      return { available: false, lang };
    }
    return { available: checkWebVoiceAvailable(synth, lang), lang };
  },

  async speak(options: {
    text: string;
    lang: string;
    languageLabel?: string;
  }): Promise<ReadAloudSpeakResult> {
    const clean = cleanTextForSpeech(options.text);
    const lang = options.lang || 'en-IN';
    const label = options.languageLabel || LANGUAGE_DISPLAY_NAMES[lang] || lang;

    if (!clean) {
      return { spoken: false, available: true, lang };
    }

    const avail = await this.isLanguageAvailable({ lang });
    if (!avail.available) {
      return {
        spoken: false,
        available: false,
        lang,
        unavailableMessage: formatVoiceUnavailableMessage(label),
      };
    }

    if (Capacitor.isNativePlatform()) {
      try {
        const res = await NativeReadAloud.speak({ text: clean, lang });
        if (!res.available) {
          return {
            spoken: false,
            available: false,
            lang: res.lang || lang,
            unavailableMessage: formatVoiceUnavailableMessage(label),
          };
        }
        return res;
      } catch {
        return {
          spoken: false,
          available: false,
          lang,
          unavailableMessage: formatVoiceUnavailableMessage(label),
        };
      }
    }

    const synth = getWebSpeechSynthesis();
    if (!synth || typeof SpeechSynthesisUtterance === 'undefined') {
      return {
        spoken: false,
        available: false,
        lang,
        unavailableMessage: formatVoiceUnavailableMessage(label),
      };
    }
    try {
      synth.cancel();
      const utterance = new SpeechSynthesisUtterance(clean);
      utterance.lang = lang;
      synth.speak(utterance);
      return { spoken: true, available: true, lang };
    } catch {
      return {
        spoken: false,
        available: false,
        lang,
        unavailableMessage: formatVoiceUnavailableMessage(label),
      };
    }
  },

  async stop(): Promise<void> {
    if (Capacitor.isNativePlatform()) {
      try {
        await NativeReadAloud.stop();
      } catch {
        // Ignore stop errors
      }
      return;
    }
    const synth = getWebSpeechSynthesis();
    try {
      synth?.cancel();
    } catch {
      // Ignore stop errors
    }
  },
};
