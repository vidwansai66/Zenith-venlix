import {
  QuizAnswerRecord,
  QuizItem,
  QuizProgressState,
  updateLeitnerBox,
} from './quizEngine';

export const QUIZ_STORAGE_KEY = 'ss_daily_quiz_progress_v1';

let memoryFallbackState: QuizProgressState = { boxes: {}, answers: [] };

function emptyState(): QuizProgressState {
  return { boxes: {}, answers: [] };
}

function resolveStorage(customStorage?: Storage | null): Storage | null {
  if (customStorage !== undefined) return customStorage;
  try {
    if (typeof globalThis !== 'undefined' && 'localStorage' in globalThis && globalThis.localStorage) {
      return globalThis.localStorage;
    }
  } catch {
    return null;
  }
  return null;
}

export function loadQuizProgress(customStorage?: Storage | null): QuizProgressState {
  const storage = resolveStorage(customStorage);
  if (!storage) {
    return {
      boxes: { ...memoryFallbackState.boxes },
      answers: [...memoryFallbackState.answers],
    };
  }
  try {
    const raw = storage.getItem(QUIZ_STORAGE_KEY);
    if (!raw) return emptyState();
    const parsed = JSON.parse(raw) as Partial<QuizProgressState>;
    const boxes = parsed.boxes && typeof parsed.boxes === 'object' ? parsed.boxes : {};
    const answers = Array.isArray(parsed.answers) ? parsed.answers : [];
    const safeState: QuizProgressState = { boxes: { ...boxes }, answers: [...answers] };
    memoryFallbackState = safeState;
    return safeState;
  } catch {
    return {
      boxes: { ...memoryFallbackState.boxes },
      answers: [...memoryFallbackState.answers],
    };
  }
}

export function saveQuizProgress(state: QuizProgressState, customStorage?: Storage | null): void {
  // Never store any patient identifiers; store only item IDs, choices, correctness, topic, and date.
  const sanitized: QuizProgressState = {
    boxes: { ...state.boxes },
    answers: state.answers.map((a) => ({
      itemId: String(a.itemId),
      topic: a.topic,
      chosenIndex: Number(a.chosenIndex),
      correct: Boolean(a.correct),
      date: String(a.date),
    })),
  };
  memoryFallbackState = sanitized;
  const storage = resolveStorage(customStorage);
  if (!storage) return;
  try {
    storage.setItem(QUIZ_STORAGE_KEY, JSON.stringify(sanitized));
  } catch {
    // Graceful no-op when storage quota or access throws in restricted environments
  }
}

export function recordQuizAnswer(
  item: Pick<QuizItem, 'id' | 'topic' | 'answer_index'>,
  chosenIndex: number,
  today: string,
  customStorage?: Storage | null,
): { state: QuizProgressState; record: QuizAnswerRecord } {
  const prev = loadQuizProgress(customStorage);
  const correct = chosenIndex === item.answer_index;
  const nextCard = updateLeitnerBox(prev.boxes[item.id], correct, today);
  const record: QuizAnswerRecord = {
    itemId: item.id,
    topic: item.topic,
    chosenIndex,
    correct,
    date: today,
  };
  const nextState: QuizProgressState = {
    boxes: {
      ...prev.boxes,
      [item.id]: nextCard,
    },
    answers: [...prev.answers, record],
  };
  saveQuizProgress(nextState, customStorage);
  return { state: nextState, record };
}

export function resetQuizProgress(customStorage?: Storage | null): void {
  memoryFallbackState = emptyState();
  const storage = resolveStorage(customStorage);
  if (!storage) return;
  try {
    storage.removeItem(QUIZ_STORAGE_KEY);
  } catch {
    // Graceful no-op
  }
}
