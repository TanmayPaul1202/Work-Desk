# Privacy and release review

Review date: 2 November 2026

This is an implementation inventory, not a legal opinion or a certification of compliance.

## Implemented in this repository

- Public Privacy Policy, Terms of Service, Cookies Policy, and Refund Policy pages are linked from the public footer.
- Account creation requires a separate checkbox accepting the Terms and acknowledging the Privacy Policy. The accepted policy version and timestamp are saved with the account.
- A public privacy request and complaint form collects a name, reply email, request type, and request details. An Administrator-only page can review and mark requests open, in review, or resolved.
- Profile phone, biography, accent colour, job title, avatar, and uploaded task files are optional. Public signup requires only username, name, email, and password for a named team workspace account.
- The app uses Django session and CSRF cookies. No advertising or analytics scripts, pixels, or cookies were found; no optional cookie banner is currently needed.
- Google Fonts and DiceBear avatar calls were removed. Generated avatars now use local SVG data. No third-party iframe embeds or stock photographs were found.
- Bootstrap is loaded from jsDelivr and Font Awesome from cdnjs. Those requests can disclose ordinary connection data to the CDN providers; the Privacy and Cookies pages disclose this. Self-host these libraries or add verified integrity controls before relying on the service for sensitive work.
- Focus Coach calculations run in local application code and do not call an AI API.
- Image uploads are user-provided; uploaders are responsible for having rights to share them. The favicon and UI artwork are repository assets.
- Forms now use explicit labels, keyboard-visible focus indicators, skip links, and text alternatives for informative images. Avatar images next to visible names are decorative and use empty alt text.

## Operator actions before public or commercial launch

1. Confirm the legal operator name, contact address, business address, and governing jurisdiction. “By Tanmay Paul” is a project credit, not a complete legal identity or registered-business statement.
2. Confirm the Supabase hosting region, backups, retention/deletion behavior, subprocessors, and cross-border data handling, then update the Privacy Policy with verified facts.
3. Review outstanding privacy requests regularly, verify identity before disclosing or erasing records, and define a response target and escalation route.
4. Decide whether children may use the service. The app has no age verification or parental-consent workflow; do not knowingly onboard children without appropriate controls.
5. Define data retention and backup deletion periods. Account deactivation does not erase associated project history. Existing accounts are asked to accept the current policy after the migration, and cannot continue into the workspace until they do.
6. The privacy/account schema migration `accounts.0003_user_legal_acceptance_at_and_more` must be applied before signup consent recording and privacy-request submission work. Back up the database and confirm the target before running `python manage.py migrate` against Supabase.
7. Keep `DEBUG=False`, a non-default secret, HTTPS, secure cookies, restricted database credentials, and protected persistent media in production. Development defaults are not production safeguards.
8. No payments exist today. Publish concrete prices, cancellation rules, refund timelines, and support details before introducing checkout.
9. Recheck every claim, data flow, external asset, and policy whenever analytics, email, payments, embeddings, or new storage providers are added.

## DPDP Act timing note

The Central Government's 13 November 2025 commencement notification phases the Digital Personal Data Protection Act, 2023. Sections 3–17 and several related provisions are scheduled eighteen months after publication (13 May 2027); other provisions commenced earlier. The policy therefore avoids claiming that WorkDesk is certified or fully compliant. Recheck the official notifications and rules before launch and as commencement dates arrive.

Official references:

- [Digital Personal Data Protection Act, 2023 (MeitY)](https://www.meity.gov.in/writereaddata/files/Digital%20Personal%20Data%20Protection%20Act%202023.pdf)
- [Commencement notification G.S.R. 843(E), 13 November 2025 (MeitY Gazette PDF)](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf)
- [DPDP Rules and official updates (MeitY)](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025-2)
