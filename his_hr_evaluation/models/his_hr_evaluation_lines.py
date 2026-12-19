from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .common import HEAD, RATINGS, _his_guard, _his_is_hr_on, _is_evaluator, _is_own


def _state(rec):
    return rec.sudo().evaluation_id.state


def _evaluator_in_manager(rec):
    return _is_evaluator(rec.env, rec.sudo().evaluation_id) and _state(rec) == "manager"


def _head_in_validation(rec):
    ev = rec.sudo().evaluation_id
    return rec.env.user.has_group(HEAD) and not _is_own(rec.env, ev) and ev.state == "validation"


def _refuse_unless(records, test):
    if records.env.su:
        return
    for rec in records:
        if not test(rec):
            raise AccessError(records.env._("This part of the annual evaluation is not yours to change at this step."))


class HisHrEvaluationCriterion(models.Model):
    """Les criteres notes chaque annee ; la RH tient la liste."""

    _name = "his.hr.evaluation.criterion"
    _description = "Evaluation Criterion"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    description = fields.Text(translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    managers_only = fields.Boolean(
        string="Managers Only", help="Added only for employees who manage at least one person."
    )


class HisHrEvaluationLine(models.Model):
    """Un critere de l'evaluation : la colonne de la salariee, puis celle du responsable."""

    _name = "his.hr.evaluation.line"
    _description = "Evaluation Criterion Line"
    _order = "sequence, id"

    evaluation_id = fields.Many2one("his.hr.evaluation", required=True, index=True, ondelete="cascade")
    criterion_id = fields.Many2one("his.hr.evaluation.criterion", required=True, readonly=True, ondelete="restrict")
    # Le libelle suit le critere, dans la langue de qui lit.
    name = fields.Char(string="Criterion", related="criterion_id.name")
    sequence = fields.Integer(readonly=True)
    self_rating = fields.Selection(RATINGS, string="My Rating")
    self_comment = fields.Text(string="My Comment")
    manager_rating = fields.Selection(RATINGS, string="Manager's Rating")
    manager_comment = fields.Text(string="Manager's Comment")

    def _his_allowed(self):
        ev = self.sudo().evaluation_id
        if _is_own(self.env, ev) and ev.state == "self":
            return {"self_rating", "self_comment"}
        if _evaluator_in_manager(self):
            return {"manager_rating", "manager_comment"}
        return set()

    @api.model_create_multi
    def create(self, vals_list):
        # Les criteres sont poses au lancement, en sudo.
        if not self.env.su:
            raise AccessError(self.env._("The criteria are set when the campaign is launched."))
        return super().create(vals_list)

    def write(self, vals):
        _his_guard(self, vals, lambda rec: rec._his_allowed())
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_never_by_hand(self):
        _refuse_unless(self, lambda rec: False)


class HisHrEvaluationObjective(models.Model):
    """Objectifs : ceux de l'an dernier, notes ; ceux de l'an prochain, fixes par le responsable."""

    _name = "his.hr.evaluation.objective"
    _description = "Evaluation Objective"
    _order = "kind desc, id"

    evaluation_id = fields.Many2one("his.hr.evaluation", required=True, index=True, ondelete="cascade")
    kind = fields.Selection(
        [("review", "Last Year's Objective"), ("next", "Next Year's Objective")], required=True, default="next"
    )
    name = fields.Char(string="Objective", required=True)
    measure = fields.Char(string="Measure of Success")
    self_rating = fields.Selection(RATINGS, string="My Rating")
    manager_rating = fields.Selection(RATINGS, string="Manager's Rating")
    comment = fields.Text(string="Manager's Comment")

    def _his_allowed(self):
        ev = self.sudo().evaluation_id
        if self.kind == "review":
            if _is_own(self.env, ev) and ev.state == "self":
                return {"self_rating"}
            if _evaluator_in_manager(self):
                return {"manager_rating", "comment"}
        elif _evaluator_in_manager(self):
            return {"name", "measure", "comment"}
        return set()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Le responsable fixe les objectifs de l'an prochain ; ceux de l'an dernier viennent du lancement.
        _refuse_unless(records, lambda rec: rec.kind == "next" and _evaluator_in_manager(rec))
        return records

    def write(self, vals):
        _his_guard(self, vals, lambda rec: rec._his_allowed())
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_next_by_evaluator(self):
        _refuse_unless(self, lambda rec: rec.kind == "next" and _evaluator_in_manager(rec))


class HisHrEvaluationRecommendation(models.Model):
    """Recommandation du responsable ; la RH la retient ou non ; retenue, elle devient
    une action de developpement."""

    _name = "his.hr.evaluation.recommendation"
    _description = "Evaluation Recommendation"
    _order = "id"

    evaluation_id = fields.Many2one("his.hr.evaluation", required=True, index=True, ondelete="cascade")
    kind = fields.Selection(
        [
            ("training", "Training"),
            ("coaching", "Coaching"),
            ("mentoring", "Mentoring"),
            ("mobility", "Mobility"),
            ("other", "Other"),
        ],
        required=True,
        default="training",
    )
    name = fields.Char(string="Description", required=True)
    theme_id = fields.Many2one("his.hr.training.theme", string="Training Theme")
    hr_status = fields.Selection([("kept", "Kept"), ("dropped", "Not Kept")], string="HR Decision")
    action_id = fields.Many2one("his.hr.development.action", string="Development Action", readonly=True)

    def _his_allowed(self):
        allowed = set()
        if _evaluator_in_manager(self):
            allowed |= {"kind", "name", "theme_id"}
        ev = self.sudo().evaluation_id
        if (_his_is_hr_on(self.env, ev) and ev.state == "hr") or _head_in_validation(self):
            allowed |= {"hr_status"}
        return allowed

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        _refuse_unless(records, _evaluator_in_manager)
        if not self.env.su and any(rec.hr_status or rec.action_id for rec in records):
            raise AccessError(self.env._("HR decides on a recommendation after the manager has sent it."))
        return records

    def write(self, vals):
        _his_guard(self, vals, lambda rec: rec._his_allowed())
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_by_evaluator(self):
        _refuse_unless(self, _evaluator_in_manager)

    @api.constrains("kind", "theme_id")
    def _check_theme(self):
        for rec in self:
            if rec.kind == "training" and not rec.theme_id:
                raise ValidationError(_("Choose the training theme of %s.", rec.name))
