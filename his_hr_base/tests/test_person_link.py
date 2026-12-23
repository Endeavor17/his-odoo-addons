# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""hr.employee est un miroir du referentiel Personnes, jamais sa source."""

from odoo import Command
from odoo.addons.his_hr_base import BACKUP_TABLE, post_init_hook
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError


@tagged("post_install", "-at_install")
class TestPersonLink(TransactionCase):
    def _employee(self, **vals):
        return self.env["hr.employee"].create({"name": "Test Employe", **vals})

    def _make_legacy(self, employee, matricule):
        """Ramene un employe a l'etat « avant reprise » : matricule brut, pas de fiche.

        La fiche creee par create() est supprimee, pas seulement detachee : son
        partenaire doit redevenir libre, sinon la reprise le verrait deja pris
        et creerait un second contact — un artefact du test, pas le
        comportement reel sur une base d'avant migration.
        """
        person = employee.person_id
        employee.person_id = False
        person.unlink()
        self.env.cr.execute(
            "INSERT INTO %s (employee_id, matricule) VALUES (%%s, %%s) "
            "ON CONFLICT (employee_id) DO UPDATE SET matricule = EXCLUDED.matricule" % BACKUP_TABLE,
            (employee.id, matricule),
        )

    # --- Regle 1 : tout employe cree obtient une fiche et un matricule ------

    def test_create_links_a_person(self):
        employee = self._employee()
        self.assertTrue(employee.person_id)
        self.assertEqual(employee.person_id.type_personne, "employe")
        self.assertEqual(employee.person_id.source_system, "odoo_hr")
        self.assertRegex(employee.matricule_institutionnel, r"^HIS-\d{4}-\d{6}-[0-9X]$")

    def test_matricule_mirrors_the_person(self):
        """Le champ de l'employe suit la fiche : c'est un related, pas une copie."""
        employee = self._employee()
        self.assertEqual(
            employee.matricule_institutionnel,
            employee.person_id.matricule_institutionnel,
        )

    def test_explicit_person_id_is_not_overridden(self):
        person = self.env["his.person"].create(
            {
                "name": "Deja Enregistre",
                "type_personne": "enseignant",
                "source_system": "manual",
            }
        )
        employee = self._employee(person_id=person.id)
        self.assertEqual(employee.person_id, person)
        self.assertEqual(employee.matricule_institutionnel, person.matricule_institutionnel)

    def test_two_employees_get_distinct_matricules(self):
        first, second = self._employee(), self._employee()
        self.assertNotEqual(first.matricule_institutionnel, second.matricule_institutionnel)

    # --- Regle 1 bis : un seul partenaire par humain ------------------------

    def test_create_reuses_the_employee_work_contact(self):
        """La fiche personne se pose sur le contact que l'employe a deja."""
        before = self.env["res.partner"].search_count([])
        employee = self._employee()
        self.assertTrue(employee.work_contact_id, "hr n'a pas cree de contact")
        self.assertEqual(
            employee.person_id.partner_id,
            employee.work_contact_id,
            "la fiche personne pointe un autre contact que celui de l'employe",
        )
        self.assertEqual(
            self.env["res.partner"].search_count([]),
            before + 1,
            "un second contact a ete cree pour le meme humain",
        )

    def test_shared_work_contact_is_refused(self):
        """Deux employes sur un meme contact rendraient le matricule ambigu."""
        first = self._employee()
        with self.assertRaises(ValidationError):
            self._employee(work_contact_id=first.work_contact_id.id)

    def test_a_deleted_employee_comes_back_on_the_same_identity(self):
        """Supprimer un employe garde sa fiche personne : le recreer depuis son compte la reprend."""
        user = new_test_user(self.env, "zz_revenant")
        user.action_create_employee()
        person = user.employee_ids.person_id
        matricule = person.matricule_institutionnel
        user.employee_ids.unlink()
        user.invalidate_recordset()

        user.action_create_employee()

        self.assertEqual(user.employee_ids.person_id, person)
        self.assertEqual(user.employee_ids.matricule_institutionnel, matricule)

    def test_an_identity_still_in_use_is_not_shared(self):
        """Un employe archive tient encore son matricule ; une fiche etudiant se rattache a la main."""
        archived = self._employee()
        archived.active = False
        with self.assertRaises(ValidationError):
            self._employee(work_contact_id=archived.work_contact_id.id)
        student = self.env["his.person"].create(
            {"name": "Etudiante", "type_personne": "etudiant", "source_system": "manual"}
        )
        with self.assertRaises(ValidationError):
            self._employee(work_contact_id=student.partner_id.id)

    def test_a_partner_carries_at_most_one_person(self):
        employee = self._employee()
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.env["his.person"].create(
                {
                    "partner_id": employee.work_contact_id.id,
                    "type_personne": "etudiant",
                    "source_system": "manual",
                }
            )

    def test_partner_of_a_live_person_cannot_be_deleted(self):
        """ondelete='restrict' : supprimer un contact ne detruit pas une identite.

        Teste sur une personne sans employe : pour un employe, hr refuse deja
        la suppression de son contact de travail (UserError) avant meme que la
        contrainte n'entre en jeu. Le matricule est donc protege deux fois,
        mais c'est bien `restrict` qui couvre les etudiants, que hr ignore.
        """
        person = self.env["his.person"].create(
            {
                "name": "Etudiante Test",
                "type_personne": "etudiant",
                "source_system": "manual",
            }
        )
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            person.partner_id.unlink()

    # --- Regle 2 : la reprise ne perd ni ne remplace aucune valeur ----------

    def test_backfill_preserves_existing_values(self):
        legacy = {}
        for matricule in ("HIS-2023-000004-8", "HIS-2024-000117-9", "HIS-2022-000031"):
            employee = self._employee()
            self._make_legacy(employee, matricule)
            legacy[employee] = matricule

        post_init_hook(self.env)

        for employee, matricule in legacy.items():
            self.assertTrue(employee.person_id, "employe non rattache")
            self.assertEqual(
                employee.person_id.matricule_institutionnel,
                matricule,
                "matricule reemis ou derive au lieu d'etre repris",
            )
            self.assertEqual(employee.matricule_institutionnel, matricule)
            self.assertEqual(employee.person_id.type_personne, "employe")

    def test_backfill_preserves_legacy_value_without_checksum(self):
        """Une valeur sans cle de controle est reprise telle quelle, pas rejetee."""
        employee = self._employee()
        self._make_legacy(employee, "HIS-2022-000031")
        post_init_hook(self.env)
        self.assertEqual(employee.matricule_institutionnel, "HIS-2022-000031")

    def test_backfill_is_idempotent(self):
        employee = self._employee()
        self._make_legacy(employee, "HIS-2023-000055-4")

        post_init_hook(self.env)
        person = employee.person_id
        count_before = self.env["his.person"].with_context(active_test=False).search_count([])

        post_init_hook(self.env)
        self.assertEqual(employee.person_id, person, "fiche remplacee au second passage")
        self.assertEqual(
            self.env["his.person"].with_context(active_test=False).search_count([]),
            count_before,
            "le second passage a cree des fiches en doublon",
        )
        self.assertEqual(employee.matricule_institutionnel, "HIS-2023-000055-4")

    def test_backfill_mints_for_employees_without_any_matricule(self):
        """Un employe sans matricule du tout en recoit un neuf, et une fiche."""
        employee = self._employee()
        employee.person_id = False
        self.assertFalse(employee.matricule_institutionnel)
        post_init_hook(self.env)
        self.assertTrue(employee.person_id)
        self.assertRegex(employee.matricule_institutionnel, r"^HIS-\d{4}-\d{6}-[0-9X]$")

    def test_backfill_advances_the_sequence_past_reused_numbers(self):
        """Le compteur repart au-dessus des numeros que l'ancienne sequence a brules.

        Sinon une embauche datee de la meme annee recevrait HIS-AAAA-000031-C
        alors que HIS-AAAA-000031 est deja porte : deux chaines differentes a
        cause de la cle, donc l'unicite ne dit rien, mais le meme numero pour
        deux personnes.
        """
        employee = self._employee()
        self._make_legacy(employee, "HIS-2022-000031")
        post_init_hook(self.env)

        newcomer = self.env["his.person"].create(
            {
                "name": "Nouvelle Recrue",
                "type_personne": "employe",
                "source_system": "odoo_hr",
                "matricule_sequence_date": "2022-06-01",
            }
        )
        number = int(newcomer.matricule_institutionnel.split("-")[2])
        self.assertGreater(number, 31, newcomer.matricule_institutionnel)

    # --- Regle 3 : l'annee du matricule vient de la date d'entree -----------

    def test_date_start_working_drives_the_year(self):
        if "date_start_working" not in self.env["hr.employee"]._fields:
            self.skipTest("date_start_working est fourni par maintenance_university")
        employee = self._employee(date_start_working="2021-11-02")
        self.assertTrue(
            employee.matricule_institutionnel.startswith("HIS-2021-"),
            employee.matricule_institutionnel,
        )

    # --- Regle 4 : ce module affiche ses propres champs ---------------------

    def test_module_ships_its_own_employee_view(self):
        """Les champs poses par ce module doivent etre visibles sans autre module.

        Ils dependaient auparavant de la vue de maintenance_university : les
        desinstaller rendait le matricule invisible sur la fiche employe.
        """
        view = self.env.ref(
            "his_hr_base.view_employee_form_inherit_his_hr_base",
            raise_if_not_found=False,
        )
        self.assertTrue(view, "his_hr_base n'expose aucune vue de ses champs")
        # La vue du module l'affiche elle-meme ; le sous-titre du dossier salarie
        # (refonte RH etape 2) le reprend, d'ou « au moins une fois ».
        self.assertIn('name="matricule_affiche"', view.arch_db)
        arch = self.env["hr.employee"].get_view(view_type="form")["arch"]
        self.assertGreaterEqual(
            arch.count('name="matricule_affiche"'),
            1,
            "matricule_institutionnel n'est pas affiche",
        )
        self.assertIn('name="person_id"', arch)

    def test_work_address_excludes_identity_partners(self):
        """Work Address attend une adresse, pas un etudiant ni un employe.

        Le champ natif n'a aucun domaine. Depuis que chaque personne porte un
        res.partner, le selecteur les proposait toutes.
        """
        employee = self._employee()
        Partner = self.env["res.partner"]
        proposes = Partner.search([("his_person_ids", "=", False)])
        self.assertNotIn(
            employee.person_id.partner_id,
            proposes,
            "le contact d'un employe est propose comme adresse de travail",
        )
        self.assertIn(
            self.env.company.partner_id,
            proposes,
            "l'adresse de la societe doit rester proposee",
        )

    # --- Regle 5 : types de contrat du droit algerien -----------------------

    def test_algerian_contract_types_exist_and_are_scoped(self):
        """CDI et CDD sont charges en donnee versionnee, qualifies Algerie.

        Ajoutes a cote des types livres par Odoo, jamais a leur place :
        renommer ou archiver ceux-ci casserait les fiches qui les utilisent.
        """
        algeria = self.env.ref("base.dz")
        for xmlid, code in [
            ("his_hr_base.contract_type_dz_cdi", "CDI"),
            ("his_hr_base.contract_type_dz_cdd", "CDD"),
            ("his_hr_base.contract_type_dz_temps_partiel", "CTP"),
            ("his_hr_base.contract_type_dz_apprentissage", "APP"),
        ]:
            contract_type = self.env.ref(xmlid)
            self.assertEqual(contract_type.code, code)
            self.assertEqual(contract_type.country_id, algeria)

        self.assertTrue(
            self.env["hr.contract.type"].search_count([("name", "ilike", "Permanent")]),
            "les types livres par Odoo ont ete supprimes ou renommes",
        )

    # --- Regle 6 : une seule carte physique, pointage et repas --------------

    def test_badge_id_is_the_rfid_badge(self):
        """Le Badge ID natif EST le badge RFID : un seul numero, pas deux."""
        employee = self._employee()
        employee.person_id.numero_carte = "0012345678"
        self.assertEqual(
            employee.barcode,
            "0012345678",
            "le lecteur de pointage ne verrait pas la carte de la personne",
        )

    def test_badge_written_on_the_employee_lands_on_the_person(self):
        """La saisie marche dans les deux sens, la fiche personne fait foi."""
        employee = self._employee()
        employee.barcode = "0087654321"
        self.assertEqual(employee.person_id.numero_carte, "0087654321")

    def test_hr_officer_sets_the_badge_on_the_employee(self):
        """Recette 2026-10-17 (P-10) : un RH sans droit d'ecriture sur la fiche
        personne ne pouvait pas poser le badge depuis la fiche employe."""
        hr_officer = self.env["res.users"].create(
            {
                "name": "RH Badge",
                "login": "rh.badge.test",
                "group_ids": [Command.set(self.env.ref("hr.group_hr_user").ids)],
            }
        )
        employee = self._employee()
        self.env.invalidate_all()
        employee.with_user(hr_officer).barcode = "0011223344"
        self.assertEqual(employee.person_id.numero_carte, "0011223344")

    def test_badge_cannot_be_shared_by_two_people(self):
        first, second = self._employee(), self._employee()
        first.barcode = "0011112222"
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            second.barcode = "0011112222"

    def test_malformed_badge_fails_loudly(self):
        """Odoo refuse un Badge ID non alphanumerique : on ne l'avale pas."""
        employee = self._employee()
        with self.assertRaises(ValidationError):
            employee.person_id.numero_carte = "04:A2:B3:C4"

    def test_le_matricule_ne_se_tape_pas_sur_la_fiche_employe(self):
        rh = new_test_user(self.env, login="zz_rh_mat", groups="base.group_user,hr.group_hr_user")
        employe = self.env["hr.employee"].with_user(rh).create({"name": "Zz Matricule"})
        vrai = employe.matricule_institutionnel
        self.assertTrue(vrai)
        with self.assertRaisesRegex(AccessError, "issued by the system"):
            employe.matricule_institutionnel = "HIS-2020-777777-0"
        self.assertEqual(employe.matricule_institutionnel, vrai)


@tagged("post_install", "-at_install")
class TestAccesReferentiel(TransactionCase):
    """Qui a le droit de lire le referentiel des personnes.

    Il contenait les etudiants, les candidats et les matricules a vie du
    groupe, en lecture, pour TOUT utilisateur interne — une ligne d'ACL sur
    base.group_user et un menu sans groupe suffisaient. Ces tests tiennent les
    deux sens : ce qui est ferme, et ce qui doit rester ouvert.
    """

    def _user(self, login, roles=()):
        groupes = [self.env.ref("base.group_user").id]
        groupes += [self.env.ref(r).id for r in roles]
        return self.env["res.users"].create(
            {
                "name": login,
                "login": login,
                "group_ids": [(6, 0, groupes)],
            }
        )

    def test_un_salarie_ordinaire_ne_lit_pas_le_referentiel(self):
        salarie = self._user("zz_salarie")

        with self.assertRaises(AccessError):
            self.env["his.person"].with_user(salarie).search([])
        with self.assertRaises(AccessError):
            self.env["his.engagement"].with_user(salarie).search([])

    def test_un_salarie_ordinaire_ne_voit_pas_le_menu_identite(self):
        salarie = self._user("zz_salarie_menu")

        visibles = (
            self.env["ir.ui.menu"]
            .with_user(salarie)
            .search(
                [],
            )
            ._filter_visible_menus()
        )

        self.assertNotIn(self.env.ref("his_person_core.menu_his_person_root"), visibles)

    def test_les_rh_lisent_le_referentiel_sans_pouvoir_l_ecrire(self):
        """Le formulaire employe affiche la fiche personne : sans lecture, il
        se bloquerait entierement pour l'equipe RH."""
        rh = self._user("zz_rh", ["hr.group_hr_user"])

        self.env["his.person"].with_user(rh).search([])
        self.assertFalse(
            self.env["his.person"]
            .with_user(rh)
            .check_access_rights(
                "write",
                raise_exception=False,
            ),
            "les RH lisent le referentiel, ils n'emettent pas de matricule",
        )
        self.assertIn(
            self.env.ref("his_person_core.menu_his_person_root"),
            self.env["ir.ui.menu"].with_user(rh).search([])._filter_visible_menus(),
        )

    def test_le_gestionnaire_garde_l_ecriture(self):
        gestionnaire = self._user(
            "zz_gest",
            ["his_person_core.group_his_person_manager"],
        )
        self.assertTrue(
            self.env["his.person"]
            .with_user(gestionnaire)
            .check_access_rights(
                "write",
                raise_exception=False,
            ),
        )
