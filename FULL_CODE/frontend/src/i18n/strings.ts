export type SupportedUiLang = 'en' | 'te' | 'hi';

export const EN_STRINGS = {
  // Navigation tabs
  'nav.today': 'Overview',
  'nav.households': 'Households',
  'nav.medicine': 'Medicine',
  'nav.askAi': 'Ask AI',
  'nav.alerts': 'Alerts',
  'nav.more': 'More',
  'nav.allVisits': 'All visits',
  'nav.mapAndRoutes': 'Map and routes',
  'nav.profile': 'Profile',

  // Sync status
  'sync.synced': 'Synced',
  'sync.syncing': 'Syncing',
  'sync.pending': '{count} waiting to sync',
  'sync.needsReview': 'Needs review',
  'sync.local': 'Saved on this phone',
  'sync.waiting': 'Waiting to sync',

  // Status & Priority (plain language)
  'status.urgent': 'Urgent',
  'status.soon': 'Soon',
  'status.due': 'Due',
  'status.thisWeek': 'This week',
  'status.dueNow': 'Due now',
  'status.dueNowSince': 'Due now · {since}',
  'status.overdue': 'Overdue',
  'status.overdueSince': 'Overdue · {since}',
  'status.done': 'Done',
  'status.new': 'New',
  'status.seen': 'Seen',
  'status.referred': 'Referred',
  'status.noDate': 'No date recorded',
  'status.scanned': 'Scanned',
  'status.partlyChecked': 'Partly checked',
  'status.noteAdded': 'Note added',
  'status.housesNeedLocation': '{count} houses need a location',

  // More page
  'more.title': 'More',
  'more.allVisitsTitle': 'All visits',
  'more.allVisitsSubtitle': 'View your full pending and done visit queue',
  'more.mapTitle': 'Map and routes',
  'more.mapSubtitle': 'Plan visits across your assigned villages',
  'more.syncTitle': 'Sync and review',
  'more.syncSubtitle': 'Check local changes and resolve conflicts',
  'more.profileTitle': 'Profile',
  'more.profileSubtitle': 'ASHA ID, assigned villages, and sign out',
  'more.appearanceTitle': 'Appearance',
  'more.appearanceSubtitle': 'Choose light, dark, or phone theme',

  // Today & Visits
  'today.title': 'Overview',
  'today.openVisits': 'Open visit list',
  'today.askAi': 'Ask AI',
  'today.assignedHouseholds': 'Assigned households',
  'today.pendingVisits': 'Pending visits',
  'today.urgentVisits': 'Urgent visits',
  'today.doneVisits': 'Done visits',
  'today.topScheduledVisits': 'Top scheduled visits',
  'today.viewAll': 'View all',
  'today.alertsTitle': 'Alerts',
  'today.openAlerts': 'Open alerts',
  'today.scheduleBreakdown': 'Visit summary',
  'visits.title': 'Visit list',
  'visits.dueDate': 'Due date',
  'visits.markVisitDone': 'Mark visit done',
  'visits.savedLocally': 'Visit saved on this phone (waiting to sync) at {time}.',
  'visits.pendingCount': 'Pending ({count})',
  'visits.doneCount': 'Done ({count})',

  // AI Assistant
  'ai.title': 'Ask MedShield',
  'ai.worksOffline': 'Works offline',
  'ai.titleOffline': 'Ask MedShield · Works offline',
  'ai.titlePreview': 'Ask MedShield · UI preview',
  'ai.titlePending': 'Ask MedShield · Native assistant pending',
  'ai.titleLoading': 'Ask MedShield · Loading models...',
  'ai.titleError': 'Ask MedShield · Assistant unavailable',
  'ai.titleLive': 'Ask MedShield',
  'ai.badgeGuidance': 'Protocol guidance',
  'ai.badgePreview': 'UI preview',
  'ai.sampleHeading': 'Try asking',
  'ai.sampleQ1': 'When is the 3rd ANC checkup due?',
  'ai.sampleQ2': 'Pregnant woman has severe headache and blurred vision',
  'ai.sampleQ3': 'Newborn weight is 1.6 kg at birth',
  'ai.sampleQ4': 'Diabetes patient is sweating and blood sugar is below 70',
  'ai.escBannerInfo': 'If you see this danger sign now, refer immediately.',
  'ai.dangerTitle': 'Refer now',
  'ai.dangerTitle108': 'Refer now – call 108',
  'ai.call108': 'Call 108',
  'ai.protocolChip': 'Protocol {id}',
  'ai.refusalHistory': 'Out-of-scope redirects',
  'ai.moreActions': 'More options',
  'ai.clearChat': 'Clear',
  'ai.details': 'Details',

  // Alerts
  'alerts.title': 'Alerts',
  'alerts.headerSubtitle': 'Mothers and babies who need you soon',
  'alerts.needsAction': 'Needs action',
  'alerts.allFilter': 'All',
  'alerts.all': 'All statuses',
  'alerts.acknowledge': 'Mark seen',
  'alerts.markReferred': 'Mark referred',
  'alerts.clinicalReviewRequired': 'Clinician/ASHA review required',

  // Common UI
  'common.close': 'Close',
  'common.technicalDetails': 'Technical details',
  'common.viewDetails': 'View details',
  'common.hideDetails': 'Hide details',
  'common.openHousehold': 'Open household',

  // Pre-visit brief
  'brief.button': 'Brief',
  'brief.title': 'Pre-visit brief',
  'brief.draftBadge': 'Protocol excerpts – draft, pending clinician review',
  'brief.whyToday': 'Why today',
  'brief.check': 'Check',
  'brief.askDanger': 'Ask about these danger signs',
  'brief.lastReadings': 'Last readings',
  'brief.fixInRecord': 'Fix in record',
  'brief.noDueItems': 'No due visits recorded for this member',
  'brief.noReadings': 'No prior clinical readings recorded',
  'brief.noQualityFlags': 'No missing or conflicting fields detected',
  'brief.loadingMember': 'Loading member record...',
  'brief.protocolError': 'Could not load full protocol section',

  // Daily quiz & supervisor summary
  'quiz.cardTitle': 'Daily protocol quiz',
  'quiz.twoMinBadge': '2 min',
  'quiz.streak': '{days}d streak',
  'quiz.todayDone': '{done} of {total} answered today',
  'quiz.startButton': 'Start 5-question quiz',
  'quiz.continueButton': 'Continue quiz',
  'quiz.practiceAgain': 'Practice 5 more',
  'quiz.pageTitle': 'Daily Quiz',
  'quiz.questionCounter': 'Question {current} of {total}',
  'quiz.translationBadge': 'AI-assisted translation – pending review',
  'quiz.romanToggle': 'Roman script',
  'quiz.showEnglish': 'Show original (English protocol)',
  'quiz.hideEnglish': 'Hide original',
  'quiz.correctFeedback': 'Correct',
  'quiz.incorrectFeedback': 'Check protocol',
  'quiz.nextQuestion': 'Next question',
  'quiz.finishQuiz': 'Finish quiz',
  'quiz.scoreHeading': 'Today’s score: {score} / {total}',
  'quiz.topicsToRevise': 'Topics to revise',
  'quiz.allTopicsStrong': 'Great job — no missed topics in this set!',
  'quiz.supervisorTitle': 'Supervisor summary',
  'quiz.onThisPhone': 'on this phone',
  'quiz.last7Days': 'Last 7 days ({start} to {end})',
  'quiz.overallAccuracy': '{pct}% accuracy ({correct}/{total})',
  'quiz.weakestThree': '3 weakest topics',
  'quiz.noQuizAttempts': 'No quiz answers recorded in the last 7 days on this phone yet.',
  'quiz.nextStepNote': 'Next step: sync summary to PHC supervisor dashboard when approved.',
  'quiz.topic.pregnancy': 'Pregnancy & ANC',
  'quiz.topic.delivery': 'Labour & Delivery',
  'quiz.topic.newborn': 'Newborn (HBNC)',
  'quiz.topic.child': 'Child & Nutrition',
  'quiz.topic.ncd': 'NCD & Adult Danger Signs',
  'quiz.topic.schedule': 'VIS & Immunisation Schedule',
} as const;

export type StringKey = keyof typeof EN_STRINGS;

const EMPTY_TRANSLATIONS: Record<StringKey, string> = Object.fromEntries(
  (Object.keys(EN_STRINGS) as StringKey[]).map((k) => [k, '']),
) as Record<StringKey, string>;

/**
 * English dictionary plus empty Telugu/Hindi shells.
 * Empty values fall back to English until native speakers fill them in.
 */
export const STRINGS: Record<SupportedUiLang, Record<StringKey, string>> = {
  en: EN_STRINGS,
  te: {
    ...EMPTY_TRANSLATIONS,
    'brief.button': 'సంగ్రహం',
    'brief.title': 'సందర్శనకు ముందు సంగ్రహం',
    'brief.draftBadge': 'ప్రోటోకాల్ అంశాలు – డ్రాఫ్ట్, వైద్యుల సమీక్ష పెండింగ్‌లో ఉంది',
    'brief.whyToday': 'ఈరోజు ఎందుకు',
    'brief.check': 'పరీక్షించండి',
    'brief.askDanger': 'ఈ ప్రమాద సంకేతాల గురించి అడగండి',
    'brief.lastReadings': 'చివరి రీడింగ్‌లు',
    'brief.fixInRecord': 'రికార్డులో సరిదిద్దండి',
    'brief.noDueItems': 'ఈ సభ్యునికి బాకీ ఉన్న సందర్శనలు లేవు',
    'brief.noReadings': 'మునుపటి రీడింగ్‌లు నమోదు కాలేదు',
    'brief.noQualityFlags': 'లోపించిన లేదా విరుద్ధమైన వివరాలు లేవు',
    'brief.loadingMember': 'సభ్యుని వివరాలు లోడ్ అవుతున్నాయి...',
    'brief.protocolError': 'పూర్తి ప్రోటోకాల్ విభాగాన్ని లోడ్ చేయలేకపోయాము',
    'quiz.cardTitle': 'రోజువారీ ప్రోటోకాల్ క్విజ్',
    'quiz.twoMinBadge': '2 నిమిషాలు',
    'quiz.streak': '{days} రోజుల వరుస',
    'quiz.todayDone': 'ఈరోజు {total} లో {done} పూర్తి అయ్యాయి',
    'quiz.startButton': '5 ప్రశ్నల క్విజ్ ప్రారంభించండి',
    'quiz.continueButton': 'క్విజ్ కొనసాగించండి',
    'quiz.practiceAgain': 'మరో 5 ప్రశ్నలు ప్రాక్టీస్ చేయండి',
    'quiz.pageTitle': 'రోజువారీ క్విజ్',
    'quiz.questionCounter': 'ప్రశ్న {current} / {total}',
    'quiz.translationBadge': 'AI-assisted translation – pending review',
    'quiz.romanToggle': 'రోమన్ లిపి (Tenglish)',
    'quiz.showEnglish': 'Show original (English protocol)',
    'quiz.hideEnglish': 'మూల ఇంగ్లీష్ దాచండి',
    'quiz.correctFeedback': 'సరైన సమాధానం',
    'quiz.incorrectFeedback': 'ప్రోటోకాల్ చూడండి',
    'quiz.nextQuestion': 'తదుపరి ప్రశ్న',
    'quiz.finishQuiz': 'క్విజ్ పూర్తి చేయండి',
    'quiz.scoreHeading': 'ఈరోజు స్కోరు: {score} / {total}',
    'quiz.topicsToRevise': 'పునశ్చరణ చేయాల్సిన అంశాలు',
    'quiz.allTopicsStrong': 'బాగుంది — ఈ సెట్‌లో తప్పులు లేవు!',
    'quiz.supervisorTitle': 'సూపర్‌వైజర్ సారాంశం',
    'quiz.onThisPhone': 'ఈ ఫోన్‌లో (on this phone)',
    'quiz.last7Days': 'గత 7 రోజులు ({start} నుండి {end})',
    'quiz.overallAccuracy': '{pct}% ఖచ్చితత్వం ({correct}/{total})',
    'quiz.weakestThree': 'బలహీనమైన 3 అంశాలు',
    'quiz.noQuizAttempts': 'గత 7 రోజుల్లో ఈ ఫోన్‌లో క్విజ్ సమాధానాలు లేవు.',
    'quiz.nextStepNote': 'తదుపరి దశ: ఆమోదం తర్వాత PHC సూపర్‌వైజర్‌కు సింక్ చేయబడుతుంది.',
    'quiz.topic.pregnancy': 'గర్భధారణ & ANC',
    'quiz.topic.delivery': 'ప్రసవం & కాన్పు',
    'quiz.topic.newborn': 'నవజాత శిశువు (HBNC)',
    'quiz.topic.child': 'చిన్నపిల్లలు & పోషకాహారం',
    'quiz.topic.ncd': 'NCD & పెద్దల ప్రమాద సంకేతాలు',
    'quiz.topic.schedule': 'VIS & టీకాల షెడ్యూల్',
  },
  hi: {
    ...EMPTY_TRANSLATIONS,
    'brief.button': 'संक्षिप्त',
    'brief.title': 'भेंट-पूर्व संक्षिप्त जानकारी',
    'brief.draftBadge': 'प्रोटोकॉल अंश – ड्राफ्ट, चिकित्सक समीक्षा लंबित',
    'brief.whyToday': 'आज क्यों',
    'brief.check': 'जांचें',
    'brief.askDanger': 'इन खतरे के संकेतों के बारे में पूछें',
    'brief.lastReadings': 'पिछली रीडिंग',
    'brief.fixInRecord': 'रिकॉर्ड में सुधारें',
    'brief.noDueItems': 'इस सदस्य के लिए कोई देय विज़िट दर्ज नहीं है',
    'brief.noReadings': 'कोई पिछली रीडिंग दर्ज नहीं है',
    'brief.noQualityFlags': 'कोई छूटा या विरोधाभासी रिकॉर्ड नहीं मिला',
    'brief.loadingMember': 'सदस्य रिकॉर्ड लोड हो रहा है...',
    'brief.protocolError': 'पूरा प्रोटोकॉल अनुभाग लोड नहीं हो सका',
    'quiz.cardTitle': 'दैनिक प्रोटोकॉल क्विज़',
    'quiz.twoMinBadge': '2 मिनट',
    'quiz.streak': '{days} दिन लगातार',
    'quiz.todayDone': 'आज {total} में से {done} उत्तर दिए गए',
    'quiz.startButton': '5-प्रश्न क्विज़ शुरू करें',
    'quiz.continueButton': 'क्विज़ जारी रखें',
    'quiz.practiceAgain': '5 और प्रश्न अभ्यास करें',
    'quiz.pageTitle': 'दैनिक क्विज़',
    'quiz.questionCounter': 'प्रश्न {current} / {total}',
    'quiz.translationBadge': 'AI-assisted translation – pending review',
    'quiz.romanToggle': 'रोमन लिपि (Hinglish)',
    'quiz.showEnglish': 'Show original (English protocol)',
    'quiz.hideEnglish': 'मूल अंग्रेज़ी छुपाएं',
    'quiz.correctFeedback': 'सही उत्तर',
    'quiz.incorrectFeedback': 'प्रोटोकॉल देखें',
    'quiz.nextQuestion': 'अगला प्रश्न',
    'quiz.finishQuiz': 'क्विज़ समाप्त करें',
    'quiz.scoreHeading': 'आज का स्कोर: {score} / {total}',
    'quiz.topicsToRevise': 'दोहराने योग्य विषय',
    'quiz.allTopicsStrong': 'बहुत बढ़िया — इस सेट में सभी उत्तर सही हैं!',
    'quiz.supervisorTitle': 'सुपरवाइज़र सारांश',
    'quiz.onThisPhone': 'इस फ़ोन पर (on this phone)',
    'quiz.last7Days': 'पिछले 7 दिन ({start} से {end})',
    'quiz.overallAccuracy': '{pct}% सटीकता ({correct}/{total})',
    'quiz.weakestThree': 'सबसे कमज़ोर 3 विषय',
    'quiz.noQuizAttempts': 'पिछले 7 दिनों में इस फ़ोन पर कोई क्विज़ उत्तर दर्ज नहीं है।',
    'quiz.nextStepNote': 'अगला कदम: स्वीकृति के बाद PHC सुपरवाइज़र डैशबोर्ड पर सिंक जोड़ें।',
    'quiz.topic.pregnancy': 'गर्भावस्था और ANC',
    'quiz.topic.delivery': 'प्रसव और देखभाल',
    'quiz.topic.newborn': 'नवजात शिशु (HBNC)',
    'quiz.topic.child': 'शिशु और पोषण',
    'quiz.topic.ncd': 'NCD और वयस्क खतरे के संकेत',
    'quiz.topic.schedule': 'VIS और टीकाकरण सारणी',
  },
};

let activeUiLang: SupportedUiLang = 'en';

export function setUiLanguage(lang: SupportedUiLang): void {
  activeUiLang = lang;
}

export function getUiLanguage(): SupportedUiLang {
  return activeUiLang;
}

export function t(
  key: StringKey,
  vars?: Record<string, string | number>,
  lang: SupportedUiLang = activeUiLang,
): string {
  const localized = STRINGS[lang]?.[key];
  let template: string = localized && localized.trim().length > 0 ? localized : EN_STRINGS[key];

  if (vars) {
    for (const [varName, value] of Object.entries(vars)) {
      template = template.replace(new RegExp(`\\{${varName}\\}`, 'g'), String(value));
    }
  }
  return template;
}

const HUMANIZE_MAP: Record<string, string> = {
  overview: 'Today',
  pending_sync: 'Waiting to sync',
  synced: 'Synced',
  conflict: 'Needs review',
  failed: 'Needs review',
  ocr_completed: 'Scanned',
  partially_verified: 'Partly checked',
  verified: 'Checked',
  followup_note_added: 'Note added',
  note_added: 'Note added',
  visit_completed: 'Visit done',
  alert_acknowledged: 'Seen',
  alert_referred: 'Referred',
  location_captured: 'Location saved',
  location_verified: 'Location saved',
  location_missing: 'Location needed',
  critical: 'Urgent',
  high: 'Soon',
  moderate: 'Soon',
  low: 'Routine',
  open: 'New',
  acknowledged: 'Seen',
  referred: 'Referred',
  resolved: 'Done',
  due_today: 'Due now',
  overdue: 'Overdue',
  due_this_week: 'This week',
  completed: 'Done',
  active: 'Active',
  pending: 'Waiting',
  pass: 'Passed',
};

/**
 * Converts snake_case, UPPER_CASE, and status/event codes into plain sentence-case UI labels.
 */
export function humanize(raw: string | null | undefined, fallback = ''): string {
  const text = String(raw ?? '').trim();
  if (!text) return fallback;

  const missingMatch = /^LOCATION_MISSING\s*:\s*(\d+)$/i.exec(text);
  if (missingMatch) {
    return t('status.housesNeedLocation', { count: missingMatch[1] });
  }

  const normalized = text.toLowerCase();
  if (normalized in HUMANIZE_MAP) {
    return HUMANIZE_MAP[normalized];
  }

  if (/^[A-Za-z0-9_]+$/.test(text) && (text.includes('_') || text === text.toUpperCase())) {
    const words = normalized.replace(/_/g, ' ').replace(/\s+/g, ' ').trim();
    return words ? words.charAt(0).toUpperCase() + words.slice(1) : fallback;
  }

  return text;
}
