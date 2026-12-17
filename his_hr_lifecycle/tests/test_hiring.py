import base64
from datetime import timedelta

from odoo.exceptions import AccessError, UserError

from .common import PDF, PNG, HisHiringCase


class TestHiring(HisHiringCase):
    def _mails(self, hiring):
        # les courriels a la recrue portent le lien ; l'avis d'activite a la RH, non
        # sans fiche : le lien de depot ne passe pas par l'historique de l'embauche
        return self.env["mail.mail"].search_count(
            [
                ("model", "=", False),
                ("email_to", "ilike", hiring.private_email),
                ("body_html", "ilike", "/his/hr/hiring/"),
            ]
        )

    def test_start_creates_candidate_without_matricule(self):
        hiring = self._hiring()
        person = hiring.sudo().person_id
        self.assertEqual(hiring.state, "collecting")
        self.assertEqual(person.type_personne, "candidat")
        self.assertFalse(person.matricule_institutionnel)
        self.assertEqual(person.email_personnel, "yasmine@perso.test")
        self.assertEqual(self._mails(hiring), 1)

    def test_start_suggests_existing_person(self):
        known = self.env["his.person"].create(
            {
                "name": "Karim Ancien",
                "email_personnel": "karim@perso.test",
                "type_personne": "etudiant",
                "his_confirmed_new": True,
            }
        )
        hiring = self._hiring(start=False, name="Karim Ancien", private_email="karim@perso.test")
        # la suggestion doit survivre : un avertissement, pas une exception qui l'annulerait
        hiring.action_start()
        self.assertEqual(hiring.sudo().suggested_person_id, known)
        self.assertEqual(hiring.state, "draft")
        hiring.action_use_suggested_person()
        hiring.action_start()
        self.assertEqual(hiring.sudo().person_id, known)
        # un etudiant recrute reste etudiant tant qu'il n'a pas signe (et apres : Task 3)
        self.assertEqual(known.type_personne, "etudiant")

    def test_confirmed_new_creates_person(self):
        self.env["his.person"].create(
            {
                "name": "Karim Ancien",
                "email_personnel": "karim@perso.test",
                "type_personne": "etudiant",
                "his_confirmed_new": True,
            }
        )
        hiring = self._hiring(start=False, name="Karim Ancien", private_email="karim@perso.test", confirmed_new=True)
        hiring.action_start()
        self.assertEqual(hiring.state, "collecting")
        self.assertEqual(hiring.sudo().person_id.type_personne, "candidat")

    def test_active_employee_is_refused(self):
        hiring = self._hiring(start=False)
        hiring.sudo().person_id = self.employee.sudo().person_id
        with self.assertRaises(UserError):
            hiring.action_start()

    def test_start_creates_missing_documents(self):
        cdd = self._hiring()
        self.assertEqual(set(cdd.sudo().document_ids.type_id.ids), {self.t_id.id, self.t_cdd.id})
        cdi = self._hiring(
            name="Ines Indetermine",
            private_email="ines@perso.test",
            phone=False,
            contract_type_id=self.cdi.id,
            contract_end_date=False,
        )
        self.assertEqual(cdi.sudo().document_ids.type_id, self.t_id)

    def test_cdd_needs_end_date(self):
        with self.assertRaises(Exception):
            self._hiring(start=False, contract_end_date=False)

    def test_reminder_and_escalation_periods(self):
        hiring = self._hiring()
        Hiring = self.env["his.hr.hiring"]
        admin_acts = lambda: hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user)  # noqa: E731
        Hiring._cron_hiring_followup(today=self.today + timedelta(days=3))
        self.assertEqual(self._mails(hiring), 2)
        Hiring._cron_hiring_followup(today=self.today + timedelta(days=5))
        self.assertEqual(self._mails(hiring), 2)
        self.assertFalse(admin_acts())
        Hiring._cron_hiring_followup(today=self.today + timedelta(days=6))
        self.assertEqual(len(admin_acts()), 1)
        Hiring._cron_hiring_followup(today=self.today + timedelta(days=9))
        self.assertEqual(self._mails(hiring), 4)
        self.assertEqual(len(admin_acts()), 1)
        # tout arrive : l'escalade se ferme, seule reste la tache de controle
        self._complete(hiring)
        self.assertEqual(admin_acts().mapped("summary"), ["Check the file of Yasmine Recrue"])

    def test_all_uploaded_moves_to_checking(self):
        hiring = self._hiring()
        hiring.sudo().image_1920 = base64.b64encode(PNG)
        docs = hiring.sudo().document_ids
        docs[0].write({"file": base64.b64encode(PDF), "state": "uploaded"})
        self.assertEqual(hiring.state, "collecting")
        docs[1].write({"file": base64.b64encode(PDF), "state": "uploaded"})
        self.assertEqual(hiring.state, "checking")
        self.assertTrue(hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user))

    def test_reject_sends_reason_and_reopens(self):
        hiring = self._complete(self._hiring())
        doc = hiring.sudo().document_ids[0]
        wizard = (
            self.env["his.hr.document.reject.wizard"]
            .with_user(self.admin_user)
            .create({"document_id": doc.id, "reason": "Blurred scan"})
        )
        before = self.env["mail.mail"].search_count([])
        wizard.action_reject()
        self.assertEqual(doc.state, "rejected")
        self.assertEqual(hiring.state, "collecting")
        self.assertEqual(self.env["mail.mail"].search_count([]), before + 1)

    def test_talent_reads_no_wage(self):
        hiring = self._hiring()
        talent = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Tina Talent",
                    "login": "talent.hiring@his.test",
                    "group_ids": [(6, 0, [self.env.ref("his_hr_dossier.group_hr_talent").id])],
                }
            )
        )
        self.assertEqual(hiring.with_user(talent).name, "Yasmine Recrue")
        with self.assertRaises(AccessError):
            hiring.with_user(talent).read(["wage"])

    def test_team_manager_sees_own_hiring_only(self):
        mine = self._hiring()
        other = self._hiring(name="Omar Autre", private_email="omar@perso.test", phone=False, manager_id=False)
        visible = self.env["his.hr.hiring"].with_user(self.manager_user).search([])
        self.assertIn(mine, visible)
        self.assertNotIn(other, visible)

    # --- Relecture finale ---------------------------------------------------------

    def test_close_task_across_languages(self):
        # la tache nait pendant le depot (langue du navigateur), se ferme depuis l'interface RH en francais
        self.env["res.lang"]._activate_lang("fr_FR")
        self.env["ir.module.module"]._load_module_terms(["his_hr_lifecycle"], ["fr_FR"])
        self.admin_user.lang = "fr_FR"
        hiring = self._hiring()
        self._complete(hiring.with_context(lang="en_US"))
        hiring.with_user(self.admin_user).with_context(lang="fr_FR").action_send_contract()
        self.assertFalse(hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user))

    def test_second_open_hiring_refused(self):
        first = self._hiring()
        second = self._hiring(start=False, name="Yasmine Bis", private_email="ybis@perso.test", phone=False)
        second.sudo().person_id = first.sudo().person_id
        with self.assertRaises(UserError):
            second.action_start()

    def test_hr_admin_who_manages_a_team_sees_all_hirings(self):
        # les regles de groupes ne s'additionnent qu'entre groupes qui en ont une
        other = self._hiring(name="Omar Autre", private_email="omar@perso.test", phone=False, manager_id=False)
        self.admin_user.group_ids = [(4, self.env.ref("his_hr_dossier.group_hr_team_manager").id)]
        self.assertIn(other, self.env["his.hr.hiring"].with_user(self.admin_user).search([]))

    # --- PR 3 : petits correctifs de la relecture de la PR 2 -------------------------

    def test_no_reminder_after_link_expired(self):
        hiring = self._hiring()
        hiring.sudo().token_expires_on = self.today + timedelta(days=2)
        self.env["his.hr.hiring"]._cron_hiring_followup(today=self.today + timedelta(days=3))
        # seul le lien initial est parti
        self.assertEqual(self._mails(hiring), 1)

    def test_cancel_voids_contract_ack(self):
        hiring = self._hiring()
        self._complete(hiring)
        hiring.action_send_contract()
        ack = hiring.sudo().contract_ack_id
        hiring.with_user(self.admin_user).action_cancel()
        self.assertEqual(ack.state, "cancelled")
        self.assertFalse(ack._his_sign(hiring.name, "10.0.0.1"))

    def test_mark_done_without_assets(self):
        hiring = self._hiring()
        self._complete(hiring)
        hiring.action_send_contract()
        hiring.sudo().contract_ack_id._his_sign(hiring.name, "10.0.0.1")
        hiring.with_user(self.admin_user).action_mark_done()
        self.assertEqual(hiring.state, "done")
