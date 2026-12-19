import { describe, expect, it } from 'vitest';
import {
  computeQuizStreak,
  computeSupervisorSummary,
  DAILY_QUIZ_SIZE,
  defaultQuizLanguageForUi,
  getAllQuizItems,
  getLocalizedQuizContent,
  QuizItem,
  QuizLanguage,
  QuizProgressState,
  selectDailyQuizSet,
  updateLeitnerBox,
} from '../quizEngine';
import {
  loadQuizProgress,
  recordQuizAnswer,
  resetQuizProgress,
  saveQuizProgress,
} from '../quizStore';

const TODAY = '2026-10-26';

describe('quizEngine', () => {
  it('applies Leitner intervals: wrong -> box 1 (+1d), right 1->2 (+3d), 2->3 (+7d), 3->3 (+7d)', () => {
    const b1Right = updateLeitnerBox(undefined, true, TODAY);
    expect(b1Right.box).toBe(2);
    expect(b1Right.dueDate).toBe('2026-10-29');

    const b2Right = updateLeitnerBox(b1Right, true, '2026-10-29');
    expect(b2Right.box).toBe(3);
    expect(b2Right.dueDate).toBe('2026-11-05');

    const b3Right = updateLeitnerBox(b2Right, true, '2026-11-05');
    expect(b3Right.box).toBe(3);
    expect(b3Right.dueDate).toBe('2026-11-12');

    const b3Wrong = updateLeitnerBox(b3Right, false, '2026-11-12');
    expect(b3Wrong.box).toBe(1);
    expect(b3Wrong.dueDate).toBe('2026-11-13');
  });

  it('selects a deterministic daily set of 5 items for a given date and prefers today visit topics', () => {
    const allItems = getAllQuizItems();
    const emptyProgress: QuizProgressState = { boxes: {}, answers: [] };
    const ncdVisits = [{ due_item: 'BP-followup' }, { due_item: 'Sugar-followup' }];

    const run1 = selectDailyQuizSet(allItems, emptyProgress, TODAY, ncdVisits, DAILY_QUIZ_SIZE);
    const run2 = selectDailyQuizSet(allItems, emptyProgress, TODAY, ncdVisits, DAILY_QUIZ_SIZE);

    expect(run1).toHaveLength(5);
    expect(run1.map((i) => i.id)).toEqual(run2.map((i) => i.id));
    expect(run1.every((i) => i.topic === 'ncd')).toBe(true);

    // Next day gives a distinct deterministic selection or due items
    const runNextDay = selectDailyQuizSet(allItems, emptyProgress, '2026-10-27', ncdVisits, DAILY_QUIZ_SIZE);
    expect(runNextDay).toHaveLength(5);
    expect(runNextDay.map((i) => i.id)).not.toEqual(run1.map((i) => i.id));
  });

  it('computes streaks and 7-day supervisor topic accuracy and 3 weakest topics', () => {
    const answers = [
      // Outside 7-day window (2026-10-18) -> excluded from 7d summary, breaks streak unless 24/25
      { itemId: 'ESC-R01', topic: 'ncd' as const, chosenIndex: 1, correct: false, date: '2026-10-18' },
      // Streak days 24, 25, 26
      { itemId: 'ESC-R04', topic: 'pregnancy' as const, chosenIndex: 0, correct: true, date: '2026-10-24' },
      { itemId: 'ESC-R05', topic: 'pregnancy' as const, chosenIndex: 0, correct: true, date: '2026-10-25' },
      { itemId: 'ESC-R33', topic: 'newborn' as const, chosenIndex: 1, correct: false, date: '2026-10-25' },
      { itemId: 'ESC-R34', topic: 'newborn' as const, chosenIndex: 0, correct: true, date: '2026-10-26' },
      { itemId: 'ESC-R42', topic: 'child' as const, chosenIndex: 1, correct: false, date: '2026-10-26' },
      { itemId: 'VIS-ANC-1', topic: 'schedule' as const, chosenIndex: 0, correct: false, date: '2026-10-26' },
    ];

    expect(computeQuizStreak(answers, TODAY)).toBe(3);

    const summary = computeSupervisorSummary(answers, TODAY, 7);
    expect(summary.windowStartDate).toBe('2026-10-20');
    expect(summary.windowEndDate).toBe(TODAY);
    expect(summary.totalAnswered).toBe(6);
    expect(summary.totalCorrect).toBe(3);
    expect(summary.overallAccuracyPct).toBe(50);

    const byName = Object.fromEntries(summary.byTopic.map((s) => [s.topic, s]));
    expect(byName.pregnancy.accuracyPct).toBe(100);
    expect(byName.newborn.accuracyPct).toBe(50);
    expect(byName.child.accuracyPct).toBe(0);
    expect(byName.schedule.accuracyPct).toBe(0);
    expect(byName.ncd.answered).toBe(0);

    expect(summary.weakestTopics.map((t) => t.topic)).toEqual(['child', 'schedule', 'newborn']);
  });
});

describe('quizStore resilience', () => {
  it('survives missing or throwing localStorage without leaking patient fields', () => {
    resetQuizProgress(null);
    expect(loadQuizProgress(null)).toEqual({ boxes: {}, answers: [] });

    const throwingStorage = {
      length: 0,
      clear: () => {},
      key: () => null,
      getItem: () => {
        throw new Error('Storage disabled');
      },
      setItem: () => {
        throw new Error('Quota exceeded');
      },
      removeItem: () => {
        throw new Error('Blocked');
      },
    } as Storage;

    const item = getAllQuizItems()[0];
    const res = recordQuizAnswer(item, item.answer_index, TODAY, throwingStorage);
    expect(res.record.correct).toBe(true);
    expect(res.state.boxes[item.id].box).toBe(2);

    const reloaded = loadQuizProgress(throwingStorage);
    expect(reloaded.boxes[item.id].box).toBe(2);
    expect(reloaded.answers).toHaveLength(1);
    expect(JSON.stringify(reloaded)).not.toContain('member_id');

    saveQuizProgress({ boxes: {}, answers: [] }, null);
    resetQuizProgress(null);
  });
});

describe('multilingual quiz behavior', () => {
  it('keeps identical option count and answer index across all 5 languages and falls back to English', () => {
    const langs: QuizLanguage[] = ['en', 'hi', 'hinglish', 'te', 'tenglish'];
    const items = getAllQuizItems();
    expect(items.length).toBeGreaterThan(0);

    for (const item of items.slice(0, 15)) {
      const enView = getLocalizedQuizContent(item, 'en');
      for (const lang of langs) {
        const view = getLocalizedQuizContent(item, lang);
        expect(view.options.length).toBe(enView.options.length);
        expect(view.answer_index).toBe(enView.answer_index);
        expect(view.stem.trim().length).toBeGreaterThan(0);
        expect(view.explanation.trim().length).toBeGreaterThan(0);
      }
    }

    // Missing translation falls back cleanly to English
    const partialItem: QuizItem = {
      id: 'PARTIAL-1',
      topic: 'pregnancy',
      section_id: 'ESC-2.1',
      stem: { en: 'Bleeding in pregnancy' },
      options: { en: ['Call 108', 'See MO same day'] },
      answer_index: 0,
      explanation: { en: 'Any bleeding from the vagina during pregnancy' },
    };
    const fallbackView = getLocalizedQuizContent(partialItem, 'tenglish');
    expect(fallbackView.usedFallback).toBe(true);
    expect(fallbackView.stem).toBe(partialItem.stem.en);
    expect(fallbackView.options).toEqual(partialItem.options.en);
    expect(fallbackView.explanation).toBe(partialItem.explanation.en);
  });

  it('maps UI languages and Roman script toggle and keeps Leitner state across language switches', () => {
    expect(defaultQuizLanguageForUi('en', false)).toBe('en');
    expect(defaultQuizLanguageForUi('hi', false)).toBe('hi');
    expect(defaultQuizLanguageForUi('hi', true)).toBe('hinglish');
    expect(defaultQuizLanguageForUi('te', false)).toBe('te');
    expect(defaultQuizLanguageForUi('te', true)).toBe('tenglish');

    resetQuizProgress(null);
    const sample = getAllQuizItems()[0];
    const { state } = recordQuizAnswer(sample, sample.answer_index, TODAY, null);
    const localizedAfterSwitch = getLocalizedQuizContent(sample, 'tenglish');

    expect(localizedAfterSwitch.id).toBe(sample.id);
    expect(state.boxes[localizedAfterSwitch.id].box).toBe(2);
    resetQuizProgress(null);
  });
});
