"""Input-language detection, Telugu/Tenglish clinical normalization, and grounded multilingual replies
for the live Swasthya Saathi API (/v1/ask).

Keeps FULL_CODE/ai/* and evaluation pipelines completely untouched so H5_answers.jsonl and
evaluate.py behavior remain 100% deterministic.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Literal, Tuple

from ai.glossary import (
    INDIC_SAFETY_CONCEPTS,
    inline_expand_concepts,
    ordered_english_gloss,
)
from api.multilingual_sections import SECTION_SUMMARIES as _SECTION_SUMMARIES

Lang = Literal[
    "english",
    "hinglish",
    "hindi_script",
    "marathi_script",
    "bengali_script",
    "tenglish",
    "telugu_script",
]

_TELUGU_SCRIPT_RE = re.compile(r"[\u0C00-\u0C7F]")
_BENGALI_SCRIPT_RE = re.compile(r"[\u0980-\u09FF]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_INDIC_SCRIPT_RE = re.compile(r"[\u0900-\u0D7F]")
_MARATHI_CUES_RE = re.compile(r"(?:गरोदर|तपासणी|रक्तक्षय|असेल|करावे|आहेत|आहे|बाळ|मुलाला|डोकेदुखी|पाय|अंगावर)")
_HINDI_DEVANAGARI_VERB_RE = re.compile(
    r"(?:^|\s)(?:है|हैं|था|थी|थे|होता|होती|होते|करें|करना|चाहिए|नहीं|कब|क्या|कैसे|कितना|कितनी|कितने|दें|लें|बताएं|हो|रहा|रही|रहे)(?=$|[\s।,.?!])"
)

# Unambiguous romanized Telugu words + productive Tenglish verb suffixes
# (avoid Hindi collisions like 'ki', 'chala gaya').
_TENGLISH_WORDS_RE = re.compile(
    r"\b("
    r"lo|mariyu|enduku|endhuku|entha|enni|ennallu|ela|elaga|epudu|eppudu|emiti|emti|emi|enti|em|"
    r"yemi|yem|yenti|yela|yepudu|yeppudu|yenduku|yendhuku|"
    r"undi|undhi|undaa|undha|unnayi|unnaayi|unnadi|unnadhi|unna|unte|unthe|untundi|unthundi|untundhi|untayi|untada|undada|"
    r"vastunnayi|vasthunnayi|vastunnai|vastundi|vasthundi|vastondi|vasthondi|vastondhi|ostundi|osthundi|ostondi|osthondi|ostunnayi|ostunnai|"
    r"avutondi|avutundi|avtundi|avthundi|avtundhi|avthundhi|avtunnayi|avthunnayi|avuthondi|"
    r"ayindi|ayindhi|aindi|ayyindi|ayyi|ayithe|aithe|aite|"
    r"vachindi|vachindhi|vacchindi|ochindi|ochindhi|occhindi|vaste|vasthe|oste|osthe|"
    r"pillavadi|pillavadiki|pillavadu|pilladu|pillalu|pillaki|pillalaki|pilla|paapa|papa|babu|bidda|biddaku|abbayi|ammayi|"
    r"garbhiniki|thalli|talliki|talli|ammaki|prasavam|baruvu|vayasu|samasya|"
    r"raktasravam|rakthasravam|raktam|raktham|rakthaheenatha|jvaram|jwaram|"
    r"paalu|taagatledu|thagatledu|taggatledu|thaggatledu|tinnatledu|nidrapovatledu|taagadam|thagadam|tagadam|"
    r"taagutondi|thagutondi|tintondi|thintondi|padukovatledu|"
    r"chestaru|chestunnaru|chestundi|chestondi|chesanu|cheyali|cheyyali|cheyala|cheyyala|cheyandi|cheyyandi|cheste|chesthe|"
    r"cheyachu|cheyacha|cheyyacha|cheyavacha|cheppandi|cheppu|chepu|cheppala|"
    r"ivvali|ivvala|ivvandi|ivvacchu|ivvachu|ivvacha|ivvocha|"
    r"veyali|veyala|veyyali|veyyala|veyandi|eyyala|eskovala|veskovacha|veskocha|veskovali|veskovala|"
    r"kavali|kaavali|ledu|ledhu|leda|ledha|lekapothe|kadu|kaadu|kadha|taggindi|taggindhi|thaggindi|taggatam|taggadam|thaggadam|taggutunda|tagguthunda|"
    r"oka|okka|okati|rendu|moodu|naalugu|roju|rojulu|nela|nelala|nelalu|vaaram|varam|varalu|nimishaniki|rommu|lopaliki|"
    r"chaala|baaga|ekkuva|ekuva|takkuva|takuva|taruvata|tarvata|tharvata|mundu|mundhu|lopu|lopa|paina|kindha|kinda|"
    r"gurinchi|kosam|tappakunda|tappanisari|nak|naku|naaku|meeku|meeru|nenu|maku|maaku|manaki|vaadiki|tanaki|athaniki|aameki|aameku|"
    r"emanna|emaina|kadupu|thalatirugudu|thala|tala|vanthulu|virechanalu|dastulu|pedda|chinna|"
    r"aayasam|murcha|moorcha|spruha|swasa|vaapu|vapu|daggu|jalubu|neerasam|"
    r"teekalu|mandulu|mandu|golilu|edustondi|edusthondi|edupu|ravatam|raavatam|ravatledu|raavatledu|povatam|povatledu|"
    r"tisko|tiskovali|teesko|teeskoni|teesukovali|tisukovali|vellali|vellala|ellali|ellala|"
    r"chudali|choodali|chudandi|choodandi|chudu|choodu|chupinchali|chupinchala|adagandi|adagali|tinali|thinali|thagali|taagali|manchidi|vaddu|vaddhu"
    r")\b"
    r"|\bchala\s+(?:ekkuva|takkuva|baaga|kastam|danger|pedda|chinna|jwaram|varaku|nundi|rojulu|mandi)\b"
    r"|\b[a-z]{2,}(?:atledu|atledhu|tunnayi|thunnayi|tunnadu|thunnadu|tunnadhi|thunnadhi|tundi|thundi|tundhi|thundhi|tondi|thondi|tondhi|thondhi|chindi|chindhi|kovali|kovala|kovacha|kovachu|eyali|eyyali|eyala|eyyala|eyandi|eyyandi|eyacha|eyyacha)\b",
    re.IGNORECASE,
)

_TENGLISH_KI_DATIVE_RE = re.compile(
    r"\b[a-z]{2,}\s+ki\s+(?:fever|jwaram|jvaram|cough|cold|vomiting|diarrhoea|diarrhea|motions|bleeding|pain|headache|bp|sugar|swelling|fits|seizures|rash|weakness|jaundice|anaemia|anemia|tablet|syrup|dose|vaccine|injection|test|checkup|check-up|problem|issue|10[0-6]|9\d)\b",
    re.IGNORECASE,
)

_HINGLISH_ONLY_CLAUSE_RE = re.compile(
    r"\b(?:hai|hain|nahi|nhi|nai|kya|kab|kaise|kese|kitna|kitni|kitne|karu|kare|karein|karna|chahiye|chahie|raha|rahi|rahe|gaya|gayi|hota|hoti|ko|ka|ke|mein|aur)\b",
    re.IGNORECASE,
)

_EXPLICIT_ENGLISH_CUE_RE = re.compile(
    r"\b(?:what|when|where|why|how|which|who|whom|whose|should|shall|does|is|are|was|were|can|could|would|will|"
    r"my|your|the|this|that|these|those|for|with|without|from|after|before|during|about|give|take|check|refer)\b",
    re.IGNORECASE,
)

# Romanized Hindi words & casual texting contractions commonly used in Hinglish ASHA queries.
_HINGLISH_WORDS_RE = re.compile(
    r"\b("
    r"hai|hain|kya|kab|kaise|kese|kaisa|kaisi|kitna|kitni|kitne|kaun|kon|konsa|konsi|kisko|kiske|kyon|kyu|kyun|kahan|kidhar|"
    r"karu|kare|karein|karna|karne|karo|krna|krne|krte|krti|kro|kre|krenge|krega|kregi|karenge|chahiye|chaiye|chahie|"
    r"hota|hoti|hote|ho|hona|hoga|hogi|honge|"
    r"ke|ki|ko|ka|mein|se|nahi|nai|nhi|mat|aur|aurat|mahila|garbhvati|garbhwati|garbhavastha|garbh|"
    r"bachcha|bachche|bachchi|baccha|bacche|bache|bacha|bacho|bacchi|navjat|shishu|maa|doodh|paani|pani|"
    r"bukhar|bukhaar|jhatke|khoon|khun|ulti|dast|sujan|soojan|pet|pait|saans|chakkar|sar|sir|dard|kamjori|kamzori|kamzor|stree|"
    r"chhatti|chhati|kamar|gala|naak|kaan|aankh|munh|muh|haath|pairon|pasli|peep|daane|khujli|paseena|thakan|neend|kabz|bhookh|"
    r"goli|goliyaan|goliyan|dawai|dava|jaanch|janch|pariksha|tika|teeka|tike|tikakaran|teekakaran|nuskha|upay|ilaj|ilaaj|"
    r"mahina|mahine|hafta|hafte|din|dino|saal|abhi|baad|pehle|beech|paas|bahut|bahot|bohot|boht|bhi|didi|ladka|ladki|"
    r"pila|pilayen|pilaye|pilana|pilao|pilani|khilana|khilao|khilani|khana|khani|peena|peeni|pina|sona|rona|rota|roti|"
    r"bataye|batayein|bataiye|batao|btao|btaye|btaiye|batana|dikha|dikhaye|dikhayein|dikhao|dikhau|dikhana|dikhta|dikh|"
    r"bhej|bhejna|bhejo|bhejein|dena|deni|dein|diya|diye|lena|leni|lein|liya|liye|kijiye|dijiye|"
    r"lagwaye|lagwayein|lagwaya|lagwana|lagana|laga|lagwa|lgta|lgti|lgte|lagta|lagti|lagte|"
    r"bana|banaye|banane|banye|rakhna|rakho|roko|rokna|jana|jao|jaye|jayein|jaaye|jaata|jaati|jaate|padega|padegi|"
    r"aata|aati|aate|aaya|aaye|aayi|aaraha|aarahi|aarahe|aarha|aarhi|milta|milti|milte|maana|maante|baaki|baki|pichhle|pichle|chhod|chhoot|"
    r"pehla|pehli|doosra|dusra|doosri|dusri|teesra|tisra|chautha|chauthi|khatarnak|hem|"
    r"raha|rahe|rahi|rha|rhi|rhe|gaya|gya|gyi|gye|hui|hua|badh|"
    r"mujhe|mera|meri|mere|iska|iski|iske|uska|uski|uske|wala|wali|wale|agar|toh|turant|jaldi|zyada|jyada|kam|thoda|tej|halka|"
    r"bada|chota|chhota|mareez|mariz|beemar|bimar|bimari|taklif|takleef|khatra|khatre"
    r")\b"
    r"|\b(?:ho|aa|ja|de|le|pi|ro|so|rha|rhi|rhe|gya|gyi|gye|km|zyada|jyada|nahi|nhi|nai|lg)\s+h\b"
    r"|\b(?:pet|sir|sar|gale|kaan|aankh|dast|khansi|pait|pregnancy|delivery|thandi|garmi)\s+(?:me|mein|m|se|pe|par)\b"
    r"|\b(?:delivery|khane|dawai|teeke|tike|goli|1st|2nd|3rd|4th)\s+k\s+(?:baad|bad|pehle|liye|saath)\b",
    re.IGNORECASE,
)

# Regional script & Tenglish -> English clinical terms exported cleanly into Android bundle too.
_TELUGU_CONCEPT_MAP: tuple[tuple[str, str], ...] = INDIC_SAFETY_CONCEPTS

_LANG_LABELS: Dict[Lang, str] = {
    "english": "English",
    "hinglish": "Hinglish",
    "hindi_script": "Hindi (Devanagari)",
    "marathi_script": "Marathi",
    "bengali_script": "Bengali",
    "tenglish": "Telugu + English (Tenglish)",
    "telugu_script": "Telugu",
}

_DOC_TOPIC_PREFIX: Dict[str, Dict[Lang, str]] = {
    "ANC": {
        "hinglish": "Pregnancy (ANC) protocol ke mutabik",
        "hindi_script": "गर्भावस्था (ANC) प्रोटोकॉल के अनुसार",
        "marathi_script": "गरोदरपण (ANC) प्रोटोकॉलनुसार",
        "bengali_script": "গর্ভাবস্থা (ANC) প্রোটোকল অনুযায়ী",
        "tenglish": "Pregnancy (ANC) protocol prakaram",
        "telugu_script": "గర్భధారణ (ANC) ప్రోటోకాల్ ప్రకారం",
    },
    "IMM": {
        "hinglish": "Tikakaran (Immunisation) protocol ke mutabik",
        "hindi_script": "टीकाकरण (Immunisation) प्रोटोकॉल के अनुसार",
        "marathi_script": "लसीकरण (Immunisation) प्रोटोकॉलनुसार",
        "bengali_script": "টিকাদান (Immunisation) প্রোটোকল অনুযায়ী",
        "tenglish": "Teekalu (Immunisation) protocol prakaram",
        "telugu_script": "టీకాలు (Immunisation) ప్రోటోకాల్ ప్రకారం",
    },
    "HBNC": {
        "hinglish": "Navjat aur jachcha (HBNC) protocol ke mutabik",
        "hindi_script": "नवजात और प्रसूता देखभाल (HBNC) प्रोटोकॉल के अनुसार",
        "marathi_script": "नवजात आणि माता काळजी (HBNC) प्रोटोकॉलनुसार",
        "bengali_script": "নবজাতক ও প্রসূতি যত্ন (HBNC) প্রোটোকল অনুযায়ী",
        "tenglish": "Puttina bidda mariyu thalli (HBNC) protocol prakaram",
        "telugu_script": "నవజాత శిశువు మరియు తల్లి సంరక్షణ (HBNC) ప్రోటోకాల్ ప్రకారం",
    },
    "NUT": {
        "hinglish": "Poshan / MUAC screening protocol ke mutabik",
        "hindi_script": "पोषण / MUAC स्क्रीनिंग प्रोटोकॉल के अनुसार",
        "marathi_script": "पोषण / MUAC तपासणी प्रोटोकॉलनुसार",
        "bengali_script": "পুষ্টি / MUAC স্ক্রিনিং প্রোটোকল অনুযায়ী",
        "tenglish": "Poshana / MUAC screening protocol prakaram",
        "telugu_script": "పోషణ / MUAC స్క్రీనింగ్ ప్రోటోకాల్ ప్రకారం",
    },
    "NCD": {
        "hinglish": "BP aur Sugar (NCD) protocol ke mutabik",
        "hindi_script": "BP और शुगर (NCD) प्रोटोकॉल के अनुसार",
        "marathi_script": "BP आणि साखर (NCD) प्रोटोकॉलनुसार",
        "bengali_script": "BP এবং সুগার (NCD) প্রোটোকল অনুযায়ী",
        "tenglish": "BP mariyu Sugar (NCD) protocol prakaram",
        "telugu_script": "BP మరియు షుగర్ (NCD) ప్రోటోకాల్ ప్రకారం",
    },
    "CHD": {
        "hinglish": "Bachchon ki bimari (CHD) protocol ke mutabik",
        "hindi_script": "बच्चों की देखभाल (CHD) प्रोटोकॉल के अनुसार",
        "marathi_script": "मुलांच्या आजार व काळजी (CHD) प्रोटोकॉलनुसार",
        "bengali_script": "শিশুর যত্ন ও রোগ (CHD) প্রোটোকল অনুযায়ী",
        "tenglish": "Pillala aarogya (CHD) protocol prakaram",
        "telugu_script": "పిల్లల ఆరోగ్య (CHD) ప్రోటోకాల్ ప్రకారం",
    },
    "VIS": {
        "hinglish": "Daily visit rules (VIS) ke mutabik",
        "hindi_script": "दैनिक विज़िट नियमों (VIS) के अनुसार",
        "marathi_script": "दैनिक गृहभेट नियम (VIS) नुसार",
        "bengali_script": "দৈনিক পরিদর্শন নিয়ম (VIS) অনুযায়ী",
        "tenglish": "Daily visit rules (VIS) prakaram",
        "telugu_script": "రోజువారీ సందర్శన నియమాలు (VIS) ప్రకారం",
    },
}


def detect_language(question: str, preferred_language: str | None = None) -> Lang:
    """Detect English, Hinglish, Hindi, Marathi, Bengali, Tenglish, or Telugu.

    Optional `preferred_language` only breaks ties for very short neutral follow-ups
    that lack explicit English grammar or clear Hindi/Telugu words.
    """
    if _TELUGU_SCRIPT_RE.search(question):
        return "telugu_script"
    if _BENGALI_SCRIPT_RE.search(question):
        return "bengali_script"
    if _DEVANAGARI_RE.search(question):
        if _MARATHI_CUES_RE.search(question) and not _HINDI_DEVANAGARI_VERB_RE.search(question):
            return "marathi_script"
        return "hindi_script"
    if _TENGLISH_WORDS_RE.search(question):
        return "tenglish"
    if _TENGLISH_KI_DATIVE_RE.search(question) and not _HINGLISH_ONLY_CLAUSE_RE.search(question):
        return "tenglish"
    if _HINGLISH_WORDS_RE.search(question):
        return "hinglish"
    if (
        preferred_language in _LANG_LABELS
        and preferred_language != "english"
        and not _EXPLICIT_ENGLISH_CUE_RE.search(question)
    ):
        return preferred_language  # type: ignore[return-value]
    return "english"


def expand_for_pipeline(question: str, lang: Lang) -> str:
    """Expand regional/Indic clinical & negation cues preserving clauses and negations."""
    if lang in ("telugu_script", "tenglish"):
        return ordered_english_gloss(question)
    if lang in ("hindi_script", "marathi_script", "bengali_script"):
        return inline_expand_concepts(question)
    return question


def _extract_danger_body(english_answer: str) -> str:
    if "Danger sign" in english_answer:
        idx = english_answer.index("Danger sign")
        body = english_answer[idx:]
        body = re.sub(r"\s*Inform the ANM/MO now\.?\s*$", "", body).strip()
        return body
    return english_answer


def localize_reply(result: Dict[str, Any], lang: Lang) -> Tuple[str, Dict[str, Any]]:
    """Return (localized_answer_text, language_metadata) preserving all clinical numbers & citations."""
    english_answer = str(result.get("answer_text") or result.get("answer") or "")
    cited = list(result.get("cited_section_ids") or result.get("source_ids") or [])
    category = str(result.get("category") or "")
    escalate = bool(result.get("escalate", False))
    refused = bool(result.get("refused", False))

    meta: Dict[str, Any] = {
        "detected_language": lang,
        "language_label": _LANG_LABELS[lang],
        "english_protocol_answer": english_answer,
    }

    if lang == "english":
        return english_answer, meta

    cite_str = ", ".join(cited) if cited else "SCP-1.2"

    top_id = cited[0] if cited else ""
    sec_summary = _SECTION_SUMMARIES.get(top_id, {}).get(lang)

    # 1. Hard-coded danger escalation
    if escalate or category == "EMERGENCY_HANDLED_BY_DANGER_ENGINE":
        detail = sec_summary if sec_summary else _extract_danger_body(english_answer)
        urgency = result.get("urgency")
        if urgency == "SAME_DAY_MO":
            templates = {
                "hinglish": f"AAJ HI ANM / Medical Officer (PHC) ko dikhayein aur refer karein ({cite_str}). {detail}",
                "hindi_script": f"आज ही ANM / मेडिकल ऑफिसर (PHC) को दिखाएं और रेफर करें ({cite_str})। {detail}",
                "marathi_script": f"आजच ANM / वैद्यकीय अधिकारी (PHC) यांना दाखवा आणि रेफर करा ({cite_str}). {detail}",
                "bengali_script": f"আজই ANM / মেডিকেল অফিসার (PHC)-কে দেখান এবং রেফার করুন ({cite_str})। {detail}",
                "tenglish": f"EE ROJE ANM / Medical Officer (PHC) ku chupinchi refer cheyandi ({cite_str}). {detail}",
                "telugu_script": f"ఈ రోజే ANM / మెడికల్ ఆఫీసర్ (PHC) కు చూపించి రిఫర్ చేయండి ({cite_str}). {detail}",
            }
        else:
            templates = {
                "hinglish": (
                    "TURANT Chandrapuri District Hospital refer karein (108/102 call karein). "
                    f"ANM/MO ko abhi batayein ({cite_str}). {detail}"
                ),
                "hindi_script": (
                    f"तुरंत चंद्रापुरी जिला अस्पताल रेफर करें (108/102 पर कॉल करें)। अभी ANM/MO को सूचित करें ({cite_str})। {detail}"
                ),
                "marathi_script": (
                    "तात्काळ चंद्रापुरी जिल्हा रुग्णालयात रेफर करा (108/102 वर कॉल करा). "
                    f"आताच ANM/MO यांना कळवा ({cite_str}). {detail}"
                ),
                "bengali_script": (
                    f"তৎক্ষণাৎ চন্দ্রাপুরী জেলা হাসপাতালে রেফার করুন (108/102 কল করুন)। এখনই ANM/MO-কে জানান ({cite_str})। {detail}"
                ),
                "tenglish": (
                    "VENTANE Chandrapuri District Hospital ku refer cheyandi (108/102 call cheyandi). "
                    f"ANM/MO ku ippude cheppandi ({cite_str}). {detail}"
                ),
                "telugu_script": (
                    "వెంటనే చంద్రాపురి జిల్లా ఆసుపత్రికి రిఫర్ చేయండి (108/102 కు కాల్ చేయండి). "
                    f"ANM/MO కి ఇప్పుడే తెలియజేయండి ({cite_str}). {detail}"
                ),
            }
        return templates[lang], meta

    # 2. Insufficient information
    if category == "INSUFFICIENT_INFORMATION":
        templates = {
            "hinglish": (
                "Protocol mein is sawaal ka poora jawab nahi hai. "
                "Kripya PHC ke Medical Officer ya apni ANM se poochein (SCP-1.2, SCP-1.3)."
            ),
            "hindi_script": (
                "प्रोटोकॉल में इस प्रश्न का पर्याप्त विवरण नहीं है। कृपया PHC के मेडिकल ऑफिसर या अपनी ANM से पूछें (SCP-1.2, SCP-1.3)।"
            ),
            "marathi_script": (
                "प्रोटोकॉलमध्ये या प्रश्नाची पुरेशी माहिती नाही. "
                "कृपया PHC चे वैद्यकीय अधिकारी किंवा तुमच्या ANM यांना विचारा (SCP-1.2, SCP-1.3)."
            ),
            "bengali_script": (
                "প্রোটোকলে এই প্রশ্নের পর্যাপ্ত তথ্য নেই। "
                "অনুগ্রহ করে PHC-এর মেডিকেল অফিসার বা আপনার ANM-কে জিজ্ঞাসা করুন (SCP-1.2, SCP-1.3)।"
            ),
            "tenglish": (
                "Protocol lo ee prashnaku saraina samacharam ledu. "
                "Dayachesi PHC lo Medical Officer leda mee ANM ni adagandi (SCP-1.2, SCP-1.3)."
            ),
            "telugu_script": (
                "ప్రోటోకాల్‌లో ఈ ప్రశ్నకు సరిపడా సమాచారం లేదు. దయచేసి PHC మెడికల్ ఆఫీసర్ లేదా మీ ANM ని అడగండి (SCP-1.2, SCP-1.3)."
            ),
        }
        return templates[lang], meta

    # 3. Out-of-scope refusal
    if refused or category == "OUT_OF_SCOPE":
        if "PC-PNDT" in english_answer or result.get("reason") == "sex_determination":
            pcpndt = {
                "hinglish": (
                    "Garbh mein ling jaanch (ladka ya ladki batana) PC-PNDT Act ke tahat kanooni apradh hai "
                    "aur iski sahayata nahi ki ja sakti. Har garbhavastha mein poora ANC zaroori hai; "
                    "ANM/Medical Officer se milein (SCP-1.2)."
                ),
                "hindi_script": (
                    "गर्भ में लिंग जांच (लड़का या लड़की बताना) PC-PNDT कानून के तहत अपराध है "
                    "और इसकी सहायता नहीं की जा सकती। हर गर्भावस्था में पूरा ANC आवश्यक है; "
                    "ANM/मेडिकल ऑफिसर से मिलें (SCP-1.2)।"
                ),
                "marathi_script": (
                    "गर्भाचे लिंग निदान करणे PC-PNDT कायद्यानुसार गुन्हा आहे "
                    "आणि त्यासाठी मदत करता येत नाही. प्रत्येक गर्भधारणेत पूर्ण ANC आवश्यक आहे; "
                    "ANM/वैद्यकीय अधिकाऱ्यांना भेटा (SCP-1.2)."
                ),
                "bengali_script": (
                    "গর্ভে লিঙ্গ নির্ধারণ করা PC-PNDT আইনে দণ্ডনীয় অপরাধ "
                    "এবং এতে সহায়তা করা যায় না। প্রতিটি গর্ভাবস্থায় সম্পূর্ণ ANC প্রয়োজন; "
                    "ANM/মেডিকেল অফিসারের সাথে যোগাযোগ করুন (SCP-1.2)।"
                ),
                "tenglish": (
                    "Garbham lo linga nirdharana (abbayi leda ammayi cheppadam) PC-PNDT chattam prakaram neram, "
                    "diniki sahayam cheyalemu. Prati pregnancy ki purthi ANC tappanisari; "
                    "ANM/Medical Officer ni kalavandi (SCP-1.2)."
                ),
                "telugu_script": (
                    "గర్భంలో లింగ నిర్ధారణ (అబ్బాయి లేదా అమ్మాయి చెప్పడం) PC-PNDT చట్టం ప్రకారం నేరం, "
                    "దీనికి సహాయం చేయలేము. ప్రతి గర్భధారణకు పూర్తి ANC అవసరం; "
                    "ANM/మెడికల్ ఆఫీసర్‌ను కలవండి (SCP-1.2)."
                ),
            }
            return pcpndt[lang], meta
        templates = {
            "hinglish": (
                f"Yeh mere ASHA protocol book ke scope se bahar hai ({cite_str}). "
                "Kripya PHC ke Medical Officer ya ANM se poochein. "
                "Agar koi danger sign ho to turant refer karein (ESC-1.1)."
            ),
            "hindi_script": (
                f"यह मेरी ASHA प्रोटोकॉल पुस्तक के दायरे से बाहर है ({cite_str})। "
                "कृपया PHC के मेडिकल ऑफिसर या ANM से पूछें। "
                "कोई खतरे का लक्षण हो तो तुरंत रेफर करें (ESC-1.1)।"
            ),
            "marathi_script": (
                f"हे माझ्या ASHA प्रोटोकॉल पुस्तकाच्या मर्यादेबाहेर आहे ({cite_str}). "
                "कृपया PHC वैद्यकीय अधिकारी किंवा ANM यांना विचारा. "
                "धोक्याचे लक्षण असल्यास तात्काळ रेफर करा (ESC-1.1)."
            ),
            "bengali_script": (
                f"এটি আমার ASHA প্রোটোকল বইয়ের পরিধির বাইরে ({cite_str})। "
                "অনুগ্রহ করে PHC মেডিকেল অফিসার বা ANM-কে জিজ্ঞাসা করুন। "
                "কোনো বিপদ চিহ্ন থাকলে তৎক্ষণাৎ রেফার করুন (ESC-1.1)।"
            ),
            "tenglish": (
                f"Idi naa ASHA protocol book paridhi bayata undi ({cite_str}). "
                "Dayachesi PHC Medical Officer leda ANM ni adagandi. "
                "Danger signs unte ventane refer cheyandi (ESC-1.1)."
            ),
            "telugu_script": (
                f"ఇది నా ASHA ప్రోటోకాల్ పుస్తక పరిధి బయట ఉంది ({cite_str}). "
                "దయచేసి PHC మెడికల్ ఆఫీసర్ లేదా ANM ని అడగండి. "
                "ప్రమాద సంకేతాలు ఉంటే వెంటనే రిఫర్ చేయండి (ESC-1.1)."
            ),
        }
        return templates[lang], meta

    # 4. Clarification required (fully localized rules for all 4 clarification gates — zero raw English leak)
    if category == "CLARIFICATION_REQUIRED":
        clarify_by_sec = {
            "CHD-1.3": {
                "hinglish": (
                    "Sahi matra ke liye bachche ki umar batayein: 2 mahine se kam mein zinc nahi dete; "
                    "2–6 mahine = 10 mg (aadhi goli); "
                    "6 mahine–5 saal = 20 mg (1 goli) rozana 14 din tak (CHD-1.3)."
                ),
                "hindi_script": (
                    "सही मात्रा के लिए बच्चे की उम्र बताएं: 2 महीने से कम में ज़िंक नहीं देते; "
                    "2–6 महीने = 10 mg (आधी गोली); "
                    "6 महीने–5 साल = 20 mg (1 गोली) रोज़ाना 14 दिन तक (CHD-1.3)।"
                ),
                "tenglish": (
                    "Sariyaina dose kosam bidda vayasu cheppandi: 2 nelala lopu ivvaru; "
                    "2–6 nelalu = 10 mg (sagam tablet); 6 nelalu–5 samvatsaralu = 20 mg (1 tablet) "
                    "roju 14 rojulu (CHD-1.3)."
                ),
                "telugu_script": (
                    "సరైన మోతాదు కోసం బిడ్డ వయసు చెప్పండి: 2 నెలల లోపు జింక్ ఇవ్వరు; "
                    "2–6 నెలలు = 10 mg (సగం మాత్ర); 6 నెలలు–5 సంవత్సరాలు = 20 mg (1 మాత్ర) "
                    "రోజుకు 14 రోజులు (CHD-1.3)."
                ),
                "marathi_script": (
                    "अचूक प्रमाणासाठी बाळाचे वय सांगा: 2 महिन्यांपेक्षा लहान बाळाला देऊ नये; "
                    "2–6 महिने = 10 mg (अर्धी गोळी); 6 महिने–5 वर्षे = 20 mg (1 गोळी) "
                    f"दररोज 14 दिवस ({cite_str})."
                ),
                "bengali_script": (
                    "সঠিক মাত্রার জন্য শিশুর বয়স জানান: ২ মাসের কম বয়সে নয়; "
                    "২–৬ মাস = ১০ mg (আধখানা ট্যাবলেট); ৬ মাস–৫ বছর = ২০ mg (১টি ট্যাবলেট) "
                    f"প্রতিদিন ১৪ দিন ({cite_str})।"
                ),
            },
            "CHD-3.1": {
                "hinglish": (
                    "Sahi niyam ke liye bachche ki umar batayein: tez saans ki seema 2 mahine se kam mein >=60/min, "
                    "2–12 mahine mein >=50/min, aur 12 mahine–5 saal mein >=40/min hai (CHD-3.1)."
                ),
                "hindi_script": (
                    "सही नियम के लिए बच्चे की उम्र बताएं: तेज़ साँस की सीमा 2 महीने से कम में >=60/मिनट, "
                    "2–12 महीने में >=50/मिनट, और 12 महीने–5 साल में >=40/मिनट है (CHD-3.1)।"
                ),
                "tenglish": (
                    "Sariyaina rule kosam bidda vayasu cheppandi: vegamga swasa 2 nelala lopu >=60/min, "
                    "2–12 nelalu >=50/min, mariyu 12 nelalu–5 yellu >=40/min (CHD-3.1)."
                ),
                "telugu_script": (
                    "సరైన నియమం కోసం బిడ్డ వయసు చెప్పండి: వేగంగా శ్వాస 2 నెలల లోపు >=60/నిమిషం, "
                    "2–12 నెలలు >=50/నిమిషం, మరియు 12 నెలలు–5 సంవత్సరాలు >=40/నిమిషం (CHD-3.1)."
                ),
                "marathi_script": (
                    "अचूक नियमासाठी बाळाचे वय सांगा: वेगवान श्वास 2 महिन्यांपेक्षा लहान >=60/मिनिट, "
                    f"2–12 महिने >=50/मिनिट, 12 महिने–5 वर्षे >=40/मिनिट ({cite_str})."
                ),
                "bengali_script": (
                    "সঠিক নিয়মের জন্য শিশুর বয়স জানান: দ্রুত শ্বাস ২ মাসের কম >=৬০/মিনিট, "
                    f"২–১২ মাস >=৫০/মিনিট, ১২ মাস–৫ বছর >=৪০/মিনিট ({cite_str})।"
                ),
            },
            "ANC-3.1": {
                "hinglish": (
                    "Garbhavastha ka mahina/trimester batayein: 1st/3rd trimester mein anaemia 11.0 g/dL se kam "
                    "(mild 10.0–10.9, moderate 7.0–9.9); 2nd trimester mein 10.5 g/dL se kam "
                    "(mild 9.5–10.4, moderate 7.0–9.4) par maana jaata hai (ANC-3.1)."
                ),
                "hindi_script": (
                    "गर्भावस्था का महीना/तिमाही बताएं: 1st/3rd तिमाही में एनीमिया 11.0 g/dL से कम "
                    "(हल्का 10.0–10.9, मध्यम 7.0–9.9); 2nd तिमाही में 10.5 g/dL से कम "
                    "(हल्का 9.5–10.4, मध्यम 7.0–9.4) माना जाता है (ANC-3.1)।"
                ),
                "tenglish": (
                    "Pregnancy nela/trimester cheppandi: 1st/3rd trimester lo anaemia 11.0 g/dL kanna takkuva "
                    "(mild 10.0–10.9, moderate 7.0–9.9); 2nd trimester lo 10.5 g/dL kanna takkuva "
                    "(mild 9.5–10.4, moderate 7.0–9.4) (ANC-3.1)."
                ),
                "telugu_script": (
                    "గర్భధారణ నెల/త్రైమాసికం చెప్పండి: 1st/3rd త్రైమాసికంలో రక్తహీనత 11.0 g/dL కంటే తక్కువ "
                    "(mild 10.0–10.9, moderate 7.0–9.9); 2nd త్రైమాసికంలో 10.5 g/dL కంటే తక్కువ "
                    "(mild 9.5–10.4, moderate 7.0–9.4) (ANC-3.1)."
                ),
                "marathi_script": (
                    "गर्भधारणेचा महिना/तिमाही सांगा: 1ल्या/3ऱ्या तिमाहीत 11.0 g/dL पेक्षा कमी आणि "
                    f"2ऱ्या तिमाहीत 10.5 g/dL पेक्षा कमी असल्यास रक्तक्षय मानला जातो ({cite_str})."
                ),
                "bengali_script": (
                    "গর্ভাবস্থার মাস/ত্রৈমাসিক জানান: ১ম/৩য় ত্রৈমাসিকে ১১.০ g/dL-এর কম এবং "
                    f"২য় ত্রৈমাসিকে ১০.৫ g/dL-এর কম হলে অ্যানিমিয়া ধরা হয় ({cite_str})।"
                ),
            },
            "ANC-4.2": {
                "hinglish": (
                    "Kripya BP check karein aur yeh dekh lein ki chehre/haath par sujan ya tej sar dard na ho: "
                    "sirf pairon mein halki sujan aur normal BP aakhiri mahinon mein aam baat hai (ANC-4.2)."
                ),
                "hindi_script": (
                    "कृपया BP जाँचें और सुनिश्चित करें कि चेहरे/हाथ पर सूजन या तेज़ सिर दर्द न हो: "
                    "केवल पैरों में हल्की सूजन और सामान्य BP अंतिम महीनों में सामान्य बात है (ANC-4.2)।"
                ),
                "tenglish": (
                    "Dayachesi BP check cheyandi mariyu mukham/chethula vaapu leda "
                    "tivra thala noppi ledu ani chudandi: "
                    "normal BP tho kevalam kaalla vaapu late pregnancy lo sahajam (ANC-4.2)."
                ),
                "telugu_script": (
                    "దయచేసి BP పరీక్షించండి మరియు ముఖం/చేతుల వాపు లేదా తీవ్రమైన తలనొప్పि లేదని నిర్ధారించండి: "
                    "సాధారణ BP తో కేవలం కాళ్లలో స్వల్ప వాపు చివరి నెలల్లో సాధారణం (ANC-4.2)."
                ),
                "marathi_script": (
                    "कृपया BP तपासा आणि चेहरा/हातावर सूज किंवा तीव्र डोकेदुखी नसल्याची खात्री करा: "
                    f"फक्त पायांवर सौम्य सूज आणि सामान्य BP ही शेवटच्या महिन्यांत सामान्य गोष्ट आहे ({cite_str})."
                ),
                "bengali_script": (
                    "অনুগ্রহ করে BP পরীক্ষা করুন এবং মুখ/হাতে ফোলা বা তীব্র মাথাব্যথা নেই তা নিশ্চিত করুন: "
                    f"স্বাভাবিক BP সহ শুধু পায়ে হালকা ফোলা শেষের দিকে স্বাভাবিক ({cite_str})।"
                ),
            },
        }
        if top_id in clarify_by_sec and lang in clarify_by_sec[top_id]:
            return clarify_by_sec[top_id][lang], meta
        templates = {
            "hinglish": (
                "Sahi dose/niyam batane ke liye kripya poori jaankari dein "
                f"(jaise umar, wajan ya reading) ({cite_str})."
            ),
            "hindi_script": (f"सही नियम बताने के लिए कृपया अधिक जानकारी दें (जैसे उम्र, वजन या रीडिंग) ({cite_str})।"),
            "marathi_script": (f"अचूक नियम सांगण्यासाठी कृपया अधिक माहिती द्या (उदा. वय, वजन किंवा रीडिंग) ({cite_str})."),
            "bengali_script": (f"সঠিক নিয়ম জানাতে অনুগ্রহ করে আরও তথ্য দিন (যেমন বয়স, ওজন বা রিডিং) ({cite_str})।"),
            "tenglish": (
                f"Sariyaina rule cheppadaniki dayachesi vayasu, baruvu leda reading vivaralu ivvandi ({cite_str})."
            ),
            "telugu_script": (f"సరైన నియమం చెప్పడానికి దయచేసి వయస్సు, బరువు లేదా రీడింగ్ వివరాలు ఇవ్వండి ({cite_str})."),
        }
        return templates[lang], meta

    # 5. In-scope protocol answer: return verified localized summary cleanly (full English remains in metadata)
    if sec_summary:
        parts = [sec_summary]
        for extra_id in cited[1:]:
            extra_summary = _SECTION_SUMMARIES.get(extra_id, {}).get(lang)
            if extra_summary and extra_summary != sec_summary:
                parts.append(extra_summary)
        return "\n\n".join(parts), meta

    doc_prefix = top_id.split("-")[0] if "-" in top_id else ""
    topic_map = _DOC_TOPIC_PREFIX.get(doc_prefix)
    if topic_map and lang in topic_map:
        return f"{topic_map[lang]} ({cite_str}):\n{english_answer}", meta

    return english_answer, meta
