import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Languages,
  RotateCcw,
  Sparkles,
  Volume2,
  VolumeX,
  XCircle,
} from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { useOperationalDate } from '../../hooks/useOperationalDate';
import { useVisits } from '../../hooks/useVisits';
import { aiService } from '../../services/ai/aiService';
import { readAloudService, voiceLocaleForQuizLanguage } from '../../services/readAloud';
import { getUiLanguage, SupportedUiLang, t } from '../../i18n/strings';
import { ProtocolSectionOut } from '../../types/domain';
import {
  Banner,
  Button,
  Card,
  FormattedProtocolText,
  Modal,
  SectionHeader,
  Skeleton,
  StatusChip,
  renderInlineMarkdown,
} from '../../components/common';
import {
  computeQuizStreak,
  DAILY_QUIZ_SIZE,
  defaultQuizLanguageForUi,
  getAllQuizItems,
  getLocalizedQuizContent,
  getQuizDraftLabels,
  QuizLanguage,
  QuizTopic,
  selectDailyQuizSet,
} from './quizEngine';
import { loadQuizProgress, recordQuizAnswer } from './quizStore';

const TOPIC_KEY_BY_NAME: Record<QuizTopic, Parameters<typeof t>[0]> = {
  pregnancy: 'quiz.topic.pregnancy',
  delivery: 'quiz.topic.delivery',
  newborn: 'quiz.topic.newborn',
  child: 'quiz.topic.child',
  ncd: 'quiz.topic.ncd',
  schedule: 'quiz.topic.schedule',
};

export const QuizPage: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { operationalDate } = useOperationalDate();
  const { data: visitsData } = useVisits(user?.ashaId);

  const [uiLang, setUiLang] = useState<SupportedUiLang>(() => getUiLanguage());
  const [romanScript, setRomanScript] = useState(false);
  const quizLang: QuizLanguage = defaultQuizLanguageForUi(uiLang, romanScript);

  const [progress, setProgress] = useState(() => loadQuizProgress());
  const [sessionSalt, setSessionSalt] = useState('');
  const [sessionItems, setSessionItems] = useState(() =>
    selectDailyQuizSet(
      getAllQuizItems(),
      loadQuizProgress(),
      operationalDate,
      visitsData?.items ?? [],
      DAILY_QUIZ_SIZE,
      '',
    ),
  );
  const [currentIdx, setCurrentIdx] = useState(0);
  const [sessionChoices, setSessionChoices] = useState<Record<string, { chosen: number; correct: boolean }>>({});
  const [finished, setFinished] = useState(false);
  const [showEnglishOriginal, setShowEnglishOriginal] = useState(false);

  const [sectionModal, setSectionModal] = useState<{
    sectionId: string;
    loading: boolean;
    data: ProtocolSectionOut | null;
    error: string | null;
  } | null>(null);
  const [speakingPart, setSpeakingPart] = useState<'question' | 'explanation' | null>(null);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      void readAloudService.stop();
    };
  }, []);

  const quizLanguageLabel = (lang: QuizLanguage): string => {
    switch (lang) {
      case 'hi':
        return 'Hindi';
      case 'hinglish':
        return 'Hinglish (en-IN)';
      case 'te':
        return 'Telugu';
      case 'tenglish':
        return 'Tenglish (en-IN)';
      default:
        return 'English';
    }
  };

  const handleToggleSpeak = async (part: 'question' | 'explanation', text: string, langOverride?: string) => {
    setVoiceNotice(null);
    if (speakingPart === part) {
      await readAloudService.stop();
      setSpeakingPart(null);
      return;
    }
    setSpeakingPart(part);
    const targetLang = langOverride || voiceLocaleForQuizLanguage(quizLang);
    const label = langOverride === 'en-IN' ? 'English' : quizLanguageLabel(quizLang);
    const res = await readAloudService.speak({
      text,
      lang: targetLang,
      languageLabel: label,
    });
    if (!res.available) {
      setSpeakingPart(null);
      setVoiceNotice(res.unavailableMessage ?? `Voice not installed for ${label} – showing text`);
    }
  };

  const labels = useMemo(() => getQuizDraftLabels(), []);
  const streak = useMemo(() => computeQuizStreak(progress.answers, operationalDate), [progress.answers, operationalDate]);

  const currentItem = sessionItems[currentIdx];
  const localized = useMemo(
    () => (currentItem ? getLocalizedQuizContent(currentItem, quizLang) : null),
    [currentItem, quizLang],
  );
  const currentChoice = currentItem ? sessionChoices[currentItem.id] : undefined;

  const sessionScore = useMemo(
    () => Object.values(sessionChoices).filter((c) => c.correct).length,
    [sessionChoices],
  );

  const missedTopics = useMemo(() => {
    const set = new Set<QuizTopic>();
    for (const item of sessionItems) {
      const ch = sessionChoices[item.id];
      if (ch && !ch.correct) set.add(item.topic);
    }
    return Array.from(set);
  }, [sessionItems, sessionChoices]);

  const handleSelectOption = (optIdx: number) => {
    if (!currentItem || currentChoice) return;
    const result = recordQuizAnswer(currentItem, optIdx, operationalDate);
    setProgress(result.state);
    setSessionChoices((prev) => ({
      ...prev,
      [currentItem.id]: { chosen: optIdx, correct: result.record.correct },
    }));
    setShowEnglishOriginal(false);
  };

  const handleNext = () => {
    setShowEnglishOriginal(false);
    if (currentIdx + 1 < sessionItems.length) {
      setCurrentIdx((idx) => idx + 1);
    } else {
      setFinished(true);
    }
  };

  const handleStartAnotherSet = () => {
    const nextSalt = `${Date.now()}-${Object.keys(progress.answers).length}`;
    const nextItems = selectDailyQuizSet(
      getAllQuizItems(),
      progress,
      operationalDate,
      visitsData?.items ?? [],
      DAILY_QUIZ_SIZE,
      nextSalt,
    );
    setSessionSalt(nextSalt);
    setSessionItems(nextItems);
    setSessionChoices({});
    setCurrentIdx(0);
    setFinished(false);
    setShowEnglishOriginal(false);
  };

  const handleOpenSection = async (sectionId: string) => {
    setSectionModal({ sectionId, loading: true, data: null, error: null });
    try {
      const sec = await aiService.getSection(sectionId);
      setSectionModal({ sectionId, loading: false, data: sec, error: null });
    } catch (err) {
      setSectionModal({
        sectionId,
        loading: false,
        data: null,
        error: err instanceof Error ? err.message : t('brief.protocolError', undefined, uiLang),
      });
    }
  };

  return (
    <div className="ss-page-stack" data-session-salt={sessionSalt || 'default'}>
      <SectionHeader
        title={t('quiz.pageTitle', undefined, uiLang)}
        action={
          <Button
            type="button"
            size="sm"
            variant="ghost"
            leftIcon={<ArrowLeft size={15} />}
            onClick={() => navigate('/asha/overview')}
          >
            {t('nav.today', undefined, uiLang)}
          </Button>
        }
      />

      {/* Draft & Multilingual Controls Card */}
      <Card padding={14} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <StatusChip variant="info">{labels.statusLabel}</StatusChip>
            {quizLang !== 'en' && (
              <StatusChip variant="warn">{t('quiz.translationBadge', undefined, uiLang)}</StatusChip>
            )}
          </div>
          <StatusChip variant="neutral">{t('quiz.streak', { days: streak }, uiLang)}</StatusChip>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'space-between' }}>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
            <Languages size={15} strokeWidth={1.75} style={{ color: 'var(--text-muted)' }} aria-hidden="true" />
            {(['en', 'hi', 'te'] as SupportedUiLang[]).map((langOption) => (
              <Button
                key={langOption}
                type="button"
                size="sm"
                variant={uiLang === langOption ? 'primary' : 'secondary'}
                onClick={() => setUiLang(langOption)}
              >
                {langOption.toUpperCase()}
              </Button>
            ))}
          </div>

          {(uiLang === 'hi' || uiLang === 'te') && (
            <Button
              type="button"
              size="sm"
              variant={romanScript ? 'primary' : 'ghost'}
              onClick={() => setRomanScript((v) => !v)}
            >
              {t('quiz.romanToggle', undefined, uiLang)}
            </Button>
          )}
        </div>
      </Card>

      {finished || !localized ? (
        <Card padding={18} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Sparkles size={20} strokeWidth={1.75} style={{ color: 'var(--accent-primary)' }} />
            <h3 style={{ fontSize: 18, color: 'var(--text-heading)', margin: 0 }}>
              {t('quiz.scoreHeading', { score: sessionScore, total: sessionItems.length }, uiLang)}
            </h3>
          </div>

          <div className="ss-inner-section">
            <strong style={{ fontSize: 14, color: 'var(--text-heading)' }}>
              {t('quiz.topicsToRevise', undefined, uiLang)}
            </strong>
            {missedTopics.length === 0 ? (
              <p style={{ margin: 0, fontSize: 13.5, color: 'var(--status-success-fg)' }}>
                {t('quiz.allTopicsStrong', undefined, uiLang)}
              </p>
            ) : (
              <div className="ss-chips-row">
                {missedTopics.map((topic) => (
                  <StatusChip key={topic} variant="warn">
                    {t(TOPIC_KEY_BY_NAME[topic], undefined, uiLang)}
                  </StatusChip>
                ))}
              </div>
            )}
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Button
              type="button"
              variant="primary"
              leftIcon={<RotateCcw size={15} />}
              onClick={handleStartAnotherSet}
            >
              {t('quiz.practiceAgain', undefined, uiLang)}
            </Button>
            <Button type="button" variant="secondary" onClick={() => navigate('/asha/overview')}>
              {t('nav.today', undefined, uiLang)}
            </Button>
          </div>
        </Card>
      ) : (
        <Card padding={18} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-muted)' }}>
              {t('quiz.questionCounter', { current: currentIdx + 1, total: sessionItems.length }, uiLang)}
            </span>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <StatusChip variant="neutral">{t(TOPIC_KEY_BY_NAME[localized.topic], undefined, uiLang)}</StatusChip>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label={speakingPart === 'question' ? 'Stop reading question' : 'Read question aloud'}
                onClick={() =>
                  void handleToggleSpeak(
                    'question',
                    `${localized.stem}. ${localized.options.join('. ')}`,
                  )
                }
                leftIcon={speakingPart === 'question' ? <VolumeX size={14} /> : <Volume2 size={14} />}
              >
                {speakingPart === 'question' ? 'Stop' : 'Listen'}
              </Button>
            </div>
          </div>

          {voiceNotice && <Banner variant="info">{voiceNotice}</Banner>}

          <div style={{ fontSize: 16.5, fontWeight: 600, color: 'var(--text-heading)', lineHeight: 1.45 }}>
            {localized.stem}
          </div>

          {/* Large tap-target options */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {localized.options.map((optLabel, idx) => {
              const isAnswered = Boolean(currentChoice);
              const isCorrectOption = idx === localized.answer_index;
              const isChosenOption = currentChoice?.chosen === idx;

              let borderColor = 'var(--border-strong)';
              let background = 'var(--bg-surface)';
              if (isAnswered) {
                if (isCorrectOption) {
                  borderColor = 'var(--status-success-fg)';
                  background = 'var(--status-success-bg, var(--bg-surface-muted))';
                } else if (isChosenOption) {
                  borderColor = 'var(--status-danger-fg)';
                  background = 'var(--status-danger-bg, var(--bg-surface-muted))';
                }
              }

              return (
                <button
                  key={`${localized.id}-opt-${idx}`}
                  type="button"
                  disabled={isAnswered}
                  onClick={() => handleSelectOption(idx)}
                  style={{
                    textAlign: 'left',
                    padding: '14px 16px',
                    minHeight: 52,
                    borderRadius: 12,
                    border: `2px solid ${borderColor}`,
                    background,
                    color: 'var(--text-primary)',
                    fontSize: 14.5,
                    fontWeight: isChosenOption || (isAnswered && isCorrectOption) ? 650 : 500,
                    cursor: isAnswered ? 'default' : 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 10,
                  }}
                >
                  <span>{optLabel}</span>
                  {isAnswered && isCorrectOption && (
                    <CheckCircle2 size={18} style={{ color: 'var(--status-success-fg)', flexShrink: 0 }} />
                  )}
                  {isAnswered && isChosenOption && !isCorrectOption && (
                    <XCircle size={18} style={{ color: 'var(--status-danger-fg)', flexShrink: 0 }} />
                  )}
                </button>
              );
            })}
          </div>

          {/* Immediate Feedback + Verbatim Explanation */}
          {currentChoice && (
            <div className="ss-inner-section" style={{ gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <StatusChip variant={currentChoice.correct ? 'success' : 'danger'}>
                  {currentChoice.correct
                    ? t('quiz.correctFeedback', undefined, uiLang)
                    : t('quiz.incorrectFeedback', undefined, uiLang)}
                </StatusChip>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    aria-label={speakingPart === 'explanation' ? 'Stop reading explanation' : 'Read explanation aloud'}
                    onClick={() => void handleToggleSpeak('explanation', localized.explanation)}
                    leftIcon={speakingPart === 'explanation' ? <VolumeX size={14} /> : <Volume2 size={14} />}
                  >
                    {speakingPart === 'explanation' ? 'Stop' : 'Listen'}
                  </Button>
                  <button
                    type="button"
                    onClick={() => void handleOpenSection(localized.section_id)}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: '3px 9px',
                      borderRadius: 999,
                      border: '1px solid var(--border-strong)',
                      background: 'var(--bg-surface)',
                      color: 'var(--text-link)',
                      fontSize: 12,
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <BookOpen size={12} />
                    {localized.section_id}
                  </button>
                </div>
              </div>

              <div style={{ fontSize: 13.5, color: 'var(--text-primary)', lineHeight: 1.5 }}>
                {renderInlineMarkdown(localized.explanation, `exp-${localized.id}`)}
              </div>

              {quizLang !== 'en' && (
                <div>
                  <button
                    type="button"
                    onClick={() => setShowEnglishOriginal((v) => !v)}
                    style={{
                      background: 'none',
                      border: 'none',
                      padding: 0,
                      color: 'var(--text-link)',
                      fontSize: 12.5,
                      fontWeight: 600,
                      textDecoration: 'underline',
                      cursor: 'pointer',
                    }}
                  >
                    {showEnglishOriginal
                      ? t('quiz.hideEnglish', undefined, uiLang)
                      : t('quiz.showEnglish', undefined, uiLang)}
                  </button>
                  {showEnglishOriginal && (
                    <div
                      style={{
                        marginTop: 8,
                        padding: 10,
                        borderRadius: 8,
                        background: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        fontSize: 13,
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {renderInlineMarkdown(localized.englishExplanation, `exp-en-${localized.id}`)} ({localized.section_id})
                    </div>
                  )}
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button type="button" variant="primary" onClick={handleNext}>
                  {currentIdx + 1 < sessionItems.length
                    ? t('quiz.nextQuestion', undefined, uiLang)
                    : t('quiz.finishQuiz', undefined, uiLang)}
                </Button>
              </div>
            </div>
          )}
        </Card>
      )}

      <Modal
        open={Boolean(sectionModal)}
        onClose={() => setSectionModal(null)}
        title={sectionModal ? t('ai.protocolChip', { id: sectionModal.sectionId }, uiLang) : ''}
        subtitle={sectionModal?.data?.title}
        footer={
          <Button type="button" variant="secondary" onClick={() => setSectionModal(null)}>
            {t('common.close', undefined, uiLang)}
          </Button>
        }
      >
        {sectionModal?.loading && <Skeleton variant="row" count={3} height={24} />}
        {sectionModal?.error && <Banner variant="warn">{sectionModal.error}</Banner>}
        {sectionModal?.data && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <StatusChip variant="info">{labels.statusLabel}</StatusChip>
            <FormattedProtocolText content={sectionModal.data.content} />
          </div>
        )}
      </Modal>
    </div>
  );
};
