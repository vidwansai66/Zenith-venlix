import fieldContentData from '../fieldContent/fieldContent.json';
import { AuditEvent, ParsedBP } from '../../data_engine/cleaner';
import { diffDaysIso } from '../../data_engine/config';
import { EnrichedRegisterRow } from '../../data_engine/mapping';
import { buildVisitExplanation, extractMemberDataQualityFlags } from '../../data_engine/prioritizationExplain';
import { VisitItem } from '../../data_engine/rules';
import {
  DataQualityFlag,
  MemberProfileOut,
  VisitExplanation,
  VisitItemOut,
  VisitPriority,
  VisitStatus,
} from '../../types/domain';

export interface BriefExcerpt {
  section_id: string;
  text: string;
}

export interface BriefCheckItem extends BriefExcerpt {
  due_item: string;
}

export interface BriefDueItem {
  due_item: string;
  status: VisitStatus;
  due_date: string | null;
  priority: VisitPriority;
  rule_id: string;
  source_section: string;
  is_high_risk: boolean;
  reason: VisitExplanation;
}

export interface BriefReading {
  label: string;
  value: string;
  date: string | null;
  threshold: BriefExcerpt;
}

export type DangerGroupKey = 'pregnant' | 'postnatal' | 'newborn' | 'child_under_5' | 'ncd_adult';

export interface PreVisitBrief {
  statusLabel: string;
  who: {
    member_id: string;
    name: string;
    age_days: number | null;
    age_label: string;
    relation: string;
    household_id: string;
    house_no: string;
    village: string;
  };
  groups: DangerGroupKey[];
  dueItems: BriefDueItem[];
  checks: BriefCheckItem[];
  askAbout: BriefExcerpt[];
  lastReadings: BriefReading[];
  dataQuality: DataQualityFlag[];
}

export type PreVisitMemberInput = Partial<MemberProfileOut> & {
  days_since_delivery?: number | null;
};

interface FieldContentShape {
  statusLabel: string;
  briefMap: Record<string, BriefExcerpt[]>;
  dangerSignsByGroup: Record<DangerGroupKey, BriefExcerpt[]>;
  thresholds: Record<string, BriefExcerpt>;
}

const CONTENT = fieldContentData as FieldContentShape;

function parseBpString(raw: string | null | undefined): ParsedBP | null {
  const val = String(raw ?? '').trim();
  const match = /^(\d{1,3})\s*\/\s*(\d{1,3})$/.exec(val);
  if (!match) return null;
  const systolic = Number.parseInt(match[1], 10);
  const diastolic = Number.parseInt(match[2], 10);
  if (systolic <= 0 || diastolic <= 0) return null;
  return { systolic, diastolic, normalized_str: `${systolic}/${diastolic}` };
}

function computeAgeDays(member: PreVisitMemberInput, today: string): number | null {
  if (typeof member.age_days === 'number' && Number.isFinite(member.age_days)) {
    return member.age_days;
  }
  if (member.dob) {
    const diff = diffDaysIso(today, member.dob);
    if (diff !== null && diff >= 0) return diff;
  }
  return null;
}

function formatAgeLabel(ageDays: number | null): string {
  if (ageDays === null || !Number.isFinite(ageDays) || ageDays < 0) {
    return 'Age not recorded';
  }
  if (ageDays <= 60) {
    return `${ageDays} day${ageDays === 1 ? '' : 's'}`;
  }
  if (ageDays < 730) {
    const months = Math.floor(ageDays / 30);
    return `${months} month${months === 1 ? '' : 's'}`;
  }
  const years = Math.floor(ageDays / 365);
  return `${years} year${years === 1 ? '' : 's'}`;
}

function toEnrichedRow(member: PreVisitMemberInput, memberId: string): EnrichedRegisterRow {
  const ancBp = parseBpString(member.last_anc_bp);
  const ncdBp = parseBpString(member.last_bp_reading);
  return {
    member_id: memberId,
    household_id: String(member.household_id ?? ''),
    village: String(member.village ?? ''),
    asha_id: String(member.asha_id ?? ''),
    name: String(member.name ?? ''),
    relation: String(member.relation ?? ''),
    sex: String(member.sex ?? ''),
    dob: String(member.dob ?? ''),
    pregnant: String(member.pregnant ?? ''),
    lmp_date: String(member.lmp_date ?? ''),
    edd: String(member.edd ?? ''),
    anc_visit_dates: '',
    last_anc_bp: String(member.last_anc_bp ?? ''),
    last_hb_gdl: member.last_hb_gdl !== null && member.last_hb_gdl !== undefined ? String(member.last_hb_gdl) : '',
    td_booster_eligible: String(member.td_booster_eligible ?? ''),
    td_doses: '',
    place_of_delivery: String(member.place_of_delivery ?? ''),
    birth_weight_kg:
      member.birth_weight_kg !== null && member.birth_weight_kg !== undefined ? String(member.birth_weight_kg) : '',
    hbnc_visits_done: (member.hbnc_visits_done ?? []).join(','),
    child_vaccines: '',
    last_muac_cm:
      member.last_muac_cm !== null && member.last_muac_cm !== undefined ? String(member.last_muac_cm) : '',
    last_muac_date: String(member.last_muac_date ?? ''),
    bilateral_pitting_oedema: String(member.bilateral_pitting_oedema ?? ''),
    ncd_condition: String(member.ncd_condition ?? ''),
    last_bp_check_date: String(member.last_bp_check_date ?? ''),
    last_bp_reading: String(member.last_bp_reading ?? ''),
    last_sugar_check_date: String(member.last_sugar_check_date ?? ''),
    last_rbs_mg_dl:
      member.last_rbs_mg_dl !== null && member.last_rbs_mg_dl !== undefined ? String(member.last_rbs_mg_dl) : '',
    dob_date: String(member.dob ?? ''),
    lmp_date_parsed: member.lmp_date ?? null,
    edd_date_parsed: member.edd ?? null,
    last_muac_date_parsed: member.last_muac_date ?? null,
    last_bp_check_date_parsed: member.last_bp_check_date ?? null,
    last_sugar_check_date_parsed: member.last_sugar_check_date ?? null,
    last_anc_bp_parsed: ancBp,
    last_bp_reading_parsed: ncdBp,
    last_hb_gdl_clean: member.last_hb_gdl ?? null,
    birth_weight_kg_clean: member.birth_weight_kg ?? null,
    last_muac_cm_clean: member.last_muac_cm ?? null,
    last_rbs_mg_dl_clean: member.last_rbs_mg_dl ?? null,
    pregnant_clean: String(member.pregnant ?? '').trim().toUpperCase(),
    td_booster_eligible_clean: String(member.td_booster_eligible ?? '').trim().toUpperCase(),
    bilateral_pitting_oedema_clean: String(member.bilateral_pitting_oedema ?? '').trim().toUpperCase(),
    ncd_condition_clean: String(member.ncd_condition ?? '').trim().toUpperCase(),
    place_of_delivery_clean: String(member.place_of_delivery ?? '').trim().toLowerCase(),
    anc_visit_dates_clean: [],
    hbnc_visits_done_clean: [...(member.hbnc_visits_done ?? [])],
    td_doses_clean: { ...(member.td_doses ?? {}) },
    td_doses_unknown: [],
    child_vaccines_clean: { ...(member.child_vaccines ?? {}) },
    child_vaccines_unknown: [],
    anc_visit_date_list: [],
    hbnc_visit_list: (member.hbnc_visits_done ?? []).map(String),
    td_dose_entries: [],
    child_vaccine_entries: [],
    house_no: String(member.house_no ?? ''),
    head_member_id: '',
    head_name: '',
    household_members_count: '',
    asha_name: String(member.asha_name ?? ''),
  };
}

function toVisitItem(item: VisitItemOut): VisitItem {
  return {
    member_id: item.member_id,
    due_item: item.due_item,
    priority: item.priority,
    status: item.status,
    due_date: item.due_date,
    rule_id: item.rule_id,
    source_section: item.source_section,
    is_high_risk: item.is_high_risk,
    household_id: item.household_id,
    village: item.village,
    asha_id: item.asha_id,
  };
}

function resolveBriefExcerpts(dueItem: string): BriefExcerpt[] {
  if (dueItem in CONTENT.briefMap) {
    return CONTENT.briefMap[dueItem];
  }
  if (dueItem.startsWith('ANC-')) return CONTENT.briefMap['ANC-*'] ?? [];
  if (dueItem.startsWith('HBNC-')) return CONTENT.briefMap['HBNC-D*'] ?? [];
  if (dueItem.startsWith('Td-')) return CONTENT.briefMap['Td-*'] ?? [];
  return [];
}

function detectDangerGroups(
  member: PreVisitMemberInput,
  ageDays: number | null,
  dueItems: readonly VisitItemOut[],
): DangerGroupKey[] {
  const groups: DangerGroupKey[] = [];
  const preg = String(member.pregnant ?? '').trim().toUpperCase();
  const ncd = String(member.ncd_condition ?? '').trim().toUpperCase();
  const codes = dueItems.map((d) => d.due_item);

  const isPregnant =
    preg === 'Y' ||
    codes.some((c) => c.startsWith('ANC-') || c.startsWith('Td-') || c === 'HRP-followup');
  if (isPregnant) groups.push('pregnant');

  const isPostnatal =
    !isPregnant &&
    ((typeof member.days_since_delivery === 'number' &&
      member.days_since_delivery >= 0 &&
      member.days_since_delivery <= 42) ||
      (Boolean(member.place_of_delivery) && ageDays !== null && ageDays > 3650));
  if (isPostnatal) groups.push('postnatal');

  const isNewborn =
    (ageDays !== null && ageDays >= 0 && ageDays <= 42) || codes.some((c) => c.startsWith('HBNC-D'));
  if (isNewborn) groups.push('newborn');

  const isChildUnder5 =
    !isNewborn &&
    ((ageDays !== null && ageDays > 42 && ageDays < 1827) ||
      codes.some((c) => c === 'MUAC-check' || /^(Penta|OPV|RVV|fIPV|PCV|MR|DPT|BCG|HepB)/.test(c)));
  if (isChildUnder5) groups.push('child_under_5');

  const isNcdAdult =
    Boolean(ncd) || codes.some((c) => c === 'BP-followup' || c === 'Sugar-followup');
  if (isNcdAdult) groups.push('ncd_adult');

  return groups;
}

function buildLastReadings(member: PreVisitMemberInput): BriefReading[] {
  const readings: BriefReading[] = [];
  const preg = String(member.pregnant ?? '').trim().toUpperCase();

  if (member.last_anc_bp) {
    readings.push({
      label: 'Last ANC BP',
      value: member.last_anc_bp,
      date: null,
      threshold: CONTENT.thresholds.bp_pregnancy,
    });
  }

  if (member.last_hb_gdl !== null && member.last_hb_gdl !== undefined) {
    const threshold =
      member.last_hb_gdl < 7.0
        ? CONTENT.thresholds.hb_pregnancy_severe
        : CONTENT.thresholds.hb_pregnancy_moderate;
    readings.push({
      label: 'Last Hb',
      value: `${member.last_hb_gdl} g/dL`,
      date: null,
      threshold,
    });
  }

  if (member.last_muac_cm !== null && member.last_muac_cm !== undefined) {
    const threshold =
      member.last_muac_cm < 11.5 ? CONTENT.thresholds.muac_sam : CONTENT.thresholds.muac_mam;
    readings.push({
      label: 'Last MUAC',
      value: `${member.last_muac_cm} cm`,
      date: member.last_muac_date ?? null,
      threshold,
    });
  }

  if (member.last_bp_reading) {
    const parsed = parseBpString(member.last_bp_reading);
    let threshold = CONTENT.thresholds.bp_ncd_high;
    if (preg === 'Y') {
      threshold = CONTENT.thresholds.bp_pregnancy;
    } else if (parsed && (parsed.systolic >= 180 || parsed.diastolic >= 110)) {
      threshold = CONTENT.thresholds.bp_ncd_severe;
    }
    readings.push({
      label: 'Last BP',
      value: member.last_bp_reading,
      date: member.last_bp_check_date ?? null,
      threshold,
    });
  }

  if (member.last_rbs_mg_dl !== null && member.last_rbs_mg_dl !== undefined) {
    const threshold =
      member.last_rbs_mg_dl < 70 ? CONTENT.thresholds.sugar_low : CONTENT.thresholds.sugar_high;
    readings.push({
      label: 'Last blood sugar (RBS)',
      value: `${member.last_rbs_mg_dl} mg/dl`,
      date: member.last_sugar_check_date ?? null,
      threshold,
    });
  }

  return readings;
}

export function buildPreVisitBrief(
  member: PreVisitMemberInput,
  visitItems: readonly VisitItemOut[],
  today: string,
  auditEvents: readonly AuditEvent[] = [],
): PreVisitBrief {
  const safeMember = member ?? {};
  const memberId = String(safeMember.member_id ?? visitItems[0]?.member_id ?? '');
  const ageDays = computeAgeDays(safeMember, today);
  const enrichedRow = toEnrichedRow(safeMember, memberId);

  const memberVisits = visitItems
    .filter((v) => !memberId || !v.member_id || v.member_id === memberId)
    .slice()
    .sort((a, b) => a.priority - b.priority);

  const dueItems: BriefDueItem[] = memberVisits.map((v) => ({
    due_item: v.due_item,
    status: v.status,
    due_date: v.due_date,
    priority: v.priority,
    rule_id: v.rule_id,
    source_section: v.source_section,
    is_high_risk: v.is_high_risk,
    reason: v.explanation ?? buildVisitExplanation(toVisitItem(v), enrichedRow, today),
  }));

  const checks: BriefCheckItem[] = [];
  const seenChecks = new Set<string>();
  for (const item of dueItems) {
    for (const excerpt of resolveBriefExcerpts(item.due_item)) {
      const key = `${excerpt.section_id}::${excerpt.text}`;
      if (seenChecks.has(key)) continue;
      seenChecks.add(key);
      checks.push({
        due_item: item.due_item,
        section_id: excerpt.section_id,
        text: excerpt.text,
      });
    }
  }

  const groups = detectDangerGroups(safeMember, ageDays, memberVisits);
  const askAbout: BriefExcerpt[] = [];
  const seenDanger = new Set<string>();
  for (const group of groups) {
    for (const excerpt of CONTENT.dangerSignsByGroup[group] ?? []) {
      const key = `${excerpt.section_id}::${excerpt.text}`;
      if (seenDanger.has(key)) continue;
      seenDanger.add(key);
      askAbout.push(excerpt);
    }
  }

  const lastReadings = buildLastReadings(safeMember);

  const extractedFlags = extractMemberDataQualityFlags(enrichedRow, [...auditEvents], today);
  const mergedFlags: DataQualityFlag[] = [];
  const seenFlags = new Set<string>();
  for (const f of [...(safeMember.data_quality_flags ?? []), ...extractedFlags]) {
    const key = `${f.flag_type}::${f.field}::${f.message}`;
    if (seenFlags.has(key)) continue;
    seenFlags.add(key);
    mergedFlags.push(f);
  }

  return {
    statusLabel: CONTENT.statusLabel,
    who: {
      member_id: memberId,
      name: String(safeMember.name ?? visitItems[0]?.member_name ?? 'Member'),
      age_days: ageDays,
      age_label: formatAgeLabel(ageDays),
      relation: String(safeMember.relation ?? '').trim(),
      household_id: String(safeMember.household_id ?? visitItems[0]?.household_id ?? ''),
      house_no: String(safeMember.house_no ?? visitItems[0]?.house_no ?? ''),
      village: String(safeMember.village ?? visitItems[0]?.village ?? ''),
    },
    groups,
    dueItems,
    checks,
    askAbout,
    lastReadings,
    dataQuality: mergedFlags,
  };
}
