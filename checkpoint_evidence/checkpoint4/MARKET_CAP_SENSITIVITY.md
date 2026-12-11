# Market-cap sensitivity

The desk re-scored Shashank's three-candidate registry as of November 22, 2026,
with the saved evidence retrieved December 2. The baseline weights were
50/30/20 for market cap, insider ownership, and equity incentives. The second
run set market cap to zero and retained the other weights at 30 and 20.

| Candidate | Baseline position | Position with market cap set to zero | Result |
| --- | --- | --- | --- |
| Vylor | Unranked | Unranked | Insider ownership remained unavailable. Equity incentive points stayed at 20. |
| MSG Rangers | Unranked | Unranked | Insider ownership remained unavailable. Equity incentive points stayed at 20. |
| Versant Media Group | Outside the ranking window | Outside the ranking window | The same 90-day window applied to both runs. |

No ranking positions moved because neither scenario produced a ranked name.
The earlier November 12 snapshot also produced zero ranked names in both cases.
This establishes score invariance for the two available nonzero equity incentive
scores and leaves rank sensitivity unmeasured for eligible names.

[New run output](spinoff-sensitivity-bounded.json) · [Earlier run output](spinoff-sensitivity.json) · [Pinned input snapshot](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/2168930fe46ccb219dc1aa1fab7bbf0f9a5bdea3/WEEK_7/spinoff_review/registry_updated_review_required.json)

With the pinned snapshot saved as `registry.json`, run from the repository root:

```bash
.venv/bin/python -m spinoff_seeker.sensitivity registry.json --start-date 2025-11-22 --factors spinoff_seeker/factors.json
```
