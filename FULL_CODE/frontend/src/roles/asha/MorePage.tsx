import React from 'react';
import { ClipboardCheck, Palette, Pill, RefreshCw, User } from 'lucide-react';
import { useSyncStatus } from '../../hooks/useSyncStatus';
import { useOperationalDate } from '../../hooks/useOperationalDate';
import { t } from '../../i18n/strings';
import { formatCalendarDate } from '../../utils/formatDate';
import { Card, ListRow, SectionHeader, StatusChip, ThemeToggle } from '../../components/common';
import { SupervisorQuizSummaryCard } from '../../features/quiz/SupervisorQuizSummaryCard';

export const MorePage: React.FC = () => {
  const { summary: syncSummary } = useSyncStatus();
  const { operationalDate } = useOperationalDate();
  const pending = syncSummary?.pending ?? 0;
  const conflicts = (syncSummary?.conflict ?? 0) + (syncSummary?.failed ?? 0);

  const syncTrailing =
    conflicts > 0 ? (
      <StatusChip variant="warn" dot>
        {t('sync.needsReview')}
      </StatusChip>
    ) : pending > 0 ? (
      <StatusChip variant="neutral">{pending}</StatusChip>
    ) : (
      <StatusChip variant="success">{t('sync.synced')}</StatusChip>
    );

  return (
    <div className="ss-page-stack">
      <SectionHeader title={t('more.title')} />

      <Card padding={0} className="ss-list-card">
        <ListRow
          to="/asha/medicine"
          leading={<Pill size={20} strokeWidth={1.75} />}
          title={t('nav.medicine')}
          subtitle="Daily-life illnesses, dosages, and low-risk guide"
          showChevron
        />
        <ListRow
          to="/asha/visits"
          leading={<ClipboardCheck size={20} strokeWidth={1.75} />}
          title="Full Visit List & Follow-ups"
          subtitle="All scheduled visits, rule explanations, and tasks"
          showChevron
        />
        <ListRow
          to="/asha/profile#sync"
          leading={<RefreshCw size={20} strokeWidth={1.75} />}
          title={t('more.syncTitle')}
          subtitle={t('more.syncSubtitle')}
          trailing={syncTrailing}
          showChevron
        />
        <ListRow
          to="/asha/profile"
          leading={<User size={20} strokeWidth={1.75} />}
          title={t('more.profileTitle')}
          subtitle={t('more.profileSubtitle')}
          showChevron
          divider={false}
        />
      </Card>

      <Card padding={0} className="ss-list-card">
        <div className="ss-appearance-row">
          <div className="ss-appearance-meta">
            <span className="ss-list-row-leading" aria-hidden="true">
              <Palette size={20} strokeWidth={1.75} />
            </span>
            <div className="ss-list-row-body">
              <span className="ss-list-row-title">{t('more.appearanceTitle')}</span>
              <span className="ss-list-row-subtitle">{t('more.appearanceSubtitle')}</span>
            </div>
          </div>
          <ThemeToggle />
        </div>
      </Card>

      <SupervisorQuizSummaryCard today={operationalDate} />

      <Card padding={14} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <div style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-heading)' }}>
          MedShield · HC-05 Frontline Health-Worker Companion (ZENITH ’26)
        </div>
        <div style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.45 }}>
          Operational date: <strong style={{ color: 'var(--text-secondary)' }}>{formatCalendarDate(operationalDate)}</strong> · Works offline &amp; on patchy 2G · Clinician-assisting only (refer emergencies to ANM / MO / 108) · Synthetic data, not for clinical use.
        </div>
      </Card>
    </div>
  );
};
