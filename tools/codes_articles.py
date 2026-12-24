"""Pose les codes articles (BEV-0001) sur le seed du catalogue.

tools/seed/codes_articles.csv est le REGISTRE : un article garde son code pour toujours,
meme si le seed est regenere ou l'article retire des listes. Un article nouveau recoit le
numero suivant de sa famille ; au premier passage, l'ordre est alphabetique par famille.

Colonnes du registre : Code, Nom, Categorie (vide = celle du convertisseur),
Categorie_POS (onglet de caisse d'un article dont la famille n'en a pas), Ancien_Code.
Pour reclasser un article SANS changer son code, remplir Categorie : l'import refuse un
code dont la famille n'est pas celle de la categorie, il faut donc rester dans la famille.

tools/seed/hors_catalogue.csv : lignes des listes fournisseur a ne pas charger, et pourquoi.
Remplace_Par : le meme produit sous un autre nom ; l'import archive alors l'ancienne fiche.

    python3 tools/codes_articles.py          # apres tools/convertir_listes_seed.py
    python3 tools/codes_articles.py --test
"""

import argparse
import csv
import re
import unicodedata
from pathlib import Path

RACINE = Path(__file__).resolve().parent / "seed"
SEED = RACINE / "Seed_Catalogue_v2.csv"
REGISTRE = RACINE / "codes_articles.csv"
HORS_CATALOGUE = RACINE / "hors_catalogue.csv"
COLONNES = ["Code", "Nom", "Categorie", "Categorie_POS", "Ancien_Code"]

# Les memes prefixes que his_stock_mdm/data/product_category_data.xml : l'import refuse un ecart.
FAMILLES = {
    "Café/Biscuits & Gâteaux": "BIS",
    "Café/Boissons": "BEV",
    "Café/Bonbons": "CND",
    "Café/Café & Thé": "HOT",
    "Café/Chocolat": "CHO",
    "Café/Emballage": "PKG",
    "Café/Glaces": "ICE",
    "Café/Snacks": "SNK",
    "Copy/Articles Bureautique": "OFF",
    "Copy/Flexy": "CPY",
    "Ménage & Nettoyage": "CLN",
    "Restaurant/Alimentations": "GRO",
    "Restaurant/Viandes": "MEA",
    "Restaurant/Épices": "SPI",
}


def lire(chemin):
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def ecrire(chemin, colonnes, lignes):
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=colonnes, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(lignes)


def cle_tri(nom):
    sans_accent = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", sans_accent).strip(), nom


def coder(lignes, registre, exclus):
    """Renvoie (lignes du seed codees, registre complete). Ne renumerote jamais.

    exclus : {nom ecarte: nom de l'article qui le remplace, ou vide}.
    """
    connus = {r["Nom"]: r for r in registre}
    dernier = {}
    for r in registre:
        if r["Code"]:
            famille, numero = r["Code"].split("-")
            dernier[famille] = max(dernier.get(famille, 0), int(numero))

    gardees = [dict(ligne) for ligne in lignes if ligne["Nom"] not in exclus]
    inconnus = {n for n in exclus.values() if n} - {ligne["Nom"] for ligne in gardees}
    if inconnus:
        raise SystemExit("Remplace_Par inconnu du seed : %s" % ", ".join(sorted(inconnus)))
    for ligne in gardees:
        anciens = [n for n in ligne["Ancien_Noms"].split(" | ") if n]
        doublons = [nom for nom, garde in exclus.items() if garde == ligne["Nom"] and nom not in anciens]
        ligne["Ancien_Noms"] = " | ".join(anciens + doublons)
        entree = connus.get(ligne["Nom"])
        if entree is None:
            # Un article renomme (fusion) garde le code de son ancien nom.
            anciens = [n.strip() for n in ligne["Ancien_Noms"].split(" | ")]
            entree = next((connus[n] for n in anciens if n in connus), None)
            if entree is None:
                entree = {**dict.fromkeys(COLONNES, ""), "Ancien_Code": ligne["Reference"]}
                registre.append(entree)
            entree["Nom"] = ligne["Nom"]
            connus[ligne["Nom"]] = entree
        if entree["Categorie"] and entree["Categorie"] != ligne["Categorie_Suggeree"]:
            # Le Format n'est permis que sur certaines categories, lues avant le reclassement.
            ligne.update({"Categorie_Suggeree": entree["Categorie"], "Format": ""})
        ligne["Categorie_POS"] = entree["Categorie_POS"] or ligne["Categorie_POS"]

    for ligne in sorted(gardees, key=lambda ligne: cle_tri(ligne["Nom"])):
        entree, famille = connus[ligne["Nom"]], FAMILLES[ligne["Categorie_Suggeree"]]
        if not entree["Code"]:
            dernier[famille] = dernier.get(famille, 0) + 1
            entree["Code"] = f"{famille}-{dernier[famille]:04d}"
        elif not entree["Code"].startswith(famille + "-"):
            raise SystemExit(f"{ligne['Nom']} : code {entree['Code']} hors de sa famille {famille}")
        ligne["Reference"] = entree["Code"]
    return gardees, sorted(registre, key=lambda r: r["Code"])


def _autotest():
    def ligne(nom, categorie, **kw):
        return {
            "Nom": nom,
            "Categorie_Suggeree": categorie,
            "Format": "",
            "Reference": "",
            "Categorie_POS": "",
            "Ancien_Noms": "",
            **kw,
        }

    seed = [ligne("Thé", "Café/Boissons", Format="1L"), ligne("Zoo", "Café/Boissons"), ligne("eau", "Café/Boissons")]
    registre = [{"Code": "", "Nom": "Thé", "Categorie": "Café/Café & Thé", "Categorie_POS": "", "Ancien_Code": "X"}]
    codees, registre = coder(seed, registre, {"absent": ""})
    codes = {r["Nom"]: r["Reference"] for r in codees}
    assert codes == {"eau": "BEV-0001", "Zoo": "BEV-0002", "Thé": "HOT-0001"}, codes
    assert codees[0]["Format"] == "", "format retire au reclassement"
    # Nouvel article, article renomme, article exclu : rien n'est renumerote.
    suite = [ligne("Aaa", "Café/Boissons"), ligne("Zoo 2", "Café/Boissons", Ancien_Noms="Zoo"), seed[2]]
    codees, registre = coder(suite, registre, {"eau": "Zoo 2"})
    assert codees[1]["Ancien_Noms"] == "Zoo | eau", "le doublon devient un ancien nom"
    codes = {r["Nom"]: r["Reference"] for r in codees}
    assert codes == {"Aaa": "BEV-0003", "Zoo 2": "BEV-0002"}, codes
    assert {r["Code"] for r in registre} == {"BEV-0001", "BEV-0002", "BEV-0003", "HOT-0001"}, "un code reste reserve"
    print("autotest : OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="controles internes puis sortie")
    if parser.parse_args().test:
        _autotest()
        return
    lignes = lire(SEED)
    exclus = {r["Nom"]: r["Remplace_Par"] for r in lire(HORS_CATALOGUE)}
    codees, registre = coder(lignes, lire(REGISTRE) if REGISTRE.exists() else [], exclus)
    ecrire(SEED, list(lignes[0]), codees)
    ecrire(REGISTRE, COLONNES, registre)
    print("%d articles codes, %d lignes ecartees" % (len(codees), len(lignes) - len(codees)))


if __name__ == "__main__":
    main()
