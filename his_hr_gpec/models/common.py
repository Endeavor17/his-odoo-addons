"""Valeurs et groupes partages par les modeles de la GPEC."""

from odoo.addons.his_hr_evaluation.models.common import RATINGS, _his_guard  # noqa: F401

TALENT = "his_hr_dossier.group_hr_talent"
HEAD = "his_hr_dossier.group_hr_head"
DIRECTOR = "his_hr_dossier.group_hr_director"
TEAM_MANAGER = "his_hr_dossier.group_hr_team_manager"
HR_READ = f"{TALENT},{DIRECTOR}"

POTENTIALS = [("low", "Low"), ("medium", "Medium"), ("high", "High")]
