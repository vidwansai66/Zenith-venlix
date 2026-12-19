import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, BookOpen, CheckSquare, ClipboardList, HeartPulse, Volume2, VolumeX } from 'lucide-react';
import { aiService } from '../../services/ai/aiService';
import { readAloudService } from '../../services/readAloud';
import { getUiLanguage, t } from '../../i18n/strings';
import { formatDay } from '../../utils/formatDate';
import { formatVisitName } from '../../utils/visitNames';
import { ProtocolSectionOut, VisitItemOut } from '../../types/domain';
import {
  Banner,
  BottomSheet,
  Button,
  FormattedProtocolText,
  Modal,
  Skeleton,
  StatusBadge,
  StatusChip,
  renderInlineMarkdown,
} from '../../components/common';
import { DataQualityFlagsPanel } from '../../components/dashboard/DataQualityFlagsPanel';
import { buildPreVisitBrief, PreVisitMemberInput } from './buildPreVisitBrief';

export interface PreVisitBriefSheetProps {
  open: boolean;
  onClose: () => void;
  member: PreVisitMemberInput | null;
  visitItems: readonly VisitItemOut[];
  today: string;
  loadingMember?: boolean;
  memberLoadError?: string | null;
}

export const PreVisitBriefSheet: React.FC<PreVisitBriefSheetProps> = ({
  open,
  onClose,
  member,
  visitItems,
  today,
  loadingMember = false,
  memberLoadError = null,
}) => {
  const [sectionModal, setSectionModal] = useState<{
    sectionId: string;
    loading: boolean;
    data: ProtocolSectionOut | null;
    error: string | null;
  } | null>(null);
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      setSpeakingKey(null);
      setVoiceNotice(null);
      void readAloudService.stop();
    }
    return () => {
      void readAloudService.stop();
    };
  }, [open]);

  const handleToggleSpeak = async (key: string, textToSpeak: string) => {
    setVoiceNotice(null);
    if (speakingKey === key) {
      await readAloudService.stop();
      setSpeakingKey(null);
      return;
    }
    setSpeakingKey(key);
    // Protocol excerpts in the pre-visit brief are verbatim English excerpts (en-IN).
    const langTag = 'en-IN';
    const langLabel = getUiLanguage() === 'en' ? 'English' : 'English';
    const res = await readAloudService.speak({
      text: textToSpeak,
      lang: langTag,
      languageLabel: langLabel,
    });
    if (!res.available) {
      setSpeakingKey(null);
      setVoiceNotice(res.unavailableMessage ?? 'Voice not installed for English – showing text');
    }
  };

  const renderSpeakButton = (key: string, label: string, textToSpeak: string) => {
    const isSpeaking = speakingKey === key;
    return (
      <Button
        type="button"
        size="sm"
        variant="ghost"
        aria-label={isSpeaking ? `Stop reading ${label}` : `Read ${label} aloud`}
        onClick={() => void handleToggleSpeak(key, textToSpeak)}
        leftIcon={isSpeaking ? <VolumeX size={14} /> : <Volume2 size={14} />}
      >
        {isSpeaking ? 'Stop' : 'Listen'}
      </Button>
    );
  };

  const brief = useMemo(() => {
    if (!open && !member && visitItems.length === 0) return null;
    return buildPreVisitBrief(member ?? {}, visitItems, today);
  }, [open, member, visitItems, today]);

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
        error: err instanceof Error ? err.message : t('brief.protocolError'),
      });
    }
  };

  const renderSectionChip = (sectionId: string) => (
    <button
      type="button"
      onClick={() => void handleOpenSection(sectionId)}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        padding: '2px 8px',
        borderRadius: 999,
        border: '1px solid var(--border-strong)',
        background: 'var(--bg-surface-muted)',
        color: 'var(--text-link)',
        fontSize: 11.5,
        fontWeight: 600,
        cursor: 'pointer',
        flexShrink: 0,
      }}
      aria-label={`Open protocol section ${sectionId}`}
    >
      <BookOpen size={11} strokeWidth={1.75} aria-hidden="true" />
      {sectionId}
    </button>
  );

  const whoLineParts = brief
    ? [
        brief.who.relation || null,
        brief.who.age_label,
        brief.who.house_no ? `House ${brief.who.house_no}` : null,
        brief.who.village || null,
      ].filter(Boolean)
    : [];

  return (
    <>
      <BottomSheet
        open={open}
        onClose={onClose}
        title={brief ? `${brief.who.name} · ${t('brief.title')}` : t('brief.title')}
        subtitle={whoLineParts.join(' · ') || undefined}
        footer={
          <Button type="button" variant="secondary" onClick={onClose}>
            {t('common.close')}
          </Button>
        }
      >
        {brief && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
              <StatusChip variant="info">{t('brief.draftBadge')}</StatusChip>
              {loadingMember && (
                <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{t('brief.loadingMember')}</span>
              )}
            </div>

            {memberLoadError && <Banner variant="warn">{memberLoadError}</Banner>}
            {voiceNotice && <Banner variant="info">{voiceNotice}</Banner>}

            {/* 1. Why today */}
            <section className="ss-inner-section">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-heading)' }}>
                  <ClipboardList size={16} strokeWidth={1.75} />
                  <strong style={{ fontSize: 14 }}>{t('brief.whyToday')}</strong>
                </div>
                {brief.dueItems.length > 0 &&
                  renderSpeakButton(
                    'why',
                    t('brief.whyToday'),
                    brief.dueItems.map((d) => `${d.due_item}. ${d.reason.human_readable_explanation}`).join(' '),
                  )}
              </div>
              {brief.dueItems.length === 0 ? (
                <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: 0 }}>{t('brief.noDueItems')}</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {brief.dueItems.map((item) => (
                    <div
                      key={`${item.due_item}-${item.rule_id}`}
                      style={{
                        padding: 10,
                        borderRadius: 10,
                        background: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 6,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: 13.5, color: 'var(--text-heading)' }}>
                          {formatVisitName(item.due_item)} ({item.due_item})
                        </strong>
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                          <StatusBadge status={item.status} dueDate={item.due_date} />
                          {renderSectionChip(item.source_section)}
                        </div>
                      </div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.45 }}>
                        {item.reason.human_readable_explanation}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* 2. Check */}
            {brief.checks.length > 0 && (
              <section className="ss-inner-section">
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-heading)' }}>
                    <CheckSquare size={16} strokeWidth={1.75} />
                    <strong style={{ fontSize: 14 }}>{t('brief.check')}</strong>
                  </div>
                  {renderSpeakButton(
                    'check',
                    t('brief.check'),
                    brief.checks.map((c) => c.text).join('. '),
                  )}
                </div>
                <ul style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {brief.checks.map((chk, idx) => (
                    <li key={`${chk.section_id}-${idx}`} style={{ fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.45 }}>
                      <span>{renderInlineMarkdown(chk.text.replace(/^[-*]\s+/, ''), `chk-${idx}`)} </span>
                      {renderSectionChip(chk.section_id)}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {/* 3. Ask about these danger signs */}
            {brief.askAbout.length > 0 && (
              <section
                className="ss-inner-section"
                style={{ borderColor: 'var(--status-danger-border, var(--border-subtle))' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--status-danger-fg)' }}>
                    <AlertTriangle size={16} strokeWidth={1.75} />
                    <strong style={{ fontSize: 14 }}>{t('brief.askDanger')}</strong>
                  </div>
                  {renderSpeakButton(
                    'danger',
                    t('brief.askDanger'),
                    brief.askAbout.map((d) => d.text).join('. '),
                  )}
                </div>
                <ul style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {brief.askAbout.map((sign, idx) => (
                    <li key={`${sign.section_id}-${idx}`} style={{ fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.45 }}>
                      <span>{renderInlineMarkdown(sign.text.replace(/^[-*]\s+/, ''), `dng-${idx}`)} </span>
                      {renderSectionChip(sign.section_id)}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {/* 4. Last readings */}
            <section className="ss-inner-section">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--text-heading)' }}>
                  <HeartPulse size={16} strokeWidth={1.75} />
                  <strong style={{ fontSize: 14 }}>{t('brief.lastReadings')}</strong>
                </div>
                {brief.lastReadings.length > 0 &&
                  renderSpeakButton(
                    'readings',
                    t('brief.lastReadings'),
                    brief.lastReadings
                      .map((r) => `${r.label} ${r.value}. ${r.threshold.text}`)
                      .join(' '),
                  )}
              </div>
              {brief.lastReadings.length === 0 ? (
                <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: 0 }}>{t('brief.noReadings')}</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {brief.lastReadings.map((r, idx) => (
                    <div
                      key={`${r.label}-${idx}`}
                      style={{
                        padding: 10,
                        borderRadius: 10,
                        background: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: 13, color: 'var(--text-heading)' }}>
                          {r.label}: {r.value}
                          {r.date ? ` (${formatDay(r.date)})` : ''}
                        </strong>
                        {renderSectionChip(r.threshold.section_id)}
                      </div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.4 }}>
                        {renderInlineMarkdown(r.threshold.text, `thr-${idx}`)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* 5. Fix in record */}
            <section className="ss-inner-section">
              <strong style={{ fontSize: 14, color: 'var(--text-heading)' }}>{t('brief.fixInRecord')}</strong>
              {brief.dataQuality.length === 0 ? (
                <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: 0 }}>{t('brief.noQualityFlags')}</p>
              ) : (
                <DataQualityFlagsPanel flags={brief.dataQuality} />
              )}
            </section>
          </div>
        )}
      </BottomSheet>

      <Modal
        open={Boolean(sectionModal)}
        onClose={() => setSectionModal(null)}
        title={sectionModal ? `${t('ai.protocolChip', { id: sectionModal.sectionId })}` : ''}
        subtitle={sectionModal?.data?.title}
        footer={
          <Button type="button" variant="secondary" onClick={() => setSectionModal(null)}>
            {t('common.close')}
          </Button>
        }
      >
        {sectionModal?.loading && <Skeleton variant="row" count={3} height={24} />}
        {sectionModal?.error && <Banner variant="warn">{sectionModal.error}</Banner>}
        {sectionModal?.data && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <StatusChip variant="info">{t('brief.draftBadge')}</StatusChip>
            <FormattedProtocolText content={sectionModal.data.content} />
          </div>
        )}
      </Modal>
    </>
  );
};
