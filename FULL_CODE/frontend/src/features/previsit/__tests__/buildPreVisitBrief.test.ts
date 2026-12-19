import { describe, expect, it } from 'vitest';
import fieldContent from '../../fieldContent/fieldContent.json';
import { VisitItemOut } from '../../../types/domain';
import { buildPreVisitBrief, PreVisitMemberInput } from '../buildPreVisitBrief';

function collectValidExcerpts(): Set<string> {
  const valid = new Set<string>();
  for (const entries of Object.values(fieldContent.briefMap)) {
    for (const e of entries) {
      valid.add(`${e.section_id}::${e.text}`);
    }
  }
  for (const entries of Object.values(fieldContent.dangerSignsByGroup)) {
    for (const e of entries) {
      valid.add(`${e.section_id}::${e.text}`);
    }
  }
  for (const e of Object.values(fieldContent.thresholds)) {
    valid.add(`${e.section_id}::${e.text}`);
  }
  return valid;
}

const VALID_EXCERPTS = collectValidExcerpts();
const TODAY = '2026-10-26';

describe('buildPreVisitBrief', () => {
  it('builds a brief for a pregnant woman with ANC due and does not mutate inputs', () => {
    const member: PreVisitMemberInput = Object.freeze({
      member_id: 'SYN-PREG-01',
      name: 'Kavita Devi',
      relation: 'Wife',
      sex: 'F',
      dob: '1999-04-10',
      household_id: 'HH-01',
      house_no: '12',
      village: 'Rampur',
      asha_id: 'ASHA-01',
      pregnant: 'Y',
      lmp_date: '2026-04-01',
      edd: '2027-01-06',
      last_anc_bp: '138/88',
      last_hb_gdl: 9.8,
    });
    const visits: VisitItemOut[] = [
      Object.freeze({
        member_id: 'SYN-PREG-01',
        member_name: 'Kavita Devi',
        household_id: 'HH-01',
        house_no: '12',
        village: 'Rampur',
        asha_id: 'ASHA-01',
        due_item: 'ANC-3',
        priority: 2,
        status: 'due_today',
        due_date: '2026-10-20',
        is_high_risk: false,
        source_section: 'VIS-2.1',
        rule_id: 'VIS-2.1:ANC-3',
      }),
    ];
    const memberSnap = JSON.stringify(member);
    const visitsSnap = JSON.stringify(visits);

    const brief = buildPreVisitBrief(member, visits, TODAY);

    expect(brief.statusLabel).toBe('Protocol excerpts – draft, pending clinician review');
    expect(brief.groups).toEqual(['pregnant']);
    expect(brief.dueItems).toHaveLength(1);
    expect(brief.dueItems[0].reason.protocol_section_ids).toContain('VIS-2.1');
    expect(brief.checks.some((c) => c.section_id === 'ANC-1.4')).toBe(true);
    expect(brief.askAbout.every((s) => s.section_id.startsWith('ESC-2.'))).toBe(true);
    expect(brief.lastReadings).toHaveLength(2);
    expect(brief.lastReadings[0].threshold.section_id).toBe('ESC-2.3');
    expect(brief.lastReadings[1].threshold.section_id).toBe('ANC-3.2');

    for (const chk of brief.checks) {
      expect(VALID_EXCERPTS.has(`${chk.section_id}::${chk.text}`)).toBe(true);
    }
    for (const dng of brief.askAbout) {
      expect(VALID_EXCERPTS.has(`${dng.section_id}::${dng.text}`)).toBe(true);
    }
    for (const r of brief.lastReadings) {
      expect(VALID_EXCERPTS.has(`${r.threshold.section_id}::${r.threshold.text}`)).toBe(true);
    }

    expect(JSON.stringify(member)).toBe(memberSnap);
    expect(JSON.stringify(visits)).toBe(visitsSnap);
  });

  it('builds newborn brief for HBNC-D7', () => {
    const member: PreVisitMemberInput = {
      member_id: 'SYN-NB-01',
      name: 'Baby Raju',
      relation: 'Son',
      sex: 'M',
      dob: '2026-10-20',
      household_id: 'HH-02',
      house_no: '4',
      village: 'Rampur',
      asha_id: 'ASHA-01',
      place_of_delivery: 'institution',
      birth_weight_kg: 2.6,
      hbnc_visits_done: [3],
    };
    const visits: VisitItemOut[] = [
      {
        member_id: 'SYN-NB-01',
        member_name: 'Baby Raju',
        household_id: 'HH-02',
        house_no: '4',
        village: 'Rampur',
        asha_id: 'ASHA-01',
        due_item: 'HBNC-D7',
        priority: 1,
        status: 'due_today',
        due_date: '2026-10-26',
        is_high_risk: true,
        source_section: 'VIS-4.1',
        rule_id: 'VIS-4.1:HBNC-D7',
      },
    ];

    const brief = buildPreVisitBrief(member, visits, TODAY);
    expect(brief.groups).toEqual(['newborn']);
    expect(brief.checks.some((c) => c.section_id === 'HBNC-3.1')).toBe(true);
    expect(brief.askAbout.some((s) => s.section_id.startsWith('ESC-4.'))).toBe(true);
    for (const chk of brief.checks) {
      expect(VALID_EXCERPTS.has(`${chk.section_id}::${chk.text}`)).toBe(true);
    }
    for (const dng of brief.askAbout) {
      expect(VALID_EXCERPTS.has(`${dng.section_id}::${dng.text}`)).toBe(true);
    }
  });

  it('builds child under-5 brief for MUAC-check', () => {
    const member: PreVisitMemberInput = {
      member_id: 'SYN-CH-01',
      name: 'Asha Kumari',
      relation: 'Daughter',
      sex: 'F',
      dob: '2024-06-01',
      household_id: 'HH-03',
      house_no: '19',
      village: 'Sundarpur',
      asha_id: 'ASHA-01',
      last_muac_cm: 11.2,
      last_muac_date: '2026-09-20',
    };
    const visits: VisitItemOut[] = [
      {
        member_id: 'SYN-CH-01',
        member_name: 'Asha Kumari',
        household_id: 'HH-03',
        house_no: '19',
        village: 'Sundarpur',
        asha_id: 'ASHA-01',
        due_item: 'MUAC-check',
        priority: 1,
        status: 'due_today',
        due_date: '2026-10-20',
        is_high_risk: true,
        source_section: 'VIS-5.2',
        rule_id: 'VIS-5.2:MUAC-check',
      },
    ];

    const brief = buildPreVisitBrief(member, visits, TODAY);
    expect(brief.groups).toEqual(['child_under_5']);
    expect(brief.checks.some((c) => c.section_id === 'NUT-1.1')).toBe(true);
    expect(brief.checks.some((c) => c.section_id === 'NUT-1.2')).toBe(true);
    expect(brief.askAbout.some((s) => s.section_id.startsWith('ESC-5.'))).toBe(true);
    expect(brief.lastReadings[0].threshold.section_id).toBe('NUT-1.2');
    for (const chk of brief.checks) {
      expect(VALID_EXCERPTS.has(`${chk.section_id}::${chk.text}`)).toBe(true);
    }
    for (const dng of brief.askAbout) {
      expect(VALID_EXCERPTS.has(`${dng.section_id}::${dng.text}`)).toBe(true);
    }
  });

  it('builds NCD adult brief for HTN patient with BP-followup', () => {
    const member: PreVisitMemberInput = {
      member_id: 'SYN-NCD-01',
      name: 'Ramesh Rao',
      relation: 'Head',
      sex: 'M',
      dob: '1965-02-15',
      household_id: 'HH-04',
      house_no: '8',
      village: 'Sundarpur',
      asha_id: 'ASHA-01',
      ncd_condition: 'HTN',
      last_bp_reading: '148/94',
      last_bp_check_date: '2026-09-10',
    };
    const visits: VisitItemOut[] = [
      {
        member_id: 'SYN-NCD-01',
        member_name: 'Ramesh Rao',
        household_id: 'HH-04',
        house_no: '8',
        village: 'Sundarpur',
        asha_id: 'ASHA-01',
        due_item: 'BP-followup',
        priority: 1,
        status: 'overdue',
        due_date: '2026-10-10',
        is_high_risk: true,
        source_section: 'VIS-5.3',
        rule_id: 'VIS-5.3:BP-followup',
      },
    ];

    const brief = buildPreVisitBrief(member, visits, TODAY);
    expect(brief.groups).toEqual(['ncd_adult']);
    expect(brief.checks.some((c) => c.section_id === 'NCD-2.1')).toBe(true);
    expect(brief.askAbout.some((s) => s.section_id.startsWith('ESC-6.'))).toBe(true);
    expect(brief.lastReadings[0].threshold.section_id).toBe('NCD-2.1');
    for (const chk of brief.checks) {
      expect(VALID_EXCERPTS.has(`${chk.section_id}::${chk.text}`)).toBe(true);
    }
    for (const dng of brief.askAbout) {
      expect(VALID_EXCERPTS.has(`${dng.section_id}::${dng.text}`)).toBe(true);
    }
  });

  it('handles an empty-data member safely without crashing', () => {
    const brief = buildPreVisitBrief({}, [], TODAY);
    expect(brief.who.name).toBe('Member');
    expect(brief.who.age_label).toBe('Age not recorded');
    expect(brief.dueItems).toEqual([]);
    expect(brief.checks).toEqual([]);
    expect(brief.askAbout).toEqual([]);
    expect(brief.lastReadings).toEqual([]);
    expect(brief.dataQuality.length).toBeGreaterThan(0);
  });
});
