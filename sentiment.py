"""
Aspect-based sentiment analysis for vehicle commentary.

Only evaluative review sentences are scored. Dry encyclopedic facts
("chassis designation code", generation histories) are rejected so they
cannot inflate a performance or reliability rating.

Evidence snippets keep the source name and URL so the UI can show a
verified reference next to every quote.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Iterable

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?|[a-z0-9]+-[a-z0-9]+")

# Historical / catalogue prose that looks authoritative but is not an owner view.
ENCYCLOPEDIC_RE = re.compile(
    r"\b("
    r"designation code|chassis code|model code|was introduced|were introduced|"
    r"named after|produced (from|between|until)|generation of|series of|"
    r"first generation|second generation|third generation|fourth generation|"
    r"facelift|platform code|engine code|body style code|"
    r"ke\d+|ae\d+|e\d{2}|znze|2zr|1nz"
    r")\b",
    re.I,
)

# Search-result / TOC chrome scraped from index pages (not real review prose).
INDEX_CHROME_RE = re.compile(
    r"("
    r"\byears? ago\b|"
    r"\b\d{1,2}\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4}\b|"
    r"\bCar Reviews?\b|"
    r"\bwith price,? specs\b|"
    r"\bride and handling\b|"
    r"\bperformance, ride\b|"
    r"\bverdict and score\b|"
    r"\b0\s+0\b"
    r")",
    re.I,
)

# A sentence must look like an opinion or review before weak unigrams count.
OPINION_MARKERS = frozenset(
    {
        "owner",
        "owners",
        "reviewer",
        "reviewers",
        "driver",
        "drivers",
        "buyer",
        "buyers",
        "we",
        "i",
        "our",
        "my",
        "feels",
        "felt",
        "seems",
        "seemed",
        "found",
        "find",
        "impressed",
        "disappointing",
        "disappointed",
        "recommend",
        "recommended",
        "avoid",
        "complaint",
        "complaints",
        "praise",
        "praised",
        "criticised",
        "criticized",
        "enjoy",
        "enjoyed",
        "prefer",
        "preferred",
        "hate",
        "love",
        "reckon",
        "think",
        "thought",
        "verdict",
        "cons",
        "pros",
    }
)

NEGATIONS = frozenset(
    {
        "not",
        "no",
        "never",
        "n't",
        "without",
        "hardly",
        "barely",
        "neither",
        "nor",
        "nobody",
        "nothing",
        "rarely",
        "seldom",
    }
)
INTENSIFIERS = {
    "very": 1.45,
    "extremely": 1.7,
    "incredibly": 1.6,
    "really": 1.3,
    "highly": 1.35,
    "super": 1.4,
    "remarkably": 1.4,
    "exceptionally": 1.5,
}
DIMINISHERS = {
    "somewhat": 0.6,
    "slightly": 0.55,
    "fairly": 0.75,
    "relatively": 0.8,
    "pretty": 0.85,
    "moderately": 0.7,
}
CONTRAST = frozenset({"but", "however", "although", "though", "yet", "whereas"})

# Prefer multi-word phrases. Weak unigrams that fire on encyclopedic prose
# (chassis, power, parts, best, great) have been removed.
RELIABILITY = (
    ("timing chain stretch", -1.2),
    ("oil leak", -1.0),
    ("oil leaks", -1.0),
    ("electrical gremlins", -1.0),
    ("bulletproof", 1.4),
    ("long lasting", 1.1),
    ("lasts forever", 1.3),
    ("well built", 1.1),
    ("build quality", 0.8),
    ("problem free", 1.2),
    ("trouble free", 1.2),
    ("oil consumption", -1.1),
    ("timing chain", -0.8),
    ("engine failure", -1.5),
    ("transmission failure", -1.5),
    ("gearbox failure", -1.4),
    ("head gasket", -1.2),
    ("dpf issues", -1.1),
    ("rust issues", -1.1),
    ("prone to rust", -1.1),
    ("safety recall", -1.0),
    ("recalled", -1.0),
    ("reliable", 1.2),
    ("reliability", 1.0),
    ("dependable", 1.1),
    ("durable", 1.1),
    ("durability", 1.0),
    ("longevity", 1.0),
    ("unbreakable", 1.3),
    ("breakdown", -1.2),
    ("lemon", -1.4),
    ("unreliable", -1.3),
    ("fragile", -0.9),
    # Published road tests describe reliability differently to owner forums.
    # These are all multi-word, so they clear the evaluative filter on their
    # own without adding ambiguous single words that inflate scores.
    ("built to last", 1.2),
    ("proven reliability", 1.2),
    ("solidly built", 1.1),
    ("feels solid", 0.9),
    ("trouble free", 1.2),
    ("no major issues", 1.0),
    ("no reported issues", 0.9),
    ("known issues", -0.9),
    ("common problems", -0.9),
    ("premature wear", -1.0),
    ("failed prematurely", -1.2),
    ("check engine light", -0.9),
    ("warranty claim", -0.7),
)

SERVICEABILITY = (
    ("cheap to run", 1.2),
    ("capped price servicing", 1.1),
    ("cheap to maintain", 1.1),
    ("costly to maintain", -1.1),
    ("expensive parts", -1.0),
    ("independent workshop", 0.8),
    ("expensive to run", -1.2),
    ("cheap to service", 1.3),
    ("expensive to service", -1.3),
    ("parts availability", 0.9),
    ("spare parts", 0.6),
    ("dealer only", -0.9),
    ("independent mechanic", 0.8),
    ("service costs", -0.5),
    ("maintenance costs", -0.5),
    ("easy to service", 1.1),
    ("hard to service", -1.1),
    ("serviceable", 0.8),
    ("unserviceable", -1.2),
    ("costly to service", -1.2),
    ("capped price service", 1.1),
    ("low running costs", 1.2),
    ("high running costs", -1.2),
    ("cheap to own", 1.1),
    ("costly to own", -1.1),
    ("expensive to maintain", -1.2),
    ("cheap servicing", 1.1),
    ("expensive servicing", -1.2),
    ("fuel efficient", 0.9),
    ("frugal", 0.9),
    ("economical", 0.8),
    ("thirsty", -0.8),
)

PERFORMANCE = (
    ("turbo lag", -0.8),
    ("body roll", -0.6),
    ("underpowered", -1.1),
    ("sluggish", -1.1),
    ("unresponsive", -0.9),
    ("lethargic", -1.0),
    ("power to weight", 0.5),
    ("handles well", 0.9),
    ("fun to drive", 1.0),
    ("dull to drive", -0.9),
    ("powerful", 0.9),
    ("peppy", 0.8),
    ("responsive", 0.9),
    ("sporty", 0.7),
    ("refined", 0.8),
    ("punchy", 0.8),
    ("planted", 0.7),
    ("engaging to drive", 1.0),
    ("easy to drive", 0.8),
    ("plenty of power", 1.0),
    ("lacks power", -1.0),
    ("struggles uphill", -1.0),
    ("smooth ride", 0.8),
    ("comfortable ride", 0.8),
    ("harsh ride", -0.9),
    ("well balanced", 0.8),
    ("grips well", 0.8),
    ("vague steering", -0.8),
    ("noisy engine", -0.7),
    ("cvt drone", -0.8),
    ("nimble", 0.8),
    ("composed", 0.7),
)

OVERALL = (
    ("highly recommend", 1.4),
    ("would recommend", 1.2),
    ("not recommend", -1.4),
    ("don't buy", -1.3),
    ("do not buy", -1.3),
    ("stay away", -1.3),
    ("worth it", 0.9),
    ("overrated", -0.9),
    ("underrated", 0.8),
    ("recommend", 1.0),
    ("recommended", 1.0),
    ("avoid", -1.2),
    ("disappointed", -1.1),
    ("disappointing", -1.1),
    ("excellent", 1.2),
    ("outstanding", 1.3),
    ("terrible", -1.3),
    ("awful", -1.3),
    ("impressive", 0.9),
    ("unimpressive", -0.8),
    ("mediocre", -0.6),
    ("fantastic", 1.2),
    ("brilliant", 1.1),
    ("rubbish", -1.2),
    ("great value", 1.1),
    ("good value", 1.0),
    ("poor value", -1.1),
    ("value for money", 0.8),
    ("hard to fault", 1.2),
    ("no complaints", 1.0),
    ("let down by", -0.9),
    ("falls short", -0.9),
    ("best in class", 1.3),
    ("class leading", 1.2),
    ("sensible choice", 0.9),
    ("safe choice", 0.8),
    ("easy to recommend", 1.3),
    ("hard to recommend", -1.2),
    ("worth considering", 0.7),
)

ASPECT_LEXICONS = {
    "reliability": RELIABILITY,
    "serviceability": SERVICEABILITY,
    "performance": PERFORMANCE,
    "overall": OVERALL,
}

MIN_HITS = 3
MIN_ABS_MASS = 1.2
NEUTRAL = 5.5
ASPECT_WEIGHTS = {
    "reliability": 0.34,
    "serviceability": 0.24,
    "performance": 0.24,
    "overall": 0.18,
}


@dataclass(frozen=True)
class SourceDocument:
    """One collected page or thread used for scoring."""

    text: str
    source: str = "Unknown"
    url: str = ""
    # Encyclopedic pages can supply photos/description but must not score sentiment.
    scoreable: bool = True


@dataclass(frozen=True)
class EvidenceSnippet:
    text: str
    source: str
    url: str
    matched: str
    polarity: str  # "supportive" | "critical"


@dataclass
class AspectScore:
    name: str
    score: float | None
    confidence: float
    hits: int
    positive_mass: float
    negative_mass: float
    evidence_positive: list[EvidenceSnippet] = field(default_factory=list)
    evidence_negative: list[EvidenceSnippet] = field(default_factory=list)

    @property
    def label(self) -> str:
        if self.score is None:
            return "Insufficient evidence"
        if self.score >= 8:
            return "Strong"
        if self.score >= 6.5:
            return "Favourable"
        if self.score >= 5:
            return "Mixed"
        if self.score >= 3.5:
            return "Cautious"
        return "Poor"


@dataclass
class SentimentReport:
    aspects: dict[str, AspectScore]
    overall: AspectScore
    n_documents: int
    n_sentences: int
    n_scored: int
    # Share of the aspect weighting that actually scored. A composite built
    # from one aspect out of four must not read like a full survey.
    aspect_coverage: float = 0.0
    aspects_scored: int = 0


def _tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.casefold())


def _sentences(text: str) -> list[str]:
    parts = [part.strip() for part in SENTENCE_RE.split(text) if part.strip()]
    return [part for part in parts if 20 <= len(part) <= 420]


def _compile_lexicon(
    pairs: tuple[tuple[str, float], ...],
) -> list[tuple[tuple[str, ...], float]]:
    return [
        (tuple(phrase.split()), float(weight))
        for phrase, weight in sorted(pairs, key=lambda item: -len(item[0].split()))
    ]


_COMPILED = {name: _compile_lexicon(pairs) for name, pairs in ASPECT_LEXICONS.items()}


def _window_modifier(tokens: list[str], index: int) -> float:
    window = tokens[max(0, index - 3) : index]
    factor = 1.0
    negated = False
    for token in window:
        if token in NEGATIONS or token.endswith("n't"):
            negated = True
        if token in INTENSIFIERS:
            factor *= INTENSIFIERS[token]
        if token in DIMINISHERS:
            factor *= DIMINISHERS[token]
    if negated:
        factor *= -1.0
    return factor


def _contrast_weight(tokens: list[str], index: int) -> float:
    for i, token in enumerate(tokens):
        if token in CONTRAST:
            return 1.35 if index > i else 0.65
    return 1.0


def _is_evaluative(sentence: str, tokens: list[str], phrase_len: int) -> bool:
    """Reject dry facts and index-page chrome; keep review/opinion language."""
    if ENCYCLOPEDIC_RE.search(sentence):
        return False
    if INDEX_CHROME_RE.search(sentence):
        return False
    if phrase_len >= 2:
        return True
    return any(token in OPINION_MARKERS for token in tokens)


def _match_hits(
    tokens: list[str],
    lexicon: list[tuple[tuple[str, ...], float]],
    sentence: str,
) -> list[tuple[int, float, int, str]]:
    """Returns (start, signed_weight, n_tokens, matched_phrase)."""
    hits: list[tuple[int, float, int, str]] = []
    used: set[int] = set()
    for phrase, polarity in lexicon:
        length = len(phrase)
        for i in range(0, len(tokens) - length + 1):
            if any(j in used for j in range(i, i + length)):
                continue
            if tuple(tokens[i : i + length]) != phrase:
                continue
            if not _is_evaluative(sentence, tokens, length):
                continue
            signed = (
                polarity * _window_modifier(tokens, i) * _contrast_weight(tokens, i)
            )
            hits.append((i, signed, length, " ".join(phrase)))
            used.update(range(i, i + length))
    return hits


def _squash(net: float) -> float:
    unit = math.tanh(net / 4.5)
    return round(NEUTRAL + unit * 4.5, 2)


def _confidence(hits: int, mass: float) -> float:
    coverage = min(1.0, hits / 10)
    strength = min(1.0, abs(mass) / 6)
    return round(0.55 * coverage + 0.45 * strength, 3)


def _normalise_docs(documents: Iterable[SourceDocument | str]) -> list[SourceDocument]:
    out: list[SourceDocument] = []
    for item in documents:
        if isinstance(item, SourceDocument):
            out.append(item)
        else:
            out.append(SourceDocument(text=str(item), source="Test corpus", url=""))
    return out


def analyse_documents(documents: Iterable[SourceDocument | str]) -> SentimentReport:
    docs = _normalise_docs(documents)
    scoreable = [doc for doc in docs if doc.scoreable and doc.text.strip()]

    aspect_raw: dict[str, dict] = {
        name: {
            "hits": 0,
            "pos": 0.0,
            "neg": 0.0,
            "pos_sents": [],
            "neg_sents": [],
        }
        for name in ASPECT_LEXICONS
    }
    scored = 0
    total_sentences = 0

    for doc in scoreable:
        for sentence in _sentences(doc.text):
            total_sentences += 1
            tokens = _tokens(sentence)
            if len(tokens) < 4:
                continue
            sentence_used = False
            for name, lexicon in _COMPILED.items():
                hits = _match_hits(tokens, lexicon, sentence)
                if not hits:
                    continue
                sentence_used = True
                bucket = aspect_raw[name]
                for _, signed, _, matched in hits:
                    bucket["hits"] += 1
                    snippet = EvidenceSnippet(
                        text=sentence,
                        source=doc.source,
                        url=doc.url,
                        matched=matched,
                        polarity="supportive" if signed >= 0 else "critical",
                    )
                    if signed >= 0:
                        bucket["pos"] += signed
                        if len(bucket["pos_sents"]) < 3 and all(
                            existing.text != sentence for existing in bucket["pos_sents"]
                        ):
                            bucket["pos_sents"].append(snippet)
                    else:
                        bucket["neg"] += abs(signed)
                        if len(bucket["neg_sents"]) < 3 and all(
                            existing.text != sentence for existing in bucket["neg_sents"]
                        ):
                            bucket["neg_sents"].append(snippet)
            if sentence_used:
                scored += 1

    aspects: dict[str, AspectScore] = {}
    for name, bucket in aspect_raw.items():
        net = bucket["pos"] - bucket["neg"]
        hits = bucket["hits"]
        mass = abs(net)
        if hits < MIN_HITS or mass < MIN_ABS_MASS:
            aspects[name] = AspectScore(
                name=name,
                score=None,
                confidence=0.0,
                hits=hits,
                positive_mass=round(bucket["pos"], 3),
                negative_mass=round(bucket["neg"], 3),
                evidence_positive=bucket["pos_sents"],
                evidence_negative=bucket["neg_sents"],
            )
            continue
        aspects[name] = AspectScore(
            name=name,
            score=_squash(net),
            confidence=_confidence(hits, net),
            hits=hits,
            positive_mass=round(bucket["pos"], 3),
            negative_mass=round(bucket["neg"], 3),
            evidence_positive=bucket["pos_sents"],
            evidence_negative=bucket["neg_sents"],
        )

    weighted_num = 0.0
    weighted_den = 0.0
    confidence_mass = 0.0
    covered_weight = 0.0
    for name, weight in ASPECT_WEIGHTS.items():
        score = aspects[name].score
        if score is None:
            continue
        conf = max(aspects[name].confidence, 0.15)
        weighted_num += score * weight * conf
        weighted_den += weight * conf
        confidence_mass += aspects[name].confidence * weight
        covered_weight += weight

    total_weight = sum(ASPECT_WEIGHTS.values())
    coverage = covered_weight / total_weight if total_weight else 0.0
    scored_aspects = sum(1 for item in aspects.values() if item.score is not None)

    if weighted_den == 0:
        overall = AspectScore("composite", None, 0.0, 0, 0.0, 0.0)
    else:
        # Confidence is the mean confidence of the aspects that scored, scaled
        # by how much of the aspect weighting they cover. Without the coverage
        # term a single well-evidenced aspect reported ~100% confidence for a
        # blend that was missing three quarters of its inputs.
        mean_confidence = confidence_mass / covered_weight if covered_weight else 0.0
        overall = AspectScore(
            name="composite",
            score=round(weighted_num / weighted_den, 2),
            confidence=round(mean_confidence * coverage, 3),
            hits=sum(item.hits for item in aspects.values()),
            positive_mass=sum(item.positive_mass for item in aspects.values()),
            negative_mass=sum(item.negative_mass for item in aspects.values()),
        )

    return SentimentReport(
        aspects=aspects,
        overall=overall,
        n_documents=len(scoreable),
        n_sentences=total_sentences,
        n_scored=scored,
        aspect_coverage=round(coverage, 3),
        aspects_scored=scored_aspects,
    )
