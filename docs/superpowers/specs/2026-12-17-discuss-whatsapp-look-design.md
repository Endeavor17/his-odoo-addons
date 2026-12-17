# Discuss that feels like WhatsApp (short design)

Date: 2026-12-17. Approved by the user in conversation ("HIS colours sounds right, go ahead").

## Intent

Staff already use WhatsApp every day. When Discuss is pushed to them, they should
recognise it at a glance and not need training. It must stay upgradable: a skin laid
over Odoo, never a fork of Discuss.

## Goals

- **Calls one tap away.** Phone and camera icons always visible in a chat's top bar,
  including the small chat window on a phone-width screen (Odoo keeps only 2 top-bar
  buttons there, so calls fall behind the name menu). The full Discuss page and the
  desktop chat window already show them.
- **WhatsApp names.** Sidebar section "Channels" becomes "Groups", "Direct messages"
  becomes "Chats" (also the "Channels" tab of the chat menu in the top bar). Structure,
  rights and features stay as they are.
- **WhatsApp chat list.** Each sidebar entry: round photo (larger), name and time of
  the last message on line one, last message preview on line two.
- **WhatsApp conversation.** Own messages on the right in a light teal bubble, others
  on the left in white, on a light patterned background, on the full Discuss page as in
  the chat window.
- **HIS colours**, not WhatsApp green: navy `#003874`, teal `#00acc0`, tokens from
  `his_theme`.

## Non-goals

Dark mode (left as Odoo draws it); new features (status, stories, read receipts);
renaming anything outside Discuss and its top-bar chat menu; Inbox / Starred / record
chatter (they keep Odoo's look).

## Anti-goals

- Copying or replacing whole Odoo templates or components (breaks on upgrade).
- Labels hard-coded in one language.

## Constraints

- English source, `i18n/fr.po` (+ `ar.po`), checked by `his_access_base` CI test.
- No module-specific font.
- Sharp-corner rule: controls square; bubbles and avatars may stay round (treated like
  photos). The user can veto.
- Must be verified by rendering (screenshots at desktop and phone width), not by
  compiling.

## Approaches

1. **Small HIS add-on `his_discuss`: CSS + `patch()` + template `t-inherit` extensions
   (chosen).** Upgrade-safe as long as selectors and names exist; a test fails when they
   disappear.
2. Fork Discuss templates/components: full control, breaks on every Odoo update.
   Rejected (anti-goal).
3. CSS only: cannot rename labels, add previews or change the phone button count.
   Rejected (misses goals).

## Decided

New module `his_discuss` (depends `mail`, `his_theme`), added to the CI module list.

## Left to the builder

Exact hooks (getter patches vs. xpath), pattern artwork, preview timing format.
