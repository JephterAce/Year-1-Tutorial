# Student database export (admin CSV + Excel, month-end delivery)

## What it is

Owner-only download of every registered (non-synthetic-QA) student as a flat
spreadsheet: `full_name, email, gender, date_of_birth, age, class, school,
phone, parent_email, registration_date, entitlements_summary`.

- Admin UI: `/admin/exports` → "Student database (Excel / CSV)" → Download
  Excel (.xlsx) or Download CSV.
- API: `GET /api/v1/admin/student-database-export?format=xlsx|csv`
  (default `xlsx`). Requires a signed-in admin session with the
  `export.download` capability, which only the `owner` role holds
  (`backend/admin_policy.py`). Responses are `Cache-Control: no-store`
  attachments and every download writes an audit event with format and
  record count only (no student data in the audit log).
- Implementation: `backend/student_database_export.py`. The .xlsx writer is
  standard-library only, so no new dependency or paid service is involved.
- Privacy: columns are allow-listed. Password hashes, tokens, session or
  other secret columns are never selected. CSV cells are formula-neutralised;
  Excel cells are stored as text, never formulas.
- Optional profile fields (gender, date of birth, school, phone, parent
  email) are picked up automatically when the registration schema provides
  those columns (`gender`/`sex`, `date_of_birth`/`dob`/`birth_date`,
  `school_name`/`school`, `phone_number`/`phone`, `parent_email`/
  `guardian_email`); until then they export blank. Age is computed from date
  of birth when no stored age exists. Entitlements summary lists active
  topic unlocks (title + class, capped at 20 titles) and bundle services
  with active/expired state and expiry date.

This is separate from the queued two-person-approval export jobs on the same
page, which remain unchanged for full per-student data-rights exports.

## Month-end delivery

A scheduled job (`think-tank-monthly-student-export`) runs on the last day of
each month (Africa/Lagos), downloads both files through the owner admin
session, emails them to emmanuelbjephter@gmail.com, uploads them to Google
Drive (private, folder "Think Tank student exports"), deletes the local
copies, and reports counts only. If any step cannot be completed it reports
the failure instead of sending anything partial or unverified.

Server-side alternative, once SMTP sending is approved and configured
(`SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`, optional `SMTP_FROM` /
`SMTP_PORT`): set `STUDENT_EXPORT_MONTHLY_ENABLED=true` (optional
`STUDENT_EXPORT_RECIPIENT`, default emmanuelbjephter@gmail.com) and run
`python student_database_export.py monthly` from `backend/` on any scheduler.
It is off by default and refuses to send while disabled or unconfigured.
`python student_database_export.py monthly --write DIR` writes both files
(mode 0600) without sending.

## Handling

The export contains personal data about minors. Keep it in the owner's
mailbox/Drive only, never forward it, and delete older copies that are no
longer needed.
