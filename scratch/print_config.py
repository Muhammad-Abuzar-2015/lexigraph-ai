import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import GROQ_MODEL, GROQ_API_KEY

print("\n" + "="*40)
print(f"GROQ_MODEL being used: {GROQ_MODEL}")
print(f"GROQ_API_KEY ends with: ...{GROQ_API_KEY[-8:] if GROQ_API_KEY else 'None'}")
print("="*40 + "\n")
