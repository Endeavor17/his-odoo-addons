"""Mon espace, carte « A venir » : les echeances de l'evaluation, lues avec les droits
de la personne (son auto-evaluation, ou l'evaluation qu'elle doit rendre)."""

from odoo.tests import tagged

from .common import HisEvaluationCase


@tagged("post_install", "-at_install")
class TestSpaceItems(HisEvaluationCase):
    def _upcoming(self, user):
        self.env.invalidate_all()
        return str(self.env["his.hr.space"].with_user(user).create({}).upcoming_html or "")

    def test_self_assessment_deadline_to_the_employee(self):
        self._evaluation("self")
        self.assertIn("Self-assessment", self._upcoming(self.employee_user))
        self.assertNotIn("Sara Salariee", self._upcoming(self.manager_user))

    def test_evaluator_deadline_to_the_evaluator(self):
        self._evaluation("manager", evaluator=self.manager_user)
        self.assertIn("Sara Salariee", self._upcoming(self.manager_user))
        # l'etape du responsable n'est pas montree a la salariee
        self.assertNotIn("Self-assessment", self._upcoming(self.employee_user))
        self.assertNotIn("Evaluation", self._upcoming(self.employee_user))
