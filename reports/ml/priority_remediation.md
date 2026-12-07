# Priority remediation and independent fictional evaluation

**Decision.** Keep the existing calibrated model as explicitly labeled advice. Require staff to select the production priority before assignment or a public reply. The candidate and independent rules improved, and both failed the [predeclared release gates](priority_acceptance.md). Public launch remains on hold.

## Root cause

Polaris contains 23,994 synthetic cases. Critical has only 892 examples (3.72%), versus 14,116 Low, 5,935 Medium and 3,051 High. Only 77 Critical cases are labeled Incident Management. The other 815 are Technical Support, and several department labels have no examples for particular priority levels. This shows label and scenario coupling. It does not establish which individual labels are wrong. Original template grouping prevented known exact/opening-template overlaps, yet the synthetic vocabulary and severity cues stayed unusually stable across groups. A class-weighted linear SVM cannot learn missing symptom language, and sigmoid calibration on synthetic labels does not correct this distribution shift. The original pipeline uses word unigrams and bigrams and picks priority by argmax. The configured confidence threshold did not cause the critical misses.

| Historical Critical report, summarized | Baseline priority | Model probability of Critical | Previous rule | Revised rule |
|---|---|---:|---|---|
| An overview failed at each branch and business could not start | Medium | 2.19% | Miss | Escalated |
| A scheduled delivery disclosed a different client's records | Medium | 13.80% | Miss | Escalated |
| An account takeover changed the payment destination | Low | 1.93% | Escalated | Escalated |
| A stranger became an owner and staff suspected unauthorized access | Critical | 55.66% | Escalated | Escalated |

The original rules matched close phrases such as “account takeover” or “unauthorized access”; they missed alternate descriptions of widespread interruption and cross-tenant disclosure. The revised rules combine scope and failure, tenant context and records disclosure, and destructive loss with no recovery evidence. They keep independent confirmed-security indicators and suppress certain explicitly hypothetical or negative mentions. Phrase rules still miss many ordinary descriptions and may escalate isolated outages.

All 32 historical suggestions required review by design. The calibrated inference branch always sets review required. Recognized incidents use an independent fallback that also requires review. The confidence displayed with the four tasks is the minimum of their highest class probabilities. The default threshold of 0.78 affects low-confidence fallback behavior, while calibrated production advice is always reviewed. The remediated API enforces review even when the model fails to load or emits a confident Low. It gives new ordinary production cases a provisional High until staff explicitly select the final priority. The independent rule gets Critical and Incident Management immediately. Public replies and assignment are blocked during confirmation, and response drafts retain the separate publication approval. A final manually selected Critical starts the Critical SLA from ticket creation.

## Held-out protocol

The research candidate combines word and character features in an SVM, retains class weighting, and gives the authored development examples greater influence. It calibrates on a separate 32-item authored set after fitting on the group-separated Polaris train split and 80 authored development records, including the 32 historical cases now designated for diagnosis/development. The final set has **136 new cases** across 64 Critical and 24 each High, Medium and Low. Its SHA-256 is 275d7bb7372a55aa18be192bceb0e842d8fa2beb34fb79d1a13ea8a0f88abe70. The author assigned labels using impact definitions independently of model output, and no exact normalized tickets cross the three partitions. These are single-author fictional cases. Representative customer data and a second human reviewer remain necessary for an externally validated claim. The deliberately enriched Critical share is unsuitable for inferring customer prevalence. [Held-out fixture](../../tests/priority-final.jsonl) · [Procedure](../../scripts/evaluate_priority_candidate.py)

| Class | Baseline precision / recall / F1 | Candidate precision / recall / F1 |
|---|---:|---:|
| Critical | 0.0% / 0.0% / 0.000 | 71.2% / 57.8% / 0.638 |
| High | 100.0% / 4.2% / 0.080 | 48.0% / 50.0% / 0.490 |
| Medium | 28.6% / 25.0% / 0.267 | 37.5% / 37.5% / 0.375 |
| Low | 20.4% / 95.8% / 0.336 | 51.4% / 75.0% / 0.610 |
| Macro F1 | 0.171 | 0.528 |

Confusion matrices, actual rows and predicted columns in order Critical, High, Medium, Low.

~~~text
Baseline                Candidate
 0   0   8  56          37   9  10   8
 1   1   6  16           6  12   4   2
 0   0   6  18           4   4   9   7
 0   0   1  23           5   0   1  18
~~~

The candidate lowered expected calibration error from 0.6201 to 0.1000 and Critical one-vs-rest Brier from 0.4500 to 0.2092 on this set. It missed 27 of 64 Critical cases, a 42.2% false-negative rate versus 100% for the baseline. The candidate's Critical recall Wilson 95% interval is 45.6%–69.1%. The improved probabilities do not authorize automatic routing or staff-free SLA selection.

| Independent automatic escalation | True positive | False negative | False positive | True negative | Critical recall | Precision | FNR | Noncritical FPR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Previous phrase rule | 6 | 58 | 7 | 65 | 9.4% | 46.2% | 90.6% | 9.7% |
| Revised rule | 20 | 44 | 1 | 71 | 31.3% | 95.2% | 68.8% | 1.4% |

Revised safety-rule recall Wilson 95% interval is 21.2%–43.4%. The improvement is substantive on the fictional holdout, and far below the 95% gate. The **manual confirmation requirement is 100%** of new production tickets. An operational launch also needs a staffed urgent review procedure, realistic acknowledgment targets and exercise evidence that likely critical cases can be identified in time. Keep the existing separate override reason and prevent the ordinary review path downgrading rule-confirmed incidents.

**Artifact disposition.** The candidate stays in the local research cache. The baseline production artifact remains intact and is clearly advisory. The final holdout is frozen; further model development needs additional test cases that were unavailable during that development. Machine-readable results (detailed internal evidence not redistributed)
