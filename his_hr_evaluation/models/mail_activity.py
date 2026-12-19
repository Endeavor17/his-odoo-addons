from odoo.addons.his_hr_space.models.mail_activity import HR_KINDS
from odoo.tools import LazyTranslate

_lt = LazyTranslate(__name__)

# Les taches de l'evaluation vont dans « A traiter » (README de his_hr_space).
HR_KINDS["his.hr.evaluation"] = _lt("Annual evaluation")
