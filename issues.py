"""
Frequent-issue extraction from collected vehicle commentary.

Phrases are grouped into owner-relevant problem categories. A mention is
counted only when it is not locally negated ("no rust", "never failed") and
the sentence is not dry encyclopedic prose. Evidence keeps the source name
and URL so the UI can show a verified reference next to every quote.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from sentiment import (
    ENCYCLOPEDIC_RE,
    INDEX_CHROME_RE,
    EvidenceSnippet,
    SourceDocument,
    _sentences,
    _tokens,
    _window_modifier,
)

MIN_MENTIONS = 1
MAX_EVIDENCE = 3


@dataclass
class FrequentIssue:
    name: str
    mentions: int
    severity: str
    evidence: list[EvidenceSnippet] = field(default_factory=list)
    photo_url: str = ""
    search_terms: tuple[str, ...] = ()
    source_note: str = ""


# (display name, match phrases, commons search terms)
_ISSUE_GROUPS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Rust and corrosion", ("rust issues", "corrosion", "rust"), ("rust", "corrosion")),
    (
        "Oil leaks or consumption",
        ("oil consumption", "oil leak", "burns oil", "oil leaks"),
        ("oil leak", "engine"),
    ),
    (
        "Timing chain or belt",
        ("timing chain stretch", "timing chain", "timing belt"),
        ("timing chain", "engine"),
    ),
    (
        "DPF and emissions",
        ("dpf issues", "adblue", "egr valve", "dpf"),
        ("dpf", "exhaust"),
    ),
    (
        "Gearbox and transmission",
        (
            "transmission failure",
            "gearbox failure",
            "transmission issues",
            "gearbox issues",
            "dual clutch shudder",
            "jerky gearbox",
        ),
        ("transmission", "gearbox"),
    ),
    (
        "Engine failure",
        ("engine failure", "head gasket", "spun bearing", "engine problems", "engine issues"),
        ("engine",),
    ),
    (
        "Electrical faults",
        ("electrical gremlins", "electrical issues", "battery drain", "infotainment issues"),
        ("electrical", "dashboard"),
    ),
    ("Recalls", ("recalled", "safety recall", "recall campaign"), ("recall",)),
    (
        "Brakes and suspension",
        ("suspension issues", "brake problems", "brake fade", "body roll"),
        ("brakes", "suspension"),
    ),
    (
        "Turbo and drivetrain",
        ("turbo lag", "turbo failure", "4wd issues", "awd issues"),
        ("turbo", "drivetrain"),
    ),
    (
        "Interior and water leaks",
        ("water leak", "sunroof leak", "interior rattles"),
        ("interior", "cabin"),
    ),
    (
        "Owner-reported problems",
        ("common problems", "known issues", "owner complaints", "typical faults"),
        ("problems",),
    ),
    (
        "Range and charging",
        ("range anxiety", "charging issues", "battery degradation"),
        ("charging", "battery"),
    ),
)


def _severity(mentions: int) -> str:
    if mentions >= 8:
        return "Widely reported"
    if mentions >= 4:
        return "Recurring"
    return "Mentioned"


# NHTSA labels a fault with a colon-delimited component path such as
# "POWER TRAIN:AUTOMATIC TRANSMISSION:TORQUE CONVERTER". The first keyword that
# matches decides the bucket, so the more specific terms are listed first.
_COMPONENT_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("AIR BAG", "SEAT BELT", "RESTRAINT"), "Airbags and restraints"),
    (("TRANSMISSION", "POWER TRAIN", "DRIVE SHAFT", "AXLE"), "Gearbox and transmission"),
    (("ENGINE", "COOLING SYSTEM"), "Engine failure"),
    (("FUEL SYSTEM", "FUEL/PROPULSION"), "Fuel system"),
    (("SERVICE BRAKES", "PARKING BRAKE", "BRAKE"), "Brakes and suspension"),
    (("SUSPENSION", "STEERING"), "Steering and suspension"),
    (("ELECTRICAL", "BATTERY"), "Electrical faults"),
    (("EXTERIOR LIGHTING", "INTERIOR LIGHTING", "LAMP"), "Lighting"),
    (("WHEELS", "TIRE", "TYRE"), "Wheels and tyres"),
    (("STRUCTURE", "LATCH", "BODY"), "Body and structure"),
    (("SEATS", "INTERIOR"), "Seats and interior"),
    (("VISIBILITY", "WIPER", "WINDSHIELD"), "Visibility and glass"),
    (("FORWARD COLLISION", "LANE DEPARTURE", "BACK OVER", "CRUISE CONTROL"), "Driver assist systems"),
    (("VEHICLE SPEED CONTROL", "THROTTLE", "ACCELERATOR"), "Throttle and speed control"),
    (("AIR CONDITIONER", "HEATER", "HVAC"), "Air conditioning"),
    (("COMMUNICATION", "AUDIO", "NAVIGATION"), "Infotainment"),
    (("TRAILER", "HITCH"), "Towing equipment"),
    (("EXHAUST", "EMISSION", "DIESEL PARTICULATE"), "DPF and emissions"),
)

_SEARCH_TERMS = {
    "Airbags and restraints": ("airbag", "seat belt"),
    "Gearbox and transmission": ("transmission", "gearbox"),
    "Engine failure": ("engine",),
    "Fuel system": ("fuel pump", "fuel tank"),
    "Brakes and suspension": ("brakes", "suspension"),
    "Steering and suspension": ("steering", "suspension"),
    "Electrical faults": ("electrical", "dashboard"),
    "Lighting": ("headlight",),
    "Wheels and tyres": ("wheel", "tyre"),
    "Body and structure": ("car body",),
    "Seats and interior": ("car interior",),
    "Visibility and glass": ("windscreen", "wiper"),
    "Driver assist systems": ("radar sensor",),
    "Throttle and speed control": ("throttle",),
    "Air conditioning": ("air conditioning",),
    "Infotainment": ("infotainment", "dashboard"),
    "Towing equipment": ("tow bar",),
    "DPF and emissions": ("dpf", "exhaust"),
    "Other reported faults": ("problems",),
}


def _bucket(component: str) -> str:
    haystack = component.upper()
    for keywords, name in _COMPONENT_MAP:
        if any(keyword in haystack for keyword in keywords):
            return name
    return "Other reported faults"


def _readable(text: str, limit: int = 320) -> str:
    """
    Complaint text arrives in capitals. Lower-casing keeps a quote legible
    without editing its wording.
    """
    cleaned = " ".join(str(text).split())
    letters = [char for char in cleaned if char.isalpha()]
    if letters and sum(char.isupper() for char in letters) / len(letters) > 0.7:
        cleaned = cleaned.capitalize()
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rsplit(" ", 1)[0] + "…"
    return cleaned


def issues_from_safety_records(recalls, complaints) -> list[FrequentIssue]:
    """
    Groups NHTSA recalls and owner complaints into issue categories.

    The regulator already classifies every record by component, so these
    counts come from a published register rather than phrase matching. Each
    quote keeps its campaign or complaint reference so it can be checked.
    """
    buckets: dict[str, dict] = {}

    def bucket_for(name: str) -> dict:
        return buckets.setdefault(
            name,
            {"mentions": 0, "recalls": 0, "evidence": [], "campaigns": []},
        )

    for recall in recalls or []:
        entry = bucket_for(_bucket(recall.component))
        entry["mentions"] += 1
        entry["recalls"] += 1
        if recall.campaign not in entry["campaigns"]:
            entry["campaigns"].append(recall.campaign)
        if len(entry["evidence"]) < MAX_EVIDENCE:
            entry["evidence"].append(
                EvidenceSnippet(
                    text=_readable(recall.summary),
                    source=f"NHTSA recall {recall.campaign} ({recall.year})",
                    url=recall.url,
                    matched=recall.component.split(":")[0].title(),
                    polarity="critical",
                )
            )

    for complaint in complaints or []:
        for component in str(complaint.component).split(","):
            component = component.strip()
            if not component:
                continue
            entry = bucket_for(_bucket(component))
            entry["mentions"] += 1
            if len(entry["evidence"]) < MAX_EVIDENCE:
                entry["evidence"].append(
                    EvidenceSnippet(
                        text=_readable(complaint.summary),
                        source=f"NHTSA complaint {complaint.odi} ({complaint.year})",
                        url=complaint.url,
                        matched=component.title(),
                        polarity="critical",
                    )
                )

    found: list[FrequentIssue] = []
    for name, entry in buckets.items():
        if entry["recalls"]:
            campaigns = ", ".join(entry["campaigns"][:3])
            severity = f"Recall issued ({entry['recalls']})"
            note = f"US NHTSA recall campaign {campaigns}"
        else:
            severity = _severity(entry["mentions"])
            note = "US NHTSA owner complaints"
        found.append(
            FrequentIssue(
                name=name,
                mentions=entry["mentions"],
                severity=severity,
                evidence=entry["evidence"],
                search_terms=_SEARCH_TERMS.get(name, ("problems",)),
                source_note=note,
            )
        )

    found.sort(key=lambda item: item.mentions, reverse=True)
    return found


def merge_issues(*groups: list[FrequentIssue]) -> list[FrequentIssue]:
    """
    Combines issue lists from different sources under one category name.

    A recall severity always wins over a text-derived one, because a
    published campaign is stronger evidence than a review mentioning a fault.
    """
    merged: dict[str, FrequentIssue] = {}
    for group in groups:
        for issue in group or []:
            existing = merged.get(issue.name)
            if existing is None:
                merged[issue.name] = FrequentIssue(
                    name=issue.name,
                    mentions=issue.mentions,
                    severity=issue.severity,
                    evidence=list(issue.evidence),
                    photo_url=issue.photo_url,
                    search_terms=issue.search_terms,
                    source_note=issue.source_note,
                )
                continue
            existing.mentions += issue.mentions
            for snippet in issue.evidence:
                if len(existing.evidence) < MAX_EVIDENCE and all(
                    snippet.text != held.text for held in existing.evidence
                ):
                    existing.evidence.append(snippet)
            if issue.severity.startswith("Recall"):
                existing.severity = issue.severity
            elif not existing.severity.startswith("Recall"):
                existing.severity = _severity(existing.mentions)
            notes = [note for note in (existing.source_note, issue.source_note) if note]
            existing.source_note = "; ".join(dict.fromkeys(notes))

    ordered = sorted(merged.values(), key=lambda item: item.mentions, reverse=True)
    return ordered


def _normalise_docs(documents: Iterable[SourceDocument | str]) -> list[SourceDocument]:
    out: list[SourceDocument] = []
    for item in documents:
        if isinstance(item, SourceDocument):
            out.append(item)
        else:
            out.append(SourceDocument(text=str(item), source="Test corpus", url=""))
    return out


def extract_frequent_issues(
    documents: Iterable[SourceDocument | str],
) -> list[FrequentIssue]:
    """Returns issue categories actually evidenced in the corpus, busiest first."""
    docs = [doc for doc in _normalise_docs(documents) if doc.scoreable and doc.text.strip()]

    found: list[FrequentIssue] = []
    for name, phrases, search_terms in _ISSUE_GROUPS:
        mentions = 0
        evidence: list[EvidenceSnippet] = []
        for doc in docs:
            for sentence in _sentences(doc.text):
                if ENCYCLOPEDIC_RE.search(sentence) or INDEX_CHROME_RE.search(sentence):
                    continue
                tokens = _tokens(sentence)
                if len(tokens) < 4:
                    continue
                hit = False
                matched = ""
                for phrase in sorted(phrases, key=len, reverse=True):
                    parts = tuple(phrase.split())
                    if not parts:
                        continue
                    for i in range(0, len(tokens) - len(parts) + 1):
                        if tuple(tokens[i : i + len(parts)]) != parts:
                            continue
                        if _window_modifier(tokens, i) < 0:
                            continue
                        hit = True
                        matched = phrase
                        break
                    if hit:
                        break
                if not hit:
                    continue
                mentions += 1
                if len(evidence) < MAX_EVIDENCE and all(
                    existing.text != sentence for existing in evidence
                ):
                    evidence.append(
                        EvidenceSnippet(
                            text=sentence,
                            source=doc.source,
                            url=doc.url,
                            matched=matched,
                            polarity="critical",
                        )
                    )
        if mentions < MIN_MENTIONS:
            continue
        found.append(
            FrequentIssue(
                name=name,
                mentions=mentions,
                severity=_severity(mentions),
                evidence=evidence,
                search_terms=search_terms,
            )
        )

    found.sort(key=lambda item: item.mentions, reverse=True)
    return found
