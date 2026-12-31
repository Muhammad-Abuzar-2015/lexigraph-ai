"""CUAD taxonomy: the 41 clause categories, their default (project-defined) risk
category, and the keyword cues used by the offline heuristic provider and by the
deterministic evidence check.

The category list and the default HIGH/MEDIUM/LOW categories are carried over from
the original project (``clause_types.risk_category`` in the seeded database).
"""
from __future__ import annotations

CUAD_TYPES = {
    "Document Name": "The name or title of the contract/agreement.",
    "Parties": "The names of the contracting parties.",
    "Agreement Date": "The date when the agreement was signed.",
    "Effective Date": "The date when the agreement becomes effective.",
    "Expiration Date": "The date when the agreement expires.",
    "Renewal Term": "Terms and conditions for renewal of the agreement.",
    "Notice Period To Terminate Renewal": "Notice period required to terminate automatic renewal.",
    "Governing Law": "The jurisdiction whose laws govern the agreement.",
    "Most Favored Nation": "Clause ensuring equal or better terms than other parties.",
    "Non-Compete": "Restrictions on competing with the other party.",
    "Exclusivity": "Exclusive rights or obligations granted to one party.",
    "No-Solicit Of Customers": "Restrictions on soliciting the other party's customers.",
    "Competitive Restriction Exception": "Exceptions to competitive restrictions.",
    "No-Solicit Of Employees": "Restrictions on soliciting the other party's employees.",
    "Non-Disparagement": "Obligations not to make negative statements about the other party.",
    "Termination For Convenience": "Right to terminate the agreement without cause.",
    "Rofr/Rofo/Rofn": "Right of First Refusal, First Offer, or First Negotiation.",
    "Change Of Control": "Provisions triggered by changes in ownership or control.",
    "Anti-Assignment": "Restrictions on assigning rights or obligations to third parties.",
    "Revenue/Profit Sharing": "Terms for sharing revenue or profits between parties.",
    "Price Restrictions": "Limitations or controls on pricing.",
    "Minimum Commitment": "Minimum purchase or performance obligations.",
    "Volume Restriction": "Limitations on volume of goods or services.",
    "Ip Ownership Assignment": "Transfer of intellectual property ownership.",
    "Joint Ip Ownership": "Shared ownership of intellectual property.",
    "License Grant": "Grant of license to use intellectual property or technology.",
    "Non-Transferable License": "License that cannot be transferred to third parties.",
    "Affiliate License-Licensor": "License rights extended to licensor's affiliates.",
    "Affiliate License-Licensee": "License rights extended to licensee's affiliates.",
    "Unlimited/All-You-Can-Eat-License": "License without usage or volume limitations.",
    "Irrevocable Or Perpetual License": "License that cannot be revoked or has no end date.",
    "Source Code Escrow": "Arrangement to hold source code with a third party.",
    "Post-Termination Services": "Services that continue after agreement terminates.",
    "Audit Rights": "Rights to audit the other party's records or compliance.",
    "Uncapped Liability": "No upper limit on the amount of liability.",
    "Cap On Liability": "A maximum limit on total liability.",
    "Liquidated Damages": "Pre-determined amount of damages in case of breach.",
    "Warranty Duration": "The period during which warranties are valid.",
    "Insurance": "Requirements for insurance coverage.",
    "Covenant Not To Sue": "Agreement not to bring legal action against the other party.",
    "Third Party Beneficiary": "Rights granted to non-signatory parties.",
}

# Default risk category per clause type, inherited from the project's seeded database.
DEFAULT_RISK_CATEGORY: dict[str, str] = {'Document Name':'LOW','Parties':'LOW','Agreement Date':'LOW','Effective Date':'LOW','Expiration Date':'LOW','Renewal Term':'LOW','Notice Period To Terminate Renewal':'LOW','Governing Law':'MEDIUM','Most Favored Nation':'HIGH','Non-Compete':'HIGH','Exclusivity':'HIGH','No-Solicit Of Customers':'HIGH','Competitive Restriction Exception':'MEDIUM','No-Solicit Of Employees':'HIGH','Non-Disparagement':'MEDIUM','Termination For Convenience':'HIGH','Rofr/Rofo/Rofn':'MEDIUM','Change Of Control':'HIGH','Anti-Assignment':'MEDIUM','Revenue/Profit Sharing':'MEDIUM','Price Restrictions':'HIGH','Minimum Commitment':'HIGH','Volume Restriction':'MEDIUM','Ip Ownership Assignment':'HIGH','Joint Ip Ownership':'HIGH','License Grant':'MEDIUM','Non-Transferable License':'MEDIUM','Affiliate License-Licensor':'LOW','Affiliate License-Licensee':'LOW','Unlimited/All-You-Can-Eat-License':'LOW','Irrevocable Or Perpetual License':'LOW','Source Code Escrow':'MEDIUM','Post-Termination Services':'LOW','Audit Rights':'MEDIUM','Uncapped Liability':'HIGH','Cap On Liability':'HIGH','Liquidated Damages':'HIGH','Warranty Duration':'MEDIUM','Insurance':'MEDIUM','Covenant Not To Sue':'HIGH','Third Party Beneficiary':'LOW'}

# Types that only carry metadata. They are extracted (and shown) but never risk-scored.
INFORMATIONAL_TYPES = {
    "Document Name", "Parties", "Agreement Date", "Effective Date", "Expiration Date",
}

# Keyword cues per clause type. Used by (a) the offline MockProvider (b) nothing else:
# the production path relies on the LLM for classification; cues never override it.
CLAUSE_CUES: dict[str, list[str]] = {
    "Document Name": [r"^\s*[A-Z][A-Z \-&,.]{6,}AGREEMENT\s*$"],
    "Parties": [r"\bis (made|entered into) (by and )?between\b", r"\bby and between\b", r"\(the [\"“‘']?(company|client|customer|vendor|supplier|licensor|licensee|distributor|contractor|provider)[\"”’']?\)"],
    "Agreement Date": [r"\bdated as of\b", r"\bentered into (as of|on)\b", r"\bas of the date\b.*\b(20|19)\d\d\b"],
    "Effective Date": [r"\beffective (date|as of)\b", r"\bshall (become|be) effective\b"],
    "Expiration Date": [r"\bexpires? (on|at)\b", r"\binitial term\b", r"\bshall (remain in force|continue) (until|for)\b", r"\bterm of (\w+ )?\(?\d+\)? (years?|months?)\b"],
    "Renewal Term": [r"\b(automatically )?renew(s|ed|al)?\b"],
    "Notice Period To Terminate Renewal": [r"\bnotice of (non-?renewal|its intent not to renew)\b", r"\bprior to the (end|expiration) of the (then[- ]current|initial) term\b"],
    "Governing Law": [r"\bgoverned by (and construed )?(in accordance with )?the laws? of\b", r"\bgoverning law\b"],
    "Most Favored Nation": [r"\bmost favou?red\b", r"\bno less favou?rable\b"],
    "Non-Compete": [r"\bnon-?compet", r"\bshall not,? (directly or indirectly,? )?(engage|compete)\b", r"\bcompetitive (business|products?)\b"],
    "Exclusivity": [r"(?<!non-)(?<!non)\bexclusive (right|supplier|provider|basis|dealing|distributor|agent|licen[sc]e|territory)", r"\b(exclusively|solely) (purchase|obtain|source|deal|supply)\b", r"\bsole and exclusive (right|supplier|provider|distributor)\b"],
    "No-Solicit Of Customers": [r"\bshall not (directly or indirectly )?solicit.{0,40}customers?\b"],
    "Competitive Restriction Exception": [r"\bnotwithstanding.{0,80}(compet|exclusiv)"],
    "No-Solicit Of Employees": [r"\bsolicit.{0,60}employees?\b", r"\bnon-?solicitation of employees\b"],
    "Non-Disparagement": [r"\bdisparag"],
    "Termination For Convenience": [r"\bterminate (this agreement )?(at any time )?(for convenience|without cause)\b", r"\bfor any reason or no reason\b"],
    "Rofr/Rofo/Rofn": [r"\bright of first (refusal|offer|negotiation)\b"],
    "Change Of Control": [r"\bchange (of|in) control\b"],
    "Anti-Assignment": [r"\b(may not|shall not|cannot) (be )?assign", r"\bassign(ment)? .{0,60}without (the )?(prior )?(written )?consent\b"],
    "Revenue/Profit Sharing": [r"\broyalt(y|ies)\b", r"\brevenue shar", r"\bprofit shar", r"\bcommission"],
    "Price Restrictions": [r"\bprice (increase|adjustment|protection)\b", r"\bshall not (increase|raise) (the )?prices?\b"],
    "Minimum Commitment": [r"\bminimum (purchase|order|commitment|volume|annual|quantity)\b"],
    "Volume Restriction": [r"\b(maximum|not exceed).{0,40}(units|volume|quantity)\b"],
    "Ip Ownership Assignment": [r"\b(hereby )?assigns? (to .{0,40})?(all )?(right, title|rights)\b", r"\bshall (be the )?(sole and )?(exclusive )?own(er)?s?\b.{0,60}(intellectual property|work product|deliverables)", r"\bwork made for hire\b"],
    "Joint Ip Ownership": [r"\bjointly own", r"\bjoint(ly)? (owned|ownership)\b"],
    "License Grant": [r"\bgrants? (to .{0,40})?(a |an )?((non-?)?exclusive|limited|royalty-free|perpetual)?[ ,\w-]{0,40}licen[sc]e\b"],
    "Non-Transferable License": [r"\bnon-?transferable\b"],
    "Affiliate License-Licensor": [r"\blicensor.{0,40}affiliates?\b"],
    "Affiliate License-Licensee": [r"\blicensee.{0,40}affiliates?\b"],
    "Unlimited/All-You-Can-Eat-License": [r"\bunlimited (use|number|licen)", r"\benterprise-wide\b"],
    "Irrevocable Or Perpetual License": [r"\b(irrevocable|perpetual)\b.{0,40}licen[sc]e", r"licen[sc]e.{0,40}\b(irrevocable|perpetual)\b"],
    "Source Code Escrow": [r"\bescrow\b"],
    "Post-Termination Services": [r"\b(upon|after|following) (the )?(termination|expiration).{0,80}(shall|will) (continue|provide|assist|transition)", r"\btransition (assistance|services)\b"],
    "Audit Rights": [r"\baudit\b", r"\binspect (the )?(books|records)\b"],
    "Uncapped Liability": [r"\b(unlimited|uncapped) liability\b", r"\bliability\b.{0,60}\b(be|is|remain) (unlimited|uncapped|without limit)\b", r"\bliability .{0,40}shall not be limited\b", r"\bno (limit|cap) on (its )?liability\b"],
    "Cap On Liability": [r"\b(aggregate |total )?liability .{0,80}(shall )?not exceed\b", r"\blimitation of liability\b", r"\bin no event.{0,120}liab(le|ility)\b", r"\bliability\b.{0,60}\bexceed\b"],
    "Liquidated Damages": [r"\bliquidated damages\b"],
    "Warranty Duration": [r"\bwarrant(y|ies|s).{0,80}(period|months?|years?|days)\b"],
    "Insurance": [r"\binsurance\b"],
    "Covenant Not To Sue": [r"\bcovenants? not to sue\b", r"\bshall not (bring|commence|institute).{0,40}(action|suit|proceeding)\b"],
    "Third Party Beneficiary": [r"\bthird[- ]party beneficiar", r"\bno third[- ]party\b"],
}
