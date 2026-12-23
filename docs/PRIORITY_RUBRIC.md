# CityOps AI — Priority Annotation Rubric (P1–P4)

This rubric is the written standard for **independent** human or LLM-judge labeling of
complaint priority (Audit item E3). Annotators must NOT see the rule scorer's output
or the classifier's confidence before assigning a label.

| Priority | SLA Target | Definition | Examples |
|---|---|---|---|
| **P1 — Critical** | 30 min – 2 h | Immediate threat to human life, safety, or critical hospital/school infrastructure. | Building fire, people trapped, gas leak, live downed electric wire, major burst water main flooding a hospital entrance, explosion/smoke. |
| **P2 — High** | 4 h | Severe service outage or major hazard affecting an arterial road or many households, without immediate life threat. | Major waterlogging blocking main road, overflowing sewage near residential area, malfunctioning traffic signal at busy junction, transformer trip affecting a block. |
| **P3 — Medium** | 24 h | Localized infrastructure issue with moderate inconvenience and safe workarounds. | Single pothole on side street, minor pipe leak with low flow, non-functional streetlight on residential lane, delayed garbage pickup (1–2 days). |
| **P4 — Low** | 48 h+ | Routine maintenance, aesthetic, or non-urgent request. | Small litter pile, faded road markings, overgrown tree branch not blocking traffic, informational inquiry. |

## Cross-Language Fairness Rule
- Equivalent complaints in English (`en`), Telugu (`te`), Hindi (`hi`), and code-mixed
  (`mixed`) text **must receive the same priority label**.
- Any systematic P1-rate gap **> 5 percentage points** across languages or wards is
  flagged for investigation (see `evaluation/results/FAIRNESS_REPORT.md`).

## Double-Annotation Protocol
- Sample at least 200 items independently labeled by two annotators against this rubric.
- Report Cohen's κ agreement alongside P1 recall and precision with 95% bootstrap
  confidence intervals.
