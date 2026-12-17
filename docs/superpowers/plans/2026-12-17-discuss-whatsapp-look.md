# Discuss WhatsApp look — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A small add-on `his_discuss` that makes Odoo 19 Discuss look and read like WhatsApp in HIS colours, without forking any Odoo template or component.

**Architecture:** One module of CSS, `patch()` on Odoo components/models, and `t-inherit` (extension mode) xpaths on `mail` templates. A Python test, run by CI, checks that every xpath and every patched name still exists in the installed `mail` sources, so an Odoo update that moves them fails CI instead of silently dropping the look.

**Tech Stack:** Odoo 19 Community, Owl, SCSS, Python `TransactionCase`, lxml.

**Spec:** `docs/superpowers/specs/2026-12-17-discuss-whatsapp-look-design.md`

## Global Constraints

- Worktree `/home/endeavor/Git/his-odoo-addons/.worktrees/discuss-whatsapp`, branch `feature/discuss-whatsapp-look`. Never touch the main checkout (another session works there).
- Odoo source to read: `~/odoo19-core` (check in Task 1 it matches the `his-odoo:py3o` image).
- English source strings; every term in `his_discuss/i18n/fr.po` and `ar.po` (CI test `his_access_base/tests/test_langue_interface.py`).
- No `font-family`. Colours only from `his_theme` tokens (`--his-navy-*`, `--his-teal`, `--his-ink*`, `--his-line*`). Controls radius 0; bubbles and avatars may be round.
- Light mode only; do not add `.dark.scss`.
- Scope selectors to `.o-mail-Discuss` and `.o-mail-ChatWindow`; Inbox, Starred and record chatter keep Odoo's look.
- Code comments in French, as in the rest of the repo; commit messages `[ADD]/[IMP] his_discuss : ...` ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Module manifest: `"version": "19.0.1.0.0"`, `"license": "LGPL-3"`, `"category": "Productivity/Discuss"`, `"depends": ["mail", "his_theme"]`, assets in `web.assets_backend`.

## Review Focus

1. **Phone-width chat window (< 768 px)**: phone and camera icons visible next to close; the name menu still opens and holds the rest. Checked by rendering (Task 5).
2. **Channel with no message yet** (new group, fresh chat): sidebar row shows the name, no preview, no "undefined" or empty time. Task 3 template guards on `thread.newestPersistentOfAllMessage`.
3. **Last message is an attachment only or a call notification**: preview shows Odoo's own `previewText` (icon + text), never raw HTML. Task 3 uses `t-out="message.previewText"` like the chat menu.
4. **Own message in Inbox or record chatter**: stays left-aligned (only channels inside Discuss move right). Task 4 condition checks `thread.model === "discuss.channel"`.
5. **Arabic (RTL) user**: own messages still sit on the "end" side and the preview truncates; no `left`/`right` hard-coded in new SCSS, use logical properties. Checked by rendering in `ar_001` (Task 5).

---

### Task 1: Module, upgrade guard, WhatsApp names

**Files:**
- Create: `his_discuss/__init__.py`, `his_discuss/__manifest__.py`, `his_discuss/README.md` (5 lines: what and why)
- Create: `his_discuss/static/src/discuss_names.js`, `his_discuss/static/src/discuss_names.xml`
- Create: `his_discuss/tests/__init__.py`, `his_discuss/tests/test_upgrade_guard.py`
- Create: `his_discuss/i18n/fr.po`, `his_discuss/i18n/ar.po`
- Modify: `.github/workflows/ci.yml` (append `his_discuss` to `MODULES`)

**Interfaces:**
- Produces: `test_upgrade_guard.py` with `MAIL_JS_NAMES = [(relative_path_under_mail_static_src, needle_string), ...]` — later tasks append their entries. Its xpath check needs no list: it reads every `t-inherit="mail.*"` template in `his_discuss/static/src/**/*.xml`.
- Produces: getter `hisCategoryName` on `DiscussSidebarCategory` (from `@mail/discuss/core/public_web/discuss_sidebar_categories`).

- [ ] **Step 1:** Check source match: `docker run --rm --entrypoint bash his-odoo:py3o -c "md5sum /usr/lib/python3/dist-packages/odoo/addons/mail/static/src/core/common/chat_window.xml"` equals `md5sum ~/odoo19-core/mail/static/src/core/common/chat_window.xml`. If not, read Odoo from the image instead.

- [ ] **Step 2: Write the failing guard test** `TestUpgradeGuard(TransactionCase)`, tagged `post_install, -at_install`:
  - `test_xpaths_still_match`: for every `<t t-inherit="mail.X" t-inherit-mode="extension">` in our XML, find the template `t-name="mail.X"` in `get_module_path("mail")/static/src/**/*.xml` (lxml), and assert each child `<xpath expr=...>` matches **exactly one** node. Message names the template and expr.
  - `test_patched_names_still_exist`: for each `(path, needle)` in `MAIL_JS_NAMES`, assert `needle in` the file text. Start with `("core/public_web/messaging_menu.js", "get _tabs()")`, `("core/public_web/messaging_menu.js", 'id: "channel"')`, `("discuss/core/public_web/discuss_sidebar_categories.js", "export class DiscussSidebarCategory ")`.
  - `test_guard_catches_a_missing_xpath`: feed the matcher a fake expr `//t[@name='no_such_node']` against `mail.DiscussSidebarCategory.main`, assert it reports 0 matches (proves the test can fail).

- [ ] **Step 3:** Run `~/sod-fix/ti.sh` (or `t.sh` with install) for `his_discuss`, tags `/his_discuss`. Expected: the xpath test fails because no XML exists yet, or passes vacuously → check the log lists the 3 tests, and the fake-expr test PASSES.

- [ ] **Step 4: Implement names.**
  - `discuss_names.xml`: extend `mail.DiscussSidebarCategory.main` at `//t[@name='titleText']` and `mail.DiscussSidebarCategory` at `//span[@t-ref='floatingCategoryName']`: replace `t-esc` with `hisCategoryName`.
  - `discuss_names.js`: patch `DiscussSidebarCategory.prototype` with `get hisCategoryName()` returning `{channels: _t("Groups"), chats: _t("Chats")}[this.category.id] ?? this.category.name` (use the component's own accessor for the category prop). Patch `MessagingMenu.prototype` `get _tabs()`: call super, set `label = _t("Groups")` on the entry with `id === "channel"`.
  - `fr.po`: Groups → Groupes, Chats → Discussions. `ar.po`: Groups → المجموعات, Chats → الدردشات. Generate the skeleton with the export recipe of `local-tour-image` memory, not by hand.
  - Add `his_discuss` to `MODULES` in `ci.yml`.

- [ ] **Step 5:** Rerun tests (his_discuss + `his_access_base` language test): all pass. Run `~/sod-fix/lint.sh` from the worktree root: clean.

- [ ] **Step 6:** Commit `[ADD] his_discuss : noms WhatsApp (Groupes, Discussions) et garde de mise a jour`.

### Task 2: Calls visible on phone width

**Files:**
- Create: `his_discuss/static/src/chat_window_calls.js`, `his_discuss/static/src/chat_window_calls.xml`
- Modify: `his_discuss/tests/test_upgrade_guard.py` (append to `MAIL_JS_NAMES`)

**Interfaces:**
- Consumes: guard test from Task 1.

- [ ] **Step 1:** Append `("core/common/chat_window.js", "get hasActionsMenu()")` and `("discuss/call/common/thread_actions.js", 'registerThreadAction("camera-call"')` to `MAIL_JS_NAMES`.
- [ ] **Step 2:** `chat_window_calls.xml` extends `mail.ChatWindow`: the inline `ActionList` (`//ActionList[@inline='true']`) gets `actions="partitionedActions.quick.slice(0, 4).reverse()"`; the `t-set name="quickActionsInDropdown"` gets `t-value="partitionedActions.quick.slice(4)"`. On a computer this changes nothing (already 4), on a phone it shows close, minimise, call, camera.
- [ ] **Step 3:** `chat_window_calls.js`: patch `ChatWindow.prototype.hasActionsMenu` so the phone uses the desktop rule (`quick.length > 3`).
- [ ] **Step 4:** Run the guard tests: pass. Commit `[IMP] his_discuss : appels visibles dans la fenetre de discussion sur telephone`.

### Task 3: WhatsApp chat list rows

**Files:**
- Create: `his_discuss/static/src/sidebar_rows.js`, `his_discuss/static/src/sidebar_rows.xml`, `his_discuss/static/src/sidebar_rows.scss`
- Modify: `his_discuss/tests/test_upgrade_guard.py`

**Interfaces:**
- Produces: getters `hisLastMessage` and `hisLastTime` on `DiscussSidebarChannel`.

- [ ] **Step 1:** Append `("core/common/thread_model.js", "newestPersistentOfAllMessage")` and `("core/common/message_model.js", "get previewText")` (adjust the needle to where `previewText` is really defined) to `MAIL_JS_NAMES`.
- [ ] **Step 2:** `sidebar_rows.xml` extends `mail.DiscussSidebarChannel.main`: inside `span.o-mail-DiscussSidebarChannel-itemName`, replace the body with two lines: line 1 = `thread.displayName` + `hisLastTime` (small, muted, end-aligned); line 2 = `<t t-out="hisLastMessage.previewText"/>` truncated, only `t-if="hisLastMessage"`.
- [ ] **Step 3:** `sidebar_rows.js`: patch `DiscussSidebarChannel.prototype`: `hisLastMessage` = `this.thread.newestPersistentOfAllMessage` (undefined-safe); `hisLastTime` = time `HH:mm` if today, `_t("Yesterday")` if yesterday, else short date (reuse `isToday` from `@mail/utils/common/dates` and luxon `DateTime` like `NotificationItem.dateText`). Add `Yesterday` to fr.po (Hier) and ar.po (أمس) only if Odoo's own `_t("Yesterday")` is not reused.
- [ ] **Step 4:** `sidebar_rows.scss` (scoped `.o-mail-DiscussSidebar` and not `.o-compact`): avatar box 40 px and round (`[name=threadAvatar]` and its `img`), row min-height 56 px, thin `--his-line-soft` divider, active row background `--his-navy-50`, unread count badge background `--his-teal`.
- [ ] **Step 5:** Guard tests pass. Commit `[IMP] his_discuss : liste des discussions facon WhatsApp`.

### Task 4: Conversation look

**Files:**
- Create: `his_discuss/static/src/message_side.js`, `his_discuss/static/src/conversation.scss`
- Modify: `his_discuss/tests/test_upgrade_guard.py`

- [ ] **Step 1:** Append `("core/common/message.js", "get isAlignedRight()")`, `("core/public_web/discuss.js", "inDiscussApp: true")`, `("core/common/message.scss", ".o-mail-ChatWindow .o-mail-Message.o-selfAuthored")` to `MAIL_JS_NAMES`.
- [ ] **Step 2:** `message_side.js`: patch `Message.prototype.isAlignedRight`: `super` OR (`env.inDiscussApp` AND message is self-authored AND `message.thread?.model === "discuss.channel"`).
- [ ] **Step 3:** `conversation.scss`:
  - copy Odoo's own self-authored row-reverse rule (message.scss, `.o-mail-ChatWindow .o-mail-Message.o-selfAuthored`) under `.o-mail-Discuss` for channel threads;
  - bubbles: `.o-mail-Message-bubble.o-green, .o-mail-Message-bubbleTail.o-green` set `--o-message-bubble-bg` to a light teal mix (`color-mix(in srgb, var(--his-teal) 14%, white)`) and border to a 30% mix; `.o-blue` set to white with `--his-line` border;
  - wallpaper: the thread scroll area (`.o-mail-Thread` inside `.o-mail-Discuss` and `.o-mail-ChatWindow`) gets `--his-navy-50` background plus a faint inline-SVG pattern (navy, opacity ≤ 0.05);
  - logical properties only (`margin-inline-*`, `inset-inline-*`).
- [ ] **Step 4:** Guard tests pass. Commit `[IMP] his_discuss : bulles et fond facon WhatsApp aux couleurs HIS`.

### Task 5: See it, then ship

- [ ] **Step 1:** Local server: `~/sod-fix/ui/serve.sh dw <worktree> <base db with mail> 8079 <setup>` with a setup script that installs `his_discuss` and creates 2 users, a group with messages from both, a DM with an attachment-only last message, and an empty new group. Drive with `ui/drv.mjs` + `ui/go.sh`.
- [ ] **Step 2:** Screenshots: Discuss page at 1440×900; chat window at 1440×900; chat window at 390×844 (phone); Discuss in `ar_001`; Inbox with an own message. Read each image and check every Review Focus line. Fix what fails, back in the owning task.
- [ ] **Step 3:** Full CI replay `~/sod-fix/ci.sh dw <snapshot worktree>`: `0 failed, 0 error(s)`, test count ≥ 400.
- [ ] **Step 4:** Update `docs/HANDOFF.md` (one line: his_discuss, on branch, not yet on staging). Commit, push, open PR. Send the screenshots to the user.
