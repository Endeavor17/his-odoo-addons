from odoo import fields, models

# role -> (champ de la societe, groupe de repli)
_ROLES = {
    "admin": ("his_hr_admin_user_id", "his_hr_dossier.group_hr_admin"),
    "head": ("his_hr_head_user_id", "his_hr_dossier.group_hr_head"),
    "it": ("his_hr_it_user_id", "his_hr_dossier.group_hr_it"),
    "payroll": ("his_hr_payroll_user_id", "his_hr_dossier.group_hr_payroll"),
    "training": ("his_hr_training_user_id", "his_hr_dossier.group_hr_training"),
    "attendance": ("his_hr_attendance_user_id", "his_hr_dossier.group_hr_attendance"),
    "talent": ("his_hr_talent_user_id", "his_hr_dossier.group_hr_talent"),
    "director": ("his_hr_director_user_id", "his_hr_dossier.group_hr_director"),
}


class ResCompany(models.Model):
    _inherit = "res.company"

    his_hr_admin_user_id = fields.Many2one("res.users", string="HR Administration Contact")
    his_hr_head_user_id = fields.Many2one("res.users", string="HR Manager Contact")
    his_hr_it_user_id = fields.Many2one("res.users", string="IT Provisioning Contact")
    his_hr_payroll_user_id = fields.Many2one("res.users", string="HR Payroll Contact")
    his_hr_training_user_id = fields.Many2one("res.users", string="HR Training Contact")
    his_hr_attendance_user_id = fields.Many2one("res.users", string="Attendance Officer Contact")
    his_hr_talent_user_id = fields.Many2one("res.users", string="Talent Acquisition Contact")
    his_hr_director_user_id = fields.Many2one("res.users", string="Executive Director (HR) Contact")
    his_hr_announcement_channel_id = fields.Many2one(
        "discuss.channel",
        string="HR Announcements Channel",
        help="Channel where HR posts announcements, shown on everyone's My Space, and where newcomers are announced "
        "with their photo before their induction. Empty: no announcement.",
    )

    def _his_hr_user(self, role):
        """Qui recoit les taches d'un role RH : la personne choisie dans les
        reglages, sinon le premier membre actif du groupe, sinon l'administrateur.
        Une activite doit toujours avoir un destinataire : mieux vaut
        l'administrateur qu'une tache perdue."""
        self.ensure_one()
        field, group_xmlid = _ROLES[role]
        user = self.sudo()[field]
        if user and user.active:
            return user
        members = self.env.ref(group_xmlid).sudo().all_user_ids.filtered("active").sorted("id")
        return members[:1] or self.env.ref("base.user_admin")
