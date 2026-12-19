import React, { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { BarChart3 } from 'lucide-react';
import { t } from '../../i18n/strings';
import { Button, Card, StatusChip } from '../../components/common';
import { computeSupervisorSummary, QuizTopic } from './quizEngine';
import { loadQuizProgress } from './quizStore';

const TOPIC_KEY_BY_NAME: Record<QuizTopic, Parameters<typeof t>[0]> = {
  pregnancy: 'quiz.topic.pregnancy',
  delivery: 'quiz.topic.delivery',
  newborn: 'quiz.topic.newborn',
  child: 'quiz.topic.child',
  ncd: 'quiz.topic.ncd',
  schedule: 'quiz.topic.schedule',
};

interface SupervisorQuizSummaryCardProps {
  today: string;
}

export const SupervisorQuizSummaryCard: React.FC<SupervisorQuizSummaryCardProps> = ({ today }) => {
  const navigate = useNavigate();

  const summary = useMemo(() => {
    const progress = loadQuizProgress();
    return computeSupervisorSummary(progress.answers, today, 7);
  }, [today]);

  return (
    <Card padding={16} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <BarChart3 size={18} strokeWidth={1.75} style={{ color: 'var(--accent-primary)' }} />
          <strong style={{ fontSize: 15, color: 'var(--text-heading)' }}>{t('quiz.supervisorTitle')}</strong>
        </div>
        <StatusChip variant="neutral">{t('quiz.onThisPhone')}</StatusChip>
      </div>

      <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
        {t('quiz.last7Days', { start: summary.windowStartDate, end: summary.windowEndDate })}
        {summary.totalAnswered > 0
          ? ` · ${t('quiz.overallAccuracy', {
              pct: summary.overallAccuracyPct,
              correct: summary.totalCorrect,
              total: summary.totalAnswered,
            })}`
          : ''}
      </div>

      {summary.totalAnswered === 0 ? (
        <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)' }}>{t('quiz.noQuizAttempts')}</p>
      ) : (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8 }}>
            {summary.byTopic.map((stat) => (
              <div
                key={stat.topic}
                style={{
                  padding: '8px 10px',
                  borderRadius: 10,
                  background: 'var(--bg-surface-muted)',
                  border: '1px solid var(--border-subtle)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 2,
                }}
              >
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  {t(TOPIC_KEY_BY_NAME[stat.topic])}
                </span>
                <strong style={{ fontSize: 13.5, color: 'var(--text-heading)' }}>
                  {stat.answered > 0 ? `${stat.accuracyPct}% (${stat.correct}/${stat.answered})` : '—'}
                </strong>
              </div>
            ))}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <strong style={{ fontSize: 13, color: 'var(--text-heading)' }}>{t('quiz.weakestThree')}</strong>
            <div className="ss-chips-row">
              {summary.weakestTopics.map((stat) => (
                <StatusChip key={stat.topic} variant={stat.accuracyPct < 70 ? 'warn' : 'info'}>
                  {t(TOPIC_KEY_BY_NAME[stat.topic])} · {stat.accuracyPct}%
                </StatusChip>
              ))}
            </div>
          </div>
        </>
      )}

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{t('quiz.nextStepNote')}</span>
        <Button type="button" size="sm" variant="secondary" onClick={() => navigate('/asha/quiz')}>
          {t('quiz.startButton')}
        </Button>
      </div>
    </Card>
  );
};
