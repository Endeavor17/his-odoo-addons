from odoo import fields, models

PAY_FILE_GROUPS = "his_hr_academic.group_acad_hr,his_hr_academic.group_acad_finance"


class ResCompany(models.Model):
    _inherit = "res.company"

    # Bloc "institution" des contrats d'enseignement (HR-04/05/06), en arabe comme les contrats.
    his_name_ar = fields.Char(string="Name (Arabic)")
    his_address_ar = fields.Char(string="Address (Arabic)")
    his_accreditation_number = fields.Char(string="Accreditation Number")
    his_accreditation_date = fields.Date(string="Accreditation Date")

    # Regles de paie que la RH n'a pas encore tranchees : des reglages, jamais du code (PR 6).
    his_acad_absence_hours = fields.Float(
        string="Hours Deducted per Absence",
        default=1.5,
        help="Each teacher absence counted by the Registrar deducts this many hours at the line's rate.",
    )
    his_acad_short_progress = fields.Selection(
        [("hold", "Hold for review"), ("pro_rata", "Pay pro rata")],
        string="Progress under 100 %",
        # The real HR-04 (2026-12-14): an unfinished contract is deducted "on a pro rata basis".
        default="pro_rata",
        required=True,
        help="Hold: the line waits for Faculty Affairs. Pro rata: hours due = planned hours x progress "
        "(the HIS contract deducts unfinished work on a pro rata basis).",
    )
    # Piece du dossier de paie : lisible des seules Affaires professorales et Finances (res.company
    # est lisible de tous les employes, portail compris).
    his_acad_moustachir_agreement = fields.Binary(
        string="Moustachir Agreement", attachment=True, groups=PAY_FILE_GROUPS
    )
    his_acad_moustachir_agreement_filename = fields.Char(
        string="Moustachir Agreement File Name", groups=PAY_FILE_GROUPS
    )
