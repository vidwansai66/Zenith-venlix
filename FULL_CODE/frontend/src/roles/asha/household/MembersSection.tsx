import React from 'react';
import { FileText } from 'lucide-react';
import { t } from '../../../i18n/strings';
import { HouseholdMemberSummaryOut } from '../../../types/domain';
import { Button, Card, EmptyState, ListRow, StatusChip } from '../../../components/common';

interface MembersSectionProps {
  members: HouseholdMemberSummaryOut[];
  onSelectMember: (memberId: string) => void;
  onOpenBrief?: (memberId: string) => void;
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return '?';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export const MembersSection: React.FC<MembersSectionProps> = ({
  members,
  onSelectMember,
  onOpenBrief,
}) => {
  if (members.length === 0) {
    return (
      <EmptyState
        title="No members listed"
        description="No member records are saved for this household."
      />
    );
  }

  return (
    <Card padding={0} className="ss-list-card">
      {members.map((m, idx) => {
        const metaParts = [m.relation, m.sex];
        if (m.pregnant === 'Y') metaParts.push('Pregnant');
        if (m.ncd_condition) metaParts.push(m.ncd_condition);

        return (
          <ListRow
            key={m.member_id}
            leading={<span className="ss-avatar-initials">{getInitials(m.name)}</span>}
            title={m.name}
            subtitle={metaParts.filter(Boolean).join(' · ')}
            trailing={
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                {m.due_items_count > 0 && (
                  <StatusChip variant={m.highest_priority === 1 ? 'danger' : 'warn'}>
                    {m.due_items_count} due
                  </StatusChip>
                )}
                {onOpenBrief && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    leftIcon={<FileText size={14} />}
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpenBrief(m.member_id);
                    }}
                  >
                    {t('brief.button')}
                  </Button>
                )}
              </div>
            }
            showChevron
            divider={idx < members.length - 1}
            onClick={() => onSelectMember(m.member_id)}
          />
        );
      })}
    </Card>
  );
};
