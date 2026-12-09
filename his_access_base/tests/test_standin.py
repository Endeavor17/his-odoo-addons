# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""L'interim date : les roles du titulaire passent au remplacant pour la duree, puis repartent."""

import base64
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time
from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

DESIGNATION = base64.b64encode(b"%PDF designation ecrite")


@tagged("post_install", "-at_install")
class TestStandin(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.interne = cls.env.ref("base.group_user")
        cls.extra = cls.env["res.groups"].create({"name": "Standin Test Right"})
        role = cls.env["his.role"].create({"name": "Role Standin Test", "group_ids": [(6, 0, cls.extra.ids)]})
        cls.holder_job = cls.env["hr.job"].create({"name": "Holder Post", "role_ids": [(6, 0, role.ids)]})
        cls.other_job = cls.env["hr.job"].create({"name": "Other Post"})
        cls.holder = cls._user("holder", cls.holder_job)
        cls.standin = cls._user("standin", cls.other_job)
        cls.today = fields.Date.today()

    @classmethod
    def _user(cls, name, job):
        user = cls.env["res.users"].create(
            {"name": name, "login": "zz_standin_%s" % name, "group_ids": [(6, 0, [cls.interne.id])]}
        )
        cls.env["hr.employee"].create({"name": name, "job_id": job.id, "user_id": user.id})
        return user

    def _record(self, date_from=None, date_to=None, designation=DESIGNATION):
        return self.env["his.standin"].create(
            {
                "holder_id": self.holder.id,
                "standin_id": self.standin.id,
                "date_from": date_from or self.today,
                "date_to": date_to or self.today + timedelta(days=3),
                "designation": designation,
                "designation_name": "designation.pdf",
            }
        )

    def test_roles_default_to_the_holder_post(self):
        self.assertEqual(self._record().role_ids, self.holder_job.role_ids)

    def test_activation_grants_roles(self):
        record = self._record()
        record.action_activate()
        self.assertEqual(record.state, "active")
        self.assertIn(self.extra, self.standin.group_ids)
        self.assertIn(self.extra, self.holder.group_ids)  # the holder keeps theirs

    def test_no_activation_without_designation(self):
        record = self._record(designation=False)
        with self.assertRaises(UserError):
            record.action_activate()

    def test_future_record_waits_for_cron(self):
        record = self._record(date_from=self.today + timedelta(days=1), date_to=self.today + timedelta(days=2))
        record.action_activate()
        self.assertEqual(record.state, "scheduled")
        self.assertNotIn(self.extra, self.standin.group_ids)
        with freeze_time(self.today + timedelta(days=1)):
            self.env["his.standin"]._cron_sync()
        self.assertEqual(record.state, "active")
        self.assertIn(self.extra, self.standin.group_ids)

    def test_cron_ends_and_removes_roles(self):
        record = self._record()
        record.action_activate()
        with freeze_time(self.today + timedelta(days=4)):
            self.env["his.standin"]._cron_sync()
        self.assertEqual(record.state, "ended")
        self.assertNotIn(self.extra, self.standin.group_ids)
        self.assertIn(self.extra, self.holder.group_ids)

    def test_standin_is_not_access_drift(self):
        self._record().action_activate()
        self.standin._his_controler_acces()
        self.assertFalse(self.standin.his_access_issue)

    def test_end_now(self):
        record = self._record()
        record.action_activate()
        record.action_end()
        self.assertEqual(record.state, "ended")
        self.assertNotIn(self.extra, self.standin.group_ids)

    def test_active_for_finds_the_record(self):
        record = self._record()
        record.action_activate()
        self.assertEqual(self.env["his.standin"]._his_active_for(self.standin, fields.Datetime.now()), record)
        self.assertFalse(self.env["his.standin"]._his_active_for(self.holder, fields.Datetime.now()))

    def test_only_access_admin_creates(self):
        with self.assertRaises(AccessError):
            self.env["his.standin"].with_user(self.holder).create(
                {
                    "holder_id": self.holder.id,
                    "standin_id": self.holder.id,
                    "date_from": self.today,
                    "date_to": self.today,
                }
            )

    def test_dates_in_order(self):
        with self.assertRaises(ValidationError):
            self._record(date_from=self.today, date_to=self.today - timedelta(days=1))


@tagged("post_install", "-at_install")
class TestStandinReview(TestStandin):
    """Revue de la tache 5 : verrous, notifications, roles, paires interdites."""

    def test_people_and_roles_locked_once_active(self):
        record = self._record()
        record.action_activate()
        for vals in ({"standin_id": self.holder.id}, {"role_ids": [(5, 0, 0)]}, {"designation": False}):
            with self.assertRaises(UserError):
                record.write(vals)

    def test_state_only_through_actions(self):
        record = self._record(designation=False)
        with self.assertRaises(UserError):
            record.write({"state": "active"})

    def test_active_record_cannot_be_deleted(self):
        record = self._record()
        record.action_activate()
        with self.assertRaises(UserError):
            record.unlink()

    def test_plain_user_cannot_activate(self):
        record = self._record()
        with self.assertRaises(AccessError):
            record.with_user(self.holder).action_activate()

    def test_holder_and_standin_notified(self):
        record = self._record()
        record.action_activate()
        comment = self.env.ref("mail.mt_comment")
        posted = record.message_ids.filtered(lambda m: m.subtype_id == comment)
        self.assertTrue(posted)
        self.assertIn(self.standin.partner_id, record.message_partner_ids)
        record.action_end()
        self.assertGreater(len(record.message_ids.filtered(lambda m: m.subtype_id == comment)), len(posted))

    def test_own_post_groups_kept_at_end(self):
        own = self.env["res.groups"].create({"name": "Standin Own Right"})
        self.other_job.role_ids = self.env["his.role"].create({"name": "Own Role", "group_ids": [(6, 0, own.ids)]})
        self.standin.employee_ids._his_appliquer_roles_du_poste()
        record = self._record()
        record.action_activate()
        record.action_end()
        self.assertIn(own, self.standin.group_ids)
        self.assertNotIn(self.extra, self.standin.group_ids)

    def test_overlapping_standin_survives_the_other_end(self):
        first, second = self._record(), self._record(date_to=self.today + timedelta(days=9))
        (first | second).action_activate()
        first.action_end()
        self.assertIn(self.extra, self.standin.group_ids)

    def test_roles_limited_to_the_holder_post(self):
        foreign = self.env["his.role"].create({"name": "Foreign Role", "group_ids": [(6, 0, self.extra.ids)]})
        with self.assertRaises(UserError):
            self._record().role_ids = foreign

    def test_standin_must_be_an_employee_account(self):
        counter = self.env["res.users"].create(
            {"name": "Till", "login": "zz_standin_till", "his_account_type": "counter"}
        )
        with self.assertRaises(UserError):
            self.env["his.standin"].create(
                {
                    "holder_id": self.holder.id,
                    "standin_id": counter.id,
                    "date_from": self.today,
                    "date_to": self.today,
                }
            )

    def test_forbidden_pair_refused(self):
        a = self.env["res.groups"].create({"name": "Cashier Test"})
        b = self.env["res.groups"].create({"name": "Seller Test"})
        self.other_job.role_ids = self.env["his.role"].create({"name": "Seller", "group_ids": [(6, 0, b.ids)]})
        self.standin.employee_ids._his_appliquer_roles_du_poste()
        self.holder_job.role_ids |= self.env["his.role"].create({"name": "Cashier", "group_ids": [(6, 0, a.ids)]})
        self.env["ir.model.data"].create(
            [
                {"module": "his_access_base_test", "name": "cashier", "model": "res.groups", "res_id": a.id},
                {"module": "his_access_base_test", "name": "seller", "model": "res.groups", "res_id": b.id},
            ]
        )
        record = self._record()
        pairs = [("his_access_base_test.cashier", "his_access_base_test.seller", "test")]
        with (
            patch("odoo.addons.his_access_base.models.his_standin.SEPARATION_DES_TACHES", pairs),
            self.assertRaises(UserError),
        ):
            record.action_activate()

    def test_role_edit_reaches_active_standins(self):
        record = self._record()
        record.action_activate()
        record.role_ids.sudo().group_ids = [(5, 0, 0)]
        self.assertNotIn(self.extra, self.standin.group_ids)
