def post_init_hook(env):
    """The main company is HIS (values of HR's forms), unless an admin already chose its code. HTC and IRA are
    set by hand (README): the hook never guesses which company is which."""
    company = env.ref("base.main_company")
    if company.his_doc_code or env["res.company"].search_count([("his_doc_code", "=", "HIS")]):
        return
    company.write(
        {
            "his_doc_code": "HIS",
            "his_doc_legal_name": company.his_doc_legal_name or "SARL HIGHER INSTITUTE OF SCIENCES",
            "his_doc_address": company.his_doc_address or "114 Route Bordj El Bahri, Bordj El Kiffan – Alger",
            "his_doc_employer_number": company.his_doc_employer_number or "16 447 822 51",
        }
    )
