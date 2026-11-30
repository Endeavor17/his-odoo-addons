"""Une embauche directe de recette : deux pieces exigees a l'embauche (une pour
tous, une pour les CDD seulement), un poste, la responsable d'equipe du socle."""

import base64
from datetime import timedelta

from odoo import fields
from odoo.addons.his_hr_dossier.tests.common import HisHrCase

# Octets minimaux reconnus par guess_mimetype
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
# Vrai PNG 1x1 : le champ Image le relit avec PIL
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


class HisHiringCase(HisHrCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.cdd = ref("his_hr_base.contract_type_dz_cdd")
        cls.cdi = ref("his_hr_base.contract_type_dz_cdi")
        Type = cls.env["his.hr.document.type"]
        cls.t_id = Type.create({"name": "ID card (hiring)", "stage": "hiring"})
        cls.t_cdd = Type.create(
            {"name": "Fixed-term form", "stage": "hiring", "contract_type_ids": [(6, 0, [cls.cdd.id])]}
        )
        cls.job = cls.env["hr.job"].create({"name": "Accountant (hiring test)"})
        cls.today = fields.Date.today()

    def _hiring_vals(self, **kw):
        vals = {
            "name": "Yasmine Recrue",
            "private_email": "yasmine@perso.test",
            "phone": "0550 11 22 33",
            "job_id": self.job.id,
            "manager_id": self.manager_emp.id,
            "contract_type_id": self.cdd.id,
            "start_date": self.today + timedelta(days=14),
            "contract_end_date": self.today + timedelta(days=380),
            "trial_end_date": self.today + timedelta(days=104),
            "wage": 80000,
        }
        vals.update(kw)
        return vals

    def _hiring(self, start=True, **kw):
        hiring = self.env["his.hr.hiring"].with_user(self.admin_user).create(self._hiring_vals(**kw))
        if start:
            hiring.action_start()
        return hiring

    def _send(self, hiring):
        self._complete(hiring)
        hiring.action_send_contract()
        return hiring.sudo().contract_ack_id

    def _sign(self, hiring):
        ack = self._send(hiring)
        assert ack._his_sign(hiring.name, "10.0.0.9")
        return hiring

    def _complete(self, hiring):
        """Toutes les pieces deposees et acceptees, la photo posee."""
        hiring.sudo().image_1920 = base64.b64encode(PNG)
        for doc in hiring.sudo().document_ids:
            doc.write({"file": base64.b64encode(PDF), "file_name": "x.pdf", "state": "uploaded"})
        hiring.sudo().document_ids.action_accept()
        return hiring
