"""Advisory textbook meaning-preservation checker (PRD Section 6.14).

Splits a simplified explanation into atomic factual claims, aligns each claim
against retrieved source textbook sentences using TF-IDF cosine similarity,
optionally runs a local pretrained NLI model (when available offline/cached),
and ALWAYS combines results with targeted deterministic rule checks for:
  - Numbers, units, and dates
  - Negation and polarity/antonym flips
  - Dropped or distorted conditions and exceptions
  - Technical-term / symbol drift

Output is explicitly marked advisory; it does not claim perfect factual verification.
"""

from __future__ import annotations

import os
import re
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ADVISORY_NOTICE = (
    "Advisory check only — automated meaning-preservation checks help surface potential "
    "numeric/unit changes, negation flips, dropped conditions, or technical-term drift, "
    "but do not guarantee perfect factual verification. Always verify against the source textbook."
)

DEFAULT_NLI_MODEL = "cross-encoder/nli-deberta-v3-small"
FALLBACK_NLI_MODEL = "MoritzLaurer/DeBERTa-v3-small-mnli-fever-docnli-ling-2c"

_NLI_LOCK = threading.Lock()
_NLI_LOADED = False
_NLI_PIPELINE: Optional[Dict[str, Any]] = None
_NLI_ERROR: Optional[str] = None

# Abbreviations whose trailing period should not split a sentence.
_ABBREVIATIONS = (
    "Dr", "Mr", "Mrs", "Ms", "Prof", "Sr", "Jr", "St", "vs", "etc", "Fig", "Figs",
    "Eq", "Eqs", "No", "Nos", "Ch", "Sec", "Vol", "Art", "Approx", "approx", "al",
    "e.g", "i.e", "p", "pp", "U.S", "U.K", "Ph.D", "M.D",
)
_ABBREV_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(a) for a in _ABBREVIATIONS) + r")\.",
    flags=re.IGNORECASE,
)

# Common stopwords & everyday simplification vocabulary that should never trigger
# technical-term drift flags.
_STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can", "could",
    "did", "do", "does", "doing", "done", "for", "from", "had", "has", "have", "having",
    "he", "her", "here", "hers", "him", "his", "how", "i", "in", "into", "is", "it",
    "its", "itself", "just", "me", "more", "most", "my", "of", "on", "once", "or",
    "other", "our", "ours", "out", "over", "own", "same", "she", "should", "so", "some",
    "such", "than", "that", "the", "their", "theirs", "them", "then", "there", "these",
    "they", "this", "those", "through", "to", "too", "under", "until", "up", "very",
    "was", "we", "were", "what", "when", "where", "which", "who", "whom", "why", "will",
    "with", "would", "you", "your", "yours", "about", "after", "again", "against", "all",
    "also", "any", "because", "before", "between", "both", "but", "during", "each",
    "few", "further", "if", "no", "nor", "not", "now", "off", "only", "same", "while",
}

_COMMON_GENERAL_WORDS: Set[str] = {
    "accurate", "actually", "addition", "already", "amount", "answer", "approach",
    "around", "article", "average", "basically", "become", "becomes", "beginning",
    "behavior", "between", "beyond", "branch", "called", "cannot", "capable", "cases",
    "category", "causes", "central", "certain", "change", "changes", "chapter", "clear",
    "clearly", "common", "compare", "compared", "complete", "complex", "concept",
    "concepts", "condition", "conditions", "connect", "consider", "consists", "constant",
    "contain", "contains", "content", "context", "continue", "control", "correct",
    "create", "created", "creates", "current", "data", "define", "defined", "defines",
    "definition", "degree", "depend", "depends", "describe", "described", "describes",
    "detail", "details", "determine", "develop", "difference", "different", "direct",
    "directly", "distance", "divided", "document", "during", "earlier", "easier",
    "easily", "effect", "effective", "effects", "element", "elements", "enable", "energy",
    "enough", "entire", "equal", "equals", "especially", "essential", "evaluate",
    "events", "every", "evidence", "exact", "exactly", "example", "examples", "except",
    "exist", "exists", "explain", "explained", "explains", "explanation", "expression",
    "factor", "factors", "feature", "features", "figure", "final", "finally", "first",
    "follow", "following", "follows", "force", "forces", "form", "format", "forms",
    "found", "function", "functions", "further", "general", "generally", "generate",
    "given", "gives", "greater", "group", "groups", "growth", "happen", "happens",
    "higher", "however", "human", "idea", "ideas", "identify", "image", "impact",
    "important", "include", "included", "includes", "including", "increase", "increases",
    "increased", "indicate", "indicates", "individual", "information", "initial", "input",
    "inside", "instead", "interest", "internal", "involve", "involved", "involves",
    "issue", "items", "known", "large", "larger", "largest", "later", "layer", "layers",
    "leads", "learn", "learning", "least", "length", "level", "levels", "light", "likely",
    "limit", "limited", "limits", "linear", "lines", "linked", "living", "local",
    "location", "longer", "lower", "major", "makes", "making", "manner", "material",
    "materials", "matter", "maximum", "meaning", "means", "measure", "measured",
    "measurement", "mechanism", "medium", "member", "memory", "method", "methods",
    "middle", "minimum", "minor", "model", "models", "modern", "moment", "motion",
    "movement", "multiple", "natural", "nature", "nearly", "necessary", "needed",
    "negative", "network", "normal", "normally", "noted", "number", "numbers", "object",
    "objects", "observe", "observed", "obtain", "occur", "occurs", "occurred", "often",
    "operate", "operates", "operation", "opposite", "order", "original", "other",
    "others", "outcome", "output", "outside", "overall", "paper", "partial", "particular",
    "parts", "passed", "pattern", "patterns", "people", "percent", "percentage", "perform",
    "performs", "period", "person", "phase", "physical", "place", "places", "plain",
    "point", "points", "portion", "position", "positive", "possible", "power", "practice",
    "predict", "present", "pressure", "prevent", "prevents", "previous", "primary",
    "principle", "problem", "problems", "process", "processes", "produce", "produced",
    "produces", "product", "products", "program", "project", "proper", "property",
    "properties", "provide", "provided", "provides", "public", "purpose", "quality",
    "quantity", "question", "quick", "quickly", "range", "rapid", "rapidly", "rate",
    "rates", "rather", "ratio", "reach", "reaches", "react", "reaction", "reading",
    "ready", "reason", "reasons", "receive", "recent", "record", "reduce", "reduced",
    "reduces", "refer", "refers", "region", "regular", "relate", "related", "relates",
    "relation", "relationship", "relative", "release", "released", "releases", "remain",
    "remains", "remove", "removed", "repeat", "replace", "report", "represent",
    "represents", "require", "required", "requires", "research", "response", "result",
    "results", "retain", "return", "returns", "review", "right", "roughly", "round",
    "rules", "running", "sample", "scale", "science", "score", "search", "second",
    "section", "seems", "select", "selected", "sense", "separate", "sequence", "series",
    "serve", "serves", "service", "session", "setting", "several", "shape", "share",
    "shared", "short", "shorter", "shown", "shows", "signal", "signals", "significant",
    "similar", "simple", "simply", "single", "situation", "sizes", "slower", "small",
    "smaller", "smallest", "social", "solution", "solve", "someone", "something",
    "sometimes", "source", "sources", "space", "special", "specific", "speed", "stage",
    "stages", "standard", "start", "starts", "state", "stated", "states", "statement",
    "status", "steps", "still", "store", "stored", "stores", "strength", "strong",
    "stronger", "structure", "structures", "student", "students", "study", "subject",
    "substance", "summary", "supply", "support", "supported", "supports", "surface",
    "system", "systems", "table", "taken", "takes", "taking", "target", "tasks", "terms",
    "testing", "textbook", "theory", "therefore", "things", "think", "third", "though",
    "thought", "thousand", "three", "times", "together", "topic", "topics", "total",
    "toward", "towards", "track", "transfer", "transport", "treated", "treatment", "trial",
    "trigger", "types", "typical", "typically", "unable", "understand", "understanding",
    "unique", "units", "universal", "unless", "unlike", "update", "upper", "usage",
    "useful", "using", "usual", "usually", "valid", "value", "values", "variable",
    "variables", "variation", "various", "version", "versus", "volume", "water", "waves",
    "weight", "whereas", "whether", "whole", "widely", "within", "without", "words",
    "working", "works", "world", "written", "wrong", "years",
    "summary", "overview", "explanation", "simplified", "basically", "essentially",
    "means", "meaning", "means", "happening", "allows", "allow", "helps", "help",
    "keeps", "keep", "turns", "turn", "moves", "move", "needs", "need", "uses", "use",
    "gets", "get", "puts", "put", "sets", "set", "acts", "act", "works", "work",
    "always", "never", "often", "rarely", "seldom", "mostly", "mainly", "purely",
    "solely", "merely", "strictly", "completely", "totally", "entirely", "fully",
    "decrease", "decreases", "decreased", "decreasing", "disease", "diseases",
    "database", "databases", "purchase", "paraphrase", "rephrase", "phrase", "phrases",
    "please", "erase", "showcase", "released", "releasing", "increasing", "inside", "outside",
    "decide", "decides", "provide", "divide", "divides", "beside", "besides", "reside",
    "slide", "guide", "pride", "stride", "wide", "side", "sides",
}

_COMMON_ACRONYMS: Set[str] = {"US", "UK", "EU", "UN", "AM", "PM", "OK", "ID", "VS", "NO", "EG", "IE", "TV"}

_UNIT_ALIASES: Dict[str, str] = {
    "%": "%",
    "percent": "%",
    "percentage": "%",
    "pct": "%",
    "mg": "mg",
    "milligram": "mg",
    "milligrams": "mg",
    "g": "g",
    "gm": "g",
    "gram": "g",
    "grams": "g",
    "kg": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "mcg": "mcg",
    "ug": "mcg",
    "µg": "mcg",
    "microgram": "mcg",
    "micrograms": "mcg",
    "ml": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "l": "l",
    "liter": "l",
    "liters": "l",
    "litre": "l",
    "litres": "l",
    "mm": "mm",
    "millimeter": "mm",
    "millimeters": "mm",
    "cm": "cm",
    "centimeter": "cm",
    "centimeters": "cm",
    "m": "m",
    "meter": "m",
    "meters": "m",
    "metre": "m",
    "metres": "m",
    "km": "km",
    "kilometer": "km",
    "kilometers": "km",
    "kilometre": "km",
    "kilometres": "km",
    "ms": "ms",
    "millisecond": "ms",
    "milliseconds": "ms",
    "s": "s",
    "sec": "s",
    "secs": "s",
    "second": "s",
    "seconds": "s",
    "min": "min",
    "mins": "min",
    "minute": "min",
    "minutes": "min",
    "h": "h",
    "hr": "h",
    "hrs": "h",
    "hour": "h",
    "hours": "h",
    "day": "day",
    "days": "day",
    "week": "week",
    "weeks": "week",
    "month": "month",
    "months": "month",
    "year": "year",
    "years": "year",
    "yr": "year",
    "yrs": "year",
    "°c": "c",
    "c": "c",
    "celsius": "c",
    "°f": "f",
    "f": "f",
    "fahrenheit": "f",
    "kelvin": "k",
    "k": "k",
    "hz": "hz",
    "khz": "khz",
    "mhz": "mhz",
    "ghz": "ghz",
    "kb": "kb",
    "mb": "mb",
    "gb": "gb",
    "tb": "tb",
    "mol": "mol",
    "mmol": "mmol",
    "mmhg": "mmhg",
    "bpm": "bpm",
    "kcal": "kcal",
    "cal": "cal",
    "j": "j",
    "kj": "kj",
    "kj/mol": "kj/mol",
    "kcal/mol": "kcal/mol",
    "ev": "ev",
    "w": "w",
    "kw": "kw",
    "v": "v",
    "mv": "mv",
    "a": "a",
    "ma": "ma",
    "m/s^2": "m/s^2",
    "m/s²": "m/s^2",
    "m/s": "m/s",
    "km/h": "km/h",
    "mph": "mph",
    "pa": "pa",
    "kpa": "kpa",
    "atm": "atm",
    "ph": "ph",
    "bit": "bit",
    "bits": "bit",
    "byte": "byte",
    "bytes": "byte",
    "nm": "nm",
    "um": "um",
    "µm": "um",
}

# Single-letter SI symbols that can collide with ordinary lowercase English words (e.g. "1 a day").
_CASE_SENSITIVE_SINGLE_UNITS: Set[str] = {"a"}

_UNIT_PATTERN_STR = "|".join(
    sorted((re.escape(u) for u in _UNIT_ALIASES.keys()), key=len, reverse=True)
)
_QUANTITY_RE = re.compile(
    rf"(?<![a-zA-Z0-9_])([+-]?\d+(?:,\d{{3}})*(?:\.\d+)?)\s*({_UNIT_PATTERN_STR})(?![a-zA-Z])",
    flags=re.IGNORECASE,
)
_STANDALONE_NUM_RE = re.compile(r"(?<![a-zA-Z0-9_])([+-]?\d+(?:,\d{3})*(?:\.\d+)?)(?![a-zA-Z0-9_%])")
_YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20\d{2}|2100)\b")

_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|none|neither|nor|cannot|can't|won't|don't|doesn't|didn't|"
    r"isn't|aren't|wasn't|weren't|shouldn't|wouldn't|couldn't|hasn't|haven't|hadn't|"
    r"without|lack|lacks|lacking|absent|unable|impossible|false|incorrect|wrong|"
    r"fail\s+to|fails\s+to|failed\s+to|does\s+not|do\s+not|did\s+not|is\s+not|are\s+not)\b",
    flags=re.IGNORECASE,
)

_ANTONYM_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("increase", "decrease"),
    ("increases", "decreases"),
    ("increased", "decreased"),
    ("increasing", "decreasing"),
    ("increases", "reduces"),
    ("increase", "reduce"),
    ("raises", "lowers"),
    ("raise", "lower"),
    ("raised", "lowered"),
    ("raising", "lowering"),
    ("rises", "falls"),
    ("rise", "fall"),
    ("higher", "lower"),
    ("highest", "lowest"),
    ("high", "low"),
    ("more", "less"),
    ("greater", "less"),
    ("greater", "smaller"),
    ("larger", "smaller"),
    ("largest", "smallest"),
    ("longest", "shortest"),
    ("above", "below"),
    ("before", "after"),
    ("earliest", "latest"),
    ("ascending", "descending"),
    ("inside", "outside"),
    ("internal", "external"),
    ("always", "never"),
    ("all", "none"),
    ("possible", "impossible"),
    ("reversible", "irreversible"),
    ("active", "inactive"),
    ("soluble", "insoluble"),
    ("mutable", "immutable"),
    ("direct", "indirect"),
    ("directly", "inversely"),
    ("dependent", "independent"),
    ("causes", "prevents"),
    ("cause", "prevent"),
    ("allows", "blocks"),
    ("allow", "block"),
    ("promoting", "blocking"),
    ("promotes", "blocks"),
    ("promote", "block"),
    ("promotes", "inhibits"),
    ("promote", "inhibit"),
    ("activates", "inhibits"),
    ("activate", "inhibit"),
    ("stimulates", "inhibits"),
    ("stimulate", "inhibit"),
    ("gains", "loses"),
    ("gain", "lose"),
    ("absorbs", "releases"),
    ("absorb", "release"),
    ("attraction", "repulsion"),
    ("attracts", "repels"),
    ("attract", "repel"),
    ("positive", "negative"),
    ("true", "false"),
    ("valid", "invalid"),
    ("required", "optional"),
    ("necessary", "unnecessary"),
    ("present", "absent"),
    ("exothermic", "endothermic"),
    ("aerobic", "anaerobic"),
    ("convex", "concave"),
    ("open", "closed"),
    ("maximum", "minimum"),
    ("faster", "slower"),
    ("fast", "slow"),
    ("fifo", "lifo"),
    ("synchronous", "asynchronous"),
    ("volatile", "nonvolatile"),
    ("acidic", "basic"),
    ("acidic", "alkaline"),
    ("covalent", "ionic"),
    ("oxidation", "reduction"),
    ("oxidized", "reduced"),
    ("prokaryotic", "eukaryotic"),
    ("prokaryotes", "eukaryotes"),
    ("mitosis", "meiosis"),
    ("dominant", "recessive"),
    ("arteries", "veins"),
    ("artery", "vein"),
    ("converging", "diverging"),
    ("converges", "diverges"),
    ("constructive", "destructive"),
    ("kinetic", "potential"),
    ("elastic", "inelastic"),
    ("conductor", "insulator"),
    ("conductors", "insulators"),
    ("inflation", "deflation"),
    ("surplus", "deficit"),
    ("directed", "undirected"),
    ("cyclic", "acyclic"),
    ("lossless", "lossy"),
    ("symmetric", "asymmetric"),
)

_STRONG_CONDITION_RE = re.compile(
    r"\b(when\s+and\s+only\s+when|only\s+when|only\s+if|provided\s+that|except\s+for|"
    r"under\s+the\s+condition|on\s+condition\s+that|as\s+long\s+as|in\s+the\s+presence\s+of|"
    r"in\s+the\s+absence\s+of|unless|except|excluding|whereas|although|even\s+though|if)\b",
    flags=re.IGNORECASE,
)
_RESTRICTION_RE = re.compile(
    r"\b(only\s+when|only\s+if|exclusively|unless|except\s+for|except|only)\b",
    flags=re.IGNORECASE,
)
_HEDGE_RE = re.compile(
    r"\b(sometimes|usually|often|typically|may|might|in\s+some\s+cases|partially|rarely|most|some)\b",
    flags=re.IGNORECASE,
)
_UNIVERSAL_RE = re.compile(
    r"\b(always|all|every|never|exclusively|guaranteed|in\s+all\s+cases|completely|universally)\b",
    flags=re.IGNORECASE,
)

_BIG_O_RE = re.compile(r"\bO\([^)]{1,30}\)")
_CHEMICAL_OR_MIXED_RE = re.compile(r"\b(?:[A-Z][a-z]?\d+(?:[A-Z][a-z]?\d*)*|[a-z][A-Z][A-Za-z0-9]*)\b")
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,8}(?:-\d+)?\b")
_TECH_SUFFIX_RE = re.compile(
    r"^[a-z]{4,}(?:osis|itis|ase|lysis|sphere|plasm|plast|plasts|chondria|some|somes|"
    r"cyte|cytes|blast|troph|phile|phobe|phage|zyme|zymes|stasis|kinesis|merase|"
    r"logy|metry|graphy|pathy|ide|ides|ium|oid|morph|therm|volt|watt|tron|gen|"
    r"emia|uria|ases|isms|ization|isation|ectomy|scopy)$",
    flags=re.IGNORECASE,
)
_POSSESSIVE_PROPER_RE = re.compile(r"\b([A-Z][a-z]{2,})(?:'s|’s)\b")


def _clean_text(text: str) -> str:
    cleaned = str(text or "")
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"(?m)^\s*#{1,6}\s+", "", cleaned)
    return cleaned.strip()


def _split_into_sentences(text: str) -> List[str]:
    """Split text into clean sentences while preserving decimals and common abbreviations."""
    cleaned = _clean_text(text)
    if not cleaned:
        return []

    sentinel = "\x00"
    sentences: List[str] = []

    for raw_line in re.split(r"[\r\n]+", cleaned):
        line = re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s+", "", raw_line).strip()
        if not line:
            continue
        protected = _ABBREV_PATTERN.sub(lambda m: f"{m.group(1)}{sentinel}", line)
        # Protect decimals like 3.14 or 0.05
        protected = re.sub(r"(\d)\.(\d)", rf"\1{sentinel}\2", protected)
        # Split on sentence-ending punctuation
        parts = re.split(r"(?<=[.!?])\s+", protected)
        for part in parts:
            restored = part.replace(sentinel, ".").strip()
            if restored:
                sentences.append(restored)
    return sentences


def split_claims(simplified_text: str) -> List[str]:
    """Split a simplified explanation into atomic factual claims."""
    raw_sentences = _split_into_sentences(simplified_text)
    claims: List[str] = []
    for sent in raw_sentences:
        # Split semicolons into atomic claims when both clauses are meaningful
        sub_parts = [p.strip() for p in re.split(r";\s+", sent) if p.strip()]
        for part in sub_parts:
            # Skip heading-only labels like "Key points:" if there are multiple items
            if part.endswith(":") and len(part.split()) <= 5 and len(raw_sentences) > 1:
                continue
            words = re.findall(r"[A-Za-z0-9]+", part)
            if len(words) < 3 and len(raw_sentences) > 1:
                continue
            claims.append(part)
    if not claims and (simplified_text or "").strip():
        claims.append(_clean_text(simplified_text))
    return claims


def extract_source_sentences(
    source_passages: Union[str, Sequence[Union[str, Dict[str, Any]]]]
) -> List[Dict[str, Any]]:
    """Flatten textbook passages into sentence records preserving page/file metadata."""
    if isinstance(source_passages, str):
        passages: List[Dict[str, Any]] = [{"text": source_passages, "page_number": None}]
    else:
        passages = []
        for item in source_passages or []:
            if isinstance(item, str):
                if item.strip():
                    passages.append({"text": item, "page_number": None})
            elif isinstance(item, dict):
                text = str(item.get("text") or item.get("source") or item.get("content") or "").strip()
                if text:
                    page = item.get("page_number")
                    if page is None:
                        page = item.get("source_page", item.get("page"))
                    passages.append({
                        "text": text,
                        "page_number": page,
                        "filename": item.get("filename") or item.get("document"),
                    })

    records: List[Dict[str, Any]] = []
    for idx, passage in enumerate(passages):
        sents = _split_into_sentences(passage["text"])
        for sent in sents:
            if len(re.findall(r"[A-Za-z0-9]+", sent)) < 2:
                continue
            records.append({
                "text": sent,
                "page_number": passage.get("page_number"),
                "filename": passage.get("filename"),
                "passage_index": idx,
            })
    return records


def _content_tokens(text: str) -> Set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {t for t in tokens if len(t) >= 2 and t not in _STOPWORDS}


def _stem_like(token: str) -> str:
    t = token.lower()
    for suffix in ("ings", "ing", "edly", "ed", "ies", "es", "s", "ly"):
        if len(t) > len(suffix) + 3 and t.endswith(suffix):
            return t[:-len(suffix)]
    return t


def _align_claims_to_sources(
    claims: List[str],
    source_sentences: List[Dict[str, Any]],
    top_k: int = 2,
) -> List[List[Dict[str, Any]]]:
    """Align each claim to top 1-2 source sentences via TF-IDF cosine similarity."""
    if not claims or not source_sentences:
        return [[] for _ in claims]

    source_texts = [s["text"] for s in source_sentences]
    sim_matrix = None
    try:
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english", sublinear_tf=True)
        corpus = source_texts + claims
        matrix = vectorizer.fit_transform(corpus)
        src_mat = matrix[: len(source_texts)]
        claim_mat = matrix[len(source_texts) :]
        sim_matrix = cosine_similarity(claim_mat, src_mat)
    except ValueError:
        sim_matrix = None

    alignments: List[List[Dict[str, Any]]] = []
    src_token_sets = [_content_tokens(t) for t in source_texts]
    src_stem_sets = [{_stem_like(w) for w in toks} for toks in src_token_sets]

    for c_idx, claim in enumerate(claims):
        c_toks = _content_tokens(claim)
        c_stems = {_stem_like(w) for w in c_toks}
        scored: List[Tuple[float, float, int]] = []
        for s_idx in range(len(source_sentences)):
            tfidf_score = float(sim_matrix[c_idx][s_idx]) if sim_matrix is not None else 0.0
            s_stems = src_stem_sets[s_idx]
            if c_stems and s_stems:
                overlap = len(c_stems & s_stems) / max(1, len(c_stems))
            else:
                overlap = 0.0
            # Blend TF-IDF cosine similarity with stem overlap so short technical
            # sentences with symbols/numbers still align accurately.
            combined = 0.72 * tfidf_score + 0.28 * overlap if sim_matrix is not None else overlap
            scored.append((combined, tfidf_score, s_idx))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        picked: List[Dict[str, Any]] = []
        best_combined = scored[0][0] if scored else 0.0
        for rank, (comb, tfidf_s, s_idx) in enumerate(scored[:top_k]):
            if rank > 0 and (comb < 0.14 or comb < 0.55 * best_combined):
                continue
            item = dict(source_sentences[s_idx])
            item["similarity"] = round(float(comb), 4)
            item["tfidf_similarity"] = round(float(tfidf_s), 4)
            picked.append(item)
        alignments.append(picked)
    return alignments


def _parse_number(raw: str) -> Optional[float]:
    try:
        return float(raw.replace(",", ""))
    except (ValueError, TypeError):
        return None


def _extract_quantities(text: str) -> List[Tuple[float, str, str]]:
    """Return list of (numeric_value, canonical_unit, raw_display)."""
    results: List[Tuple[float, str, str]] = []
    for match in _QUANTITY_RE.finditer(text):
        raw_unit_token = match.group(2)
        unit_raw = raw_unit_token.lower()
        if unit_raw in _CASE_SENSITIVE_SINGLE_UNITS and raw_unit_token != raw_unit_token.upper():
            continue
        val = _parse_number(match.group(1))
        unit = _UNIT_ALIASES.get(unit_raw, unit_raw)
        if val is not None:
            results.append((val, unit, match.group(0).strip()))
    return results


def _extract_standalone_numbers(text: str) -> List[Tuple[float, str]]:
    """Extract numeric tokens (excluding numbers already matched with units)."""
    masked = _QUANTITY_RE.sub(" ", text)
    results: List[Tuple[float, str]] = []
    for match in _STANDALONE_NUM_RE.finditer(masked):
        val = _parse_number(match.group(1))
        if val is not None:
            results.append((val, match.group(1)))
    return results


def _numbers_close(a: float, b: float) -> bool:
    if a == b:
        return True
    return abs(a - b) <= max(1e-6, 1e-4 * max(abs(a), abs(b)))


def _check_numbers_units_dates(claim: str, evidence_text: str, full_source_text: str) -> List[Dict[str, str]]:
    flags: List[Dict[str, str]] = []

    claim_quants = _extract_quantities(claim)
    ev_quants = _extract_quantities(evidence_text)
    full_quants = _extract_quantities(full_source_text)

    for c_val, c_unit, c_raw in claim_quants:
        exact_in_source = any(_numbers_close(c_val, s_val) and c_unit == s_unit for s_val, s_unit, _ in full_quants)
        if exact_in_source:
            continue

        same_unit_ev = [q for q in ev_quants if q[1] == c_unit]
        same_val_diff_unit_ev = [q for q in ev_quants if _numbers_close(q[0], c_val) and q[1] != c_unit]

        if same_unit_ev:
            src_disp = ", ".join(sorted({q[2] for q in same_unit_ev}))
            flags.append({
                "type": "number_unit",
                "severity": "contradiction",
                "message": f"Numeric value mismatch: claim states '{c_raw}' while source states '{src_disp}'.",
            })
        elif same_val_diff_unit_ev:
            src_disp = ", ".join(sorted({q[2] for q in same_val_diff_unit_ev}))
            flags.append({
                "type": "number_unit",
                "severity": "contradiction",
                "message": f"Unit mismatch: claim states '{c_raw}' while source states '{src_disp}'.",
            })
        elif ev_quants:
            src_disp = ", ".join(sorted({q[2] for q in ev_quants[:3]}))
            flags.append({
                "type": "number_unit",
                "severity": "contradiction",
                "message": f"Quantity mismatch: claim states '{c_raw}' which conflicts with source value(s) '{src_disp}'.",
            })
        else:
            flags.append({
                "type": "number_unit",
                "severity": "warning",
                "message": f"Ungrounded quantity '{c_raw}' does not appear in the source passage.",
            })

    # Years / dates check
    claim_years = set(_YEAR_RE.findall(claim))
    ev_years = set(_YEAR_RE.findall(evidence_text))
    full_years = set(_YEAR_RE.findall(full_source_text))
    missing_years = claim_years - full_years
    if missing_years:
        if ev_years:
            flags.append({
                "type": "number_unit",
                "severity": "contradiction",
                "message": (
                    f"Year/date mismatch: claim cites {', '.join(sorted(missing_years))} "
                    f"while source cites {', '.join(sorted(ev_years))}."
                ),
            })
        else:
            flags.append({
                "type": "number_unit",
                "severity": "warning",
                "message": f"Year/date {', '.join(sorted(missing_years))} is not present in the source passage.",
            })

    # Standalone numbers (excluding years already handled)
    claim_nums = [(v, r) for v, r in _extract_standalone_numbers(claim) if r not in claim_years]
    ev_nums = [(v, r) for v, r in _extract_standalone_numbers(evidence_text) if r not in ev_years]
    full_nums = [(v, r) for v, r in _extract_standalone_numbers(full_source_text) if r not in full_years]
    # Also include quantity bare values from full source so "10" isn't flagged when source says "10 mg"
    full_all_vals = [v for v, _ in full_nums] + [v for v, _, _ in full_quants]
    ev_all_vals = [(v, r) for v, r in ev_nums] + [(v, raw) for v, _, raw in ev_quants]

    for c_val, c_raw in claim_nums:
        if any(_numbers_close(c_val, s_val) for s_val in full_all_vals):
            continue
        if ev_all_vals:
            src_disp = ", ".join(sorted({r for _, r in ev_all_vals[:3]}))
            flags.append({
                "type": "number_unit",
                "severity": "contradiction",
                "message": f"Number mismatch: claim states '{c_raw}' while source states '{src_disp}'.",
            })
        else:
            flags.append({
                "type": "number_unit",
                "severity": "warning",
                "message": f"Numeric value '{c_raw}' is not mentioned in the source passage.",
            })

    return flags


def _negation_modifies_term(text: str, term: str) -> bool:
    """Return True if a negation cue immediately precedes `term` (within 2 intervening words)."""
    pattern = re.compile(
        rf"\b(?:not|never|no|cannot|can't|won't|don't|doesn't|didn't|isn't|aren't|wasn't|weren't)\b"
        rf"(?:\s+[a-z]+){{0,2}}\s+\b{re.escape(term)}\b",
        flags=re.IGNORECASE,
    )
    return bool(pattern.search(text))


def _check_negation_flip(claim: str, evidence_text: str, overlap_ratio: float) -> List[Dict[str, str]]:
    flags: List[Dict[str, str]] = []
    if not evidence_text or overlap_ratio < 0.12:
        return flags

    claim_negs = _NEGATION_RE.findall(claim)
    ev_negs = _NEGATION_RE.findall(evidence_text)
    claim_neg_parity = len(claim_negs) % 2
    ev_neg_parity = len(ev_negs) % 2

    claim_words = set(re.findall(r"[a-z]+", claim.lower()))
    ev_words = set(re.findall(r"[a-z]+", evidence_text.lower()))

    flipped_antonyms: List[Tuple[str, str]] = []
    for a, b in _ANTONYM_PAIRS:
        if a in claim_words and b in ev_words and a not in ev_words and b not in claim_words:
            flipped_antonyms.append((a, b))
        elif b in claim_words and a in ev_words and b not in ev_words and a not in claim_words:
            flipped_antonyms.append((b, a))

    # Only treat (negation flip + antonym flip) as a meaning-preserving double negation
    # when the negation actually modifies the flipped antonym locally (e.g. "does not decrease"
    # vs "increases"), rather than reinforcing separate clauses ("immutable ... cannot" vs "mutable ... can").
    cancelling_double_flip = False
    if claim_neg_parity != ev_neg_parity and flipped_antonyms:
        c_term, s_term = flipped_antonyms[0]
        if (claim_neg_parity == 1 and _negation_modifies_term(claim, c_term)) or (
            ev_neg_parity == 1 and _negation_modifies_term(evidence_text, s_term)
        ):
            cancelling_double_flip = True

    if claim_neg_parity != ev_neg_parity and not cancelling_double_flip:
        if claim_neg_parity == 1:
            cue = claim_negs[0]
            msg = f"Negation flip: claim introduces negation ('{cue}') that reverses the positive source statement."
        else:
            cue = ev_negs[0]
            msg = f"Negation flip: claim omits source negation ('{cue}'), reversing its polarity."
        flags.append({"type": "negation", "severity": "contradiction", "message": msg})
    elif flipped_antonyms and not cancelling_double_flip:
        c_term, s_term = flipped_antonyms[0]
        flags.append({
            "type": "negation",
            "severity": "contradiction",
            "message": f"Polarity/direction reversal: claim says '{c_term}' while source says '{s_term}'.",
        })

    return flags


def _check_condition_drop(claim: str, evidence_text: str, overlap_ratio: float) -> List[Dict[str, str]]:
    flags: List[Dict[str, str]] = []
    if not evidence_text or overlap_ratio < 0.12:
        return flags

    ev_conds = [m.group(1).lower() for m in _STRONG_CONDITION_RE.finditer(evidence_text)]
    claim_conds = [m.group(1).lower() for m in _STRONG_CONDITION_RE.finditer(claim)]
    ev_hedges = [m.group(1).lower() for m in _HEDGE_RE.finditer(evidence_text)]
    claim_universals = [m.group(1).lower() for m in _UNIVERSAL_RE.finditer(claim)]
    ev_universals = [m.group(1).lower() for m in _UNIVERSAL_RE.finditer(evidence_text)]
    claim_restricts = [m.group(1).lower() for m in _RESTRICTION_RE.finditer(claim)]
    ev_restricts = [m.group(1).lower() for m in _RESTRICTION_RE.finditer(evidence_text)]

    if ev_conds and not claim_conds:
        dropped = ", ".join(sorted(set(ev_conds)))
        if claim_universals:
            univ = ", ".join(sorted(set(claim_universals)))
            flags.append({
                "type": "condition",
                "severity": "contradiction",
                "message": (
                    f"Overgeneralization: claim uses '{univ}' while dropping the source "
                    f"condition/exception ('{dropped}')."
                ),
            })
        else:
            flags.append({
                "type": "condition",
                "severity": "warning",
                "message": f"Condition or exception dropped: source qualifies this with '{dropped}'.",
            })
    elif ev_hedges and claim_universals and not ev_universals:
        flags.append({
            "type": "condition",
            "severity": "contradiction",
            "message": (
                f"Overgeneralization: claim uses absolute language ('{claim_universals[0]}') "
                f"whereas source hedges with '{ev_hedges[0]}'."
            ),
        })

    if claim_restricts and not ev_restricts and not ev_conds:
        flags.append({
            "type": "condition",
            "severity": "warning",
            "message": (
                f"Added restriction: claim introduces '{claim_restricts[0]}' "
                "which is not stated as an exclusive condition in the source."
            ),
        })

    return flags


def _extract_technical_candidates(text: str) -> Dict[str, Set[str]]:
    """Identify domain symbols, acronyms, named terms, and technical-morphology words."""
    big_o = set(_BIG_O_RE.findall(text))
    acronyms = {m for m in _ACRONYM_RE.findall(text) if m not in _COMMON_ACRONYMS}
    chem_mixed = set(_CHEMICAL_OR_MIXED_RE.findall(text))

    # Non-sentence-initial capitalized proper nouns (e.g., Dijkstra, Krebs, Bayes)
    # plus sentence-initial possessive named laws/algorithms (e.g., Kruskal's, Pascal's).
    proper_nouns: Set[str] = set()
    for match in _POSSESSIVE_PROPER_RE.finditer(text):
        word = match.group(1)
        if word.lower() not in _COMMON_GENERAL_WORDS and word.lower() not in _STOPWORDS:
            proper_nouns.add(word)
    tokens_with_pos = list(re.finditer(r"\b([A-Z][a-z]{3,})\b", text))
    for idx, match in enumerate(tokens_with_pos):
        word = match.group(1)
        if match.start() == 0:
            continue
        # Skip if immediately preceded by sentence-ending punctuation or colon
        prefix = text[max(0, match.start() - 3): match.start()]
        if any(ch in prefix for ch in ".!?:;\n"):
            continue
        if word.lower() not in _COMMON_GENERAL_WORDS and word.lower() not in _STOPWORDS:
            proper_nouns.add(word)

    # Technical suffix domain words (e.g., photosynthesis, ribosomes, glycolysis, osmosis)
    domain_words: Set[str] = set()
    for word in re.findall(r"\b[A-Za-z]{6,}\b", text):
        low = word.lower()
        if low in _COMMON_GENERAL_WORDS or low in _STOPWORDS:
            continue
        if _TECH_SUFFIX_RE.match(low):
            domain_words.add(low)

    return {
        "big_o": big_o,
        "acronyms": acronyms,
        "chem_mixed": chem_mixed,
        "proper_nouns": proper_nouns,
        "domain_words": domain_words,
    }


def _check_technical_term_drift(
    claim: str, evidence_text: str, full_source_text: str
) -> List[Dict[str, str]]:
    flags: List[Dict[str, str]] = []
    if not full_source_text:
        return flags

    claim_tech = _extract_technical_candidates(claim)
    ev_tech = _extract_technical_candidates(evidence_text)
    full_lower = full_source_text.lower()
    full_stems = {_stem_like(w) for w in re.findall(r"[a-z0-9]+", full_lower)}

    # 1. Big-O / complexity notation drift
    missing_big_o = {sym for sym in claim_tech["big_o"] if sym.lower() not in full_lower}
    if missing_big_o:
        severity = "contradiction" if ev_tech["big_o"] else "warning"
        if ev_tech["big_o"]:
            msg = (
                f"Complexity/symbol mismatch: claim states {', '.join(sorted(missing_big_o))} "
                f"while source states {', '.join(sorted(ev_tech['big_o']))}."
            )
        else:
            msg = f"Technical notation {', '.join(sorted(missing_big_o))} not found in source passages."
        flags.append({"type": "technical_term", "severity": severity, "message": msg})

    # 2. Acronyms & mixed chemical/biological identifiers (DNA, ATP, mRNA, CO2, TCP, UDP)
    missing_acronyms = {
        term for term in (claim_tech["acronyms"] | claim_tech["chem_mixed"])
        if not re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", full_source_text, flags=re.IGNORECASE)
    }
    if missing_acronyms:
        ev_symbols = ev_tech["acronyms"] | ev_tech["chem_mixed"]
        if ev_symbols and not (missing_acronyms & ev_symbols):
            flags.append({
                "type": "technical_term",
                "severity": "warning",
                "message": (
                    f"Technical symbol/acronym drift: claim uses {', '.join(sorted(missing_acronyms))} "
                    f"which is absent from source (source mentions {', '.join(sorted(ev_symbols))})."
                ),
            })
        else:
            flags.append({
                "type": "technical_term",
                "severity": "warning",
                "message": f"Technical symbol/acronym {', '.join(sorted(missing_acronyms))} is not in the source passages.",
            })

    # 3. Proper nouns & technical-morphology terms absent from source
    missing_named = {
        term for term in claim_tech["proper_nouns"]
        if term.lower() not in full_lower and _stem_like(term) not in full_stems
    }
    missing_domain = {
        term for term in claim_tech["domain_words"]
        if term not in full_lower and _stem_like(term) not in full_stems
    }
    missing_terms = sorted(missing_named | missing_domain)
    if missing_terms:
        flags.append({
            "type": "technical_term",
            "severity": "warning",
            "message": f"Technical term(s) not present in source textbook: {', '.join(missing_terms[:5])}.",
        })

    return flags


def _load_nli_model() -> Optional[Dict[str, Any]]:
    """Lazy-load a local/cached pretrained NLI model without hanging offline."""
    global _NLI_LOADED, _NLI_PIPELINE, _NLI_ERROR
    if (
        os.environ.get("MEANING_NLI_DISABLED", "").strip().lower() in {"1", "true", "yes"}
        or os.environ.get("MEANING_CHECKER_DISABLE_NLI", "").strip().lower() in {"1", "true", "yes"}
    ):
        _NLI_ERROR = "Disabled via environment variable"
        return None
    if _NLI_LOADED:
        return _NLI_PIPELINE
    with _NLI_LOCK:
        if _NLI_LOADED:
            return _NLI_PIPELINE
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except Exception as exc:
            _NLI_ERROR = f"transformers/torch unavailable: {exc}"
            _NLI_LOADED = True
            return None

        primary = os.environ.get("MEANING_NLI_MODEL", DEFAULT_NLI_MODEL).strip() or DEFAULT_NLI_MODEL
        candidates = [primary]
        if FALLBACK_NLI_MODEL not in candidates:
            candidates.append(FALLBACK_NLI_MODEL)
        allow_download = os.environ.get("MEANING_NLI_ALLOW_DOWNLOAD", "").strip().lower() in {"1", "true", "yes"}

        last_err = None
        for model_name in candidates:
            for local_only in ([True, False] if allow_download else [True]):
                try:
                    tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=local_only)
                    model = AutoModelForSequenceClassification.from_pretrained(model_name, local_files_only=local_only)
                    model.eval()
                    id2label = getattr(model.config, "id2label", None) or {}
                    _NLI_PIPELINE = {
                        "model_name": model_name,
                        "tokenizer": tokenizer,
                        "model": model,
                        "torch": torch,
                        "id2label": {int(k): str(v).lower() for k, v in id2label.items()},
                    }
                    _NLI_LOADED = True
                    return _NLI_PIPELINE
                except Exception as exc:
                    last_err = exc
        _NLI_ERROR = f"Local NLI weights unavailable: {last_err}"
        _NLI_LOADED = True
        return None


def _predict_nli(premise: str, hypothesis: str, nli: Dict[str, Any]) -> Tuple[str, float]:
    torch = nli["torch"]
    tokenizer = nli["tokenizer"]
    model = nli["model"]
    id2label = nli["id2label"]

    encoded = tokenizer(
        premise,
        hypothesis,
        truncation=True,
        max_length=512,
        return_tensors="pt",
    )
    with torch.no_grad():
        logits = model(**encoded).logits[0]
        probs = torch.softmax(logits, dim=-1).tolist()

    mapped: Dict[str, float] = {"supported": 0.0, "contradicted": 0.0, "insufficiently_supported": 0.0}
    if id2label and any(any(k in lbl for k in ("entail", "contra", "neut")) for lbl in id2label.values()):
        for idx, prob in enumerate(probs):
            lbl = id2label.get(idx, "")
            if "contra" in lbl:
                mapped["contradicted"] += float(prob)
            elif "not_entail" in lbl or "neut" in lbl:
                mapped["insufficiently_supported"] += float(prob)
            elif "entail" in lbl:
                mapped["supported"] += float(prob)
    elif len(probs) == 3:
        # Standard cross-encoder/nli-deberta-v3-small index order: 0=contradiction, 1=entailment, 2=neutral
        mapped["contradicted"] = float(probs[0])
        mapped["supported"] = float(probs[1])
        mapped["insufficiently_supported"] = float(probs[2])
    elif len(probs) == 2:
        mapped["supported"] = float(probs[0])
        mapped["insufficiently_supported"] = float(probs[1])
    else:
        return "insufficiently_supported", 0.5

    best_label = max(mapped.items(), key=lambda kv: kv[1])
    return best_label[0], round(best_label[1], 3)


def check_meaning_preservation(
    simplified_text: str,
    source_passages: Union[str, Sequence[Union[str, Dict[str, Any]]]],
    use_nli: bool = True,
) -> Dict[str, Any]:
    """Check whether a simplified explanation preserves the meaning of source textbook passages."""
    claims = split_claims(simplified_text)
    source_sentences = extract_source_sentences(source_passages)
    full_source_text = " ".join(s["text"] for s in source_sentences)

    nli = _load_nli_model() if use_nli else None
    nli_model_name = nli["model_name"] if nli else None
    nli_status = "loaded" if nli else ("disabled" if not use_nli else (_NLI_ERROR or "unavailable"))
    engine_used = f"nli:{nli_model_name}+rules" if nli else "tfidf_rules_fallback"

    if not claims:
        return {
            "advisory_notice": ADVISORY_NOTICE,
            "engine_used": engine_used,
            "nli_available": nli is not None,
            "nli_model_name": nli_model_name,
            "nli_status": nli_status,
            "overall_status": "no_claims",
            "summary_counts": {
                "supported": 0,
                "contradicted": 0,
                "insufficiently_supported": 0,
                "total": 0,
            },
            "claims": [],
        }

    alignments = _align_claims_to_sources(claims, source_sentences, top_k=2)
    claim_results: List[Dict[str, Any]] = []
    counts = {"supported": 0, "contradicted": 0, "insufficiently_supported": 0}

    for claim, matched_sents in zip(claims, alignments):
        primary_ev = matched_sents[0] if matched_sents else None
        evidence_text = " ".join(s["text"] for s in matched_sents) if matched_sents else ""
        top_evidence_sentence = primary_ev["text"] if primary_ev else ""
        source_page = primary_ev.get("page_number") if primary_ev else None
        source_filename = primary_ev.get("filename") if primary_ev else None
        alignment_score = float(primary_ev["similarity"]) if primary_ev else 0.0

        c_stems = {_stem_like(w) for w in _content_tokens(claim)}
        e_stems = {_stem_like(w) for w in _content_tokens(evidence_text)}
        overlap_ratio = len(c_stems & e_stems) / max(1, len(c_stems)) if c_stems else 0.0

        flags: List[Dict[str, str]] = []
        if source_sentences:
            flags.extend(_check_numbers_units_dates(claim, evidence_text, full_source_text))
            flags.extend(_check_negation_flip(claim, top_evidence_sentence, overlap_ratio))
            flags.extend(_check_condition_drop(claim, evidence_text, overlap_ratio))
            flags.extend(_check_technical_term_drift(claim, evidence_text, full_source_text))

        has_contradiction_flag = any(f["severity"] == "contradiction" for f in flags)
        has_warning_flag = any(f["severity"] == "warning" for f in flags)

        # Base classification via NLI (if available) or TF-IDF + lexical support fallback
        if not source_sentences or alignment_score < 0.06:
            label = "insufficiently_supported"
            confidence = 0.72
            reason = "No closely matching sentence was found in the retrieved textbook passages."
        elif nli is not None:
            nli_label, nli_conf = _predict_nli(evidence_text, claim, nli)
            label = nli_label
            confidence = nli_conf
            reason = f"NLI model classified this claim as {nli_label.replace('_', ' ')} against the aligned passage."
        else:
            # Transparent deterministic TF-IDF + lexical recall fallback
            if alignment_score >= 0.28 and overlap_ratio >= 0.45:
                label = "supported"
                confidence = min(0.92, round(0.55 + 0.32 * alignment_score + 0.18 * overlap_ratio, 3))
                reason = "Claim aligns closely with the retrieved textbook sentence with no detected rule conflicts."
            elif overlap_ratio >= 0.62 and alignment_score >= 0.20:
                label = "supported"
                confidence = min(0.88, round(0.52 + 0.25 * alignment_score + 0.22 * overlap_ratio, 3))
                reason = "Key terms and concepts match the aligned source sentence with no detected rule conflicts."
            else:
                label = "insufficiently_supported"
                confidence = round(max(0.52, min(0.82, 0.80 - 0.35 * alignment_score)), 3)
                reason = (
                    "Low overlap with retrieved source passages; the claim may introduce details "
                    "not explicitly stated in the textbook excerpt."
                )

        # Combine deterministic rule flags with base classification (rules always apply)
        if has_contradiction_flag:
            label = "contradicted"
            confidence = round(max(confidence, 0.88), 3)
            contradiction_msgs = [f["message"] for f in flags if f["severity"] == "contradiction"]
            reason = " ".join(contradiction_msgs)
        elif has_warning_flag and label == "supported":
            label = "insufficiently_supported"
            confidence = round(max(0.68, min(confidence, 0.84)), 3)
            warning_msgs = [f["message"] for f in flags if f["severity"] == "warning"]
            reason = " ".join(warning_msgs)
        elif flags and label == "insufficiently_supported":
            flag_msgs = [f["message"] for f in flags]
            reason = " ".join(flag_msgs)

        counts[label] += 1
        claim_results.append({
            "claim": claim,
            "label": label,
            "confidence": round(float(confidence), 3),
            "evidence_sentence": top_evidence_sentence,
            "evidence_sentences": [
                {
                    "text": s["text"],
                    "page_number": s.get("page_number"),
                    "filename": s.get("filename"),
                    "similarity": s.get("similarity", 0.0),
                }
                for s in matched_sents
            ],
            "source_page": source_page,
            "source_filename": source_filename,
            "alignment_score": round(alignment_score, 3),
            "flags": [{"type": f["type"], "message": f["message"], "severity": f["severity"]} for f in flags],
            "reason": reason,
        })

    if counts["contradicted"] > 0:
        overall_status = "contradicted"
    elif counts["insufficiently_supported"] > 0:
        overall_status = "insufficiently_supported"
    else:
        overall_status = "supported"

    return {
        "advisory_notice": ADVISORY_NOTICE,
        "engine_used": engine_used,
        "nli_available": nli is not None,
        "nli_model_name": nli_model_name,
        "nli_status": nli_status,
        "overall_status": overall_status,
        "summary_counts": {
            "supported": counts["supported"],
            "contradicted": counts["contradicted"],
            "insufficiently_supported": counts["insufficiently_supported"],
            "total": len(claim_results),
        },
        "claims": claim_results,
    }
