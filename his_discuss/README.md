# HIS Discuss

Discuss skinned like WhatsApp in HIS colours, so staff moving off WhatsApp need no training.
Only CSS, `patch()` and `t-inherit` extensions: no Odoo template or component is copied.
`tests/test_upgrade_guard.py` fails when an Odoo update removes a node or a name this module
hooks into: fix the hook, never the test.
