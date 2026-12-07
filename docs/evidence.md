# Engineering evidence and limitations

Historical original-project evidence is summarized here without operational identifiers or private run links.

- Original local checks: 58 backend tests passed, 3 frontend component tests passed and four Chromium scenarios passed. These included authentication, tenant controls and PostgreSQL workflows.
- Original hosted v1.1 test: 24 mixed requests, zero errors and 323 ms p95 latency. This is a small workload, not a throughput or uptime guarantee.
- Original encrypted independent backup restore rehearsal: 14.77 seconds in an isolated environment.
- Original private CI: a successful six-job run included source and history checks, Python/PostgreSQL/frontend/Chromium tests and four image vulnerability gates. An isolated intentional test failure was rejected by the release controls.

These results do not establish that the curated repository passed. The independent export must run its own validation workflow and fresh-clone smoke test. See the Actions tab for evidence on the exact portfolio revision.

AI evaluation is deliberately separated from software reliability. The [model card](../reports/ml/model_card.md) documents the gap between the synthetic benchmark and authored held-out cases. Critical recall did not meet automated release gates. Real-world accuracy is not established.
