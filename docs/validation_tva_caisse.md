# Validation des règles fiscales des caisses (TVA)

| | |
|---|---|
| **Objet** | Faire valider par l'équipe métier et le comptable les règles de TVA appliquées par Odoo aux ventes en caisse |
| **Établissement** | Groupe HIS-HTC-IRA |
| **Préparé par** | Équipe informatique (Odoo) |
| **Date** | 12/10/2026 |
| **Version** | 1.0 |
| **Statut** | **En attente de validation** — la mise en production attend les signatures de la section 9 |

---

## Résumé

1. Aujourd'hui, **aucune caisse ne collecte de TVA**. Les ventes sont donc déclarées sans TVA, alors que la TVA y est due.
2. Le système va appliquer le **taux normal de 19 %**, **compris dans le prix affiché** : **aucun prix de vente ne change** pour le client.
3. Les articles ne sont pas validés un par un (plus de 1 100 fiches). **On fait valider des règles par famille d'articles.** Le système les applique ensuite automatiquement.
4. Certaines questions relèvent d'une **décision fiscale de l'établissement**, pas de l'informatique (repas étudiants, articles à taux réduit, gratuités). Elles sont listées en section 9 et **doivent être tranchées par écrit**.
5. Tout ce qui n'est pas dans ce document (timbre sur les espèces, achats, frais de scolarité) est **hors périmètre** et fera l'objet d'une validation séparée.

### Comment valider ce document

- Lire les sections 1 à 8 : elles expliquent chaque règle et pourquoi elle est proposée.
- Remplir le tableau de la **section 9** : pour chaque décision, cocher *Validé* ou *Refusé*, et en cas de refus indiquer la règle à appliquer à la place.
- Signer en bas. **Une décision non signée n'est pas mise en production.**

> Les articles de loi sont cités pour faciliter la vérification par le comptable. L'informatique applique les règles qu'on lui donne : **le choix du traitement fiscal relève de l'établissement et de son comptable.**

---

## 1. Prérequis à confirmer avant tout

Les règles ci-dessous supposent que les points suivants sont vrais. **Si l'un d'eux est faux, tout le document est à revoir.**

| # | Prérequis | Pourquoi c'est déterminant |
|---|---|---|
| P1 | L'entité qui encaisse en caisse relève du **régime du réel** (et non de l'IFU). | Une entité à l'IFU ne facture pas de TVA. Si c'est le cas, la TVA ne doit **pas** être activée. |
| P2 | On sait **quelle entité juridique** (NIF) encaisse chaque caisse : restaurant, cafétéria, Copy Center. | Si plusieurs entités du groupe vendent, chacune déclare sa propre TVA (G50) sous son propre NIF. |
| P3 | Les identifiants fiscaux de l'entité (**NIF, NIS, RC, article d'imposition**) sont communiqués à l'informatique. | Ils doivent figurer sur les factures (décret exécutif 05-468). |

---

## 2. Ce que vendent les caisses

Le catalogue compte **1 166 articles**, issus des listes fournisseurs. Seuls les articles marqués « disponibles en caisse » sont concernés par la TVA de vente.

| Famille | Nb d'articles | Vendus en caisse ? |
|---|---:|---|
| Café / Boissons | 210 | Oui |
| Café / Chocolat | 147 | Oui |
| Café / Divers | 137 | Oui |
| Café / Snacks | 125 | Oui |
| Café / Biscuits & Gâteaux | 120 | Oui |
| Café / Bonbons | 40 | Oui |
| Copy / Articles bureautique (stylos, cahiers, feuilles d'examen…) | 129 | Oui |
| Café / Emballage (gobelets, sachets…) | 31 | Non : consommés en interne |
| Restaurant / Alimentation, épices, viandes | 123 | Non : ingrédients des repas |
| Ménage & Nettoyage | 84 | Non : usage interne |

S'y ajoutent des articles **hors catalogue de stock** :

- **les repas** et **les forfaits repas** (crédits prépayés),
- **les prestations du Copy Center** (photocopie, impression, reliure…),
- **les cartes cadeaux et recharges de porte-monnaie électronique**, si elles sont utilisées.

---

## 3. Règle de calcul : 19 %, compris dans le prix

**Règle proposée.** Le prix affiché en caisse est le prix **toutes taxes comprises (TTC)**. Odoo en déduit le montant hors taxe et la TVA.

- Le client paie exactement le prix affiché, comme aujourd'hui. *Loi 04-02, art. 6 : le prix affiché est le montant total à payer.*
- Taux normal de **19 %** (CTCA, art. 21).
- Formule : HT = TTC ÷ 1,19 ; TVA = TTC − HT.

**Exemple vérifié sur une caisse de test :**

| Article | Prix payé (TTC) | Hors taxe | TVA 19 % |
|---|---:|---:|---:|
| Repas | 600,00 DA | 504,20 DA | 95,80 DA |
| Candia chocolat 20 cl | 60,00 DA | 50,42 DA | 9,58 DA |
| **Total ticket** | **660,00 DA** | **554,62 DA** | **105,38 DA** |

**Conséquence à accepter.** Les prix ne changent pas. La TVA est donc **prise sur la marge actuelle** : sur un repas à 600 DA, l'établissement encaisse désormais 504,20 DA de recette et reverse 95,80 DA à l'État. Pour garder la même recette nette, il faut **augmenter les prix**. Cette décision commerciale revient à l'établissement (décision D2).

**Arrondi.** La TVA est calculée et arrondie ligne par ligne. Sur un ticket de plusieurs lignes, le total peut différer d'**un centime** d'un calcul fait sur le total. C'est le fonctionnement standard d'Odoo (décision D3).

**Correction d'une anomalie existante.** Plus de 900 fiches du catalogue portaient une TVA 19 % **en sus** du prix. Le jour où un prix y aurait été saisi, le client aurait payé 19 % de plus que l'étiquette. Ces fiches passent en TVA comprise.

---

## 4. Quelle TVA pour quelle famille

Le taux est **le même partout (19 %)**. Seule la **ligne de la déclaration G50** change, pour que le comptable distingue la revente de marchandises, la restauration et les services.

| Famille | TVA appliquée | Ligne de déclaration | Justification |
|---|---|---|---|
| Repas et forfaits repas | 19 % — consommation sur place | Restauration | Prestation de restauration |
| Prestations du Copy Center | 19 % — autres services | Prestations de services | Service, pas une marchandise |
| Tous les autres articles vendus en caisse (boissons, snacks, biscuits, bonbons, bureautique…) | 19 % — revente en l'état | Revente de marchandises | Articles achetés et revendus sans transformation |
| Cartes cadeaux, recharges porte-monnaie | **Aucune** à la vente | — | Voir 5.3 |
| Articles non vendus (ingrédients, emballages, ménage) | Sans objet | — | Pas de vente |

**Règle de repli.** Tout article vendu en caisse qui **n'entre dans aucune règle particulière** reçoit « 19 % revente en l'état ». C'est le traitement de droit commun d'un commerce de revente. Le risque : un article qui relèverait en réalité d'un **taux réduit (9 %)** ou d'une **exonération** serait taxé à tort à 19 %. D'où la décision D5.

**Exception respectée.** Un article auquel le comptable a déjà affecté une autre taxe **à la main** n'est pas modifié.

---

## 5. Cas particuliers

### 5.1 Les repas étudiants

L'exonération des **restaurants d'étudiants** (CTCA, art. 9) vise, selon notre lecture, les **œuvres universitaires sans but lucratif**. L'établissement étant privé, la règle proposée est de **taxer les repas à 19 %**.

> **C'est le point le plus sensible du document.** S'il est mal tranché, l'établissement déclare trop ou pas assez de TVA sur tous les repas servis. **Le comptable doit confirmer par écrit** que l'exonération ne s'applique pas à HIS (décision D4).

### 5.2 Forfaits repas (crédits prépayés)

- Le **forfait est taxé au moment de sa vente**. Pour une prestation de services, la TVA est due à l'**encaissement** (CTCA, art. 14).
- Le repas servi ensuite **sur crédits** (ticket à 0 DA) **n'est pas taxé une seconde fois**.
- **Conséquence :** si un forfait est **remboursé**, la TVA déjà déclarée doit être régularisée (décision D6).

### 5.3 Cartes cadeaux et porte-monnaie électronique

- La recharge n'est **pas une vente** : c'est de l'argent mis de côté par le client. **Pas de TVA à la recharge.**
- La TVA est appliquée quand le client **achète un article** avec ce solde, selon la TVA de l'article acheté.
- Cela évite de taxer deux fois (une fois à la recharge, une fois à l'achat) (décision D7).

### 5.4 Remises

La TVA porte sur le **prix réellement payé, après remise**. Un article à 100 DA vendu 80 DA donne une TVA calculée sur 80 DA.

### 5.5 Repas et articles offerts (personnel, événements, invités)

Un repas **remis gratuitement** (repas du personnel, événement, invité de la direction) peut être considéré comme une **livraison à soi-même**, ou un avantage en nature, **taxable sur sa valeur**. Le système ne gère pas ce cas automatiquement aujourd'hui. **L'établissement doit dire comment ces gratuités sont traitées** (décision D8).

---

## 6. Ce qui est remis au client

| Situation | Document | Référence |
|---|---|---|
| Vente à un particulier (étudiant, visiteur) | **Ticket de caisse**, envoyé par courriel s'il est connu | Loi 04-02, art. 10 |
| Particulier qui demande une facture | **Facture**, sur demande | Loi 04-02, art. 10 |
| Vente à une entreprise ou un professionnel | **Facture obligatoire** | Loi 04-02, art. 10 ; décret 05-468 |

Le ticket et la facture affichent le **montant de TVA** et le **total TTC**. La facture porte les mentions obligatoires du décret 05-468, dont les identifiants fiscaux du vendeur (prérequis P3) et, pour un client professionnel, ceux du client.

---

## 7. Ce que le système fait, et ce qu'il ne fait pas

**Le système fait :**

- appliquer automatiquement les règles des sections 3 à 5 à tous les articles vendus en caisse au jour de la mise en production ;
- donner à tout **nouvel article** la TVA « 19 % revente en l'état » par défaut ;
- calculer, imprimer et comptabiliser la TVA à chaque vente, puis à la clôture de caisse.

**Le système ne fait pas, et cela reste la responsabilité de l'établissement :**

- **classer correctement un nouvel article** qui ne serait pas de la simple revente : un nouveau repas, une nouvelle prestation de reprographie, un article à taux réduit ou exonéré. Quelqu'un doit être désigné pour vérifier la TVA de chaque article créé (décision D9) ;
- vérifier la situation fiscale de l'établissement (régime, exonérations) ;
- déposer la déclaration G50 et payer la TVA.

---

## 8. Hors périmètre de ce document

Ces sujets ne sont **pas** traités ici. Ils ne doivent pas être considérés comme validés par la signature de ce document.

| Sujet | Pourquoi c'est important |
|---|---|
| **Droit de timbre sur les paiements en espèces** (Code du timbre) | Concerne toutes les ventes payées en espèces. À traiter dans une validation dédiée. |
| **Achats fournisseurs et TVA déductible** | Si une partie de l'activité est exonérée (frais de scolarité par exemple) et une autre taxable (caisses), la TVA sur les achats ne serait récupérable qu'au **prorata**. Ce point doit être tranché avant d'activer les achats dans Odoo. |
| **TVA sur les frais de scolarité** | Si un jour les frais de scolarité sont facturés dans Odoo, leur statut TVA doit être validé à part. L'enjeu financier est bien plus important que celui des caisses. |
| **Conservation des documents** | Les pièces comptables (tickets, factures, écritures) doivent être conservées **10 ans** (Code de commerce, art. 12). Dès la mise en production réelle, plus aucune donnée comptable n'est supprimée. |

---

## 9. Décisions à valider

Cocher une case par ligne. En cas de refus, écrire dans *Commentaire* la règle à appliquer à la place.

| # | Décision | Section | Validé | Refusé | Commentaire / règle alternative |
|---|---|---|:---:|:---:|---|
| P1–P3 | Les prérequis de la section 1 sont confirmés (régime du réel, entité par caisse, identifiants fiscaux fournis) | 1 | ☐ | ☐ | |
| D1 | TVA au taux normal de 19 % sur les ventes en caisse | 3 | ☐ | ☐ | |
| D2 | Prix affichés **inchangés**, TVA comprise (la TVA réduit la recette nette ; une éventuelle hausse de prix est décidée à part) | 3 | ☐ | ☐ | |
| D3 | Arrondi de la TVA ligne par ligne (écart possible d'un centime) | 3 | ☐ | ☐ | |
| D4 | **Les repas étudiants de HIS ne bénéficient pas de l'exonération** des restaurants d'étudiants et sont taxés à 19 % | 5.1 | ☐ | ☐ | |
| D5 | Aucun article vendu en caisse ne relève d'un taux réduit (9 %) ni d'une exonération. *Sinon, en donner la liste ou la famille dans Commentaire.* | 4 | ☐ | ☐ | |
| D6 | Forfaits repas taxés à la vente ; repas servis sur crédits non retaxés ; remboursement = régularisation de TVA | 5.2 | ☐ | ☐ | |
| D7 | Cartes cadeaux et recharges sans TVA ; TVA appliquée à l'achat | 5.3 | ☐ | ☐ | |
| D8 | Traitement des repas et articles offerts : ☐ taxés sur leur valeur ☐ non taxés ☐ autre (préciser) | 5.5 | ☐ | ☐ | |
| D9 | Personne responsable de vérifier la TVA de chaque nouvel article créé : *(nom, fonction)* | 7 | ☐ | ☐ | |
| D10 | Ticket pour les particuliers, facture sur demande ou pour les professionnels | 6 | ☐ | ☐ | |
| D11 | Les sujets de la section 8 sont hors périmètre et seront validés séparément | 8 | ☐ | ☐ | |

### Signatures

| Rôle | Nom | Date | Signature |
|---|---|---|---|
| Comptable / responsable financier | | | |
| Direction (ou délégataire) | | | |
| Responsable restauration / cafétéria | | | |
| Responsable Copy Center | | | |

**Mise en production :** après signature de toutes les décisions, ou avec les règles alternatives indiquées en commentaire.

---

## Annexe — Références citées

| Texte | Objet |
|---|---|
| Code des taxes sur le chiffre d'affaires (CTCA), art. 9 | Exonérations, dont restaurants d'étudiants |
| CTCA, art. 14 | Fait générateur : livraison pour les biens, encaissement pour les services |
| CTCA, art. 21 et 23 | Taux normal (19 %) et taux réduit (9 %) |
| Loi 04-02 du 23/06/2004 (pratiques commerciales), art. 6 | Le prix affiché est le prix total à payer |
| Loi 04-02, art. 10 | Facture entre professionnels ; ticket ou facture sur demande pour le consommateur |
| Décret exécutif 05-468 du 10/12/2005 | Mentions obligatoires de la facture |
| Code du timbre | Droit de timbre sur les paiements en espèces (hors périmètre) |
| Code de commerce, art. 12 | Conservation des documents comptables pendant 10 ans |

*Les numéros d'articles et le texte en vigueur sont à confirmer par le comptable au regard de la dernière loi de finances.*
