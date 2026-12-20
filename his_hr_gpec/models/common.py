"""Valeurs et groupes partages par les modeles de la GPEC."""

from odoo.addons.his_hr_evaluation.models.common import RATINGS, _his_guard  # noqa: F401

TALENT = "his_hr_dossier.group_hr_talent"
HEAD = "his_hr_dossier.group_hr_head"
DIRECTOR = "his_hr_dossier.group_hr_director"
TEAM_MANAGER = "his_hr_dossier.group_hr_team_manager"
HR_READ = f"{TALENT},{DIRECTOR}"

POTENTIALS = [("low", "Low"), ("medium", "Medium"), ("high", "High")]

ACTION_KINDS = [
    ("training", "Training"),
    ("coaching", "Coaching"),
    ("mentoring", "Mentoring"),
    ("mobility", "Internal Mobility"),
    ("financial", "Financial Incentive"),
    ("recognition", "Recognition"),
    ("non_renewal", "Contract Non-Renewal"),
    ("other", "Other"),
]
# Les sortes que le responsable lit (spec 7) ; prime et non-renouvellement restent RH + Directeur.
ACTION_KINDS_DEV = ("training", "coaching", "mentoring", "mobility", "other")
DECISION_KINDS = [
    ("recruitment", "Recruitment"),
    ("training", "Training"),
    ("mobility", "Mobility"),
    ("coaching", "Coaching"),
    ("reorganisation", "Reorganisation"),
    ("other", "Other"),
]
SHEET_STATES = [
    ("prepare", "Preparation"),
    ("calibration", "Calibration"),
    ("validation", "Validation"),
    ("decision", "Director's Decision"),
    ("done", "Done"),
]
SHEET_KINDS = [
    ("department", "Department"),
    ("management", "Management"),
    ("hr", "HR Team"),
    ("none", "No Department"),
]
# Colonnes du tableau GPEC, par xmlid de categorie (spec 6.5).
CATEGORY_COLUMNS = {
    "category_star": "cat_star",
    "category_high_potential": "cat_high_potential",
    "category_solid": "cat_solid",
    "category_to_develop": "cat_to_develop",
    "category_at_risk": "cat_at_risk",
}


def _param_int(env, key, default):
    try:
        return int(env["ir.config_parameter"].sudo().get_param(key, default))
    except (TypeError, ValueError):
        return default
