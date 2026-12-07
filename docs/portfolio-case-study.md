# Portfolio case study · SupportIQ

**Business problem.** In a support queue, decisions about ownership, urgency, and customer replies can become hard to explain once they are split across tools. SupportIQ makes each decision visible in one workflow and shows where a human must intervene.

**Role.** Business technology analyst and implementer on a student portfolio project. I translated intake, escalation, and reporting requirements into API policies, acceptance cases, and a dashboard data model.

**What changed.** I connected the existing React and FastAPI application to authenticated customer workflows backed by PostgreSQL. Customers can see their own history, replies, and resolution feedback. Agents can review recommendations, assign work, publish an approved reply, and trace changes in the audit log. The first-response SLA is based on a public staff reply. The response assistant searches policy excerpts using Sentence Transformers and pgvector, identifies the provider, and requires separate draft approval and publication.

**What the evidence changed.** A random evaluation put 3,305 of 4,799 holdout rows in template groups also found in training. Grouping removed that overlap, but scores on the synthetic source stayed near ceiling. The 32-ticket authored probe produced macro F1 of 0.41–0.60, with just 1 of 4 critical examples correctly marked by the model. I kept model recommendations advisory and implemented explicit critical incident rules.

**Reporting.** Five dimensions and five fact views let service owners compare intake, first-response SLA, reviewer decisions, model confidence, and customer feedback by operational cohort. The report uses current assignments and priorities, so the model documentation explains how historical events can move between cohorts.

**Five-minute demo.** Start as a customer with a duplicate bill. As an agent, review the route and publish a reference-backed reply after approval. Resolve the case and switch back to the customer to leave a rating. Then compare the same outcome in the audit trail and PostgreSQL reporting view. Discuss the performance gap between the synthetic source and authored scenarios before describing the boundaries of automation.

**SaaS beta preparation.** I added organization memberships and database-enforced tenant isolation, then used separate production containers to verify the customer workflow and restart persistence. I then hosted the educational portfolio on one Azure VM with isolated fictional workspaces and verified self-service access. The hosted workflow remains advisory and requires staff confirmation. [Current Azure evidence](../AZURE_DEPLOYMENT_STATUS.md)

[Project report](../FINAL_PROJECT_REPORT.md) · [Verification matrix](../FEATURE_VERIFICATION_MATRIX.md) · [Power BI guide](bi-reporting.md)
