import { describe, expect, it } from 'vitest';
import {
  cleanTextForSpeech,
  formatVoiceUnavailableMessage,
  readAloudService,
  voiceLocaleForQuizLanguage,
} from '../readAloud';

describe('readAloud service', () => {
  it('maps quiz languages to expected TTS locales including en-IN for Roman scripts', () => {
    expect(voiceLocaleForQuizLanguage('en')).toBe('en-IN');
    expect(voiceLocaleForQuizLanguage('hi')).toBe('hi-IN');
    expect(voiceLocaleForQuizLanguage('te')).toBe('te-IN');
    expect(voiceLocaleForQuizLanguage('hinglish')).toBe('en-IN');
    expect(voiceLocaleForQuizLanguage('tenglish')).toBe('en-IN');
  });

  it('strips markdown formatting before TTS playback', () => {
    expect(cleanTextForSpeech('- **BP 140/90 or more** | Check urine')).toBe('BP 140/90 or more , Check urine');
  });

  it('returns clear unavailable message when speechSynthesis or matching voice is absent', async () => {
    const res = await readAloudService.speak({
      text: 'Any bleeding from the vagina during pregnancy.',
      lang: 'te-IN',
      languageLabel: 'Telugu',
    });
    expect(res.spoken).toBe(false);
    expect(res.available).toBe(false);
    expect(res.unavailableMessage).toBe(formatVoiceUnavailableMessage('Telugu'));
    expect(res.unavailableMessage).toBe('Voice not installed for Telugu – showing text');
  });
});
