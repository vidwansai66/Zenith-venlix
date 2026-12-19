import React, { useId, useState } from 'react';
import {
  Calendar,
  ChevronDown,
  ChevronUp,
  FileText,
  Home,
  MapPin,
  SlidersHorizontal,
} from 'lucide-react';
import { VisitItemOut } from '../../types/domain';
import { t } from '../../i18n/strings';
import { formatDay, formatTime } from '../../utils/formatDate';
import {
  Banner,
  Button,
  Card,
  StatusBadge,
  StatusChip,
  TechnicalDetails,
} from '../common';

interface VisitCardProps {
  visit: VisitItemOut;
  onSelect: (visit: VisitItemOut) => void;
  onOpenHousehold?: (householdId: string) => void;
  onOpenBrief?: (visit: VisitItemOut) => void;
}

export const VisitCard: React.FC<VisitCardProps> = ({
  visit,
  onSelect,
  onOpenHousehold,
  onOpenBrief,
}) => {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();

  const leftEdgeColor = visit.completed_at
    ? 'var(--status-success-fg)'
    : visit.priority === 1
      ? 'var(--status-danger-fg)'
      : visit.priority === 2
        ? 'var(--status-warn-fg)'
        : 'var(--border-strong)';

  return (
    <Card
      interactive
      padding={16}
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
        borderLeft: `4px solid ${leftEdgeColor}`,
      }}
    >
      {/* Level 1 — Title on full-width line, single status chip row below */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
        <div className="ss-card-title-row">
          <h3 style={{ fontSize: 16, overflowWrap: 'break-word', wordBreak: 'normal' }}>
            {visit.member_name}
          </h3>
          <div
            style={{
              marginTop: 4,
              fontSize: 14,
              fontWeight: 600,
              color: 'var(--text-link)',
              overflowWrap: 'break-word',
              wordBreak: 'normal',
            }}
          >
            {visit.due_item}
          </div>
        </div>

        <div className="ss-chips-row">
          {visit.completed_at ? (
            <StatusChip variant="success">{t('status.done')}</StatusChip>
          ) : (
            <StatusBadge status={visit.status} dueDate={visit.due_date} />
          )}
        </div>
      </div>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          flexWrap: 'wrap',
          fontSize: 13,
          color: 'var(--text-secondary)',
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <MapPin size={15} strokeWidth={1.75} />
          {visit.village} · House {visit.house_no}
        </span>
        <span className="ss-date-nowrap" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <Calendar size={15} strokeWidth={1.75} />
          {visit.due_date ? formatDay(visit.due_date) : t('status.noDate')}
        </span>
      </div>

      {/* Level 2 — Expanded Detail View */}
      <div
        id={detailsId}
        className="ss-disclosure-panel"
        data-open={expanded ? 'true' : 'false'}
        aria-hidden={!expanded}
      >
        <div className="ss-disclosure-inner">
          <div className="ss-inner-section" style={{ marginTop: 2 }}>
            <div className="ss-kv-grid">
              <div>
                <div className="ss-kv-label">Care plan</div>
                <div className="ss-kv-value">
                  {visit.is_high_risk ? 'High-risk follow-up' : 'Routine follow-up'}
                </div>
              </div>
              {visit.completed_at && (
                <div>
                  <div className="ss-kv-label">Done</div>
                  <div className="ss-kv-value">
                    <span className="ss-date-nowrap">
                      {formatDay(visit.completed_at)} · {formatTime(visit.completed_at)}
                    </span>
                  </div>
                </div>
              )}
            </div>

            {visit.completion_notes && (
              <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
                <strong>Notes:</strong> {visit.completion_notes}
              </div>
            )}

            {visit.is_high_risk && !visit.completed_at && (
              <Banner variant="warn">
                Prioritize this home visit and check for danger signs. Refer to ANM or Medical Officer if needed.
              </Banner>
            )}

            <TechnicalDetails>
              <div>Member ID: <code>{visit.member_id}</code></div>
              <div>Household ID: <code>{visit.household_id}</code></div>
              <div>Protocol section: <code>{visit.source_section}</code></div>
              <div>Rule ID: <code>{visit.rule_id}</code></div>
              <div>Assigned ASHA: <code>{visit.asha_id}</code></div>
              {visit.due_date && <div>Raw due date: <code>{visit.due_date}</code></div>}
              {visit.completed_at && <div>Completed timestamp: <code>{visit.completed_at}</code></div>}
            </TechnicalDetails>
          </div>
        </div>
      </div>

      {/* Consistent Card Footer Actions */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          paddingTop: 10,
          borderTop: '1px solid var(--border-subtle)',
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            aria-expanded={expanded}
            aria-controls={detailsId}
            onClick={() => setExpanded((v) => !v)}
            rightIcon={expanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          >
            {expanded ? t('common.hideDetails') : t('common.viewDetails')}
          </Button>

          {onOpenHousehold && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => onOpenHousehold(visit.household_id)}
              leftIcon={<Home size={15} />}
            >
              Household
            </Button>
          )}

          {onOpenBrief && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => onOpenBrief(visit)}
              leftIcon={<FileText size={15} />}
            >
              {t('brief.button')}
            </Button>
          )}
        </div>

        <Button
          type="button"
          size="sm"
          variant={visit.completed_at ? 'ghost' : 'primary'}
          onClick={() => onSelect(visit)}
          leftIcon={<SlidersHorizontal size={15} />}
        >
          {visit.completed_at ? 'View record' : 'Update visit'}
        </Button>
      </div>
    </Card>
  );
};
