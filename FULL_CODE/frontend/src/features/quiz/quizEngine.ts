import fieldContentData from '../fieldContent/fieldContent.json';
import { addDaysIso, diffDaysIso } from '../../data_engine/config';
import { SupportedUiLang } from '../../i18n/strings';
import { VisitItemOut } from '../../types/domain';

export type QuizTopic = 'pregnancy' | 'delivery' | 'newborn' | 'child' | 'ncd' | 'schedule';
export type QuizLanguage = 'en' | 'hi' | 'hinglish' | 'te' | 'tenglish';
export type LeitnerBox = 1 | 2 | 3;

export const DAILY_QUIZ_SIZE = 5;
export const LEITNER_INTERVAL_DAYS: Record<LeitnerBox, number> = {
  1: 1,
  2: 3,
  3: 7,
};
export const ALL_QUIZ_TOPICS: readonly QuizTopic[] = [
  'pregnancy',
  'delivery',
  'newborn',
  'child',
  'ncd',
  'schedule',
] as const;

export interface QuizItem {
  id: string;
  topic: QuizTopic;
  section_id: string;
  stem: Partial<Record<QuizLanguage, string>> & { en: string };
  options: Partial<Record<QuizLanguage, string[]>> & { en: string[] };
  answer_index: number;
  explanation: Partial<Record<QuizLanguage, string>> & { en: string };
  translation_status?: string;
}

export interface LocalizedQuizView {
  id: string;
  topic: QuizTopic;
  section_id: string;
  language: QuizLanguage;
  usedFallback: boolean;
  stem: string;
  options: string[];
  answer_index: number;
  explanation: string;
  englishExplanation: string;
}

export interface LeitnerCardState {
  box: LeitnerBox;
  lastAnsweredDate: string;
  dueDate: string;
  attempts: number;
  correctCount: number;
}

export interface QuizAnswerRecord {
  itemId: string;
  topic: QuizTopic;
  chosenIndex: number;
  correct: boolean;
  date: string;
}

export interface QuizProgressState {
  boxes: Record<string, LeitnerCardState>;
  answers: QuizAnswerRecord[];
}

export interface TopicAccuracyStat {
  topic: QuizTopic;
  answered: number;
  correct: number;
  accuracyPct: number;
}

export interface SupervisorQuizSummary {
  windowStartDate: string;
  windowEndDate: string;
  totalAnswered: number;
  totalCorrect: number;
  overallAccuracyPct: number;
  byTopic: TopicAccuracyStat[];
  weakestTopics: TopicAccuracyStat[];
}

interface FieldContentQuizShape {
  statusLabel: string;
  translationLabel: string;
  quizItems: QuizItem[];
}

const CONTENT = fieldContentData as FieldContentQuizShape;

export function getAllQuizItems(): QuizItem[] {
  return CONTENT.quizItems;
}

export function getQuizDraftLabels(): { statusLabel: string; translationLabel: string } {
  return {
    statusLabel: CONTENT.statusLabel,
    translationLabel: CONTENT.translationLabel,
  };
}

export function defaultQuizLanguageForUi(uiLang: SupportedUiLang, useRomanScript = false): QuizLanguage {
  if (uiLang === 'hi') return useRomanScript ? 'hinglish' : 'hi';
  if (uiLang === 'te') return useRomanScript ? 'tenglish' : 'te';
  return 'en';
}

export function getLocalizedQuizContent(item: QuizItem, language: QuizLanguage): LocalizedQuizView {
  const enStem = item.stem.en;
  const enOpts = item.options.en;
  const enExp = item.explanation.en;

  const rawStem = item.stem[language]?.trim();
  const rawOpts = item.options[language];
  const rawExp = item.explanation[language]?.trim();

  const optsValid =
    Array.isArray(rawOpts) &&
    rawOpts.length === enOpts.length &&
    rawOpts.every((o) => typeof o === 'string' && o.trim().length > 0);

  const usedFallback = language !== 'en' && (!rawStem || !optsValid || !rawExp);

  return {
    id: item.id,
    topic: item.topic,
    section_id: item.section_id,
    language,
    usedFallback,
    stem: rawStem || enStem,
    options: optsValid ? rawOpts : enOpts,
    answer_index: item.answer_index,
    explanation: rawExp || enExp,
    englishExplanation: enExp,
  };
}

export function updateLeitnerBox(
  prev: LeitnerCardState | undefined,
  correct: boolean,
  today: string,
): LeitnerCardState {
  const prevBox: LeitnerBox = prev?.box ?? 1;
  const nextBox: LeitnerBox = !correct ? 1 : prevBox === 1 ? 2 : 3;
  const waitDays = LEITNER_INTERVAL_DAYS[nextBox];
  return {
    box: nextBox,
    lastAnsweredDate: today,
    dueDate: addDaysIso(today, waitDays),
    attempts: (prev?.attempts ?? 0) + 1,
    correctCount: (prev?.correctCount ?? 0) + (correct ? 1 : 0),
  };
}

export function mapVisitItemsToQuizTopics(visitItems: readonly Pick<VisitItemOut, 'due_item'>[]): Set<QuizTopic> {
  const topics = new Set<QuizTopic>();
  for (const v of visitItems) {
    const code = String(v.due_item ?? '').trim();
    if (code.startsWith('ANC-') || code.startsWith('Td-') || code === 'HRP-followup') {
      topics.add('pregnancy');
      topics.add('schedule');
    } else if (code.startsWith('HBNC-')) {
      topics.add('newborn');
      topics.add('delivery');
      topics.add('schedule');
    } else if (code === 'MUAC-check' || /^(BCG|HepB|OPV|Penta|RVV|fIPV|PCV|MR|DPT)/.test(code)) {
      topics.add('child');
      topics.add('schedule');
    } else if (code === 'BP-followup' || code === 'Sugar-followup') {
      topics.add('ncd');
    }
  }
  return topics;
}

function hashDateSeed(seedStr: string): number {
  let h = 2166136261;
  for (let i = 0; i < seedStr.length; i += 1) {
    h ^= seedStr.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function seededShuffle<T>(arr: readonly T[], seedKey: string): T[] {
  const out = [...arr];
  const rng = mulberry32(hashDateSeed(seedKey));
  for (let i = out.length - 1; i > 0; i -= 1) {
    const j = Math.floor(rng() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

export function selectDailyQuizSet(
  items: readonly QuizItem[],
  progress: QuizProgressState,
  today: string,
  visitItems: readonly Pick<VisitItemOut, 'due_item'>[] = [],
  count = DAILY_QUIZ_SIZE,
  salt = '',
): QuizItem[] {
  if (items.length === 0 || count <= 0) return [];
  const preferredTopics = mapVisitItemsToQuizTopics(visitItems);
  const shuffled = seededShuffle(items, `${today}::${salt}`);

  const dueTodayMatched: QuizItem[] = [];
  const dueTodayOther: QuizItem[] = [];
  const unseenMatched: QuizItem[] = [];
  const unseenOther: QuizItem[] = [];
  const futureMatched: QuizItem[] = [];
  const futureOther: QuizItem[] = [];

  for (const item of shuffled) {
    const state = progress.boxes[item.id];
    const isMatched = preferredTopics.has(item.topic);

    if (!state) {
      if (isMatched) unseenMatched.push(item);
      else unseenOther.push(item);
    } else if (state.dueDate <= today) {
      if (isMatched) dueTodayMatched.push(item);
      else dueTodayOther.push(item);
    } else {
      if (isMatched) futureMatched.push(item);
      else futureOther.push(item);
    }
  }

  // Sort due items so box 1 precedes box 2 precedes box 3 while preserving seeded order within each box
  const byBoxAsc = (a: QuizItem, b: QuizItem) =>
    (progress.boxes[a.id]?.box ?? 1) - (progress.boxes[b.id]?.box ?? 1);
  dueTodayMatched.sort(byBoxAsc);
  dueTodayOther.sort(byBoxAsc);

  const ordered = [
    ...dueTodayMatched,
    ...dueTodayOther,
    ...unseenMatched,
    ...unseenOther,
    ...futureMatched,
    ...futureOther,
  ];
  return ordered.slice(0, Math.min(count, ordered.length));
}

export function computeQuizStreak(answers: readonly QuizAnswerRecord[], today: string): number {
  const days = new Set(answers.map((a) => a.date).filter(Boolean));
  if (days.size === 0) return 0;

  let cursor = days.has(today) ? today : addDaysIso(today, -1);
  if (!days.has(cursor)) return 0;

  let streak = 0;
  while (days.has(cursor)) {
    streak += 1;
    cursor = addDaysIso(cursor, -1);
  }
  return streak;
}

export function computeSupervisorSummary(
  answers: readonly QuizAnswerRecord[],
  today: string,
  windowDays = 7,
): SupervisorQuizSummary {
  const safeWindow = Math.max(1, windowDays);
  const startDate = addDaysIso(today, -(safeWindow - 1));
  const counts: Record<QuizTopic, { answered: number; correct: number }> = {
    pregnancy: { answered: 0, correct: 0 },
    delivery: { answered: 0, correct: 0 },
    newborn: { answered: 0, correct: 0 },
    child: { answered: 0, correct: 0 },
    ncd: { answered: 0, correct: 0 },
    schedule: { answered: 0, correct: 0 },
  };

  let totalAnswered = 0;
  let totalCorrect = 0;

  for (const ans of answers) {
    const diff = diffDaysIso(today, ans.date);
    if (diff === null || diff < 0 || diff >= safeWindow) continue;
    if (!(ans.topic in counts)) continue;
    counts[ans.topic].answered += 1;
    totalAnswered += 1;
    if (ans.correct) {
      counts[ans.topic].correct += 1;
      totalCorrect += 1;
    }
  }

  const byTopic: TopicAccuracyStat[] = ALL_QUIZ_TOPICS.map((topic) => {
    const c = counts[topic];
    const accuracyPct = c.answered > 0 ? Math.round((c.correct / c.answered) * 100) : 0;
    return {
      topic,
      answered: c.answered,
      correct: c.correct,
      accuracyPct,
    };
  });

  const attemptedTopics = byTopic.filter((s) => s.answered > 0);
  const pool = attemptedTopics.length > 0 ? [...attemptedTopics] : [...byTopic];
  pool.sort((a, b) => {
    if (a.accuracyPct !== b.accuracyPct) return a.accuracyPct - b.accuracyPct;
    return b.answered - a.answered;
  });

  return {
    windowStartDate: startDate,
    windowEndDate: today,
    totalAnswered,
    totalCorrect,
    overallAccuracyPct: totalAnswered > 0 ? Math.round((totalCorrect / totalAnswered) * 100) : 0,
    byTopic,
    weakestTopics: pool.slice(0, 3),
  };
}
