# Part of Odoo. See LICENSE file for full copyright and licensing details.
import re
import unicodedata

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.osv import expression

MATRICULE_SEQUENCE_CODE = "his.person.matricule.institutionnel"
# Ce qu'une fiche personne ecrit sur son contact (en sudo, sans droit sur les contacts). Le reste du
# contact - banque, societe, adresses, etiquettes - se change sur le contact, avec ses droits.
PARTNER_FIELDS_VIA_PERSON = frozenset({"name", "email", "phone", "active", "lang", "image_1920"})

# Format documente : HIS-AAAA-NNNNNN-C. La sequence ne produit que
# HIS-AAAA-NNNNNN ; la cle de controle est calculee puis concatenee.
MATRICULE_RE = re.compile(r"^HIS-\d{4}-\d{6}-[0-9X]$")

# Poids mod 11, de droite a gauche, appliques aux 6 chiffres sequentiels.
# Choix confirme avec Endeavor (cf. README, section "Cle de controle").
# Isole ici volontairement : si l'algorithme change, seuls cette constante et
# _compute_matricule_checksum bougent, rien d'autre.
CHECKSUM_WEIGHTS = (2, 3, 4, 5, 6, 7)


def _compute_matricule_checksum(sequential_number):
    """Cle de controle d'un matricule, a partir de sa portion sequentielle.

    `sequential_number` : les 6 chiffres (str ou int). Retourne un caractere.

    Mod 11 pondere 2..7 de droite a gauche ; reste 10 -> 'X' (comme ISBN-10),
    ce qui garde la cle sur un seul caractere.

    Fonction pure : aucun acces ORM, testable isolement du modele et de la
    sequence.
    """
    digits = str(sequential_number).strip()
    if not digits.isdigit():
        raise ValueError("Portion sequentielle non numerique : %r" % (sequential_number,))
    digits = digits.zfill(6)
    if len(digits) != 6:
        raise ValueError("Portion sequentielle attendue sur 6 chiffres : %r" % (sequential_number,))
    total = sum(int(digit) * weight for digit, weight in zip(reversed(digits), CHECKSUM_WEIGHTS, strict=False))
    remainder = total % 11
    return "X" if remainder == 10 else str(remainder)


def strip_matricule_checksum(matricule):
    """Le matricule sans sa cle de controle : HIS-AAAA-NNNNNN-C -> HIS-AAAA-NNNNNN.

    Fonction pure, comme le calcul de la cle. Retourne la valeur telle quelle si
    elle n'a pas la forme attendue — une valeur de reprise anterieure a ce
    module n'a pas forcement de cle a retirer.
    """
    if not matricule:
        return matricule
    return (MATRICULE_RE.match(matricule) and matricule[:-2]) or matricule


def normalize_text(value):
    """Forme comparable d'un nom : sans accent, sans ponctuation, minuscule.

    Utilisee par le rapprochement probabiliste (cf. his_person_sync_sheets).
    Placee ici et non dans l'adaptateur : un second adaptateur (Uniflow) doit
    normaliser exactement pareil, sinon les scores ne sont pas comparables.
    """
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(value))
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^0-9a-z\s]", " ", stripped.lower()).split())


class HisPerson(models.Model):
    _name = "his.person"
    _description = "Person (HIS-HTC-IRA Group)"
    # Heritage par delegation : chaque personne porte un vrai res.partner.
    #
    # Pourquoi pas un modele autonome : la carte RFID, le portefeuille repas et
    # le POS travaillent tous sur partner_id. Sans partenaire dessous, il
    # faudrait tenir deux fiches synchronisees par humain — exactement le
    # probleme de double source de verite que ce module existe pour supprimer.
    #
    # Pourquoi pas _inherit sur res.partner : cela poserait le matricule et le
    # type de personne sur TOUS les contacts, et melerait des milliers
    # d'etudiants aux contacts commerciaux dans chaque selecteur de contact,
    # chaque portail et chaque regle de securite du systeme.
    #
    # La delegation evite les deux : his.person reste la surface de travail,
    # avec ses vues, sa securite et ses regles, et un partenaire suit
    # automatiquement pour tout ce qui, en aval, en aura besoin.
    _inherits = {"res.partner": "partner_id"}
    _inherit = ["mail.thread"]
    _order = "matricule_institutionnel"
    # Un agent tape le matricule affiche (sans cle) : ilike sur la forme
    # longue le contient. Sert a tous les selecteurs de personne du groupe.
    _rec_names_search = ["name", "matricule_institutionnel"]

    # delegate=True est exige par l'ORM en 19.0 (orm/model_classes.py) : sans
    # lui le modele ne se charge pas.
    #
    # ondelete='restrict' et non 'cascade' (les deux sont acceptes) : supprimer
    # un contact depuis l'application Contacts ne doit jamais detruire une
    # identite ni liberer un matricule deja distribue.
    #
    # Pas d'auto_join : il court-circuite les regles d'enregistrement dans les
    # recherches, ce qui n'a pas sa place sur un ancrage d'identite a acces
    # restreint.
    partner_id = fields.Many2one(
        "res.partner",
        string="Contact",
        required=True,
        delegate=True,
        ondelete="restrict",
        index=True,
    )

    # readonly=True au niveau ORM : le matricule est emis a la creation et
    # jamais reemis. Le rendre editable, meme par un administrateur, casserait
    # l'identifiant sur lequel s'appuieront la carte RFID et le portefeuille.
    matricule_institutionnel = fields.Char(
        string="Institutional Registration Number",
        copy=False,
        readonly=True,
        index=True,
        tracking=True,
    )

    # Forme affichee : le matricule sans sa cle de controle.
    #
    # Une cle de controle ne detecte une faute de frappe que pour qui la
    # recopie : elle n'apporte rien a la lecture a l'ecran.
    # Elle reste stockee et transmise : c'est la carte RFID et la caisse qui
    # s'en serviront, en recalculant la cle a la lecture pour rejeter un scan
    # errone. Cachee a l'ecran, elle continue donc de proteger le chemin
    # machine, celui ou personne ne peut relire.
    #
    # store=False : un champ calcule stocke de plus serait une seconde copie
    # d'un identifiant a vie, a tenir en phase. Le calcul est une troncature.
    matricule_affiche = fields.Char(
        string="Registration Number",
        compute="_compute_matricule_affiche",
        search="_search_matricule_affiche",
    )

    # Le nom latin, l'email institutionnel et le telephone viennent du
    # partenaire par delegation : `name`, `email`, `phone`. Les redefinir ici
    # recreerait la duplication que la delegation supprime.
    #
    # res.partner n'a qu'un seul champ email (et plus de `mobile` depuis
    # 19.0). L'adresse institutionnelle est l'adresse officielle — celle que
    # liront le portail, les documents et le POS — elle occupe donc `email`.
    # L'adresse personnelle reste une donnee propre au referentiel.
    nom_arabe = fields.Char(string="Name (Arabic)", tracking=True)
    email_personnel = fields.Char(string="Personal Email")

    # Numero de carte physique (RFID / badge). Saisissable a la main comme
    # importe : les cartes arrivent tantot de l'export d'admission, tantot du
    # service qui les grave.
    #
    # ponytail: un seul champ, pas de modele de carte. Suffit pour que la
    # caisse resolve carte -> personne. Ce qu'il ne couvre PAS : le cycle de
    # vie (perte, reedition, desactivation). Une carte remplacee ecrase la
    # precedente et l'historique disparait — acceptable tant qu'aucun solde
    # n'est attache, a reprendre dans un modele his.card (person_id, numero,
    # etat, dates de validite) des que le portefeuille repas arrive. C'est le
    # chantier RFID/portefeuille, pas celui-ci.
    numero_carte = fields.Char(
        string="RFID Badge",
        copy=False,
        index=True,
        tracking=True,
        help="RFID badge number, as the reader returns it. This is the field the till "
        "looks up to find the person. A badge belongs to one person only.\n\nNot "
        'to be confused with the native "Badge ID" on the employee record '
        "(hr.employee.barcode): that one identifies staff at the time clock and "
        "logs a cashier into the till. It is not the meal badge.",
    )

    # Selection et non un jeu de booleens : la liste des types s'allongera
    # (alumni, prestataire...) et doit pouvoir grandir sans migration de
    # schema. Ce champ reflete le statut courant, il ne definit pas
    # l'identite : un candidat devenu etudiant puis employe garde la meme
    # fiche et le meme matricule.
    type_personne = fields.Selection(
        selection=[
            ("employe", "Employee"),
            ("enseignant", "Teacher"),
            ("etudiant", "Student"),
            ("candidat", "Applicant"),
        ],
        string="Person Type",
        required=True,
        tracking=True,
    )
    # Le champ actif vient du partenaire par delegation : archiver une
    # personne archive son contact. Un seul etat, pas deux a tenir en phase.

    source_system = fields.Selection(
        selection=[
            ("odoo_hr", "Odoo HR"),
            ("google_sheets", "Google Sheets"),
            ("uniflow", "Uniflow"),
            ("manual", "Manual Entry"),
        ],
        string="Source System",
        required=True,
        # Une fiche saisie a l'ecran n'a pas d'autre source ; sans defaut, la
        # creation echouait sur une erreur SQL brute (recette P-23).
        default="manual",
        tracking=True,
    )
    his_confirmed_new = fields.Boolean(
        string="Confirmed New Person",
        copy=False,
        tracking=True,
        help="Ticked when the register proposed an existing record and a person "
        "confirmed this one is somebody else (a namesake).",
    )
    external_ref = fields.Char(
        string="Source Reference",
        help="Identifier of the record in its source system (sheet row, Uniflow "
        "key...). Used to trace the data back to its origin.",
    )

    engagement_ids = fields.One2many(
        "his.engagement",
        "person_id",
        string="Engagements",
        help="Dated paths of this person. The identity does not change from one path "
        "to the next: an application rejected then resubmitted gives two "
        "engagements, never two records.",
    )

    match_method = fields.Selection(
        selection=[
            ("deterministic", "Deterministic"),
            ("probabilistic", "Probabilistic (Confirmed)"),
            ("new", "Creation"),
        ],
        string="Matching Method",
        readonly=True,
        tracking=True,
    )
    matched_by = fields.Many2one(
        "res.users",
        string="Match Confirmed By",
        readonly=True,
        tracking=True,
    )
    matched_on = fields.Datetime(string="Confirmation Date", readonly=True, tracking=True)

    _matricule_institutionnel_unique = models.Constraint(
        "unique(matricule_institutionnel)",
        "This institutional registration number is already assigned to another person.",
    )
    # Un partenaire, une personne. hr.employee.work_contact_id peut etre
    # partage entre plusieurs employes (res.partner.employee_ids est un
    # One2many, et le coeur d'Odoo teste explicitement len(employee_ids) <= 1).
    # Sans cette contrainte, deux fiches personne pourraient pointer le meme
    # partenaire et l'ancrage d'identite cesserait d'etre un-par-humain.
    _partner_id_unique = models.Constraint(
        "unique(partner_id)",
        "This contact already carries a person record.",
    )
    # Une carte, une personne. Sans cela deux fiches pourraient porter le meme
    # numero et la caisse ne saurait pas qui debiter.
    _numero_carte_unique = models.Constraint(
        "unique(numero_carte)",
        "This RFID badge is already assigned to another person.",
    )

    @api.depends("matricule_institutionnel")
    def _compute_matricule_affiche(self):
        for person in self:
            person.matricule_affiche = strip_matricule_checksum(
                person.matricule_institutionnel,
            )

    def _search_matricule_affiche(self, operator, value):
        """Rend la forme courte cherchable, alors que la base stocke la longue.

        Indispensable : l'utilisateur voit HIS-AAAA-NNNNNN et le tape tel quel.
        Sans cela sa recherche ne trouverait rien.

        Odoo 19 normalise `=` en `in` (et `!=` en `not in`), avec un OrderedSet
        en valeur, AVANT d'appeler cette methode : tester `operator == '='` ne
        s'y declencherait jamais. Verifie en instrumentant l'appel.
        """
        if operator in ("in", "not in"):
            # Une egalite par valeur : chaque forme courte doit retrouver la
            # valeur complete qui la prolonge d'un tiret et d'une cle.
            domain = (
                expression.OR([[("matricule_institutionnel", "=like", str(item) + "%")] for item in value])
                if value
                else [expression.FALSE_LEAF]
            )
            return domain if operator == "in" else ["!", *domain]
        return [("matricule_institutionnel", operator, value)]

    def _his_attribuer_matricule(self, sequence_date=None):
        """Emet le matricule d'une fiche qui n'en a pas encore.

        Le pendant de la regle ci-dessus : un candidat entre dans le
        referentiel sans numero, et le recoit au moment ou l'institution
        s'engage reellement — l'encaissement des frais d'inscription, appele
        depuis his_admission.

        Idempotent : une fiche qui porte deja un matricule n'en change jamais.
        Un matricule est a vie ; le reemettre serait pire que de ne pas en
        avoir.
        """
        sequence = self.env["ir.sequence"].sudo()
        for person in self:
            if person.matricule_institutionnel:
                continue
            base = sequence.next_by_code(
                MATRICULE_SEQUENCE_CODE,
                sequence_date=fields.Date.to_date(sequence_date) or fields.Date.context_today(self),
            )
            if not base:
                raise ValidationError(
                    _("Sequence %s not found: cannot issue a registration number.", MATRICULE_SEQUENCE_CODE)
                )
            person.sudo().matricule_institutionnel = "%s-%s" % (
                base,
                _compute_matricule_checksum(base[-6:]),
            )

    @api.model_create_multi
    def create(self, vals_list):
        # Le droit de creer une fiche est celui de his.person (gestionnaire des
        # personnes), pas celui de creer n'importe quel contact : une fois ce
        # droit verifie, la fiche et son contact delegue sont crees en sudo (le
        # createur reste l'utilisateur). Verifie AVANT la sequence, sinon chaque
        # refus brule un matricule (recette 2026-10-17, P-04 et P-23).
        self.check_access("create")
        for vals in vals_list:
            self._his_check_partner_vals(vals)
            if vals.get("partner_id") and not self.env.su:
                # Le contact d'un compte (un administrateur...) ne devient pas une fiche personne.
                partner = self.env["res.partner"].browse(vals["partner_id"])
                partner.check_access("write")
                if partner.sudo().with_context(active_test=False).user_ids:
                    raise AccessError(_("The contact of a user account cannot become a person record."))
        self._his_check_matricule_issued(vals_list)
        self._his_check_duplicates(vals_list)
        sequence = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            # UN CANDIDAT N'EST PAS ENCORE QUELQU'UN DE L'INSTITUTION.
            #
            # Le matricule est un identifiant a vie, tire d'une sequence qui ne
            # se recycle jamais — supprimer une fiche ne « libere » pas son
            # numero, c'est ecrit plus haut dans ce fichier. L'emettre au
            # premier contact revenait donc a en bruler un par candidature :
            # sur les chiffres reels du CRM, 954 opportunites perdues sur
            # 1558, soit six numeros sur dix distribues a des gens qui ne
            # seront jamais etudiants. Deux fiches de recette portaient deja un
            # matricule alors que leur candidature etait perdue.
            #
            # Le candidat existe donc dans le referentiel — il faut bien un
            # dossier pour instruire son admission — mais SANS numero. Il le
            # recoit a l'encaissement des frais d'inscription, via
            # _his_attribuer_matricule. Voir hypothese A1.
            if vals.get("type_personne") == "candidat" and not vals.get("matricule_institutionnel"):
                vals.pop("matricule_sequence_date", None)
                vals["matricule_institutionnel"] = False  # dit ici : un defaut personnel n'en pose pas un
                continue
            # Cle de service, jamais un champ : elle ne sert qu'a choisir la
            # plage annuelle de la sequence (embauche antidatee ou future).
            sequence_date = vals.pop("matricule_sequence_date", None)
            if vals.get("matricule_institutionnel"):
                # Valeur pre-existante (reprise RH, import Sheets). On ne la
                # reformate pas et on ne recalcule pas sa cle : une valeur
                # anterieure a ce module peut ne pas en avoir. Elle est
                # stockee telle quelle ; seule la contrainte d'unicite
                # s'applique. C'est a l'import de signaler ce qui est malforme.
                continue
            sequence_date = fields.Date.to_date(sequence_date) or fields.Date.context_today(self)
            base = sequence.next_by_code(MATRICULE_SEQUENCE_CODE, sequence_date=sequence_date)
            if not base:
                # Sequence absente : installation cassee. Mieux vaut refuser la
                # creation que poser une fiche sans matricule ou avec un
                # matricule fabrique ailleurs.
                raise ValidationError(
                    _("Sequence %s not found: cannot issue a registration number.", MATRICULE_SEQUENCE_CODE)
                )
            vals["matricule_institutionnel"] = "%s-%s" % (
                base,
                _compute_matricule_checksum(base[-6:]),
            )
        people = super(HisPerson, self.sudo()).create(vals_list).sudo(self.env.su)
        # Marque le partenaire cree par delegation. Ne bloque rien : c'est ce
        # qui permettra plus tard aux Ventes et aux Achats d'ecarter les
        # etudiants de leurs selecteurs de contacts par defaut.
        category = self.env.ref(
            "his_person_core.categ_partner_identite",
            raise_if_not_found=False,
        )
        if category:
            people.partner_id.sudo().write({"category_id": [(4, category.id)]})
        return people

    def _his_check_matricule_issued(self, vals_list):
        """Un matricule s'emet ; seuls les imports et les ponts (en sudo) reprennent une valeur existante."""
        if not self.env.su and any(vals.get("matricule_institutionnel") for vals in vals_list):
            raise AccessError(_("A registration number is issued by the system, not typed."))

    def _his_check_duplicates(self, vals_list):
        """Une saisie manuelle qui ressemble a une fiche existante est arretee.

        Deux fiches pour la meme personne, ce sont deux matricules et deux
        portefeuilles (recette P-12). Le README veut un humain pour confirmer un
        rapprochement : on lui montre la fiche trouvee ; s'il s'agit vraiment
        d'un homonyme, il coche « Confirmed New Person ». Un appelant qui a deja
        rapproche (match_method pose : imports, assistant InSite) a eu son
        passage par _find_or_flag_match.
        """
        for vals in vals_list:
            if vals.get("source_system", "manual") != "manual" or vals.get("matricule_institutionnel"):
                continue
            if vals.get("his_confirmed_new") or vals.get("match_method"):
                continue
            match = self.sudo()._find_or_flag_match(vals, types=None)
            existing = match["person"]
            if existing:
                raise UserError(
                    _(
                        "%(name)s looks like %(existing)s (%(matricule)s), already in the register. Open that "
                        "record; if this really is somebody else, tick “Confirmed New Person” and save again.",
                        name=vals.get("name") or "",
                        existing=existing.display_name,
                        matricule=existing.matricule_institutionnel or _("no registration number yet"),
                    )
                )

    def write(self, vals):
        # readonly=True bloque l'UI mais pas un write() serveur ni un import.
        # La regle « un matricule n'est jamais reemis » doit tenir cote
        # serveur, sinon ce n'est pas une regle.
        if "matricule_institutionnel" in vals:
            for person in self:
                if (
                    person.matricule_institutionnel
                    and vals["matricule_institutionnel"] != person.matricule_institutionnel
                ):
                    raise ValidationError(
                        _("The institutional registration number of %s cannot be changed.", person.display_name)
                    )
                if not person.matricule_institutionnel:
                    self._his_check_matricule_issued([vals])
        if not self.env.su:
            if "partner_id" in vals:
                raise AccessError(_("The contact of a person record cannot be changed."))
            self._his_check_partner_vals(vals)
            if "email" in vals and self.sudo().partner_id.with_context(active_test=False).user_ids.filtered(
                lambda u: not u.share
            ):
                # Le courriel d'un compte sert a reinitialiser son mot de passe.
                raise AccessError(_("The email of a person who has a staff account is changed on the account."))
        partner_vals = self._his_pop_partner_vals(vals)
        if partner_vals:
            # Meme raison qu'a la creation : qui peut modifier la fiche peut
            # modifier son contact, sans droit general sur les contacts.
            self.check_access("write")
            self.partner_id.sudo().write(partner_vals)
        return super().write(vals) if vals else True

    def _his_check_partner_vals(self, vals):
        if self.env.su:
            return
        refused = sorted(
            name
            for name in vals
            if name in self._fields and self._fields[name].inherited and name not in PARTNER_FIELDS_VIA_PERSON
        )
        if refused:
            raise AccessError(
                _("These contact fields are changed on the contact, not on the person record: %s", ", ".join(refused))
            )

    def _his_pop_partner_vals(self, vals):
        """Retire de vals les champs portes par le contact delegue."""
        return {
            name: vals.pop(name)
            for name in list(vals)
            if name != "partner_id" and name in self._fields and self._fields[name].inherited
        }

    # --- Rapprochement (matching) -------------------------------------------
    #
    # Volontairement porte par his.person et non par l'adaptateur Google
    # Sheets : un second adaptateur (Uniflow) doit appeler exactement le meme
    # algorithme sans dependre du premier. Un algorithme duplique derive, et
    # deux fiches pour la meme personne, c'est deux portefeuilles.

    # Poids du score probabiliste. Somme = 1.0.
    MATCH_WEIGHTS = {"nom": 0.40, "email": 0.35, "telephone": 0.25}
    # Au-dessus : candidat propose a un humain. Jamais de lien automatique.
    MATCH_THRESHOLD = 0.75

    @api.model
    def _score_candidate(self, candidate_vals, person):
        """Score de similarite [0.0, 1.0] entre une ligne source et une fiche."""
        scores = {}

        left = normalize_text(candidate_vals.get("name"))
        right = normalize_text(person.name)
        if left and right and left == right:
            scores["nom"] = 1.0
        elif left and right:
            # Recouvrement de tokens : « Ali Ben Salah » vs « Ben Salah Ali »
            # est la meme personne dans une source qui inverse nom et prenom.
            left_tokens, right_tokens = set(left.split()), set(right.split())
            union = left_tokens | right_tokens
            scores["nom"] = len(left_tokens & right_tokens) / len(union) if union else 0.0
        else:
            scores["nom"] = 0.0
        # Le nom arabe, quand les deux cotes l'ont, ne peut que confirmer.
        arabe_left = (candidate_vals.get("nom_arabe") or "").strip()
        if arabe_left and person.nom_arabe and arabe_left == person.nom_arabe.strip():
            scores["nom"] = 1.0

        candidate_emails = {
            (candidate_vals.get(field) or "").strip().lower() for field in ("email", "email_personnel")
        } - {""}
        person_emails = {(value or "").strip().lower() for value in (person.email, person.email_personnel)} - {""}
        scores["email"] = 1.0 if candidate_emails & person_emails else 0.0

        # Comparaison sur les 8 derniers chiffres : indicatif pays et
        # espaces varient d'une source a l'autre pour le meme numero.
        candidate_phone = re.sub(r"\D", "", candidate_vals.get("phone") or "")[-8:]
        person_phone = re.sub(r"\D", "", person.phone or "")[-8:]
        scores["telephone"] = 1.0 if candidate_phone and candidate_phone == person_phone else 0.0

        return sum(scores[key] * weight for key, weight in self.MATCH_WEIGHTS.items())

    @api.model
    def _find_or_flag_match(self, candidate_vals, types=("etudiant", "candidat")):  # noqa: C901 - matcheur d'identite, complexite metier suivie (annexe structure de l'audit)
        """Rapproche une ligne source d'une fiche existante, sans jamais fusionner.

        Retourne un dict :
          - `person`  : la fiche trouvee, ou None
          - `method`  : 'deterministic' | 'probabilistic' | 'new'
          - `score`   : 0.0 a 1.0
          - `conflict`: message bloquant, ou False

        'probabilistic' ne signifie PAS « rapproche » : cela signifie « a faire
        confirmer par un humain ». L'appelant ne doit rien lier tant que la
        confirmation n'est pas explicite.
        """
        matricule = (candidate_vals.get("matricule_institutionnel") or "").strip()
        if matricule:
            existing = self.with_context(active_test=False).search(
                [("matricule_institutionnel", "=", matricule)],
                limit=1,
            )
            # Chercher dans his.person suffit a couvrir aussi les employes :
            # his_hr_base miroite tout matricule d'employe dans une fiche
            # his.person. Il n'y a pas de matricule vivant hors de cette table.
            if not existing:
                return {"person": None, "method": "deterministic", "score": 1.0, "conflict": False}
            if types and existing.type_personne not in types:
                return {
                    "person": existing,
                    "method": "deterministic",
                    "score": 1.0,
                    "conflict": _(
                        "Registration number %(matricule)s already exists and belongs to a "
                        'person of type "%(type)s", which is incompatible with this source. Row '
                        "rejected: to be resolved by hand, no automatic merge.",
                        matricule=matricule,
                        type=existing.type_personne,
                    ),
                }
            return {"person": existing, "method": "deterministic", "score": 1.0, "conflict": False}

        # Second cle deterministe : la reference source. Rejouer un import a
        # l'identique doit retomber sur la meme fiche, pas en proposer un
        # rapprochement. Generique a tout adaptateur, d'ou sa place ici.
        external_ref = (candidate_vals.get("external_ref") or "").strip()
        source_system = candidate_vals.get("source_system")
        if external_ref and source_system:
            existing = self.with_context(active_test=False).search(
                [
                    ("external_ref", "=", external_ref),
                    ("source_system", "=", source_system),
                ],
                limit=1,
            )
            if existing:
                return {
                    "person": existing,
                    "method": "deterministic",
                    "score": 1.0,
                    "conflict": False,
                }

        # Ne scorer que des candidats plausibles. Scorer toutes les fiches en
        # Python coutait une passe complete par ligne importee : tenable a
        # trois fiches, pas a plusieurs milliers d'etudiants.
        #
        # Un candidat retenu par le seuil doit forcement partager au moins un
        # email, un telephone ou un mot du nom — aucun sous-ensemble de poids
        # ne franchit 0,75 sans cela. Preselectionner sur ces trois criteres ne
        # peut donc pas ecarter une correspondance que le score aurait retenue.
        #
        # ponytail: filtre exact, sans index trigramme. Si les fautes de frappe
        # dans les noms deviennent un probleme, activer pg_trgm et passer a une
        # preselection par similarite.
        criteria = []
        for value in (candidate_vals.get("email"), candidate_vals.get("email_personnel")):
            if value and value.strip():
                criteria += [("email", "=ilike", value.strip()), ("email_personnel", "=ilike", value.strip())]
        phone = re.sub(r"\D", "", candidate_vals.get("phone") or "")[-8:]
        if phone:
            criteria.append(("phone", "like", phone))
        for token in set(normalize_text(candidate_vals.get("name")).split()):
            if len(token) > 2:
                criteria.append(("name", "ilike", token))
        if not criteria:
            return {"person": None, "method": "new", "score": 0.0, "conflict": False}

        domain = ["|"] * (len(criteria) - 1) + criteria
        if types:
            domain = [("type_personne", "in", list(types)), *domain]

        best, best_score = None, 0.0
        for person in self.with_context(active_test=False).search(domain):
            score = self._score_candidate(candidate_vals, person)
            if score > best_score:
                best, best_score = person, score
        if best is not None and best_score >= self.MATCH_THRESHOLD:
            return {
                "person": best,
                "method": "probabilistic",
                "score": best_score,
                "conflict": False,
            }
        return {"person": None, "method": "new", "score": best_score, "conflict": False}

    def action_confirm_probabilistic_match(self):
        """Trace qui a confirme un rapprochement probabiliste, et quand."""
        for person in self:
            person.sudo().write(
                {
                    "match_method": "probabilistic",
                    "matched_by": self.env.user.id,
                    "matched_on": fields.Datetime.now(),
                }
            )
            person.message_post(
                body=_("Probabilistic match confirmed by %s.", self.env.user.display_name),
            )
