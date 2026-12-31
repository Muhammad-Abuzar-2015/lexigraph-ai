"""Transparent, deterministic risk rubric (version 1.0).

severity_score = clamp(base + sum(modifier deltas), 0.5, 10)

* base: HIGH 6.0 / MEDIUM 4.0 / LOW 2.0 from the clause type's default category
  (the project's seeded ``clause_types.risk_category``). Informational types score 0 and are not rated.
* protective types (a cap, insurance, escrow ... are *good* to have) start 2.0 lower.
* modifiers are regex cues on the clause's own quoted text; each applied modifier is returned in
  ``factors`` so the number can be audited. Positive = more exposure, negative = mitigation.
* bands: <4 low, 4-6.5 medium, 6.5-8.5 high, >=8.5 critical.

The score is a *rubric rating*, not a probability. Model confidence is carried separately.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from agents.cuad import DEFAULT_RISK_CATEGORY, INFORMATIONAL_TYPES
from schemas.report import RiskFactor

RUBRIC_VERSION = "1.0"
BASE = {"HIGH": 6.0, "MEDIUM": 4.0, "LOW": 2.0}

PROTECTIVE_TYPES = {
    "Cap On Liability", "Insurance", "Source Code Escrow", "Post-Termination Services",
    "Warranty Duration", "Competitive Restriction Exception", "Third Party Beneficiary",
}

DOMAIN = {
    "Revenue/Profit Sharing": "financial", "Price Restrictions": "financial", "Minimum Commitment": "financial",
    "Volume Restriction": "financial", "Liquidated Damages": "financial",
    "Uncapped Liability": "liability", "Cap On Liability": "liability", "Insurance": "liability", "Warranty Duration": "liability",
    "Termination For Convenience": "termination", "Post-Termination Services": "termination", "Change Of Control": "termination",
    "Renewal Term": "renewal", "Notice Period To Terminate Renewal": "renewal", "Expiration Date": "renewal",
    "Ip Ownership Assignment": "intellectual_property", "Joint Ip Ownership": "intellectual_property", "License Grant": "intellectual_property",
    "Non-Transferable License": "intellectual_property", "Affiliate License-Licensor": "intellectual_property",
    "Affiliate License-Licensee": "intellectual_property", "Unlimited/All-You-Can-Eat-License": "intellectual_property",
    "Irrevocable Or Perpetual License": "intellectual_property", "Source Code Escrow": "intellectual_property",
    "Governing Law": "dispute_resolution", "Covenant Not To Sue": "dispute_resolution",
    "Non-Compete": "restrictive_covenant", "Exclusivity": "restrictive_covenant", "No-Solicit Of Customers": "restrictive_covenant",
    "No-Solicit Of Employees": "restrictive_covenant", "Non-Disparagement": "restrictive_covenant", "Most Favored Nation": "restrictive_covenant",
    "Rofr/Rofo/Rofn": "restrictive_covenant", "Anti-Assignment": "assignment", "Audit Rights": "compliance",
}

_RESTRAINTS = {"Non-Compete", "Exclusivity", "No-Solicit Of Customers", "No-Solicit Of Employees", "Most Favored Nation"}
_TERM_TYPES = {"Termination For Convenience", "Renewal Term", "Notice Period To Terminate Renewal", "Change Of Control"}
_LIAB_TYPES = {"Uncapped Liability", "Liquidated Damages", "Revenue/Profit Sharing", "Minimum Commitment", "Price Restrictions"}


@dataclass(frozen=True)
class Modifier:
    name: str
    pattern: re.Pattern
    delta: float
    detail: str
    types: frozenset[str] | None = None  # None = every scored type


def _m(name, rx, delta, detail, types=None):
    return Modifier(name, re.compile(rx, re.I), delta, detail, frozenset(types) if types else None)


MODIFIERS: list[Modifier] = [
    _m("unlimited_or_uncapped", r"\b(unlimited|uncapped|without (any )?(limit|limitation|cap)|no (limit|cap))\b", 1.5, "wording is unlimited or uncapped", None),
    _m("sole_discretion", r"\b(sole|absolute)( and absolute)? discretion\b", 1.0, "one party decides at its sole discretion"),
    _m("without_notice_or_cause", r"\bwithout (prior )?(written )?(notice|cause|reason)\b", 1.0, "action permitted without notice or cause", _TERM_TYPES | {"Exclusivity", "License Grant"}),
    _m("perpetual_irrevocable", r"\b(perpetual|irrevocabl[ey]|in perpetuity)\b", 1.0, "perpetual or irrevocable commitment", {"Ip Ownership Assignment", "License Grant", "Non-Compete", "Exclusivity", "Irrevocable Or Perpetual License", "Joint Ip Ownership", "Covenant Not To Sue"}),
    _m("auto_renewal", r"\bautomatic(ally)? (renew|extend)", 1.0, "renews automatically", {"Renewal Term", "Expiration Date", "Notice Period To Terminate Renewal"}),
    _m("indemnification", r"\b(indemnif\w+|hold harmless)\b", 1.0, "contains an indemnification obligation"),
    _m("long_restraint", r"\b(three|four|five|six|seven|eight|nine|ten|[3-9]|10)\s*(\(\d+\)\s*)?years?\b", 1.0, "restraint lasts three years or more", _RESTRAINTS),
    _m("worldwide_scope", r"\b(worldwide|globally|anywhere in the world)\b", 0.5, "worldwide scope", _RESTRAINTS | {"Exclusivity"}),
    _m("penalty_language", r"\bpenalt(y|ies)\b", 1.0, "penalty wording", {"Liquidated Damages", "Minimum Commitment", "Revenue/Profit Sharing"}),
    _m("late_charges", r"\b(late (fee|charge|payment)s?|interest (at|of|on))\b", 0.5, "late-payment fees or interest", {"Revenue/Profit Sharing", "Price Restrictions", "Minimum Commitment"}),
    _m("all_rights_transfer", r"\ball (of )?(its |their |his |her )?right,? title,? and interest\b", 1.0, "assigns all right, title and interest", {"Ip Ownership Assignment"}),
    _m("short_notice", r"(?<!\w)(?:\d{1,2}|\(\d{1,2}\))\s*(business |calendar )?days?['\u2019]?\s*(prior )?(written )?notice\b", 0.8, "short notice period", _TERM_TYPES),
    # mitigating
    _m("mutuality", r"\b(mutual(ly)?|each party|either party|both parties)\b", -1.0, "obligation is mutual"),
    _m("reasonableness", r"\b(reasonabl[ey]|not be unreasonably (withheld|delayed|conditioned))\b", -0.7, "reasonableness standard applies"),
    _m("cure_period", r"\bcure period\b|\b(cure|remedy)\b[^.]{0,40}\bwithin\b", -0.8, "cure period before consequences"),
    _m("stated_limit", r"\b(shall not exceed|capped at|limited to|up to a maximum)\b", -0.8, "a monetary or numeric limit is stated", _LIAB_TYPES | {"Liquidated Damages"}),
    _m("long_notice", r"(?<!\w)(?:sixty|ninety|\d{2,3}|\(\d{2,3}\))\s*days?['\u2019]?\s*(prior )?(written )?notice\b", -0.5, "generous notice period", _TERM_TYPES),
]

_NOTICE_DAYS = re.compile(r"(?<!\w)\(?(\d{1,3})\)?\s*(?:business |calendar )?days?['\u2019]?\s*(?:prior )?(?:written )?notice\b", re.I)


def band(score: float, informational: bool = False) -> str:
    if informational:
        return "informational"
    if score < 4.0:
        return "low"
    if score < 6.5:
        return "medium"
    if score < 8.5:
        return "high"
    return "critical"


# How readily a clause is triggered, judged only from its own wording. Kept apart from severity (how bad) and confidence (how sure).
LIKELIHOOD: list[tuple[str, re.Pattern, str]] = [
    ("likely", re.compile(r"\bshall (?:automatically|be automatically)|\bautomatic(?:ally)? renew|\bautomatically\b", re.I), "takes effect automatically"),
    ("likely", re.compile(r"\bduring the (?:entire )?term\b|\bat all times\b|\beach (?:calendar |contract |fiscal )?(?:month|quarter|year)\b|\b(?:monthly|quarterly|annually)\b", re.I), "applies continuously or on a regular schedule"),
    ("possible", re.compile(r"\b(?:at any time|for any reason|for convenience|sole (?:and absolute )?discretion|at its (?:option|election)|may (?:terminate|assign|audit|inspect|elect))\b", re.I), "depends on one party choosing to act"),
    ("possible", re.compile(r"\bupon (?:\w+ ){0,6}(?:written )?notice\b", re.I), "depends on notice being given"),
    ("remote", re.compile(r"\b(?:in the event of|in case of|upon|following|if)\b[^.]{0,80}\b(?:breach|default|insolvency|bankruptcy|change (?:of|in) control|merger|infringement|gross negligence|wilful|willful)\b", re.I), "depends on a breach, insolvency or similar event"),
]


def likelihood(text: str) -> tuple[str | None, str]:
    for level, rx, why in LIKELIHOOD:
        if rx.search(text):
            return level, why
    return None, ""


def score_clause(clause_type: str, text: str) -> dict:
    """Return {base, score, band, factors[], domain, informational}."""
    if clause_type in INFORMATIONAL_TYPES:
        return {"base": 0.0, "score": 0.0, "band": "informational", "factors": [], "domain": "metadata", "informational": True, "likelihood": None, "likelihood_basis": ""}
    base = BASE[DEFAULT_RISK_CATEGORY.get(clause_type, "MEDIUM")]
    factors: list[RiskFactor] = []
    if clause_type in PROTECTIVE_TYPES:
        base -= 2.0
        factors.append(RiskFactor(name="protective_clause", delta=-2.0, detail="clause type is protective when present"))
    score = base
    for mod in MODIFIERS:
        if mod.types is not None and clause_type not in mod.types:
            continue
        m = mod.pattern.search(text)
        if not m:
            continue
        if mod.name == "short_notice":
            days = _NOTICE_DAYS.search(text)
            if not days or int(days.group(1)) > 30:
                continue
        if mod.name == "long_notice":
            days = _NOTICE_DAYS.search(text)
            if not days or int(days.group(1)) < 60:
                continue
        if mod.name == "long_restraint":
            num = re.search(r"\d+", m.group(0))
            if num and int(num.group(0)) < 3:
                continue
        factors.append(RiskFactor(name=mod.name, delta=mod.delta, detail=mod.detail))
        score += mod.delta
    score = max(0.5, min(10.0, score))
    score = round(score, 1)
    return {"base": round(base, 1), "score": score, "band": band(score), "factors": factors,
            "domain": DOMAIN.get(clause_type, "commercial"), "informational": False, **dict(zip(("likelihood", "likelihood_basis"), likelihood(text), strict=False))}


CRITICAL_PROTECTIONS = {"Cap On Liability": 0.6, "Governing Law": 0.4, "Termination For Convenience": 0.3, "Insurance": 0.2, "Warranty Duration": 0.2}


def overall_risk(scores: list[float], missing_types: list[str]) -> tuple[float, str, float]:
    """overall = 0.5*max + 0.5*mean(top-5) + missing-protection adder (capped at +1.5)."""
    if not scores:
        adder = min(1.5, sum(CRITICAL_PROTECTIONS.get(t, 0.0) for t in missing_types))
        return round(min(10.0, adder), 2), band(adder) if adder else "informational", round(adder, 2)
    top = sorted(scores, reverse=True)[:5]
    adder = min(1.5, sum(CRITICAL_PROTECTIONS.get(t, 0.0) for t in missing_types))
    total = min(10.0, 0.5 * max(scores) + 0.5 * (sum(top) / len(top)) + adder)
    return round(total, 2), band(total), round(adder, 2)


RECOMMENDED_ACTION = {
    "financial": "Confirm the commercial terms (amounts, triggers, payment timing) with finance and negotiate caps or clear formulas.",
    "liability": "Ensure liability is capped at a reasonable multiple of fees and that exclusions are mutual; check insurance backs the exposure.",
    "termination": "Seek mutual termination rights, adequate notice and a cure period; clarify what survives termination.",
    "renewal": "Diarise the notice deadline and consider replacing automatic renewal with renewal by mutual agreement.",
    "intellectual_property": "Clarify ownership of pre-existing and newly created IP and narrow any assignment or licence to what is needed.",
    "dispute_resolution": "Confirm the governing law and forum are acceptable and consider escalation steps before litigation.",
    "restrictive_covenant": "Narrow scope, geography and duration to what is commercially necessary and make the restriction mutual where possible.",
    "assignment": "Allow assignment to affiliates or on a merger, and require consent not to be unreasonably withheld.",
    "compliance": "Limit audit frequency, scope and notice, and protect confidential information of unrelated customers.",
    "commercial": "Have counsel review this provision against your standard position.",
}
