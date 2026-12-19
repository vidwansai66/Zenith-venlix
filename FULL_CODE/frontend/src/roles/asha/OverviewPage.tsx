import React, { useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, ClipboardList, RotateCcw, Search } from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { useVisits } from '../../hooks/useVisits';
import { useHouseholds } from '../../hooks/useHouseholds';
import { useDataMode } from '../../hooks/useDataMode';
import { useOperationalDate } from '../../hooks/useOperationalDate';
import { dataService } from '../../services/data/dataService';
import { VisitItemOut, VisitPriority, VisitStatus } from '../../types/domain';
import { t } from '../../i18n/strings';
import { formatCalendarDate, formatDay, formatTime } from '../../utils/formatDate';
import { buildWhyVisitSentence, formatVisitName } from '../../utils/visitNames';
import { DailyQuizOverviewCard } from '../../features/quiz/DailyQuizOverviewCard';
import {
  Banner,
  BottomSheet,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  ListRow,
  Skeleton,
  StatusBadge,
  StatusChip,
  TechnicalDetails,
  VoiceNoteControl,
} from '../../components/common';

type TodayFilterChip = 'all' | 'urgent' | 'due' | 'this_week' | 'overdue';

function workerGreeting(name: string | undefined): string {
  const cleanName = (name ?? '').trim().split(/\s+/)[0];
  return cleanName ? `Welcome, ${cleanName}` : 'Welcome';
}

export const OverviewPage: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { isOfflineSqlite } = useDataMode();
  const { operationalDate } = useOperationalDate();
  const ashaId = user?.ashaId;

  const [viewMode, setViewMode] = useState<'pending' | 'completed'>('pending');
  const [chipFilter, setChipFilter] = useState<TodayFilterChip>('all');
  const [villageFilter, setVillageFilter] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState('');

  const [selectedVisit, setSelectedVisit] = useState<VisitItemOut | null>(null);
  const [completionNotes, setCompletionNotes] = useState('');
  const [completing, setCompleting] = useState(false);
  const [completionFeedback, setCompletionFeedback] = useState<{
    kind: 'success' | 'error';
    message: string;
  } | null>(null);

  const listAnchorRef = useRef<HTMLDivElement | null>(null);

  const priorityParam: VisitPriority | undefined =
    chipFilter === 'urgent' ? 1 : chipFilter === 'due' ? 2 : undefined;
  const statusParam: VisitStatus | undefined =
    chipFilter === 'this_week'
      ? 'due_this_week'
      : chipFilter === 'overdue'
        ? 'overdue'
        : undefined;

  // Fetch summary totals unfiltered + active filtered list cleanly via existing hooks
  const { data: summaryData } = useVisits(ashaId);
  const {
    data: visitsData,
    loading: visitsLoading,
    error: visitsError,
    refetch: refetchVisits,
  } = useVisits(ashaId, {
    priority: priorityParam,
    status: statusParam,
    village: villageFilter || undefined,
  });
  const { data: hhData, loading: hhLoading } = useHouseholds({ ashaId });

  const statsSource = summaryData ?? visitsData;
  const urgentCount = statsSource?.summary_by_priority?.['1'] ?? 0;
  const dueRoutineCount = statsSource?.summary_by_priority?.['2'] ?? 0;
  const doneCount = statsSource?.completed_items_count ?? 0;
  const householdsCount = hhData?.total ?? statsSource?.asha.households_count ?? 0;
  const villages = statsSource?.asha.villages || user?.assignedVillages || [];

  const overdueCount = statsSource?.summary_by_status?.overdue ?? 0;
  const dueNowCount = statsSource?.summary_by_status?.due_today ?? 0;
  const thisWeekCount = statsSource?.summary_by_status?.due_this_week ?? 0;
  const scheduleTotal = Math.max(1, overdueCount + dueNowCount + thisWeekCount);

  const filteredItems = useMemo(() => {
    const base =
      viewMode === 'completed'
        ? (visitsData?.completed_items ?? [])
        : (visitsData?.items ?? []);
    const q = searchQuery.trim().toLowerCase();
    if (!q) return base;
    return base.filter(
      (item) =>
        item.member_name.toLowerCase().includes(q) ||
        formatVisitName(item.due_item).toLowerCase().includes(q) ||
        item.due_item.toLowerCase().includes(q) ||
        item.house_no.toLowerCase().includes(q) ||
        item.village.toLowerCase().includes(q),
    );
  }, [visitsData?.items, visitsData?.completed_items, viewMode, searchQuery]);

  const loading = (visitsLoading || hhLoading) && !visitsData;
  const hasFilters = chipFilter !== 'all' || Boolean(villageFilter) || Boolean(searchQuery.trim());

  const handleUrgentBannerAction = () => {
    setViewMode('pending');
    setChipFilter('urgent');
    listAnchorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const handleCompleteSelectedVisit = async () => {
    if (!selectedVisit || !ashaId || completing) return;
    setCompleting(true);
    setCompletionFeedback(null);
    try {
      const result = await dataService.completeVisit({
        memberId: selectedVisit.member_id,
        dueItem: selectedVisit.due_item,
        ashaId,
        notes: completionNotes,
      });
      setSelectedVisit({
        ...selectedVisit,
        completed_at: result.completed_at,
        completion_notes: result.notes,
      });
      setCompletionNotes('');
      setCompletionFeedback({
        kind: 'success',
        message: t('visits.savedLocally', { time: formatTime(result.completed_at) }),
      });
      await refetchVisits();
    } catch (err) {
      setCompletionFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Unable to save visit update.',
      });
    } finally {
      setCompleting(false);
    }
  };

  const filterChips: { key: TodayFilterChip; label: string }[] = [
    { key: 'all', label: t('alerts.allFilter') },
    { key: 'urgent', label: t('status.urgent') },
    { key: 'due', label: t('status.due') },
    { key: 'this_week', label: t('status.thisWeek') },
    { key: 'overdue', label: t('status.overdue') },
  ];

  return (
    <div className="ss-page-stack">
      {/* Greeting Header */}
      <div>
        <h2 style={{ font: 'var(--text-display)', color: 'var(--text-heading)' }}>
          {workerGreeting(statsSource?.asha.asha_name || user?.displayName)}
        </h2>
        <p style={{ fontSize: 13.5, color: 'var(--text-secondary)', marginTop: 4 }}>
          <span className="ss-date-nowrap">
            Today ({formatCalendarDate(statsSource?.reference_date || operationalDate)})
          </span>
          {villages.length > 0 ? ` · ${villages.join(', ')}` : ''}
        </p>
      </div>

      {/* Urgent Banner (hidden when 0) */}
      {urgentCount > 0 && (
        <Banner
          variant="danger"
          action={
            <Button size="sm" variant="secondary" onClick={handleUrgentBannerAction}>
              Show
            </Button>
          }
        >
          {urgentCount} {urgentCount === 1 ? 'urgent visit today' : 'urgent visits today'}
        </Banner>
      )}

      {/* One Counts Card: 2x2 Grid + Thin Stacked Bar + Legend */}
      {loading ? (
        <Skeleton variant="card" count={1} height={156} />
      ) : (
        <Card padding={16} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="ss-today-2x2">
            <div className="ss-today-metric">
              <span className="ss-today-metric-val" style={{ color: 'var(--status-danger-fg)' }}>
                {urgentCount}
              </span>
              <span className="ss-today-metric-lbl">{t('status.urgent')}</span>
            </div>
            <div className="ss-today-metric">
              <span className="ss-today-metric-val" style={{ color: 'var(--status-warn-fg)' }}>
                {dueRoutineCount}
              </span>
              <span className="ss-today-metric-lbl">{t('status.due')}</span>
            </div>
            <div className="ss-today-metric">
              <span className="ss-today-metric-val" style={{ color: 'var(--status-success-fg)' }}>
                {doneCount}
              </span>
              <span className="ss-today-metric-lbl">{t('status.done')}</span>
            </div>
            <div className="ss-today-metric">
              <span className="ss-today-metric-val" style={{ color: 'var(--text-heading)' }}>
                {householdsCount}
              </span>
              <span className="ss-today-metric-lbl">Homes</span>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div className="ss-stacked-bar" aria-label="Schedule distribution">
              {overdueCount > 0 && (
                <span
                  style={{
                    width: `${(overdueCount / scheduleTotal) * 100}%`,
                    background: 'var(--status-danger-fg)',
                  }}
                />
              )}
              {dueNowCount > 0 && (
                <span
                  style={{
                    width: `${(dueNowCount / scheduleTotal) * 100}%`,
                    background: 'var(--status-warn-fg)',
                  }}
                />
              )}
              {thisWeekCount > 0 && (
                <span
                  style={{
                    width: `${(thisWeekCount / scheduleTotal) * 100}%`,
                    background: 'var(--palette-ocean-blue)',
                  }}
                />
              )}
            </div>
            <div className="ss-stacked-legend">
              <span>
                <i style={{ background: 'var(--status-danger-fg)' }} /> {overdueCount} {t('status.overdue')}
              </span>
              <span>
                <i style={{ background: 'var(--status-warn-fg)' }} /> {dueNowCount} {t('status.dueNow')}
              </span>
              <span>
                <i style={{ background: 'var(--palette-ocean-blue)' }} /> {thisWeekCount} {t('status.thisWeek')}
              </span>
            </div>
          </div>
        </Card>
      )}

      {/* Daily 2-minute Protocol Quiz Card */}
      <DailyQuizOverviewCard today={statsSource?.reference_date || operationalDate} />

      {/* Sticky Search + Filter Chips + To do / Done Tabs */}
      <div ref={listAnchorRef} className="ss-sticky-filter-bar">
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 200px', minWidth: 0 }}>
            <Input
              placeholder="Search name, visit, or house..."
              aria-label="Search visits"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              leftIcon={<Search size={18} strokeWidth={1.75} />}
            />
          </div>

          {villages.length > 1 && (
            <select
              aria-label="Filter by village"
              className="ss-input"
              style={{ width: 'auto', minWidth: 140 }}
              value={villageFilter}
              onChange={(e) => setVillageFilter(e.target.value)}
            >
              <option value="">All villages</option>
              {villages.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
          <div role="tablist" aria-label="Visit filter chips" className="ss-chips-row">
            {filterChips.map((chip) => {
              const active = chipFilter === chip.key;
              return (
                <button
                  key={chip.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setChipFilter(chip.key)}
                  className={`ss-btn ss-btn-sm ${active ? 'ss-btn-primary' : 'ss-btn-secondary'}`}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>

          {statsSource?.completed_items_count !== undefined && (
            <div role="tablist" aria-label="To do or Done" style={{ display: 'inline-flex', gap: 6 }}>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'pending'}
                onClick={() => setViewMode('pending')}
                className={`ss-btn ss-btn-sm ${viewMode === 'pending' ? 'ss-btn-primary' : 'ss-btn-ghost'}`}
              >
                To do ({visitsData?.total_items ?? statsSource.total_items})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === 'completed'}
                onClick={() => setViewMode('completed')}
                className={`ss-btn ss-btn-sm ${viewMode === 'completed' ? 'ss-btn-primary' : 'ss-btn-ghost'}`}
              >
                {t('status.done')} ({doneCount})
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Visit Rows */}
      {visitsError && (
        <ErrorState
          title="Unable to load visits"
          message={visitsError}
          onRetry={() => void refetchVisits()}
        />
      )}

      {visitsLoading && <Skeleton variant="row" count={4} height={72} />}

      {!visitsLoading && !visitsError && filteredItems.length === 0 && (
        <EmptyState
          icon={<ClipboardList size={20} strokeWidth={1.75} />}
          title="No matching visits"
          description={
            hasFilters
              ? 'Clear or adjust your search or filter chips.'
              : viewMode === 'completed'
                ? 'Visits marked done today will show here.'
                : 'No pending visits are scheduled.'
          }
          action={
            hasFilters ? (
              <Button
                size="sm"
                variant="secondary"
                leftIcon={<RotateCcw size={16} strokeWidth={1.75} />}
                onClick={() => {
                  setChipFilter('all');
                  setVillageFilter('');
                  setSearchQuery('');
                }}
              >
                Clear filters
              </Button>
            ) : undefined
          }
        />
      )}

      {!visitsLoading && !visitsError && filteredItems.length > 0 && (
        <Card padding={0} className="ss-list-card">
          {filteredItems.map((visit, idx) => {
            const edge = visit.completed_at
              ? 'none'
              : visit.priority === 1
                ? 'danger'
                : visit.priority === 2
                  ? 'warn'
                  : 'none';
            return (
              <ListRow
                key={`${visit.member_id}-${visit.due_item}-${visit.rule_id}`}
                title={visit.member_name}
                subtitle={`${formatVisitName(visit.due_item)} · House ${visit.house_no}`}
                edge={edge}
                className="ss-visit-row"
                divider={idx < filteredItems.length - 1}
                onClick={() => {
                  setCompletionFeedback(null);
                  setCompletionNotes('');
                  setSelectedVisit(visit);
                }}
                trailing={
                  visit.completed_at ? (
                    <StatusChip variant="success">{t('status.done')}</StatusChip>
                  ) : (
                    <StatusBadge status={visit.status} dueDate={visit.due_date} />
                  )
                }
              />
            );
          })}
        </Card>
      )}

      {/* Visit BottomSheet (replaces Modal & accordion) */}
      <BottomSheet
        open={Boolean(selectedVisit)}
        onClose={() => {
          setSelectedVisit(null);
          setCompletionFeedback(null);
        }}
        title={selectedVisit ? selectedVisit.member_name : ''}
        subtitle={
          selectedVisit
            ? `${formatVisitName(selectedVisit.due_item)} · House ${selectedVisit.house_no}`
            : undefined
        }
        footer={
          selectedVisit && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                {isOfflineSqlite && !selectedVisit.completed_at && (
                  <Button
                    loading={completing}
                    onClick={() => void handleCompleteSelectedVisit()}
                    leftIcon={<CheckCircle2 size={18} strokeWidth={1.75} />}
                  >
                    {t('visits.markVisitDone')}
                  </Button>
                )}
                <Button
                  variant="ghost"
                  onClick={() => {
                    const hhId = selectedVisit.household_id;
                    setSelectedVisit(null);
                    navigate(`/asha/households/${hhId}`);
                  }}
                >
                  {t('common.openHousehold')}
                </Button>
              </div>
            </div>
          )
        }
      >
        {selectedVisit && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div className="ss-chips-row">
              {selectedVisit.completed_at ? (
                <StatusChip variant="success">{t('status.done')}</StatusChip>
              ) : (
                <StatusBadge status={selectedVisit.status} dueDate={selectedVisit.due_date} />
              )}
              {selectedVisit.due_date && (
                <span className="ss-date-nowrap" style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                  {t('visits.dueDate')}: {formatDay(selectedVisit.due_date)}
                </span>
              )}
            </div>

            <div className="ss-inner-section" style={{ paddingTop: 10 }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-heading)' }}>
                Why this visit
              </div>
              <p style={{ fontSize: 14, color: 'var(--text-primary)', lineHeight: 1.5 }}>
                {buildWhyVisitSentence(selectedVisit)}
              </p>
            </div>

            {selectedVisit.completed_at ? (
              <div className="ss-inner-section" style={{ fontSize: 13.5 }}>
                <div>
                  <strong>{t('status.done')}:</strong>{' '}
                  <span className="ss-date-nowrap">
                    {formatDay(selectedVisit.completed_at)} · {formatTime(selectedVisit.completed_at)}
                  </span>
                </div>
                {selectedVisit.completion_notes && (
                  <div style={{ color: 'var(--text-secondary)' }}>
                    <strong>Notes:</strong> {selectedVisit.completion_notes}
                  </div>
                )}
              </div>
            ) : (
              isOfflineSqlite && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <Input
                    label="Notes (optional)"
                    placeholder="Add visit notes..."
                    value={completionNotes}
                    onChange={(e) => setCompletionNotes(e.target.value)}
                  />
                  <VoiceNoteControl
                    currentValue={completionNotes}
                    onInsertTranscript={setCompletionNotes}
                    disabled={completing}
                  />
                </div>
              )
            )}

            {completionFeedback && (
              <Banner variant={completionFeedback.kind === 'error' ? 'danger' : 'info'}>
                {completionFeedback.message}
              </Banner>
            )}

            <TechnicalDetails>
              <div>Member ID: <code>{selectedVisit.member_id}</code></div>
              <div>Household ID: <code>{selectedVisit.household_id}</code></div>
              <div>Rule ID: <code>{selectedVisit.rule_id}</code></div>
              <div>Protocol section: <code>{selectedVisit.source_section}</code></div>
              <div>Village: {selectedVisit.village}</div>
              {selectedVisit.due_date && <div>Raw due date: <code>{selectedVisit.due_date}</code></div>}
              {selectedVisit.completed_at && (
                <div>Completed timestamp: <code>{selectedVisit.completed_at}</code></div>
              )}
            </TechnicalDetails>
          </div>
        )}
      </BottomSheet>
      <p style={{ fontSize: 11.5, color: 'var(--text-muted)', textAlign: 'center', margin: '4px 0 0' }}>
        HC-05 Frontline Health-Worker Companion · Clinician-assisting only · Synthetic register (not for clinical use)
      </p>
    </div>
  );
};
