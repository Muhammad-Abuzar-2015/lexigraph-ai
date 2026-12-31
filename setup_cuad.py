"""Optional one-time set-up: download CUAD, check it, and load the clause types into the database.

LexiGraph works without this. It adds the full contracts to the dataset explorer. Same as ``python -m cuad download prepare split stats``.
"""
import sys
from pathlib import Path

# Ensure project root is on sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import config  # noqa: F401  (loads .env before the database is opened)
from database.connection import init_db, SessionLocal
from database.models import ClauseType

# The 41 canonical CUAD types and descriptions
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

# The risk categories for the 41 clause types
RISK_CATEGORIES = {
    "Document Name": "LOW",
    "Parties": "LOW",
    "Agreement Date": "LOW",
    "Effective Date": "LOW",
    "Expiration Date": "LOW",
    "Renewal Term": "LOW",
    "Notice Period To Terminate Renewal": "LOW",
    "Governing Law": "MEDIUM",
    "Most Favored Nation": "HIGH",
    "Non-Compete": "HIGH",
    "Exclusivity": "HIGH",
    "No-Solicit Of Customers": "HIGH",
    "Competitive Restriction Exception": "MEDIUM",
    "No-Solicit Of Employees": "HIGH",
    "Non-Disparagement": "MEDIUM",
    "Termination For Convenience": "HIGH",
    "Rofr/Rofo/Rofn": "MEDIUM",
    "Change Of Control": "HIGH",
    "Anti-Assignment": "MEDIUM",
    "Revenue/Profit Sharing": "MEDIUM",
    "Price Restrictions": "HIGH",
    "Minimum Commitment": "HIGH",
    "Volume Restriction": "MEDIUM",
    "Ip Ownership Assignment": "HIGH",
    "Joint Ip Ownership": "HIGH",
    "License Grant": "MEDIUM",
    "Non-Transferable License": "MEDIUM",
    "Affiliate License-Licensor": "LOW",
    "Affiliate License-Licensee": "LOW",
    "Unlimited/All-You-Can-Eat-License": "LOW",
    "Irrevocable Or Perpetual License": "LOW",
    "Source Code Escrow": "MEDIUM",
    "Post-Termination Services": "LOW",
    "Audit Rights": "MEDIUM",
    "Uncapped Liability": "HIGH",
    "Cap On Liability": "HIGH",
    "Liquidated Damages": "HIGH",
    "Warranty Duration": "MEDIUM",
    "Insurance": "MEDIUM",
    "Covenant Not To Sue": "HIGH",
    "Third Party Beneficiary": "LOW",
}


def main() -> None:
    from cuad.acquire import download
    from cuad.prepare import prepare
    from cuad.splits import split
    from cuad.stats import compute

    print("Downloading CUAD (18 MB) from the Atticus Project's GitHub repository ...")
    print(f"  verified, commit {download()['commit'][:12]}")
    r = prepare()
    print(f"  {r['contracts']} contracts, {r['annotations_kept']} annotations, problems: {r['problems'] or 'none'}")
    split()
    compute()
    init_db()
    with SessionLocal() as db:
        have = {t.name for t in db.query(ClauseType).all()}
        for name, desc in CUAD_TYPES.items():
            if name not in have:
                db.add(ClauseType(name=name, description=desc, risk_category=RISK_CATEGORIES.get(name, "MEDIUM")))
        db.commit()
        print(f"Done. {db.query(ClauseType).count()} clause types in the database.")


if __name__ == "__main__":
    main()
