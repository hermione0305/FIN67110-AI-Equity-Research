# Research Analyst guardrails: presentation walkthrough

**Suggested speaker:** teammate who reviews the current branch before the presentation. This note prepares the walkthrough; it does not record that a teammate has reviewed or approved the code.

## 60-second explanation

“The Research Analyst receives a role-specific JSON packet from the fixed workflow. Its source context is selected from saved SEC filing lines; the prompt tells it to use those assigned lines, quote exact contiguous text, preserve period and unit wording, keep numbers out of claim prose, and avoid recommendations or calculations. The analyst cannot browse or choose its own next workflow step.

“The harness then checks the response against a required JSON schema and the source IDs assigned to that role. It checks that each quote appears in the cited source record, that Research claims cite filing lines, and that the claims follow the required format. The Manager reviews the parts and can return a failing part to its owning role for a bounded repair. Python and the separate Verifier check facts, periods, units, arithmetic, and report claims. If required evidence or checks remain unresolved, the report keeps that limitation visible instead of treating the prompt or model as proof.”

## Show these files

1. [`roles/research_analyst.md`](../roles/research_analyst.md): assigned-source limits; exact quotes; period, unit, and GAAP distinctions; no recommendation or calculator.
2. [`research_roles.py`](../research_roles.py): `StrategyManager.packet` builds the role-specific context and expected format; `check_claim` and `Coordinator.validation` check schema-adjacent claim rules, allowed sources, exact quotes, required sections, and Insight requirements.
3. [`team_runtime.py`](../team_runtime.py): `SingleCalls.call` records the instruction, packet, budget, response, and schema validation; model calls are bounded. The fixed graph’s repair path is limited to one return to an owning role.
4. [`desk_flow.py`](../desk_flow.py): fixed sequence from SEC/data steps through Research Analyst, Financial Analyst, Advisor, Manager, and Verifier; run status depends on successful checks.

## One concrete example

Point to `test_research_roles.py` tests `test_exact_quote_with_wrong_line_id_is_corrected_only_if_unique`, `test_code_failures_cannot_be_overridden_and_invalid_claims_withheld`, and `test_failing_parts_return_to_owner_once_and_advisor_refreshes`. Explain the distinction:

- A quote mismatch can be corrected only when the exact text maps uniquely to an allowed source line; otherwise the claim is withheld or sent for repair.
- A Manager cannot override a deterministic code failure.
- The repair pass can revise the failed part from its assigned evidence; it cannot invent evidence or force the verifier to pass.

## Likely question

**“Does this guarantee the analyst is right?”**

“No. It constrains the inputs and catches defined evidence and format failures. It does not guarantee the source is interpreted correctly or that every risk is captured. We preserve unresolved findings, inspect the filing, and keep human review separate from automated checks.”

## Before presenting

- Have the reviewer read the four files above and explain the packet, source checks, repair bound, and failure behavior in their own words.
- Open one saved run and point from a claim to its saved source line and period binding, then show one withheld or unresolved claim.
- Identify the current run status honestly. Do not call the report approved if the Manager, deterministic checks, or Verifier left unresolved findings.
- Do not describe a code test as a teammate’s independent audit.
