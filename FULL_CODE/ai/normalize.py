import re
import unicodedata


def fold(text):
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[^\w\s/.\u0900-\u0D7F-]", " ", t)  # keep Indic scripts & vowel marks, '/', '.', '-'
    t = re.sub(
        r"\bfeet\b|(?<=[a-z])(aa|ee|oo)",
        lambda m: "feet" if m.group(1) is None else {"aa": "a", "ee": "i", "oo": "u"}[m.group(1)],
        t,
    )
    t = t.replace("w", "v")
    return re.sub(r"\s+", " ", t).strip()


def tokens(text):
    return fold(text).split()


STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "he",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "she",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "which",
        "who",
        "will",
        "with",
        "how",
        "ab",
        "abhi",
        "bhi",
        "ek",
        "hai",
        "hain",
        "ho",
        "hu",
        "ka",
        "kab",
        "kar",
        "kare",
        "karein",
        "karna",
        "ke",
        "ki",
        "ko",
        "koi",
        "kya",
        "li",
        "liye",
        "me",
        "mein",
        "na",
        "nahi",
        "par",
        "pe",
        "raha",
        "rahe",
        "rahi",
        "se",
        "tha",
        "theek",
        "thi",
        "un",
        "unka",
        "unki",
        "unko",
        "us",
        "uska",
        "wo",
    }
)


def bm_tokens(text: str) -> list[str]:
    """Tokenize with fold() while filtering conversational stopwords and 1-char noise."""
    return [t for t in tokens(text) if t not in STOPWORDS and len(t) > 1]
