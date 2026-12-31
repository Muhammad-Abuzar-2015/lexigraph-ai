# Risk rubric v1.0

Deterministic, auditable, and independent of the language model. Implemented in `agents/risk_rubric.py`; every applied
modifier is returned to the UI in `factors`.

## Per clause
`severity = clamp(base + Σ modifiers, 0.5, 10)`

* **Base** from the clause type's default category in the seeded library: HIGH 6.0, MEDIUM 4.0, LOW 2.0. Informational
  types (e.g. Document Name, Parties, dates) are not rated.
* **Protective types** (Cap On Liability, Insurance, Source Code Escrow, Post-Termination Services, Warranty Duration,
  Competitive Restriction Exception, Third Party Beneficiary) start 2.0 lower: having them is good.
* **Exposure modifiers** (regex cues on the clause's own quoted text): unlimited/uncapped wording +1.5; sole discretion
  +1.0; action without notice or cause +1.0; perpetual/irrevocable +1.0; automatic renewal +1.0; indemnification +1.0;
  restraint of three years or more +1.0; worldwide scope +0.5; penalty wording +1.0; late fees/interest +0.5; assignment
  of all right, title and interest +1.0; short notice (< 30 days) +0.8.
* **Mitigating modifiers**: mutuality −1.0; reasonableness standard −0.7; cure period −0.8; a stated limit −0.8; generous
  notice (≥ 60 days) −0.5.
* Bands: `< 4` low, `< 6.5` medium, `< 8.5` high, otherwise critical.

## Per contract
`overall = 0.5·max + 0.5·mean(top 5) + missing-protection adder` (adder capped at 1.5). Missing-protection weights:
Cap On Liability 0.6, Governing Law 0.4, Termination For Convenience 0.3, Insurance 0.2, Warranty Duration 0.2.

## What the rubric is not
* It is not a probability. `likelihood` (likely, possible or remote) is a separate reading of how the clause is triggered,
  taken only from its own wording, and stays empty when the wording does not say. It never changes the score.
* Severity and **confidence** are separate: confidence reflects how sure the readers are and how well the quote matches, not how bad a clause is.
* Regex cues are blunt. They can miss unusual wording and cannot weigh commercial context. Treat the score as a triage
  aid for a human reviewer, not legal advice.
