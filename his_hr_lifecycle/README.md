# his_hr_lifecycle — embauche, intégration, suivis, revues de contrat, abattement CNAS, départ

Spec : `docs/superpowers/specs/2026-11-29-hr-wave1-design.md` (§ 6.3).

Embauche : personnel administratif seulement (pas Campus+). Le reste : salariés **et** enseignants. Ne lit ni n'écrit aucune donnée Campus+ ou InSite (test à l'appui).

- **Embauche** (p.2) : la RH administrative saisit l'embauche (personne + conditions du contrat) ;
  le référentiel propose une fiche existante (`_find_or_flag_match`) à confirmer, sinon une fiche
  « candidat » **sans matricule** est créée. La recrue dépose pièces et photo par un **lien
  personnel** (`/his/hr/hiring/<jeton>`, PDF/JPEG/PNG lus sur les octets, taille maximale en
  réglage), relance à J+3, escalade à J+6. Contrôle par la RH (refus motivé renvoyé à la recrue),
  puis contrat en décharge (lien ou scan papier).
- **Signature = déclencheur unique** : matricule émis, salarié créé sur la **même** fiche
  personne (ou réintégré : même employé, nouvelle version de contrat), pièces classées au dossier,
  visite médicale dans l'échéancier, tâches IT / responsable / pointage / paie, dossier CNAS si
  éligible, inscription à la prochaine session d'intégration. Si la mise en place échoue, la
  signature reste acquise : l'erreur s'affiche sur l'embauche et « Relancer la mise en place ».
- **Premier jour** : matériel remis (lots `his_patrimoine` ou objets libres) contre décharge ;
  il revient sur la liste de restitution du départ.
- **Sessions d'intégration** (p.3) : des événements de type « Intégration » (menu Dossiers RH >
  Sessions d'intégration, rôle RH Formation), dates fixées une fois par an. Inscription
  automatique à la signature ; liste à la Responsable RH à J-10 (objection jusqu'à J-5 en annulant
  l'inscription) ; à J-7 invitation d'agenda aux responsables et intervenants et annonce dans le
  canal choisi dans les réglages ; présence = ligne de parcours (`hr_skills_event`) + un kit sorti
  du stock. **Réglages à tenir alignés** : le mail d'accueil à J-7 est un mail du type d'événement
  « Intégration » (Événements > Configuration), le reste suit « Invitations et annonce (jours
  avant) » ; changer l'un, c'est changer l'autre.
- **Kit d'intégration** : un article stockable choisi sur la session. Le réapprovisionnement est
  une **règle de stock minimum** (Inventaire > Règles de réapprovisionnement) sur cet article :
  aucune logique d'achat ici.
- **Suivis à 1, 3 et 6 mois** (W2-10 Δ6) : questionnaire à la recrue (lien par e-mail) et à sa
  responsable (tâche sur l'embauche), réponses lues par le Recrutement et la Responsable RH.
- **Revue de contrat** (W2-05) : à J-30 de la fin d'essai ou de CDD, enquête à la responsable
  (relance J-15 à elle, escalade J-7 à la Responsable RH), décision de la Responsable RH seule,
  lettre + décharge, trace au CV interne. « Ne pas renouveler » ouvre un départ en brouillon.
- **Abattement CNAS** (W2-04) : dépôt dans le délai (10 j, à confirmer), relance tant que la
  décision manque, paie prévenue, fin d'abattement dans l'échéancier.
- **Départ** (p.4) : liste générée depuis les biens détenus (`stock.lot.his_holder_employee_id`),
  quitus par la responsable, relances, puis **l'assistant de départ d'Odoo** à la date effective
  (archive l'employé et son compte), certificat + reçu pour solde, déclaration de sortie CNAS.

Solde de congés et heures sup non récupérées : saisis à la main jusqu'à la vague 2.

Installe `event_product` (de toute façon installé avec Event) et range sa catégorie « Events » à la
racine : sous « Services », elle faisait de « Services » un nœud intermédiaire et la règle des
catégories feuilles de `his_stock_mdm` refusait tout produit créé dans « Services ».
