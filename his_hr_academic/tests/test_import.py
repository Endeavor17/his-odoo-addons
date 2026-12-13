from contextlib import contextmanager
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import HisAcadCase


@tagged("post_install", "-at_install")
class TestImport(HisAcadCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Import = cls.env["his.acad.import"].with_user(cls.users["integration"])
        cls.Model = type(cls.env["his.acad.import"])

    @contextmanager
    def _no_handler(self, source="registrar_catalogue"):
        """Every source has a handler since PR 7: take this one away for the test (R7 ledger)."""
        name = f"_his_apply_{source}"
        owner = next(klass for klass in self.Model.__mro__ if name in vars(klass))
        method = vars(owner)[name]
        delattr(owner, name)
        try:
            yield
        finally:
            setattr(owner, name, method)

    def _rows(self, **data):
        return [{"key": "C02-001", "data": {"teacher": "Nom Prenom", "hours": 30, **data}}]

    def test_same_row_twice_is_one_record(self):
        with self._no_handler():
            first = self.Import.submit("registrar_catalogue", self._rows())
            second = self.Import.submit("registrar_catalogue", self._rows())
        self.assertEqual(first["received"], 1)
        self.assertEqual(second["unchanged"], 1)
        self.assertEqual(
            self.env["his.acad.import"].search_count([("source", "=", "registrar_catalogue"), ("key", "=", "C02-001")]),
            1,
        )

    def test_changed_row_is_reapplied(self):
        calls = []

        def apply(rec):
            calls.append(rec.payload["hours"])
            rec.state = "applied"

        with patch.object(self.Model, "_his_apply_flp", apply, create=True):
            self.assertEqual(self.Import.submit("flp", self._rows())["applied"], 1)
            self.assertEqual(self.Import.submit("flp", self._rows())["unchanged"], 1)
            self.assertEqual(self.Import.submit("flp", self._rows(hours=42))["applied"], 1)
        self.assertEqual(calls, [30, 42])

    def test_failed_row_is_retried_cleanly(self):
        partner_name = "Partial Write (import test)"
        attempts = []

        def apply(rec):
            attempts.append(1)
            self.env["res.partner"].sudo().create({"name": partner_name})
            if len(attempts) == 1:
                raise ValueError("sheet cell #VALUE!")
            rec.state = "applied"

        with patch.object(self.Model, "_his_apply_flp", apply, create=True):
            result = self.Import.submit("flp", self._rows())
            self.assertEqual(result["error"], 1)
            row = self.env["his.acad.import"].search([("source", "=", "flp"), ("key", "=", "C02-001")])
            self.assertEqual(row.state, "error")
            self.assertIn("#VALUE!", row.message)
            self.assertFalse(self.env["res.partner"].search([("name", "=", partner_name)]), "no partial write")
            self.assertEqual(self.Import.submit("flp", self._rows())["applied"], 1)
        self.assertEqual(row.state, "applied")
        self.assertFalse(row.message)
        self.assertEqual(self.env["res.partner"].search_count([("name", "=", partner_name)]), 1)

    def test_submit_refused_without_integration_group(self):
        service = self.env.ref("his_role_catalogue.role_n8n_service", raise_if_not_found=False)
        admissions = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "n8n admissions",
                    "login": "acad.n8n.admissions@his.test",
                    "group_ids": [
                        (
                            6,
                            0,
                            (
                                self.env.ref("base.group_user")
                                | (service.group_ids if service else self.env["res.groups"])
                            ).ids,
                        )
                    ],
                }
            )
        )
        for user in (self.plain, self.users["hr"], admissions):
            with self.assertRaises(AccessError, msg=user.login):
                self.env["his.acad.import"].with_user(user).submit("flp", self._rows())
            with self.assertRaises(AccessError, msg=user.login):
                self.env["his.acad.import"].with_user(user).report_failure("W1", "boom")

    def test_unknown_source_rejected(self):
        with self.assertRaises(ValueError):
            self.Import.submit("other_sheet", self._rows())
        with self.assertRaises(ValueError):
            self.Import.submit("n8n_failure", self._rows())
        with self.assertRaises(ValueError):
            self.Import.submit("flp", [{"data": {}}])

    def test_report_failure_creates_error_row_and_activity(self):
        row_id = self.Import.report_failure("W1 FLP read", "HTTP 500 from Google", key="C02-007")
        row = self.env["his.acad.import"].browse(row_id)
        self.assertEqual((row.source, row.state), ("n8n_failure", "error"))
        self.assertEqual(row.key, "W1 FLP read:C02-007")
        self.assertIn("HTTP 500", row.message)
        activity = row.activity_ids
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity.user_id, self.users["hr"])
        self.assertEqual(self.Import.report_failure("W1 FLP read", "again", key="C02-007"), row_id)
        self.assertEqual(row.message, "again")
        self.assertEqual(len(row.activity_ids), 1, "one open to-do, not one per retry")
        self.assertNotIn(self.users["integration"].partner_id, row.message_partner_ids, "the robot follows nothing")

    def test_faculty_affairs_reads_the_log_others_do_not(self):
        self.Import.submit("flp", self._rows())
        self.env.invalidate_all()
        self.assertEqual(self.env["his.acad.import"].with_user(self.users["hr"]).search_count([]), 1)
        with self.assertRaises(AccessError):
            self.env["his.acad.import"].with_user(self.users["pedagogy"]).search_count([])
        with self.assertRaises(AccessError):
            self.env["his.acad.import"].with_user(self.users["hr"]).create({"source": "flp", "key": "x"})

    def test_row_received_before_its_handler_is_applied_later(self):
        with self._no_handler():
            self.assertEqual(self.Import.submit("registrar_catalogue", self._rows())["received"], 1)
            self.assertEqual(
                self.Import.submit("registrar_catalogue", self._rows())["unchanged"],
                1,
                "still no handler: nothing to do",
            )

        def apply(rec):
            rec.state = "applied"

        with patch.object(self.Model, "_his_apply_registrar_catalogue", apply, create=True):
            self.assertEqual(self.Import.submit("registrar_catalogue", self._rows())["applied"], 1)

    def test_one_failing_row_leaves_the_others_applied(self):
        def apply(rec):
            if rec.key == "C02-003":
                raise ValueError("bad row")
            rec.state = "applied"

        rows = [{"key": f"C02-00{i}", "data": {"i": i}} for i in (1, 2, 3, 4)]
        with patch.object(self.Model, "_his_apply_flp", apply, create=True):
            result = self.Import.submit("flp", rows)
        self.assertEqual((result["applied"], result["error"]), (3, 1))

    def test_same_key_twice_in_one_batch(self):
        rows = [{"key": "C02-009", "data": {"v": 1}}, {"key": " C02-009 ", "data": {"v": 2}}]
        self.Import.submit("flp", rows)
        row = self.env["his.acad.import"].search([("source", "=", "flp"), ("key", "=", "C02-009")])
        self.assertEqual(len(row), 1)
        self.assertEqual(row.payload, {"v": 2}, "the last value of the batch wins")

    def test_data_must_be_an_object(self):
        with self.assertRaises(ValueError):
            self.Import.submit("flp", [{"key": "C02-010", "data": ["not", "a", "dict"]}])

    def test_no_chatter_noise_per_row(self):
        self.Import.submit("flp", self._rows())
        row = self.env["his.acad.import"].search([("source", "=", "flp"), ("key", "=", "C02-001")])
        self.assertFalse(row.message_ids, "a sheet row is not a conversation")
        self.assertFalse(row.message_follower_ids)
