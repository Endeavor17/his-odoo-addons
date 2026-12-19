from odoo import api, fields, models
from odoo.tools import LazyTranslate

_lt = LazyTranslate(__name__)

# Les modeles RH dont les taches vont dans « A traiter », et leur libelle :
# on dit ce qu'il y a a faire, pas le nom technique du modele.
HR_KINDS = {
    "hr.leave": _lt("Time off"),
    "hr.leave.allocation": _lt("Allocation"),
    "his.hr.time.anomaly": _lt("Attendance"),
    "his.hr.overtime.request": _lt("Overtime"),
    "his.hr.overtime.week": _lt("Overtime week"),
    "his.hr.time.alert": _lt("Attendance alert"),
    "event.registration": _lt("Training"),
    "event.event": _lt("Training session"),
    "his.hr.mobility.request": _lt("Mobility"),
    "his.hr.qvp.campaign": _lt("Rate my team"),
    "his.hr.qvp.team.result": _lt("Team result"),
    "his.hr.retention.case": _lt("Retention"),
    "his.hr.turnover.report": _lt("Turnover"),
    "his.hr.development.action": _lt("Development plan"),
    "his.hr.training.need": _lt("Training need"),
    "his.hr.training.plan": _lt("Training plan"),
    "his.hr.document": _lt("HR document"),
    "his.hr.deadline": _lt("Deadline"),
    "his.hr.departure": _lt("Departure"),
    "his.hr.contract.review": _lt("Contract review"),
    "his.hr.cnas.reduction": _lt("CNAS reduction"),
    "his.hr.hiring": _lt("Hiring"),
    "hr.applicant": _lt("Recruitment"),
    "hr.job": _lt("Position"),
    "his.hr.job.request": _lt("Job request"),
    "hr.employee": _lt("Employee file"),
    "his.hr.pay.sheet": _lt("Payroll"),
}


class MailActivity(models.Model):
    _inherit = "mail.activity"

    his_hr_kind = fields.Char(string="Kind", compute="_compute_his_hr_kind")
    his_is_hr = fields.Boolean(compute="_compute_his_is_hr", search="_search_his_is_hr")

    @api.depends("res_model")
    def _compute_his_hr_kind(self):
        for act in self:
            kind = HR_KINDS.get(act.res_model)
            act.his_hr_kind = str(kind) if kind else act.sudo().res_model_id.name

    @api.depends("res_model")
    def _compute_his_is_hr(self):
        for act in self:
            act.his_is_hr = act.res_model in HR_KINDS

    def _search_his_is_hr(self, operator, value):
        if operator not in ("=", "!="):
            return NotImplemented
        inside = (operator == "=") == bool(value)
        return [("res_model", "in" if inside else "not in", list(HR_KINDS))]

    def action_his_open(self):
        """Ouvre l'ecran ou la tache se fait. La note d'equipe vit sur la campagne,
        que la responsable ne lit pas : sa liste de notes a la place."""
        self.ensure_one()
        if self.res_model == "his.hr.qvp.campaign":
            return self.env["ir.actions.act_window"]._for_xml_id("his_hr_qvp.action_his_qvp_rating")
        record = self.env[self.res_model].browse(self.res_id) if self.res_model else None
        if not record or not record.exists() or not record.has_access("read"):
            return self.action_open_document()
        return record.get_formview_action()
