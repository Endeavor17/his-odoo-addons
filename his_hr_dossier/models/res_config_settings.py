from odoo import _, api, fields, models
from odoo.tools import clean_context


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    his_hr_admin_user_id = fields.Many2one(related="company_id.his_hr_admin_user_id", readonly=False)
    his_hr_head_user_id = fields.Many2one(related="company_id.his_hr_head_user_id", readonly=False)
    his_hr_it_user_id = fields.Many2one(related="company_id.his_hr_it_user_id", readonly=False)
    his_hr_payroll_user_id = fields.Many2one(related="company_id.his_hr_payroll_user_id", readonly=False)
    his_hr_training_user_id = fields.Many2one(related="company_id.his_hr_training_user_id", readonly=False)
    his_hr_attendance_user_id = fields.Many2one(related="company_id.his_hr_attendance_user_id", readonly=False)
    his_hr_talent_user_id = fields.Many2one(related="company_id.his_hr_talent_user_id", readonly=False)
    his_hr_director_user_id = fields.Many2one(related="company_id.his_hr_director_user_id", readonly=False)
    his_hr_announcement_channel_id = fields.Many2one(
        related="company_id.his_hr_announcement_channel_id", readonly=False
    )

    his_hr_deadline_alert_days = fields.Integer(
        string="Alert (days before)", config_parameter="his_hr.deadline_alert_days", default=30
    )
    his_hr_deadline_reminder_days = fields.Integer(
        string="Reminder (days before)", config_parameter="his_hr.deadline_reminder_days", default=15
    )
    his_hr_deadline_escalation_days = fields.Integer(
        string="Escalation (days before)", config_parameter="his_hr.deadline_escalation_days", default=7
    )
    his_hr_ack_expiry_days = fields.Integer(
        string="Personal link validity (days)", config_parameter="his_hr.ack_expiry_days", default=30
    )
    his_hr_cnas_filing_days = fields.Integer(
        string="CNAS reduction filing (days)", config_parameter="his_hr.cnas_filing_days", default=10
    )
    his_hr_cnas_reminder_days = fields.Integer(
        string="CNAS decision reminder (days)", config_parameter="his_hr.cnas_reminder_days", default=15
    )
    his_hr_cnas_exit_days = fields.Integer(
        string="CNAS exit declaration (days)", config_parameter="his_hr.cnas_exit_days", default=10
    )
    his_hr_asset_reminder_days = fields.Integer(
        string="Asset return reminder (days)", config_parameter="his_hr.asset_reminder_days", default=3
    )
    his_hr_hiring_reminder_days = fields.Integer(
        string="Hiring documents reminder (days)", config_parameter="his_hr.hiring_reminder_days", default=3
    )
    his_hr_hiring_escalation_days = fields.Integer(
        string="Hiring documents escalation (days)", config_parameter="his_hr.hiring_escalation_days", default=6
    )
    his_hr_upload_max_mb = fields.Integer(
        string="Largest uploaded file (MB)", config_parameter="his_hr.upload_max_mb", default=10
    )
    his_hr_medical_visit_days = fields.Integer(
        string="Hiring medical visit (days after start)", config_parameter="his_hr.medical_visit_days", default=30
    )
    his_hr_cohort_list_days = fields.Integer(
        string="Participant list to the HR Manager (days before)",
        config_parameter="his_hr.cohort_list_days",
        default=10,
    )
    his_hr_cohort_objection_days = fields.Integer(
        string="Objections until (days before)", config_parameter="his_hr.cohort_objection_days", default=5
    )
    his_hr_cohort_welcome_days = fields.Integer(
        string="Invitations and announcement (days before)", config_parameter="his_hr.cohort_welcome_days", default=7
    )
    his_hr_followup_months = fields.Char(
        string="Follow-up surveys (months after start)", config_parameter="his_hr.followup_months", default="1,3,6"
    )

    # --- Reglages RH par l'administration RH, sans etre administrateur ---------------
    # Le coeur reserve l'enregistrement aux administrateurs. L'administration RH ne
    # change que les valeurs his_hr_* : tout le reste est ignore, et l'enregistrement
    # passe par un super-utilisateur qui reprend les valeurs courantes ailleurs.

    def _his_hr_settings_only(self):
        return not self.env.su and not self.env.is_admin() and self.env.user.has_group("his_hr_dossier.group_hr_admin")

    def _compute_display_name(self):
        # Le coeur cherche une fenetre d'action, lisible par les seuls administrateurs.
        if self._his_hr_settings_only():
            self.display_name = _("HR Files Settings")
            return
        super()._compute_display_name()

    @api.model
    def _his_hr_values(self, vals):
        return {key: value for key, value in vals.items() if key.startswith("his_hr_")}

    def _has_field_access(self, field, operation):
        # Ni lecture ni ecriture hors his_hr_* : les autres reglages portent des cles d'API.
        if field.name.startswith("his_hr_") or field.name in ("id", "display_name"):
            return super()._has_field_access(field, operation)
        return not self._his_hr_settings_only() and super()._has_field_access(field, operation)

    @api.model
    def default_get(self, fields):
        if not self._his_hr_settings_only():
            return super().default_get(fields)
        # D'autres modules ajoutent leurs cles sans regarder la liste demandee.
        res = super().default_get([name for name in fields if name.startswith("his_hr_")])
        return self._his_hr_values(res)

    @api.model_create_multi
    def create(self, vals_list):
        if self._his_hr_settings_only():
            # La societe lue hors sudo : celles de l'utilisateur seulement (le contexte peut en nommer d'autres).
            company = self.env.company
            vals_list = [dict(self._his_hr_values(vals), company_id=company.id) for vals in vals_list]
            # Sans les cles default_* du contexte : en super-utilisateur, elles ecriraient la societe.
            settings = self.sudo().with_context(clean_context(self.env.context))
            return super(ResConfigSettings, settings).create(vals_list).with_env(self.env)
        return super().create(vals_list)

    def write(self, vals):
        if self._his_hr_settings_only():
            return super(ResConfigSettings, self.sudo()).write(self._his_hr_values(vals))
        return super().write(vals)

    def execute(self):
        if self._his_hr_settings_only():
            return super(ResConfigSettings, self.sudo()).execute()
        return super().execute()
