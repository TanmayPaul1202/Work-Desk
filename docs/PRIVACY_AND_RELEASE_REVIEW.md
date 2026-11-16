# Privacy and release review

Review date: 2 November 2026

This is an implementation inventory, not a legal opinion or a certification of compliance.

## Implemented in this repository

- Public Privacy Policy, Terms of Service, Cookies Policy, and Refund Policy pages are linked from the public footer.
- Before entering the workspace, users must accept the Terms and acknowledge the Privacy Policy. The accepted policy version and timestamp are saved with the account.
- A public privacy request and complaint form collects a name, reply email, request type, and request details. A workspace Administrator can review requests associated with accounts in that workspace and mark them open, in review, or resolved.
- Public workspace signup creates a separate organization and makes the creator its first administrator. Administrators assign roles; managers can create member accounts only, with a required initial password. User, project, task, and activity views are scoped to the user's organization.
- Each new workspace starts on the Free plan, capped at 20 total accounts across all roles. Paid tiers and prices are not offered because payment processing is not enabled.
- The app uses Django session and CSRF cookies. Optional GA4 can be enabled with `GA4_MEASUREMENT_ID`; it is not loaded unless a visitor opts in. The preference is stored in local storage. Search Console verification is configurable with `GOOGLE_SITE_VERIFICATION`.
- The public contact form sends email through Django's configured backend, uses a honeypot and database-backed limit of three POST attempts per hour, and retains only an HMAC digest of the requester address for rate limiting. Expired counters are removed on contact page visits; schedule a cleanup job if strict deletion timing is required.
- Generated avatars use local SVG data. A display font loads from Google Fonts, Bootstrap from jsDelivr, and Font Awesome from cdnjs; these requests can disclose ordinary connection data to the providers. No third-party iframe embeds or stock photographs were found.
- Self-host external assets or add verified integrity controls before relying on the service for sensitive work.
- Focus Coach calculations run in local application code and do not call an AI API.
- Image uploads are user-provided; uploaders are responsible for having rights to share them. The favicon and UI artwork are repository assets.
- Forms now use explicit labels, keyboard-visible focus indicators, skip links, and text alternatives for informative images. Avatar images next to visible names are decorative and use empty alt text.

## Operator actions before public or commercial launch

1. Confirm the legal operator name, contact address, business address, and governing jurisdiction. “By Tanmay Paul” is a project credit, not a complete legal identity or registered-business statement.
2. Confirm the Supabase hosting region, backups, retention/deletion behavior, subprocessors, and cross-border data handling, then update the Privacy Policy with verified facts.
3. Review outstanding privacy requests regularly, verify identity before disclosing or erasing records, and define a response target and escalation route.
4. Decide whether children may use the service. The app has no age verification or parental-consent workflow; do not knowingly onboard children without appropriate controls.
5. Define data retention and backup deletion periods. Account deactivation does not erase associated project history. Existing accounts are asked to accept the current policy after the migration, and cannot continue into the workspace until they do.
6. Back up the database and confirm the target before applying migrations against production. The workspace migrations assign all existing users and projects to one legacy organization; split any unrelated legacy teams into separate organizations before public release.
7. Keep `DEBUG=False`, a non-default secret, HTTPS, secure cookies, restricted database credentials, and protected persistent media in production. Development defaults are not production safeguards.
8. No payments exist today. Publish concrete prices, cancellation rules, refund timelines, and support details before introducing checkout.
9. Configure `DJANGO_CONTACT_EMAIL` and production SMTP credentials, then send and verify a live delivery before launch.
10. Recheck every claim, data flow, external asset, and policy whenever analytics, email, payments, embeddings, or new storage providers are added.

## DPDP Act timing note

The Central Government's 13 November 2025 commencement notification phases the Digital Personal Data Protection Act, 2023. Sections 3–17 and several related provisions are scheduled eighteen months after publication (13 May 2027); other provisions commenced earlier. The policy therefore avoids claiming that WorkDesk is certified or fully compliant. Recheck the official notifications and rules before launch and as commencement dates arrive.

Official references:

- [Digital Personal Data Protection Act, 2023 (MeitY)](https://www.meity.gov.in/writereaddata/files/Digital%20Personal%20Data%20Protection%20Act%202023.pdf)
- [Commencement notification G.S.R. 843(E), 13 November 2025 (MeitY Gazette PDF)](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf)
- [DPDP Rules and official updates (MeitY)](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025-2)
