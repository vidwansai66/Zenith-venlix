import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, Filter, RotateCcw, Search } from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { useVisits } from '../../hooks/useVisits';
import { useDataMode } from '../../hooks/useDataMode';
import { useOperationalDate } from '../../hooks/useOperationalDate';
import { dataService } from '../../services/data/dataService';
import { VisitItemOut, VisitPriority, VisitStatus } from '../../types/domain';
import { t } from '../../i18n/strings';
import { formatCalendarDate, formatDay, formatTime } from '../../utils/formatDate';
import { useMemberDetail } from '../../hooks/useHouseholds';
import { PreVisitBriefSheet } from '../../features/previsit/PreVisitBriefSheet';
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Modal,
  Skeleton,
  StatusBadge,
  StatusChip,
  TechnicalDetails,
  VoiceNoteControl,
} from '../../components/common';
import { VisitCard } from '../../components/dashboard/VisitCard';

export const VisitListPage: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { isOfflineSqlite } = useDataMode();
  const { operationalDate } = useOperationalDate();
  const ashaId = user?.ashaId;

  const [viewMode, setViewMode] = useState<'pending' | 'completed'>('pending');
  const [priorityFilter, setPriorityFilter] = useState<VisitPriority | undefined>(undefined);
  const [statusFilter, setStatusFilter] = useState<VisitStatus | undefined>(undefined);
  const [villageFilter, setVillageFilter] = useState<string | undefined>(undefined);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedVisit, setSelectedVisit] = useState<VisitItemOut | null>(null);
  const [briefMemberId, setBriefMemberId] = useState<string | null>(null);
  const [briefFallbackVisit, setBriefFallbackVisit] = useState<VisitItemOut | null>(null);
  const [completionNotes, setCompletionNotes] = useState('');
  const [completing, setCompleting] = useState(false);
  const [completionFeedback, setCompletionFeedback] = useState<{
    kind: 'success' | 'error';
    message: string;
  } | null>(null);

  const { data, loading, error, refetch } = useVisits(ashaId, {
    priority: priorityFilter,
    status: statusFilter,
    village: villageFilter,
  });
  const {
    data: briefMemberDetail,
    loading: briefMemberLoading,
    error: briefMemberError,
  } = useMemberDetail(briefMemberId);

  const briefVisitItems = useMemo(() => {
    if (!briefMemberId) return [];
    const fromList = (data?.items ?? []).filter((v) => v.member_id === briefMemberId);
    if (fromList.length > 0) return fromList;
    if (briefMemberDetail?.due_items?.length) return briefMemberDetail.due_items;
    return briefFallbackVisit ? [briefFallbackVisit] : [];
  }, [briefMemberId, data?.items, briefMemberDetail?.due_items, briefFallbackVisit]);

  const filteredItems = useMemo(() => {
    const items =
      viewMode === 'completed' ? (data?.completed_items ?? []) : (data?.items ?? []);
    const q = searchQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.member_name.toLowerCase().includes(q) ||
        item.member_id.toLowerCase().includes(q) ||
        item.due_item.toLowerCase().includes(q) ||
        item.house_no.toLowerCase().includes(q) ||
        item.household_id.toLowerCase().includes(q) ||
        item.village.toLowerCase().includes(q),
    );
  }, [data?.items, data?.completed_items, viewMode, searchQuery]);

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
      await refetch();
    } catch (err) {
      setCompletionFeedback({
        kind: 'error',
        message: err instanceof Error ? err.message : 'Unable to save visit completion.',
      });
    } finally {
      setCompleting(false);
    }
  };

  const hasFilters = Boolean(priorityFilter || statusFilter || villageFilter || searchQuery.trim());

  const resetFilters = () => {
    setPriorityFilter(undefined);
    setStatusFilter(undefined);
    setVillageFilter(undefined);
    setSearchQuery('');
  };

  return (
    <div className="ss-page-stack">
      {/* Top Section & Filters */}
      <Card padding={16} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div className="ss-page-header">
          <div>
            <h2 style={{ fontSize: 19 }}>{t('visits.title')}</h2>
            <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 2 }}>
              {data?.asha.asha_name || ashaId} ·{' '}
              <span className="ss-date-nowrap">
                {formatCalendarDate(data?.reference_date || operationalDate)}
              </span>{' '}
              · {data ? `${filteredItems.length} of ${data.total_items} visits` : 'Loading...'}
            </p>
          </div>
          {hasFilters && (
            <Button
              size="sm"
              variant="ghost"
              onClick={resetFilters}
              leftIcon={<RotateCcw size={14} />}
            >
              Reset Filters
            </Button>
          )}
        </div>

        <div className="ss-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
          <Input
            placeholder="Search name, ID, due item, house..."
            aria-label="Search visits"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            leftIcon={<Search size={16} />}
          />

          <select
            aria-label="Filter by priority"
            className="ss-input"
            value={priorityFilter ?? ''}
            onChange={(e) =>
              setPriorityFilter(e.target.value ? (Number(e.target.value) as VisitPriority) : undefined)
            }
          >
            <option value="">All Priorities</option>
            <option value="1">{t('status.urgent')}</option>
            <option value="2">{t('status.due')}</option>
            <option value="3">{t('status.thisWeek')}</option>
          </select>

          <select
            aria-label="Filter by status"
            className="ss-input"
            value={statusFilter ?? ''}
            onChange={(e) =>
              setStatusFilter((e.target.value as VisitStatus) || undefined)
            }
          >
            <option value="">All Statuses</option>
            <option value="overdue">{t('status.overdue')}</option>
            <option value="due_today">{t('status.dueNow')}</option>
            <option value="due_this_week">{t('status.thisWeek')}</option>
          </select>

          <select
            aria-label="Filter by village"
            className="ss-input"
            value={villageFilter ?? ''}
            onChange={(e) => setVillageFilter(e.target.value || undefined)}
          >
            <option value="">All Assigned Villages</option>
            {(data?.asha.villages ?? []).map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </div>

        {/* Summary pills + Pending/Done toggle */}
        {data && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <StatusChip variant="danger">
                <Filter size={12} /> {t('status.urgent')}: {data.summary_by_priority['1'] ?? 0}
              </StatusChip>
              <StatusChip variant="warn">{t('status.due')}: {data.summary_by_priority['2'] ?? 0}</StatusChip>
              <StatusChip variant="neutral">{t('status.thisWeek')}: {data.summary_by_priority['3'] ?? 0}</StatusChip>
            </div>

            {data.completed_items_count !== undefined && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Button
                  size="sm"
                  variant={viewMode === 'pending' ? 'primary' : 'secondary'}
                  onClick={() => setViewMode('pending')}
                >
                  {t('visits.pendingCount', { count: data.total_items })}
                </Button>
                <Button
                  size="sm"
                  variant={viewMode === 'completed' ? 'primary' : 'secondary'}
                  onClick={() => setViewMode('completed')}
                >
                  {t('visits.doneCount', { count: data.completed_items_count })}
                </Button>
              </div>
            )}
          </div>
        )}
      </Card>

      {/* Content States */}
      {loading && <Skeleton variant="row" count={4} height={96} />}

      {!loading && error && (
        <ErrorState
          title="Could not load visit list"
          message={error}
          onRetry={() => void refetch()}
        />
      )}

      {!loading && !error && filteredItems.length === 0 && (
        <EmptyState
          title="No matching visits found"
          description={
            hasFilters
              ? 'Try clearing or adjusting your search query and filters.'
              : 'There are currently no due visit items for this ASHA worker.'
          }
          action={
            hasFilters ? (
              <Button variant="secondary" onClick={resetFilters}>
                Clear All Filters
              </Button>
            ) : undefined
          }
        />
      )}

      {!loading && !error && filteredItems.length > 0 && (
        <div className="ss-grid ss-grid-2">
          {filteredItems.map((visit) => (
            <VisitCard
              key={`${visit.member_id}-${visit.due_item}-${visit.rule_id}`}
              visit={visit}
              onSelect={(v) => {
                setCompletionFeedback(null);
                setCompletionNotes('');
                setSelectedVisit(v);
              }}
              onOpenHousehold={(hhId) => navigate(`/asha/households/${hhId}`)}
              onOpenBrief={(v) => {
                setBriefFallbackVisit(v);
                setBriefMemberId(v.member_id);
              }}
            />
          ))}
        </div>
      )}

      <PreVisitBriefSheet
        open={Boolean(briefMemberId)}
        onClose={() => {
          setBriefMemberId(null);
          setBriefFallbackVisit(null);
        }}
        member={
          briefMemberDetail?.member ??
          (briefFallbackVisit
            ? {
                member_id: briefFallbackVisit.member_id,
                name: briefFallbackVisit.member_name,
                household_id: briefFallbackVisit.household_id,
                house_no: briefFallbackVisit.house_no,
                village: briefFallbackVisit.village,
                asha_id: briefFallbackVisit.asha_id,
              }
            : null)
        }
        visitItems={briefVisitItems}
        today={data?.reference_date || operationalDate}
        loadingMember={briefMemberLoading}
        memberLoadError={briefMemberError}
      />

      {/* Visit Detail Modal */}
      <Modal
        open={Boolean(selectedVisit)}
        onClose={() => {
          setSelectedVisit(null);
          setCompletionFeedback(null);
        }}
        title={selectedVisit ? `${selectedVisit.member_name} — ${selectedVisit.due_item}` : ''}
        footer={
          selectedVisit && (
            <>
              <Button
                variant="secondary"
                onClick={() => {
                  const hhId = selectedVisit.household_id;
                  setSelectedVisit(null);
                  navigate(`/asha/households/${hhId}`);
                }}
              >
                {t('common.openHousehold')}
              </Button>
              {isOfflineSqlite && !selectedVisit.completed_at && (
                <Button
                  loading={completing}
                  onClick={() => void handleCompleteSelectedVisit()}
                  leftIcon={<CheckCircle2 size={15} />}
                >
                  {t('visits.markVisitDone')}
                </Button>
              )}
              <Button
                variant={isOfflineSqlite && !selectedVisit.completed_at ? 'ghost' : 'primary'}
                onClick={() => setSelectedVisit(null)}
              >
                {t('common.close')}
              </Button>
            </>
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
            </div>

            <div className="ss-inner-section">
              <div className="ss-kv-grid">
                <div>
                  <div className="ss-kv-label">Household</div>
                  <div className="ss-kv-value">House {selectedVisit.house_no}</div>
                </div>
                <div>
                  <div className="ss-kv-label">Village</div>
                  <div className="ss-kv-value">{selectedVisit.village}</div>
                </div>
                <div>
                  <div className="ss-kv-label">{t('visits.dueDate')}</div>
                  <div className="ss-kv-value">
                    <span className="ss-date-nowrap">
                      {selectedVisit.due_date ? formatDay(selectedVisit.due_date) : t('status.noDate')}
                    </span>
                  </div>
                </div>
                <div>
                  <div className="ss-kv-label">Care plan</div>
                  <div className="ss-kv-value">
                    {selectedVisit.is_high_risk ? 'High-risk follow-up' : 'Routine follow-up'}
                  </div>
                </div>
              </div>
            </div>

            <TechnicalDetails>
              <div>Member ID: <code>{selectedVisit.member_id}</code></div>
              <div>Household ID: <code>{selectedVisit.household_id}</code></div>
              <div>Protocol section: <code>{selectedVisit.source_section}</code></div>
              <div>Rule ID: <code>{selectedVisit.rule_id}</code></div>
              {selectedVisit.due_date && <div>Raw due date: <code>{selectedVisit.due_date}</code></div>}
              {selectedVisit.completed_at && <div>Completed timestamp: <code>{selectedVisit.completed_at}</code></div>}
            </TechnicalDetails>

            {selectedVisit.completed_at ? (
              <div className="ss-inner-section" style={{ fontSize: 13 }}>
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
                    label="Visit Completion Notes (Optional)"
                    placeholder="e.g. Verified ANC card and counselled on nutrition"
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
              <div
                className="ss-neu-inset"
                role={completionFeedback.kind === 'error' ? 'alert' : 'status'}
                style={{
                  padding: 12,
                  fontSize: 13,
                  borderColor:
                    completionFeedback.kind === 'error'
                      ? 'var(--status-error-border)'
                      : 'var(--status-success-border)',
                  background:
                    completionFeedback.kind === 'error'
                      ? 'var(--status-error-bg)'
                      : 'var(--status-success-bg)',
                  color:
                    completionFeedback.kind === 'error'
                      ? 'var(--status-error-text)'
                      : 'var(--status-success-text)',
                }}
              >
                {completionFeedback.message}
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
};
