from odoo.exceptions import AccessError

from odoo.addons.his_hr_lifecycle.tests.common import HisHiringCase

from .common import HisLeaveCase


class TestAccounts(HisLeaveCase):
    def _emp(self, **vals):
        return self.env["hr.employee"].create(dict({"name": "Nadir Nouveau"}, **vals))

    def _without_matricule(self, emp):
        """Le registre refuse de retirer un matricule : seul un salarie d'avant
        le registre peut en etre depourvu. On le simule en SQL."""
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE his_person SET matricule_institutionnel = NULL WHERE id = %s", [emp.sudo().person_id.id]
        )
        self.env.cr.execute("UPDATE hr_employee SET matricule_institutionnel = NULL WHERE id = %s", [emp.id])
        self.env.invalidate_all()
        return emp

    def test_ensure_user_login_email_then_matricule(self):
        with_mail = self._emp(work_email="nadir@his.test")
        user, reason = with_mail._his_ensure_user()
        self.assertEqual(user.login, "nadir@his.test")
        self.assertEqual(with_mail.user_id, user)
        self.assertFalse(reason)

        no_mail = self._emp(name="Mina Sansmail")
        user, reason = no_mail._his_ensure_user()
        self.assertEqual(user.login, no_mail.matricule_institutionnel)

        nothing = self._without_matricule(self._emp(name="Rien Dutout"))
        user, reason = nothing._his_ensure_user()
        self.assertFalse(user)
        self.assertEqual(reason, "no email and no matricule")

    def test_batch_accounts_skips_with_reasons(self):
        ok = self._emp(name="Ok Person", work_email="ok@his.test")
        nothing = self._without_matricule(self._emp(name="No Means"))
        taken = self._emp(name="Taken Login", work_email="sara@his.test")
        batch = ok | nothing | taken | self.employee
        action = batch.with_user(self.admin_user).action_his_create_users()
        self.assertTrue(ok.user_id)
        self.assertFalse(nothing.user_id)
        self.assertFalse(taken.user_id)
        message = action["params"]["message"]
        self.assertIn("1", message)
        self.assertIn("No Means: no email and no matricule", message)
        self.assertIn("Taken Login: login sara@his.test already used", message)
        self.assertNotIn("Sara Salariee", message)

    def test_batch_requires_hr_admin(self):
        emp = self._emp(name="Guarded", work_email="guarded@his.test")
        with self.assertRaises(AccessError):
            emp.with_user(self.payroll_user).action_his_create_users()
        self.assertFalse(emp.user_id)

    def test_first_login_sheet_password_authenticates(self):
        emp = self._emp(name="Paper Person", work_email="paper@his.test")
        user, _reason = emp._his_ensure_user()
        wizard = self.env["his.hr.first.login"].with_user(self.admin_user).create({"employee_ids": [(6, 0, emp.ids)]})
        action = wizard.action_print()
        line = action["data"]["lines"][0]
        self.assertEqual(line["login"], "paper@his.test")
        self.env["res.users"].with_user(user)._check_credentials(
            {"login": user.login, "password": line["password"], "type": "password"}, {"interactive": False}
        )
        self.assertNotIn("password", self.env["his.hr.first.login"]._fields)


class TestHiringAccount(HisHiringCase):
    def test_hiring_signature_creates_account(self):
        hiring = self._sign(self._hiring())
        emp = hiring.sudo().employee_id
        self.assertTrue(emp.user_id)
        self.assertEqual(emp.user_id.login, emp.matricule_institutionnel)
