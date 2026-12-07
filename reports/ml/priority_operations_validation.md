# Priority operations validation

6 December 2026, Halifax. The unchanged production calibrated artifact remains advisory. The additional 52-case fictional challenge deliberately uses alternate descriptions of major incidents and realistic noncritical lookalikes. It was held out from the previously fitted model, calibration and cutoff selection. It has 16 Critical and 12 cases each for High, Medium and Low. Its SHA-256 is ffd3243e0ec07fa73de74203e87f267d2045b75a4135c43221718756faf3b6d0. Original results on the separate 136-case holdout remain intact. [Challenge cases](../../tests/priority-operations-challenge.jsonl) · [Evaluation script](../../scripts/evaluate_combined_priority.py)

| Policy | Critical detected | Critical precision | Noncritical false positive rate |
|---|---:|---:|---:|
| Deployed baseline classifier alone | 0/16 | 0.0% | 0.0% |
| Independent rules, with or without deployed classifier argmax | 1/16 | 50.0% | 2.8% |
| Research candidate alone | 13/16 | 65.0% | 19.4% |
| Independent rules or research candidate argmax | 13/16 | 61.9% | 22.2% |
| Independent rules or research candidate at cutoff 0.50 | 12/16 | 80.0% | 8.3% |

The exploratory 0.50 cutoff was chosen from the previous 32 authored calibration records before scoring the new challenge, preserving the automated escalation precision and false-positive constraints during cutoff selection. That calibration selection caught 3 of 8 Critical cases. On the challenge the rule-plus-cutoff false-negative rate was 25.0% and the Wilson 95% recall interval was 50.5% to 89.8%. The candidate's four-class macro-F1 was 0.678 versus 0.178 for the current calibrated model. None of these comparisons met the frozen automation gates. No research classifier or cutoff was promoted.

The human workflow keeps all 52 cases eligible for mandatory confirmation. Personnel accuracy and timeliness still need timed independent review. The blinded adjudication file contains all 188 cases from the two held-out sets, with randomized order, hashed review identifiers and no ground-truth labels or predictions. A second human should fill the priority and evidence fields using the published rubric without first opening the scored datasets. The evaluation script accepts a completed copy and reports agreements, disagreements and Cohen's kappa, leaving the original evidence intact. [Machine-readable results](priority_operations_validation.json) · [Blinded review file](../../.cache/supportiq-priority-blind-review.jsonl) · [Acceptance rubric](priority_acceptance.md) · [Proposed staffed release policy](../../docs/advisory-priority-release-policy.md)
