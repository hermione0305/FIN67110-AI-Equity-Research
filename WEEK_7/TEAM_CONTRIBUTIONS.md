# Team 7 individual contributions for Checkpoint 4

*Updated to reflect the documented Checkpoint 4 work.*

**Hermione Jiang**

I integrated the research team, Verifier, and valuation worksheet into one desk and documented how to run it. Long filings exceeded the model's context limit, so I used Codex to help reduce request size while preserving the source text and citations. I verified that the initial and repair requests fit using saved filing data. I also signed the Kroger (KR) hand audit after checking 23 claims against the SEC filings. I recorded four Q3 disclosures missing from the report's statement analysis. [Desk improvement commit](https://github.com/hermione0305/FIN67110-AI-Equity-Research/commit/8ba1c1a4c96343ba5377e72a33ab6400ced29b1f) and [signed KR audit](KR_HUMAN_AUDIT_WORKSHEET.md).

**Joseph Huntine**

I took the Ready Check for the product manual and tested the Purdue connection in two steps. I first confirmed that my account could see `gpt-oss:120b`, then sent a short model request and recorded the successful `{"ok": true}` reply. This isolated the API check from filing retrieval and report generation. The full README walkthrough from a fresh clone remains unconfirmed. I also shared my earlier Windows replay comparisons for Alphabet (GOOG) and Microsoft (MSFT) as supporting test evidence. [Ready Check results](PRODUCT_MANUAL.md#1-ready-check).

**Shashank Gopalakrishnan**

Work samples are available in the [Kroger verification record](../checkpoint_evidence/checkpoint4/kroger/team/verified_report.md) and the [spin-off ranking comparison](../checkpoint_evidence/checkpoint4/MARKET_CAP_SENSITIVITY.md), which identifies his original input snapshot.

I led the Checkpoint 4 live runs. The first attempts encountered filing-heading and context-limit problems, so I tested a fix for split SEC headings such as Item 7 before using a patched desk to run Kroger (KR). All 23 numeric claims passed automated verification, and I published the report and worksheet within 24 hours of EDGAR acceptance. I also completed and signed the human source audit of the earlier Analog Devices (ADI) report. I reviewed 36 material claims and recorded zero errors and four missing or unsupported findings. [KR publication commit](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/commit/bc0680d230e03282f5be2c1f3d556e8ce7452bd4) and [signed ADI audit](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/7528f0d29892d0b6f6404eac94290f2fc1923baf/WEEK_7/ADI_HUMAN_SOURCE_AUDIT.md).

See [Shashank's contribution evidence index](SHASHANK_CONTRIBUTION_EVIDENCE.md) for the linked run artifacts and audit evidence.
