# Teacher space: the first password

Requested and approved by the user on 2026-12-26: at first login a teacher chooses their own password before anything else, with a
small "later" link. Once changed, the page never comes back. Production the same day, before the welcome mails leave.

## Why
HIS sends each teacher a temporary password by e-mail. Until today only the mail and the guide asked to change it: a teacher who
skipped that step kept a password that stays readable in a mailbox.

## Approaches
1. **Chosen: a note on the account, "the password was given by HIS".** Set when staff (or a script) set somebody else's password,
   removed when the person sets their own, or uses the "forgotten password" link. Also right for a password reset by HIS later.
2. "Never logged in before": wrong after "later", and blind to a password reset by HIS. Rejected.
3. Block the space until it is changed: a teacher with two days to answer could stay stuck. Rejected.

## Rules
- Teachers with a portal account only; students and staff keep Odoo's own pages.
- After login, and when the login link is tapped again: `/my/password?redirect=<where they were going>`. "Later" is remembered for
  the session: asked again at the next login.
- The page asks for the new password twice. The temporary one was typed at login, so it is not asked again for 30 minutes; after
  that it is, so an unattended phone does not give the account away.
- Refused with a plain sentence: empty, two different ones, too short (`auth_password_policy.minlength`), the temporary one again.
- Then the teacher goes where they were going; the space says "your password is changed". `/my/security` as a destination becomes
  the space, it has nothing left to offer.
- Accounts that exist: teachers with a password who never logged in are marked at the upgrade.

## Build
`models/res_users.py` (`his_password_temporary`, `_set_password`), `controllers/web.py` (`_login_redirect`, time of the login),
`controllers/portal.py` (`/my/password`), `views/portal_templates.xml`, `migrations/19.0.1.14.0`, `fr.po`, `ar.po`,
`tests/test_first_password.py`. Then staging, the guide (step 2), production.
