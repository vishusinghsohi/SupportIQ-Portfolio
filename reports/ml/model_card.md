# SupportIQ triage model card

**Artifact:** `tfidf-svc-grouped-v2`  
**Training source:** 23,994 synthetic tickets from Polaris Support Tickets v2, revision `9e014c72b6383d7bedfb63dc6004ff805ecae64e`  
**Intended use:** Local, human-reviewed category, priority, sentiment, and department suggestions.

Each task uses TF-IDF unigrams/bigrams and a class-weighted linear SVM. Inputs contain masked subject and body. Dataset IDs, metadata, and target columns are excluded from model inputs. An explicit mapping sends billing labels to Billing and Finance and security incidents to Incident Management. A configurable rules fallback runs when a compatible calibrated artifact is unavailable.

## Evaluation

The later [priority remediation study](priority_remediation.md) used 136 newly authored held-out cases. The new research model improved Critical recall from 0 of 64 to 37 of 64, and missed the frozen release gate. The operational artifact remains advice only. Production requires staff to select priority before assignment or public replies.

The commercial image recheck on 5 December 2026 loaded `tfidf-svc-grouped-v2` with SHA-256 `5241e3fdecc0fd525da9ffbc711698d56edf33d31ef08c4328fd11fdfdfad45b`. It reproduced the authored macro-F1 values below. The actual service recommendations marked two of four authored critical incidents after applying independent safety rules, compared with one of four from the raw calibrated classifier. All 32 created recommendations required human review. Category and priority performance remains weak and the assessment does not estimate real customer accuracy. [Exact release evaluation and timings](../../docs/evidence.md)

| Task | Random split macro F1 | Grouped calibrated macro F1 | Separate 32-ticket macro F1 |
|---|---:|---:|---:|
| Category | 0.9998 | 0.9997 | 0.4073 |
| Priority | 0.9988 | 0.9988 | 0.4364 |
| Sentiment | 0.9781 | 0.9745 | 0.6000 |
| Department | 0.9992 | 0.9992 | 0.5128 |

Of 4,799 random holdout rows, 554 had a normalized duplicate in training and 3,305 shared a detected template group. Grouped splitting assigned 14,396 rows to training, 4,799 to calibration, and 4,799 to test, with zero overlap under the implemented grouping. [Evaluation protocol and interpretation](reliability_evaluation.md) · Full metrics and confusion matrices (detailed internal evidence not redistributed)

## Controls and limits

A sigmoid calibrator fits disjoint template groups. Confidence in the UI is the minimum across the four calibrated probabilities, so its value describes the weakest prediction score rather than a calibrated joint probability. The model cannot auto-assign tickets. Deterministic incident rules run first. Incident recommendations require human review regardless of confidence. The authored fixture is frozen, synthetic, has 32 examples, and was created separately from the Polaris templates during this project phase without an external rater. Scores describe a small domain-shift probe. The dashboard displays operational accuracy only from an explicitly operationally verified report.

The authorized artifact should be built locally from the pinned source. Joblib requires a trusted artifact. Dataset files and trained binaries stay out of Git. [Dataset attribution and redistribution](../../docs/dataset-attribution.md)
