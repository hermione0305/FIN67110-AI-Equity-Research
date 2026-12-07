# AMZN live pipeline evidence

On December 7, the desk fetched AMZN's filings and XBRL facts from EDGAR and
completed in about 7 minutes 15 seconds. The Verifier finished its review with
50 of 76 claims unresolved. The desk published a limited financial summary and
worksheet, with the investment recommendation withheld.

| Pipeline transition | Saved files |
| --- | --- |
| Registry lookup to skill output | [Seeker output](skill/seeker_output.txt). The spinoff stage is not applicable to this run. |
| Skill and filings to team output | [Team facts](team/facts.json), [verification status](team/run_status.json), and [SEC financial summary](team/evidence_report.md). |
| Team output to worksheet | [Worksheet input](team/worksheet_input.json) and [worksheet calculations](worksheet/worksheet.json). |
| Summary and worksheet to final report | [Worksheet](worksheet/worksheet.md), [final report](final_report.md), and [run status](status.json). |

The worksheet is a pipeline step because it reads the saved team facts and rules,
computes the supported inputs, and supplies the worksheet section of the final
report. The files shown here were copied from the same sealed run. The full run
including its raw filings remains local.
