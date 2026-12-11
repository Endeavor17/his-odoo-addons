import base64
from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError

from .common import PDF, HisHiringCase


class TestHiringSignature(HisHiringCase):
    def _acts(self, hiring, user):
        return hiring.sudo().activity_ids.filtered(lambda a: a.user_id == user)

    def test_contract_needs_every_document_accepted(self):
        hiring = self._hiring()
        self._complete(hiring)
        hiring.sudo().document_ids[0].write({"state": "uploaded"})
        with self.assertRaises(UserError):
            hiring.action_send_contract()
        self.assertFalse(hiring.contract_ack_id)

    def test_contract_ack_has_no_employee_yet(self):
        hiring = self._hiring()
        ack = self._send(hiring)
        # le controle est fini : sa tache se ferme (recette 2026-11-30)
        self.assertFalse(hiring.sudo().activity_ids.filtered(lambda a: a.user_id == self.admin_user))
        self.assertEqual(hiring.state, "contract")
        self.assertFalse(ack.employee_id)
        self.assertEqual(ack.signer_name, "Yasmine Recrue")
        self.assertEqual(ack.recipient_email, "yasmine@perso.test")

    def test_signature_creates_employee_with_matricule(self):
        hiring = self._sign(self._hiring())
        emp = hiring.sudo().employee_id
        self.assertEqual(hiring.state, "signed")
        self.assertFalse(hiring.setup_error)
        self.assertEqual(emp.sudo().person_id, hiring.sudo().person_id)
        self.assertTrue(emp.matricule_institutionnel)
        self.assertEqual(emp.sudo().person_id.type_personne, "employe")
        self.assertEqual(emp.work_contact_id, emp.sudo().person_id.partner_id)
        self.assertEqual(emp.parent_id, self.manager_emp)
        version = emp.sudo().current_version_id
        self.assertEqual(version.contract_date_start, hiring.start_date)
        self.assertEqual(version.contract_date_end, hiring.contract_end_date)
        self.assertEqual(version.trial_date_end, hiring.trial_end_date)
        self.assertEqual(version.wage, 80000)
        self.assertEqual(version.job_id, self.job)
        self.assertEqual(
            self.env["his.person"].sudo().search_count([("email_personnel", "=", "yasmine@perso.test")]), 1
        )

    def test_paper_scan_also_triggers_setup(self):
        hiring = self._hiring()
        ack = self._send(hiring)
        ack.with_user(self.admin_user).paper_scan = base64.b64encode(PDF)
        ack.with_user(self.admin_user).action_mark_paper()
        self.assertEqual(hiring.state, "signed")
        self.assertTrue(hiring.sudo().employee_id)

    def test_documents_and_ack_move_to_employee(self):
        hiring = self._sign(self._hiring())
        emp = hiring.sudo().employee_id
        self.assertEqual(hiring.sudo().document_ids.employee_id, emp)
        self.assertEqual(len(emp.sudo().his_document_ids), 2)
        self.assertEqual(hiring.sudo().contract_ack_id.employee_id, emp)

    def test_fan_out_tasks(self):
        hiring = self._sign(self._hiring())
        for user in (self.it_user, self.manager_user, self.attendance_user, self.payroll_user):
            self.assertEqual(len(self._acts(hiring, user)), 1, user.name)
        visit = (
            self.env["his.hr.deadline"]
            .sudo()
            .search([("employee_id", "=", hiring.sudo().employee_id.id), ("kind", "=", "medical_visit")])
        )
        self.assertEqual(visit.date, hiring.start_date + timedelta(days=30))
        kinds = (
            self.env["his.hr.deadline"]
            .sudo()
            .search([("employee_id", "=", hiring.sudo().employee_id.id)])
            .mapped("kind")
        )
        self.assertIn("trial_end", kinds)
        self.assertIn("contract_end", kinds)
        medical = self.env["mail.mail"].search(
            [("model", "=", "his.hr.hiring"), ("res_id", "=", hiring.id), ("subject", "ilike", "medical")]
        )
        self.assertEqual(len(medical), 1)
        self.assertIn("yasmine@perso.test", medical.email_to or "")

    def test_no_manager_goes_to_head(self):
        hiring = self._sign(self._hiring(manager_id=False))
        self.assertTrue(self._acts(hiring, self.head_user).filtered(lambda a: "welcome" in (a.summary or "").lower()))

    def test_cnas_file_only_when_eligible(self):
        Cnas = self.env["his.hr.cnas.reduction"].sudo()
        plain = self._sign(self._hiring())
        self.assertFalse(Cnas.search([("employee_id", "=", plain.sudo().employee_id.id)]))
        eligible = self._sign(
            self._hiring(name="Ines Eligible", private_email="ines@perso.test", phone=False, cnas_eligible=True)
        )
        cnas = Cnas.search([("employee_id", "=", eligible.sudo().employee_id.id)])
        self.assertEqual(cnas.start_date, eligible.start_date)

    def test_existing_matricule_kept(self):
        student = self.env["his.person"].create(
            {
                "name": "Lina Etudiante",
                "email_personnel": "lina@perso.test",
                "type_personne": "etudiant",
                "his_confirmed_new": True,
            }
        )
        matricule = student.matricule_institutionnel
        self.assertTrue(matricule)
        hiring = self._hiring(start=False, name="Lina Etudiante", private_email="lina@perso.test", phone=False)
        hiring.action_start()
        hiring.action_use_suggested_person()
        hiring.action_start()
        self._sign(hiring)
        self.assertEqual(hiring.sudo().employee_id.matricule_institutionnel, matricule)
        self.assertEqual(student.type_personne, "etudiant")

    def test_rehire_reuses_archived_employee(self):
        former = self.env["hr.employee"].create(
            {
                "name": "Rachid Retour",
                "private_email": "rachid@perso.test",
                "contract_type_id": self.cdi.id,
                "contract_date_start": "2024-01-01",
                "contract_date_end": "2025-06-30",
            }
        )
        person = former.person_id
        former.action_archive()
        hiring = self._hiring(start=False, name="Rachid Retour", private_email="rachid@perso.test", phone=False)
        hiring.sudo().person_id = person
        hiring.action_start()
        self._sign(hiring)
        self.assertEqual(hiring.sudo().employee_id, former)
        self.assertTrue(former.active)
        self.assertEqual(former.sudo().current_version_id.contract_date_start, hiring.start_date)
        self.assertEqual(len(former.sudo().with_context(active_test=False).version_ids), 2)
        trial = self.env["his.hr.deadline"].sudo().search([("employee_id", "=", former.id), ("kind", "=", "trial_end")])
        self.assertEqual(trial.date, hiring.trial_end_date)

    def test_setup_failure_keeps_signature(self):
        hiring = self._hiring(cnas_eligible=True)
        ack = self._send(hiring)
        Cnas = type(self.env["his.hr.cnas.reduction"])
        with patch.object(Cnas, "_his_open_for", side_effect=ValidationError("CNAS down")):
            self.assertTrue(ack._his_sign(hiring.name, "10.0.0.9"))
        self.assertEqual(ack.state, "signed")
        self.assertEqual(hiring.state, "signed")
        self.assertIn("CNAS down", hiring.setup_error)
        self.assertFalse(hiring.sudo().employee_id)
        self.assertFalse(self.env["hr.employee"].sudo().search([("name", "=", "Yasmine Recrue")]))
        self.assertTrue(self._acts(hiring, self.admin_user).filtered(lambda a: "failed" in (a.summary or "")))
        hiring.with_user(self.admin_user).action_retry_setup()
        self.assertFalse(hiring.setup_error)
        self.assertEqual(len(self.env["hr.employee"].sudo().search([("name", "=", "Yasmine Recrue")])), 1)

    def test_retry_setup_is_idempotent(self):
        hiring = self._sign(self._hiring(cnas_eligible=True))
        emp = hiring.sudo().employee_id
        counts = lambda: (  # noqa: E731
            self.env["hr.employee"].sudo().search_count([("person_id", "=", hiring.sudo().person_id.id)]),
            self.env["his.hr.cnas.reduction"].sudo().search_count([("employee_id", "=", emp.id)]),
            len(hiring.sudo().activity_ids),
            self.env["his.hr.deadline"].sudo().search_count([("employee_id", "=", emp.id)]),
        )
        before = counts()
        hiring.sudo()._his_setup()
        self.assertEqual(counts(), before)

    def test_personnel_register_renders(self):
        self._sign(self._hiring())
        report = self.env.ref("his_hr_lifecycle.report_personnel_register")
        # en test, le moteur rend le HTML au lieu du PDF
        content, _fmt = (
            self.env["ir.actions.report"].with_user(self.admin_user)._render_qweb_pdf(report, self.employee.ids)
        )
        self.assertIn(b"Personnel register", content)
        self.assertIn(self.employee.name.encode(), content)

    def test_vacataire_not_in_personnel_register(self):
        teacher = self.env["hr.employee"].create(
            {
                "name": "Vacataire Registre",
                "contract_type_id": self.env.ref("his_hr_base.contract_type_dz_vacataire").id,
            }
        )
        report = self.env.ref("his_hr_lifecycle.report_personnel_register")
        content, _fmt = (
            self.env["ir.actions.report"]
            .with_user(self.admin_user)
            ._render_qweb_pdf(report, (self.employee | teacher).ids)
        )
        self.assertIn(self.employee.name.encode(), content)
        self.assertNotIn(b"Vacataire Registre", content)

    # --- Relecture finale ---------------------------------------------------------

    def _user(self, login, *groups):
        return (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create({"name": login, "login": login, "group_ids": [(6, 0, [self.env.ref(g).id for g in groups])]})
        )

    def test_contract_report_hides_wage_from_talent(self):
        # /report/... ne verifie ni les groupes ni les droits : le gabarit ne doit pas lire en sudo
        hiring = self._hiring()
        talent = self._user("talent.report@his.test", "his_hr_dossier.group_hr_talent")
        Report = self.env["ir.actions.report"].with_user(talent)
        with self.assertRaises(AccessError):
            Report._render_qweb_html("his_hr_lifecycle.report_employment_contract", hiring.ids)

    def test_register_refused_to_plain_user(self):
        plain = self._user("plain.report@his.test", "base.group_user")
        Report = self.env["ir.actions.report"].with_user(plain)
        with self.assertRaises(AccessError):
            Report._render_qweb_html("his_hr_lifecycle.report_personnel_register", self.employee.ids)

    def test_contract_pdf_hidden_from_talent(self):
        hiring = self._hiring()
        ack = self._send(hiring)
        talent = self._user("talent.ack2@his.test", "his_hr_dossier.group_hr_talent")
        with self.assertRaises(AccessError):
            ack.with_user(talent).read(["document"])
        self.assertTrue(ack.with_user(self.payroll_user).read(["document"]))

    def test_active_employee_at_signature_becomes_setup_error(self):
        hiring = self._hiring()
        ack = self._send(hiring)
        # un salarie cree par un autre chemin entre le depart et la signature
        self.env["hr.employee"].create({"name": "Yasmine Recrue", "person_id": hiring.sudo().person_id.id})
        self.assertTrue(ack._his_sign(hiring.name, "10.0.0.9"))
        self.assertTrue(hiring.setup_error)
        self.assertEqual(
            self.env["hr.employee"].sudo().search_count([("person_id", "=", hiring.sudo().person_id.id)]), 1
        )

    def test_signed_hiring_cannot_be_deleted(self):
        hiring = self._sign(self._hiring())
        emp = hiring.sudo().employee_id
        with self.assertRaises(UserError):
            hiring.with_user(self.admin_user).unlink()
        self.assertEqual(len(emp.sudo().his_document_ids), 2)

    # --- PR 3 : langue des taches, petits correctifs ---------------------------------

    def _french(self, *users):
        self.env["res.lang"]._activate_lang("fr_FR")
        self.env["ir.module.module"]._load_module_terms(["his_hr_lifecycle", "his_hr_dossier"], ["fr_FR"])
        for user in users:
            user.lang = "fr_FR"

    def test_setup_tasks_in_assignee_language(self):
        # la signature arrive d'un navigateur anglais ; chaque tache suit la langue de sa destinataire
        self._french(self.it_user, self.payroll_user, self.attendance_user)
        hiring = self._sign(self._hiring().with_context(lang="en_US"))
        name = hiring.name
        self.assertEqual(self._acts(hiring, self.it_user).summary, "Badge, comptes et équipement pour %s" % name)
        self.assertEqual(
            self._acts(hiring, self.payroll_user).summary,
            "Créer %s dans PC Paie et déclarer l'affiliation CNAS" % name,
        )
        self.assertEqual(self._acts(hiring, self.attendance_user).summary, "Fixer l'horaire de travail de %s" % name)
        # la responsable reste en anglais : son texte aussi
        self.assertTrue(self._acts(hiring, self.manager_user).summary.startswith("Prepare the welcome of"))

    def test_rehire_takes_hiring_company(self):
        other = self.env["res.company"].create({"name": "HIS Annexe"})
        former = self.env["hr.employee"].create(
            {"name": "Rachid Retour", "private_email": "rachid@perso.test", "company_id": other.id}
        )
        person = former.person_id
        former.action_archive()
        hiring = self._hiring(start=False, name="Rachid Retour", private_email="rachid@perso.test", phone=False)
        hiring.sudo().person_id = person
        hiring.action_start()
        self._sign(hiring)
        self.assertEqual(former.company_id, hiring.company_id)
