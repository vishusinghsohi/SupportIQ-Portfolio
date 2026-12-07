# Security policy

SupportIQ is an educational portfolio application using fictional support data. Do not submit real customer information, secrets, or sensitive incident details to the hosted demonstration.

Report suspected vulnerabilities privately to the repository owner using GitHub's private vulnerability reporting feature if enabled, or through a private contact channel listed on the owner's profile. Do not open public issues containing exploitable details, access tokens or personal information.

The application enforces authenticated role and organization scoping, revocable sessions, production HTTPS and database TLS configuration, and human review of AI suggestions. These controls are not a claim of independent security certification.

The public-source CI is read-only and has no access to live deployment credentials. Use a unique secret configuration for any shared installation. The example environment and seeded passwords are for an isolated loopback demo only.
