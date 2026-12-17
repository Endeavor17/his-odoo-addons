# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import LazyTranslate

from .his_document_type import BAC_FILIERE, TYPE_INSCRIPTION
from .his_specialite import CYCLE

_lt = LazyTranslate(__name__)

LIBELLES_PAIEMENT = {
    "frais_inscription_payes": _lt("Registration Fees"),
    "frais_scolarite_payes": _lt("Tuition Fees"),
    "droits_prog_qualifiant_payes": _lt("Qualifying Programme Fees"),
}

# Les deux droits exiges avant l'inscription definitive. Les droits du
# programme qualifiant n'en font pas partie : tous les etudiants n'en suivent
# pas, et le classeur ne montre aucun dossier bloque pour cette raison. Les
# ajouter au verrou serait inventer une regle.
PAIEMENTS_REQUIS_POUR_INSCRIPTION = (
    "frais_inscription_payes",
    "frais_scolarite_payes",
)


# Qui enregistre un encaissement : le guichet Finance et l'Admission (les boutons du dossier).
GROUPES_ENCAISSEMENT = ("his_admission.group_his_finance", "his_admission.group_his_admission")


class HisEngagement(models.Model):
    """Le dossier d'admission EST l'engagement.

    Pas de modele « dossier » separe. L'engagement porte deja le parcours date
    d'une personne ; le dossier d'admission n'est que ce parcours vu par le
    back-office Admission.

    Cette lecture corrige un defaut du classeur : il rangeait « Re-Registration »
    parmi les STATUTS, a cote de « Admis » et « Inscrit ». Une reinscription
    n'est pas un etat, c'est un second parcours sur la meme personne et le meme
    matricule. Les deux axes sont ici separes : `etat` et `type_inscription`.
    """

    _inherit = "his.engagement"

    # « Admis » manquait entre candidature soumise et inscription : le classeur
    # y garde 68 dossiers, c'est son etat le plus peuple. « Blocage
    # administratif » est un arret, pas un abandon — le candidat veut toujours
    # s'inscrire, c'est le dossier qui coince.
    etat = fields.Selection(
        string="Status",
        selection_add=[
            ("candidat_soumis",),
            ("admis", "Admitted"),
            ("blocage_administratif", "Administrative Hold"),
            ("inscrit",),
        ],
        ondelete={"admis": "set default", "blocage_administratif": "set default"},
    )

    type_inscription = fields.Selection(
        TYPE_INSCRIPTION,
        string="Enrolment Type",
        default="nouveau",
        tracking=True,
    )
    cycle = fields.Selection(CYCLE, string="Cycle", tracking=True)
    niveau = fields.Selection(
        selection=[
            ("l1", "L1"),
            ("l2", "L2"),
            ("l3", "L3"),
            ("m1", "M1"),
            ("m2", "M2"),
        ],
        string="Level",
        tracking=True,
    )
    specialite_id = fields.Many2one(
        "his.specialite",
        string="Specialty",
        ondelete="restrict",
        tracking=True,
    )
    domaine_id = fields.Many2one(
        related="specialite_id.domaine_id",
        string="Field of Study",
        store=True,
        readonly=True,
    )
    programme_qualifiant = fields.Selection(
        selection=[
            ("aucun", "Without Qualifying Programme"),
            ("inf", "PREP INF"),
            ("eco", "PREP ECO"),
            ("elc", "PREP ELC"),
        ],
        string="Qualifying Programme",
        default="aucun",
    )
    langue_etude = fields.Selection(
        selection=[
            ("arabe", "Arabic"),
            ("francais", "French"),
            ("anglais", "English"),
        ],
        string="Language of Study",
    )
    # Numero libre, volontairement. Ils numerotent aujourd'hui en 260511001
    # (annee + filiere + specialite + sequence) ; rien n'est verifie ni impose.
    # Le matricule institutionnel du groupe vit sur his.person et prendra le
    # relais plus tard — decision prise, pas oubli.
    numero_etudiant = fields.Char(
        string="Student Number",
        copy=False,
        index=True,
        help="Number used today by Admission. Distinct from the institutional "
        "registration number carried by the person record.",
    )
    date_inscription = fields.Date(string="Enrolment Date")

    # --- Dossier academique --------------------------------------------------

    bac_numero = fields.Char(string="Baccalaureate Number")
    bac_session = fields.Char(string="Baccalaureate Session", help="Year, e.g. 2025.")
    bac_filiere = fields.Selection(BAC_FILIERE, string="Baccalaureate Stream")
    bac_moyenne = fields.Float(string="Baccalaureate Average", digits=(4, 2))
    note_math = fields.Float(string="Maths Mark", digits=(4, 2))
    note_physique = fields.Float(string="Physics Mark", digits=(4, 2))
    type_lycee = fields.Selection(
        selection=[
            ("public", "Public"),
            ("prive", "Private"),
            ("libre", "Independent"),
        ],
        string="Institution Type",
    )

    moyenne_ponderee = fields.Float(
        string="Weighted Average",
        digits=(4, 2),
        compute="_compute_eligibilite",
        store=True,
        readonly=True,
    )
    eligibilite = fields.Selection(
        selection=[
            ("eligible", "Eligible"),
            ("a_verifier", "To Check"),
        ],
        string="Eligibility",
        compute="_compute_eligibilite",
        store=True,
        readonly=True,
    )
    eligibilite_motif = fields.Char(
        string="Reason",
        compute="_compute_eligibilite",
        store=True,
        readonly=True,
    )

    # --- Jalons du process ---------------------------------------------------

    inscription_initiale = fields.Boolean(string="Initial Enrolment")
    lettre_acceptation = fields.Boolean(string="Acceptance Letter Issued")
    inscription_definitive = fields.Boolean(string="Final Enrolment")
    lettre_definitive = fields.Boolean(string="Final Letter Issued")

    # --- Paiements -----------------------------------------------------------
    # Paye / non paye seulement, comme le classeur. Aucun montant, aucun raccord
    # a la comptabilite : la caisse encaisse dans son propre outil, le guichet
    # enregistre. Le jour ou les montants comptent, c'est un chantier account,
    # pas trois champs de plus ici.
    #
    # readonly=True ne vaut que pour l'ecran : c'est _his_check_paiements() qui
    # refuse l'ecriture cote serveur. Un encaissement ne se coche donc
    # pas, il s'enregistre par _encaisser() — le seul chemin, pour le guichet
    # comme pour l'Admission, et demain pour le module Finance qui appellera la
    # meme methode. Un chemin unique est ce qui rend la trace fiable.
    frais_inscription_payes = fields.Boolean(
        string="Registration Fees Paid",
        readonly=True,
        copy=False,
        tracking=True,
    )
    frais_scolarite_payes = fields.Boolean(
        string="Tuition Fees Paid",
        readonly=True,
        copy=False,
        tracking=True,
    )
    droits_prog_qualifiant_payes = fields.Boolean(
        string="Qualifying Programme Fees Paid",
        readonly=True,
        copy=False,
        tracking=True,
    )

    # --- Pieces --------------------------------------------------------------

    document_ids = fields.One2many(
        "his.admission.document",
        "engagement_id",
        string="File Documents",
    )
    documents_complets = fields.Boolean(
        string="Complete File",
        compute="_compute_documents_complets",
        store=True,
    )
    documents_manquants = fields.Char(
        string="Missing Documents",
        compute="_compute_documents_complets",
        store=True,
    )

    # --- Carte etudiant ------------------------------------------------------

    carte_recue_it = fields.Boolean(string="Card Received from IT")
    carte_etudiant_informe = fields.Boolean(string="Student Informed")
    carte_date_remise = fields.Date(string="Card Handover Date")

    # --- Origine commerciale -------------------------------------------------

    conseiller_id = fields.Many2one(
        "res.users",
        string="Advisor",
        tracking=True,
        help="Sales advisor who brought in this applicant. Taken from the lead at pre-admission.",
    )
    lead_id = fields.Many2one(
        "crm.lead",
        string="Original Lead",
        ondelete="set null",
        copy=False,
    )

    # --- Eligibilite ---------------------------------------------------------

    @api.depends(
        "bac_moyenne",
        "note_math",
        "note_physique",
        "domaine_id",
        "domaine_id.coef_bac",
        "domaine_id.coef_math",
        "domaine_id.coef_physique",
        "domaine_id.seuil_eligibilite",
        "domaine_id.min_bac",
        "domaine_id.min_math",
    )
    def _compute_eligibilite(self):
        """Calculee, jamais saisie.

        Le classeur laissait la formule dans une cellule recopiee a la main par
        domaine. Sa branche ST comparait `D18` — une cellule de TEXTE — au lieu
        de `C18` qui porte la moyenne. Excel juge tout texte superieur a tout
        nombre : cette branche repondait ELIGIBLE quelle que soit la moyenne, et
        un dossier sous le seuil passait sans que personne le voie. Ici la
        formule est unique et testee.
        """
        for eng in self:
            domaine = eng.domaine_id
            if not domaine or not eng.bac_moyenne:
                eng.moyenne_ponderee = 0.0
                eng.eligibilite = False
                eng.eligibilite_motif = False
                continue

            total_coef = domaine.coef_bac + domaine.coef_math + domaine.coef_physique
            moyenne = (
                eng.bac_moyenne * domaine.coef_bac
                + eng.note_math * domaine.coef_math
                + eng.note_physique * domaine.coef_physique
            ) / total_coef
            eng.moyenne_ponderee = moyenne

            # Les planchers sont eliminatoires independamment de la moyenne :
            # une excellente moyenne generale ne rachete pas une note de maths
            # sous le minimum exige par le domaine.
            if eng.bac_moyenne < domaine.min_bac:
                eng.eligibilite = "a_verifier"
                eng.eligibilite_motif = _(
                    "Baccalaureate average %(valeur).2f below the minimum %(mini).2f.",
                    valeur=eng.bac_moyenne,
                    mini=domaine.min_bac,
                )
            elif domaine.min_math and eng.note_math < domaine.min_math:
                eng.eligibilite = "a_verifier"
                eng.eligibilite_motif = _(
                    "Maths mark %(valeur).2f below the minimum %(mini).2f.",
                    valeur=eng.note_math,
                    mini=domaine.min_math,
                )
            elif moyenne < domaine.seuil_eligibilite:
                eng.eligibilite = "a_verifier"
                eng.eligibilite_motif = _(
                    "Weighted average %(valeur).2f below the threshold %(seuil).2f.",
                    valeur=moyenne,
                    seuil=domaine.seuil_eligibilite,
                )
            else:
                eng.eligibilite = "eligible"
                eng.eligibilite_motif = False

    # --- Pieces du dossier ---------------------------------------------------

    @api.depends("document_ids.fourni", "document_ids.type_id.obligatoire")
    def _compute_documents_complets(self):
        for eng in self:
            manquantes = eng.document_ids.filtered(
                lambda d: d.type_id.obligatoire and not d.fourni,
            )
            eng.documents_complets = not manquantes
            eng.documents_manquants = ", ".join(manquantes.mapped("type_id.name"))

    def _types_documents_applicables(self):
        self.ensure_one()
        return (
            self.env["his.document.type"]
            .search([])
            ._applicable(
                self.cycle,
                self.type_inscription,
                self.bac_filiere,
            )
        )

    def _sync_documents(self):
        """Ajoute les pieces devenues applicables. N'en retire jamais aucune.

        Jamais de suppression : une piece deja cochee doit garder sa trace meme
        si le dossier change de cycle ou de filiere entre-temps. Effacer la
        ligne effacerait la preuve qu'un document a reellement ete recu. Les
        lignes devenues sans objet restent visibles et se retirent a la main.
        """
        for eng in self:
            manquants = eng._types_documents_applicables() - eng.document_ids.type_id
            if manquants:
                eng.document_ids = [(0, 0, {"type_id": t.id}) for t in manquants]

    @api.model_create_multi
    def create(self, vals_list):
        engagements = super().create(vals_list)
        # Sur le resultat : une valeur par defaut ne passe pas par les valeurs recues.
        engagements._his_check_paiements({champ for eng in engagements for champ in LIBELLES_PAIEMENT if eng[champ]})
        engagements._sync_documents()
        return engagements

    def _his_check_paiements(self, champs):
        if not self.env.su and LIBELLES_PAIEMENT.keys() & champs:
            raise AccessError(_("A payment is recorded with its payment button."))

    def write(self, vals):
        self._his_check_paiements(vals.keys())
        entrants = self.filtered(lambda eng: eng.etat != "inscrit") if vals.get("etat") == "inscrit" else self.browse()
        if entrants:
            # Les types exiges, pas les lignes encore presentes : une ligne retiree revient, non fournie.
            entrants._sync_documents()
        res = super().write(vals)
        if any(not eng.cycle for eng in entrants):
            raise ValidationError(_("Set the cycle first: it decides the required documents."))
        # Seuls ces trois champs decident des pieces applicables : inutile de
        # rejouer la synchronisation a chaque edition.
        if {"cycle", "type_inscription", "bac_filiere"} & vals.keys():
            self._sync_documents()
        return res

    def action_generer_documents(self):
        """Rattrapage, pour un dossier cree avant l'ouverture d'une nouvelle piece."""
        self._sync_documents()

    # --- Encaissements -------------------------------------------------------

    def _encaisser(self, champ):
        """Enregistre un encaissement. Seul chemin vers les champs de paiement.

        sudo() : le guichet Finance n'a que la LECTURE sur le dossier
        (ir.model.access.csv). C'est voulu — il enregistre un encaissement, il
        ne corrige pas une note de BAC ni ne coche « contrat signe ». Cette
        methode est la porte etroite par laquelle il agit, et elle n'ecrit
        qu'un champ.

        C'est aussi le point d'entree que le futur module Finance appellera :
        quand la caisse notifiera un paiement, elle passera par ici et tout le
        reste — le chatter, le passage du lead en gagne — suivra sans etre
        reecrit ailleurs.
        """
        if not self.env.su and not any(self.env.user.has_group(g) for g in GROUPES_ENCAISSEMENT):
            raise AccessError(_("Only the front desk or Admission records a payment."))
        for eng in self:
            if eng[champ]:
                continue
            eng.sudo().write({champ: True})
            eng.sudo().message_post(
                body=_(
                    "%(droit)s: payment recorded by %(user)s.",
                    droit=str(LIBELLES_PAIEMENT.get(champ, champ)),
                    user=self.env.user.display_name,
                )
            )
            # C'est ICI que le candidat devient quelqu'un de l'institution.
            #
            # Le matricule est a vie et sa sequence ne se recycle jamais : le
            # poser au premier contact revenait a en bruler un par candidature,
            # dont six sur dix pour des gens qui ne seront jamais etudiants.
            # Les frais d'inscription sont non remboursables — c'est le premier
            # engagement irreversible des DEUX cotes, donc le bon moment.
            #
            # Le dossier, lui, existe depuis la pre-admission : il faut bien un
            # endroit ou enregistrer cet encaissement. Voir hypothese A1.
            if champ == "frais_inscription_payes" and eng.person_id:
                # sudo() : le guichet Finance n'a AUCUN droit sur le
                # referentiel d'identite, et c'est voulu. Emettre le matricule
                # est une consequence de l'encaissement qu'il enregistre, pas
                # un geste qu'il s'autorise — meme raisonnement que la porte
                # etroite ci-dessus.
                personne = eng.person_id.sudo()
                personne._his_attribuer_matricule()
                eng.sudo().message_post(
                    body=_(
                        "Institutional registration number assigned: %(matricule)s.",
                        matricule=personne.matricule_institutionnel,
                    )
                )

    def action_encaisser_frais_inscription(self):
        """Les frais non remboursables. C'est CE geste qui gagne le lead."""
        self._encaisser("frais_inscription_payes")
        self._his_gagner_le_lead()

    def action_encaisser_frais_scolarite(self):
        self._encaisser("frais_scolarite_payes")

    def action_encaisser_droits_prog_qualifiant(self):
        self._encaisser("droits_prog_qualifiant_payes")

    def _his_gagner_le_lead(self):
        """Pousse le lead d'origine a l'etape gagnante.

        La conversion commerciale n'est pas declaree par les Ventes : elle est
        la consequence d'un encaissement enregistre par une autre equipe. Le
        chiffre du pipeline reflete donc de l'argent recu, pas des intentions,
        et il n'y a rien a surveiller pour que cela reste vrai.
        """
        etape = self.env.ref(
            "his_crm_pipeline.stage_vente_frais_payes",
            raise_if_not_found=False,
        )
        if not etape:
            return
        for eng in self:
            if eng.lead_id and eng.lead_id.stage_id != etape:
                # sudo() : c'est le guichet qui declenche, et il n'a aucun droit
                # sur le CRM. Le fait est acquis, l'ecriture doit aboutir.
                eng.lead_id.sudo().stage_id = etape

    @api.ondelete(at_uninstall=False)
    def _unlink_except_paid(self):
        # Un encaissement n'existe que sur le dossier : l'effacer effacerait sa seule trace.
        if any(eng[champ] for eng in self for champ in LIBELLES_PAIEMENT):
            raise UserError(_("A file with a recorded payment cannot be deleted."))

    # --- Le verrou -----------------------------------------------------------

    @api.constrains(
        "etat",
        "document_ids",
        "document_ids.fourni",
        "frais_inscription_payes",
        "frais_scolarite_payes",
    )
    def _check_dossier_complet_avant_inscription(self):
        """Pas d'« Inscrit » sans dossier complet ni droits encaisses.

        Contrainte serveur et non regle de vue, meme discipline que le verrou
        d'approbation de his_crm_pipeline et que la gouvernance de
        his_stock_mdm. C'est exactement le trou du classeur : des dossiers y
        sont marques Inscrit avec des cases de pieces restees a False, parce que
        rien n'obligeait a les remplir. Une regle contournable par import ou par
        API n'est pas une regle.
        """
        for eng in self:
            if eng.etat != "inscrit":
                continue
            griefs = []
            # Relu sur les lignes : documents_manquants est stocke, donc ecrivable.
            manquantes = eng.document_ids.type_id.filtered("obligatoire") - eng.document_ids.filtered("fourni").type_id
            if manquantes:
                griefs.append(_("missing documents: %s", ", ".join(manquantes.mapped("name"))))
            impayes = [str(LIBELLES_PAIEMENT[champ]) for champ in PAIEMENTS_REQUIS_POUR_INSCRIPTION if not eng[champ]]
            if impayes:
                griefs.append(_("fees not collected: %s", ", ".join(impayes)))
            if griefs:
                raise ValidationError(
                    _(
                        '"%(personne)s" cannot move to "Enrolled" — %(griefs)s.\n\nAn incomplete '
                        'file stays in "Admitted" or "Administrative Hold".',
                        personne=eng.person_id.display_name,
                        griefs=" ; ".join(griefs),
                    )
                )
