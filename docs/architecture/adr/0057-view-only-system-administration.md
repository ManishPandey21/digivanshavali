# ADR-0057: A view-only system administration area

- Status: **Accepted**. The owner approved the plan on 1 January 2027 and the drawings on 2 January 2027. All four steps are built (see below)
- Date: 2027-01-01
- Extends: ADR-0028 §7–§8 (platform capabilities, no access to family trees)
- Relates to: ADR-0002 (row-level security), ADR-0006 (authorisation), ADR-0033 (audit retention), ADR-0054 (consent)
- Screens: [brief](../system-admin-console/brief.md)

## Context

Whoever runs Vanshavali has no screen that says whether it works, what the database holds, or why a user
cannot sign in. Today that takes a shell and SQL as the schema owner, which shows every family's private
data and can change it. The privacy model promises that a platform administrator cannot read a family's tree.

## Decision

1. **Look only.** The area has read endpoints only. No SQL box, no export.
2. **A new capability, `system.read`.** Held through `platform_capability_grant`, granted by the operator CLI to
   a named person. It is separate from `master_data.admin`, and `is_system_admin` still grants nothing.
   Requests follow ADR-0028: 404 without the capability or while the area is switched off; 403
   `admin_mfa_required` without a password + authenticator sign-in within 12 hours.
   The switch `VSH_SYSTEM_ADMIN_ENABLED` is off by default and separate from the master-data switch.
   Suggestion lists are shown, view only, to a holder of either capability.
3. **Every table has one group, fixed in code:** reference (7), accounts (9), family (71), audit (1). All
   show structure and platform-wide counts. Rows:
   - *reference*: yes;
   - *accounts*: masked; never for `auth_token` or `phone_code`;
   - *family*: never;
   - *audit*: only entries with no `tree_id`, on the Activity screen, without network addresses, `summary` or `details`.
4. **Closed by default.** Each column of a table whose rows can be opened is listed as shown, masked or hidden.
   An unlisted table shows structure only, an unlisted column is hidden, and a test fails for both.
5. **The server masks.** Hidden values never leave the database query: the query selects listed columns only.
   Secrets, tokens, hashes, encrypted values, lookup keys, provider subjects, network addresses, browser
   strings and free-text reasons are hidden. Names, emails and phone hints are masked.
6. **No way from a masked row to an account.** An account opens only after its full email address is typed.
   The lookup is a `POST`, so the address stays out of URLs and logs, and it is rate-limited.
   An account shows the number of families joined, never which.
7. **Numbers come from narrow functions.** The application role cannot count family rows (row-level security).
   `SECURITY DEFINER` functions with a pinned `search_path` return only: how many tables were counted, and job
   counts by state and fixed reason code. They take no table name, tree or person as an argument. Counts are
   stored once a day in `platform_table_count` (`app.cli.maintenance count-tables`, kept for 400 days), which the
   application role can only read. Counts from 1 to 9
   are returned as "fewer than 10", and a change is withheld when it would reveal such a count.
8. **Looking is recorded.** Opening a page of rows or an account writes an audit entry with the table name or
   account id, never the values or the address searched.

## Consequences

- One migration: the capability value, `platform_table_count`, the functions and their grants, with a downgrade.
- New module `backend/app/modules/sysadmin`. It binds no tree and imports no tree-scoped model; the existing
  import-boundary test is extended to it.
- Changing anything (retry a job, sign a user out, edit a list) needs an amendment and a step-up code.
- Support cannot look inside a family's records. A family must describe or share the problem itself.

## Stress test

| Question | Answer |
|---|---|
| Could counts reveal a family? | They are platform-wide and small ones are withheld. On a platform with very few families, totals still say something; the switch stays off until the owner accepts that. |
| Column names of family tables? | They are structure, not data, and the source is known to the operator anyway. |
| A masked email plus joining date could identify someone. | Possibly, to someone who already knows them. Dates are shown to the day only and each page is recorded. Accepted as residual risk. |
| Can an administrator test whether an address has an account? | Yes; that is the job. It needs two-step sign-in, is rate-limited and is recorded. |
| `tree`, `tree_membership` and invitations are not under row-level security. | They are grouped as family, so rows are refused by the list, and tests name each of them. |
| A future migration adds a table with personal data. | It is closed until classified, and the build fails. |
| A bug passes a table name into SQL. | Names are looked up in the fixed list and the query is built from the model, never from request text. |
| Why not a ready-made database viewer? | It would connect with broad rights, show family rows, allow edits and bypass masking and the audit. |

## Alternatives rejected

- All rows for all families: breaks the privacy promise and needs new consent wording.
- Rows with a family's approval: useful for support, but a larger feature; may return as its own ADR.
- Editing rows: skips validation, history and review, and can break relationships.

## As built: step 1

- `/admin/system/session`, `/tables`, `/tables/{name}` and `/tables/{name}/rows`, all `GET`. The lists of groups
  and columns are in `backend/app/modules/sysadmin/catalogue.py`.
- Account and owner ids are hidden in the accounts tables, so that two masked rows cannot be joined to follow
  one person. In `panchang_day` the place and the sunrise and sunset times are hidden: they say where a family asked from.
- Dates in tables whose rows are open are given to the day. Facts such as "email confirmed" are yes or no.
- Only account tables with a yes-or-no column can be filtered, and they cannot be searched by text.
- The side menu lists only the screens that exist.

## As built: step 2, Accounts and Activity

- `POST /admin/system/accounts/lookup` and `GET /admin/system/activity`, in `sysadmin/people.py`. The lookup is the
  only `POST` in the area and changes nothing but the audit trail. It has its own limit, 10 a minute
  (`VSH_SYSTEM_ADMIN_LOOKUPS_PER_MINUTE`), besides the limit for the whole area.
- The answer repeats the address that was typed, and has no name and no account id. A closed account cannot be found,
  because closing replaces its address. An account made with a phone number only has no address, so it cannot be found either.
- **Number of families.** Section 7 is about platform-wide counts; this one is for one person. `families_joined` in the
  identity module returns one whole number and nothing else, so `sysadmin` still imports no family model. Deleted
  families are not counted. It is given exactly, because it concerns the person who asked for help.
- **Password or not.** An account made with Google or a phone number starts with a random password nobody knows, and no
  column says so. `password_was_set` compares the time of the password with the time the service was linked: within
  five seconds means never chosen.
- **The reason** is the first that applies: switched off, address not confirmed, temporary password, two-step sign-in
  on, no password, consent missing, nothing found. The server sends a code; the sentence is in the app, in both languages.
- A lookup that finds nothing is recorded too, without the address, so that repeated guessing can be seen. Opening the
  area is recorded once for each sign-in.
- **Activity** reads named columns only. It shows a fixed list of actions with no `tree_id`; a new action stays out until it
  is listed. From `details` only a real table name, a known capability and the grant (shown as the holder's name) are
  used. This narrows section 3: free text in `details` is never shown. Period up to 365 days, 50 entries a page.
- `signup_source` is hidden in the accounts table as well: the model says it is never shown for a person.

## As built: step 3, Overview and System health

- `GET /admin/system/health` serves both screens. **Section 7 is narrowed:** there is no database function for job counts
  and no migration. Nothing in a family table is asked. Each part records its own result when it works or fails, and the
  two job queues are read directly.
- `app.core.events.outcome(part, reason)` keeps, in Redis (in memory without it), when a part last worked and last failed, and
  how many failures it had per hour and reason. Hours disappear after 26 hours. Parts and reasons are fixed names from
  the code; a mail server's reply, a renderer's own text or a provider's code is turned into one of them first.
  "In 24 hours" covers the current hour and the 24 before it.
- Parts: website and database (unhandled errors), background jobs, films, email, SMS, WhatsApp, imports and exports,
  storage, backups. A film refused because its contents changed is not a failure.
- **Problem:** the queue does not answer, no worker runs, or the last attempt failed. **Needs a look:** something has waited too
  long (15 minutes; films 30), or something failed but it works again. **Not measured:** nothing is recorded.
  A refused address is counted but is never by itself a problem: the mail service did its work. Not measured
  is never shown as working, and Overview names these parts beside "No problems found".
- Failures are given exactly, unlike row counts: they are platform-wide, and say nothing of who was affected.
- **Backups are not measured here.** They run outside the app, which has no access to their results. The server's own alarm
  (`BackupFailed`, `BackupStale`) watches them.
- An email that is tried four times counts as up to four failures. Waiting emails are not counted apart: they share the general queue.
- If Redis loses its data, the record starts again as "not measured". The Prometheus counters and alarms are unchanged.

## Amendment, 2 January 2027: Reach

The owner asked to see visitors and new accounts (till date, month, week), how often people come back, the average
family size and how many members of a family sign in. Overview shows them; `GET /admin/system/reach` serves them.

- **Nothing new is recorded about a person.** New accounts, active accounts and sign-ins are counted from `app_user` and
  `user_session`. "Month" and "week" are the last 30 and 7 days. Accounts are counted exactly: their rows are already open, masked.
- **Visitors** use the counter of [ADR-0032](0032-landing-visitor-measurement-cookie.md), which stays off until its conditions are met
  (notice reviewed, counsel's answer to Q20). Until then the screen says "Not counted", never 0. "Till date" is a new
  plain number, `vsh:impact:total`: browsers counted for the first time. A browser returns as new after 90 days
  without its cookie. Only browsers that open the home page are counted, and they are never linked to an account.
- **Families** come from `platform_count_usage()`, a second argument-free `SECURITY DEFINER` function run by the same daily job.
  It writes seven sums a day to `platform_usage_count`. The API gives averages and whole percentages only, from 10 families on,
  so that none can be worked out. There is no figure for one family, no largest family and no list.
- **Days a person came** = accounts used on each day, added up over 30 days, divided by the accounts used in those 30 days.
  It needs 30 daily counts, so no diary of anyone's visits is kept.
- Not chosen: page-by-page analytics or a third-party service (ADR-0032 rejects both), and logins per named family.

## As built: step 4, Suggestion lists

- `GET /admin/system/lists` and `/lists/{key}`, in `sysadmin/lists.py`; screens `/admin/master-data` and `/admin/master-data/{key}`.
  This is increment 2 of [ADR-0028](0028-super-admin-master-data-console.md) without `authority`: that column comes with editing.
  Until then every list is changed only by a new version of the app, and the screen says so.
- **Either permission opens them** (section 2), each under its own switch. A holder of `master_data.admin` alone sees this one screen;
  every other address of the area answers 404 to them.
- Only `vocabulary` and `vocabulary_term` are read. Words a family added or offered are family data: not shown, not counted.
- Words "not reviewed yet" are suggested to families too, and the screen says that.
- A list is sent whole (162 words in the longest), so searching by English, Hindi or another spelling happens in the browser.
- Looking at a list is not recorded: any signed-in person can already read these words.
