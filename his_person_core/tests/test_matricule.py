# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Un test par regle du matricule institutionnel. Il echoue si une regle saute."""

from odoo.addons.his_person_core.models.his_person import (
    MATRICULE_RE,
    _compute_matricule_checksum,
)
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger
from psycopg2 import IntegrityError


@tagged("post_install", "-at_install")
class TestMatricule(TransactionCase):
    def _person(self, **vals):
        return self.env["his.person"].create(
            {
                "name": "Test Personne",
                "type_personne": "etudiant",
                "source_system": "manual",
                **vals,
            }
        )

    # --- Regle 1 : format complet, cle de controle comprise -----------------

    def test_matricule_format(self):
        person = self._person()
        self.assertRegex(person.matricule_institutionnel, r"^HIS-\d{4}-\d{6}-[0-9X]$")
        self.assertTrue(MATRICULE_RE.match(person.matricule_institutionnel))

    def test_matricule_checksum_matches_sequential_part(self):
        """La cle stockee est bien celle des 6 chiffres qui la precedent."""
        person = self._person()
        sequential = person.matricule_institutionnel.split("-")[2]
        expected = _compute_matricule_checksum(sequential)
        self.assertEqual(person.matricule_institutionnel[-1], expected)

    # --- Regle 2 : la fonction de cle, isolee du modele et de la sequence ---

    def test_checksum_known_vectors(self):
        """Vecteurs calcules a la main : mod 11, poids 2..7 de droite a gauche."""
        # 000001 -> 1*2 = 2       -> 2 % 11 = 2
        # 000002 -> 2*2 = 4       -> 4
        # 000004 -> 4*2 = 8       -> 8
        # 000005 -> 5*2 = 10      -> reste 10 -> 'X'
        # 000010 -> 1*3 = 3       -> 3
        # 000123 -> 3*2+2*3+1*4 = 16 -> 16 % 11 = 5
        # 123456 -> 7+12+15+16+15+12 = 77 -> 77 % 11 = 0
        # 999999 -> 9*27 = 243    -> 243 % 11 = 1
        for sequential, expected in [
            ("000001", "2"),
            ("000002", "4"),
            ("000004", "8"),
            ("000005", "X"),
            ("000010", "3"),
            ("000123", "5"),
            ("123456", "0"),
            ("999999", "1"),
        ]:
            self.assertEqual(
                _compute_matricule_checksum(sequential),
                expected,
                "cle attendue %s pour %s" % (expected, sequential),
            )

    def test_checksum_accepts_int_and_pads(self):
        self.assertEqual(_compute_matricule_checksum(1), "2")
        self.assertEqual(_compute_matricule_checksum("1"), "2")

    def test_checksum_rejects_non_numeric(self):
        with self.assertRaises(ValueError):
            _compute_matricule_checksum("00A001")

    # --- Regle 3 : unicite --------------------------------------------------

    def test_matricule_unique(self):
        self._person(matricule_institutionnel="HIS-2024-000042-7")
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self._person(matricule_institutionnel="HIS-2024-000042-7")

    # --- Regle 4 : une valeur fournie est conservee telle quelle ------------

    def test_explicit_matricule_is_preserved(self):
        person = self._person(matricule_institutionnel="HIS-2021-000777-3")
        self.assertEqual(person.matricule_institutionnel, "HIS-2021-000777-3")

    def test_legacy_matricule_without_checksum_is_stored_not_rejected(self):
        """Une valeur anterieure a ce module n'a pas de cle : on la stocke quand meme.

        La rejeter ferait perdre des matricules reels deja distribues. C'est a
        l'import (his_person_sync_sheets) de signaler ce qui est malforme, pas
        au socle de refuser la donnee existante.
        """
        person = self._person(matricule_institutionnel="HIS-2023-000015")
        self.assertEqual(person.matricule_institutionnel, "HIS-2023-000015")
        self.assertFalse(MATRICULE_RE.match(person.matricule_institutionnel))

    def test_matricule_is_never_reissued(self):
        person = self._person()
        original = person.matricule_institutionnel
        with self.assertRaises(ValidationError):
            person.write({"matricule_institutionnel": "HIS-2030-000001-2"})
        self.assertEqual(person.matricule_institutionnel, original)

    # --- Regle 5 : l'annee vient de matricule_sequence_date -----------------

    def test_sequence_date_drives_year_prefix(self):
        person = self._person(matricule_sequence_date="2022-09-01")
        self.assertTrue(
            person.matricule_institutionnel.startswith("HIS-2022-"),
            person.matricule_institutionnel,
        )
        self.assertNotIn("matricule_sequence_date", person._fields)

    # --- Regle 6 : un seul compteur, tous types confondus -------------------

    def test_counter_is_shared_across_person_types(self):
        first = self._person(type_personne="employe", matricule_sequence_date="2020-03-01")
        second = self._person(type_personne="etudiant", matricule_sequence_date="2020-03-01")
        third = self._person(type_personne="enseignant", matricule_sequence_date="2020-03-01")
        numbers = [int(p.matricule_institutionnel.split("-")[2]) for p in (first, second, third)]
        self.assertEqual(numbers[1], numbers[0] + 1)
        self.assertEqual(numbers[2], numbers[1] + 1)
        self.assertEqual(len({p.matricule_institutionnel for p in (first, second, third)}), 3)

    # --- Regle 7 : la fiche est creable a la main depuis l'interface --------

    def test_manual_creation_needs_no_partner(self):
        """Saisie manuelle : la delegation cree le contact, l'utilisateur non.

        partner_id est required, mais il n'est renseigne qu'au create par la
        delegation. S'il apparait vide dans le formulaire, le client web
        bloque la sauvegarde sur « champs requis manquants » — un champ que
        l'utilisateur ne peut pas remplir.
        """
        arch = self.env["his.person"].get_view(
            view_id=self.env.ref("his_person_core.view_his_person_form").id,
            view_type="form",
        )["arch"]
        self.assertIn(
            'invisible="not partner_id"',
            arch,
            "partner_id visible et vide bloquerait toute creation manuelle",
        )
        person = self.env["his.person"].create(
            {
                "name": "Saisie Manuelle",
                "type_personne": "candidat",
                "source_system": "manual",
            }
        )
        self.assertTrue(person.partner_id, "la delegation n'a pas cree de contact")
        self.assertEqual(person.partner_id.name, "Saisie Manuelle")

    # --- Regle 8 : la cle est stockee mais pas affichee ---------------------

    def test_display_form_hides_the_checksum(self):
        person = self._person()
        self.assertRegex(person.matricule_institutionnel, r"^HIS-\d{4}-\d{6}-[0-9X]$")
        self.assertRegex(person.matricule_affiche, r"^HIS-\d{4}-\d{6}$")
        self.assertEqual(
            person.matricule_affiche,
            person.matricule_institutionnel[:-2],
            "la forme affichee doit etre la valeur complete moins sa cle",
        )

    def test_checksum_is_still_stored_and_valid(self):
        """Cachee a l'ecran, la cle reste en base : c'est elle que lira le RFID."""
        person = self._person()
        sequential = person.matricule_institutionnel.split("-")[2]
        self.assertEqual(
            person.matricule_institutionnel[-1],
            _compute_matricule_checksum(sequential),
        )

    def test_search_accepts_the_displayed_form(self):
        """L'utilisateur tape ce qu'il voit : la recherche doit aboutir."""
        person = self._person()
        court = person.matricule_affiche
        Person = self.env["his.person"]
        self.assertIn(person, Person.search([("matricule_affiche", "=", court)]))
        self.assertIn(person, Person.search([("matricule_affiche", "ilike", court)]))

    def test_search_still_accepts_the_full_form(self):
        """Une valeur complete, lue sur une carte ou un export, doit marcher aussi."""
        person = self._person()
        complet = person.matricule_institutionnel
        Person = self.env["his.person"]
        self.assertIn(person, Person.search([("matricule_affiche", "ilike", complet)]))
        self.assertIn(person, Person.search([("matricule_institutionnel", "=", complet)]))

    def test_display_form_leaves_legacy_values_untouched(self):
        """Une valeur de reprise sans cle n'a rien a tronquer."""
        person = self._person(matricule_institutionnel="HIS-2023-000015")
        self.assertEqual(person.matricule_affiche, "HIS-2023-000015")

    # --- Le candidat n'a pas encore de matricule ------------------------------

    def test_un_candidat_entre_sans_matricule(self):
        """Le matricule est a vie et sa sequence ne se recycle jamais.

        L'emettre a l'arrivee d'une candidature revenait a en bruler un par
        candidature — sur les chiffres reels du CRM, 954 opportunites perdues
        sur 1558. Un candidat entre donc dans le referentiel sans numero.
        """
        candidat = self._person(type_personne="candidat")
        self.assertFalse(candidat.matricule_institutionnel)
        self.assertFalse(candidat.matricule_affiche)

    def test_les_autres_types_gardent_leur_matricule_a_la_creation(self):
        """La regle ne vise QUE les candidats : un employe, un enseignant ou un
        etudiant appartient deja a l'institution."""
        for type_personne in ("employe", "enseignant", "etudiant"):
            personne = self._person(type_personne=type_personne)
            self.assertTrue(
                personne.matricule_institutionnel,
                "%s doit recevoir un matricule" % type_personne,
            )

    def test_le_matricule_s_attribue_ensuite_et_une_seule_fois(self):
        """Idempotent : un matricule est a vie, le reemettre serait pire que
        de ne pas en avoir."""
        candidat = self._person(type_personne="candidat")

        candidat._his_attribuer_matricule()
        premier = candidat.matricule_institutionnel
        self.assertTrue(premier)
        self.assertTrue(MATRICULE_RE.match(premier))

        candidat._his_attribuer_matricule()
        self.assertEqual(candidat.matricule_institutionnel, premier)

    def test_un_candidat_repris_avec_son_matricule_le_garde(self):
        """Une reprise qui apporte deja un numero n'est pas concernee."""
        candidat = self._person(
            type_personne="candidat",
            matricule_institutionnel="HIS-2023-000015",
        )
        self.assertEqual(candidat.matricule_institutionnel, "HIS-2023-000015")

    def test_un_gestionnaire_ne_saisit_pas_de_matricule(self):
        manager = new_test_user(
            self.env, login="zz_pm", groups="base.group_user,his_person_core.group_his_person_manager"
        )
        Person = self.env["his.person"].with_user(manager)
        faux = {"matricule_institutionnel": "HIS-2020-000001-0"}
        with self.assertRaisesRegex(AccessError, "issued by the system"):
            Person.create({"name": "Faux", "type_personne": "etudiant", **faux})
        self.env["ir.default"].with_user(manager).set(
            "his.person", "matricule_institutionnel", "HIS-2020-000002-0", user_id=True
        )
        candidat = Person.create({"name": "Cand", "type_personne": "candidat"})
        self.assertFalse(candidat.matricule_institutionnel)
        with self.assertRaisesRegex(AccessError, "issued by the system"):
            candidat.matricule_institutionnel = "HIS-2020-000003-0"
        etudiant = Person.create({"name": "Vrai", "type_personne": "etudiant"})
        etudiant.write({"matricule_institutionnel": etudiant.matricule_institutionnel})  # inchange : accepte

    def test_un_gestionnaire_ne_reecrit_pas_un_contact_par_la_fiche(self):
        """La fiche ecrit son contact en sudo : seulement le nom, le courriel, le telephone..."""
        manager = new_test_user(
            self.env, login="zz_pm_c2", groups="base.group_user,his_person_core.group_his_person_manager"
        )
        Person = self.env["his.person"].with_user(manager)
        personne = Person.create({"name": "Cand C2", "type_personne": "candidat"})
        personne.write({"name": "Cand C2 bis", "email": "c2@example.com", "phone": "0550"})
        self.assertEqual(personne.sudo().partner_id.email, "c2@example.com")
        admin_contact = self.env.ref("base.user_admin").partner_id
        with self.assertRaisesRegex(AccessError, "cannot be changed"):
            personne.write({"partner_id": admin_contact.id})
        with self.assertRaisesRegex(AccessError, "changed on the contact"):
            personne.write({"bank_ids": [(0, 0, {"acc_number": "007999"})]})
        with self.assertRaisesRegex(AccessError, "changed on the contact"):
            personne.write({"street": "1 rue X"})
        # le contact d'un compte ne devient pas une fiche, et son courriel se change sur le compte
        with self.assertRaises(AccessError):
            Person.create({"name": "Admin", "type_personne": "candidat", "partner_id": admin_contact.id})
        employe = self.env["his.person"].sudo().create({"name": "Avec Compte", "type_personne": "employe"})
        self.env["res.users"].with_context(no_reset_password=True).create(
            {"name": "Avec Compte", "login": "zz_c2_login", "partner_id": employe.partner_id.id}
        )
        with self.assertRaisesRegex(AccessError, "changed on the account"):
            employe.with_user(manager).write({"email": "pirate@example.com"})
