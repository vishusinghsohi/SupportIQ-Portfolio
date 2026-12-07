# Priority acceptance protocol

Freeze these criteria before scoring the final authored holdout. Treat mistakes on outages, suspected cross-tenant disclosure, destructive data loss, and credible active account compromise as higher cost than extra staff review. Label by impact and credible evidence. Critical means a plausible active incident with major service or customer-data impact. High means material impairment with limited scope, a workable contingency, or a looming deadline. Medium means a normal defect or investigation with continuing service. Low means information, preferences, and routine requests.

| Gate | Required result |
|---|---|
| Automated escalation safety | At least 95% critical recall, at least 65% critical precision, and no more than 15% of noncritical cases provisionally raised to Critical. Report the false-negative rate and the Wilson 95% interval for critical recall. |
| Promotion of a priority classifier | At least 90% Critical recall, at least 75% Critical precision, four-class macro-F1 at least 0.75, and no class recall below 0.65. Compare with the frozen baseline and report the calibrated top-label ECE and Critical one-vs-rest Brier score. Assess calibration on production-like prevalence before relying on probability cutoffs. |
| Human approval | 100% explicit staff priority confirmation before production assignment or final priority, regardless of the classifier or escalation score. Strong rule escalation begins immediately and stays in effect during review. No reduction in human review to improve a metric. |
| Evidence for public launch | Independent second-person review and adjudication of labels, documented staffed escalation, and targeted sign-off covering false negatives. Fictional authored records alone cannot establish customer-traffic prevalence, calibration, or incident coverage. |

Develop rules and fit candidate models using the historical diagnostic fixture, grouped Polaris training, and explicitly designated authored development and calibration files. Use the authored final file once after freezing candidate code and the acceptance thresholds. Keep outcomes even if they miss the target. The final fictional dataset can be independently authored from the original training corpus in this workspace. A second human reviewer is a separate release requirement.
