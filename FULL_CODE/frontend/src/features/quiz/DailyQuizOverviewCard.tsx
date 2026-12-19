import React, { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Flame, GraduationCap } from 'lucide-react';
import { t } from '../../i18n/strings';
import { Button, Card, StatusChip } from '../../components/common';
import { computeQuizStreak, DAILY_QUIZ_SIZE } from './quizEngine';
import { loadQuizProgress } from './quizStore';

interface DailyQuizOverviewCardProps {
  today: string;
}

export const DailyQuizOverviewCard: React.FC<DailyQuizOverviewCardProps> = ({ today }) => {
  const navigate = useNavigate();

  const { streak, doneToday } = useMemo(() => {
    const progress = loadQuizProgress();
    const s = computeQuizStreak(progress.answers, today);
    const todayCount = progress.answers.filter((a) => a.date === today).length;
    return {
      streak: s,
      doneToday: Math.min(todayCount, DAILY_QUIZ_SIZE),
    };
  }, [today]);

  return (
    <Card padding={16} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <GraduationCap size={19} strokeWidth={1.75} style={{ color: 'var(--accent-primary)' }} />
          <strong style={{ fontSize: 15, color: 'var(--text-heading)' }}>{t('quiz.cardTitle')}</strong>
          <StatusChip variant="info">{t('quiz.twoMinBadge')}</StatusChip>
        </div>

        <StatusChip variant={streak > 0 ? 'success' : 'neutral'}>
          <Flame size={12} strokeWidth={2} /> {t('quiz.streak', { days: streak })}
        </StatusChip>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
          {t('quiz.todayDone', { done: doneToday, total: DAILY_QUIZ_SIZE })}
        </span>
        <Button type="button" size="sm" variant="secondary" onClick={() => navigate('/asha/quiz')}>
          {doneToday > 0 && doneToday < DAILY_QUIZ_SIZE
            ? t('quiz.continueButton')
            : t('quiz.startButton')}
        </Button>
      </div>
    </Card>
  );
};
