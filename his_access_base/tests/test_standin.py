# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""L'interim date : les roles du titulaire passent au remplacant pour la duree, puis repartent."""

import base64
from datetime import timedelta

from freezegun import freeze_time
from odoo import fields
from odoo.exceptions import AccessError, UserError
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
        with self.assertRaises(UserError):
            self._record(date_from=self.today, date_to=self.today - timedelta(days=1))
