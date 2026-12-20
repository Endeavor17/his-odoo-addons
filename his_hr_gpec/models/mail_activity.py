from odoo.addons.his_hr_space.models.mail_activity import HR_KINDS
from odoo.tools import LazyTranslate

_lt = LazyTranslate(__name__)

# Les taches de la GPEC vont dans « A traiter » (README de his_hr_space).
HR_KINDS["his.hr.gpec.sheet"] = _lt("GPEC")
HR_KINDS["his.hr.gpec.campaign"] = _lt("GPEC")
HR_KINDS["his.hr.gpec.action"] = _lt("GPEC")
HR_KINDS["his.hr.job.sheet"] = _lt("Job sheet")
