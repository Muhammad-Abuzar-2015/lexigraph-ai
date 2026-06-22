import sys
import json
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.connection import SessionLocal
from database.models import AnalyzedContract

def main():
    db = SessionLocal()
    try:
        contracts = db.query(AnalyzedContract).order_by(AnalyzedContract.id.desc()).limit(5).all()
        if not contracts:
            print("No contracts analyzed yet in database.")
            return
            
        print(f"Found {len(contracts)} contracts in database:\n")
        for c in contracts:
            print(f"ID: {c.id}")
            print(f"Filename: {c.filename}")
            print(f"Upload Date: {c.upload_date}")
            print(f"Overall Risk Score: {c.overall_risk_score}")
            report = json.loads(c.report_json) if c.report_json else {}
            print(f"Total Clauses Found: {report.get('total_clauses_found', 0)}")
            print(f"Errors in Report: {report.get('errors', [])}")
            print(f"Risk Assessments: {len(report.get('risk_assessments', []))}")
            print("-" * 50)
    finally:
        db.close()

if __name__ == "__main__":
    main()
