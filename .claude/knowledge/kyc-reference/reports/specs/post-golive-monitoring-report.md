# Post Go-Live KYC Monitoring Report / Rapport Monitoring Post Go Live KYC

> Bilingual report specification with version tracking

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Monitoring Post Go Live KYC | Monitoring Post Go Live KYC |
| **Type** | Liste /Statistique | List / Statistics |

## Versions

- **Version 1 (FR):** 03/03/2025
- **Version 2 (FR):** 03/03/2025
  - V2 includes additional fields compared to V1 (e.g., Statut balayage)
- **English Version:** 10/10/2025

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report Name |
| Date d'exploitation de Reis | Reis operation date |

## Donnees a extraire / Data to Extract

### État des mises à jour des listes de surveillance publiques et de la liste individuelle si applicable (Liste) / Status of Updates to Public Watchlists and the Individual List (if applicable) (List)

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nom de liste | List Name | Nom de la liste (EU/OFAC/UN/INDIV) | Name of the list (EU / OFAC / UN / INDIV …) |
| Type et Nombre de Personnes | Type and Number of Person | Type de personne(Personne / Entité / Véhicule) et Nombre de personnes ajoutées/modifiées pour le type précisé | Person type (Individual / Entity / Vehicle) and number of persons added/updated for the specified type |
| Statut de l'import de la liste | List Import Status | Importé/En cours d' importation/Échoué | Imported / Import in progress / Failed |
| Date de l'import de la liste | List Import Date | Date de l'import de la liste | Date of the list import |

### Liste des balayages exécutés(Liste) / List of Executed Screenings (List)

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID | ID | Identifiant du balayage | Screening identifier |
| Date et heure de début | Start Date and Time | date et heure de début  d’exécution du balayage | Screening execution start date and time |
| Date et heure de fin | End Date and Time | date et heure de début  d’exécution du balayage | Screening execution end date and time |
| Type de balayage | Screening Type | Balayage de la base clients / Balayage des nouveaux clients | Customer database screening / New customers screening |
| Statut | Configured watchlists | Statut balayage | Configured watchlists |
| Liste de  configurations | Customer types | Listes de surveillance configurées | Configured customer types |
| Types de clients | Threshold | Types de clients configurés | Minimum match threshold |
| Seuil | With risk calculation | Seuil de correspondance minimal configuré | Yes/No |
| Avec calcul de risque | With risk recalculation | oui/non | Yes/No |
| Avec re-calcul de risque | Without list search | oui/non | Yes/No |
| Sans recherche dans les listes | Number of customers screened | oui/non | Number of customers screened |
| Nombre de clients balayés | Number of matches | Nombre de clients balayés | Number of matches |
| Nombre de correspondances | Number of customers with matches | Nombre de correspondances trouvées | Number of customers with matches |
| Nombre de clients ayant des correspondances | — | Nombre de clients ayant des correspondances trouvées | — |

### État  des règles exécutées / Status of Executed Rules

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nom de règle | Rule Name | Libellé  de règle exécutée | Executed rule label |
| Nombre | Number | Nombre d'exécutions de la règle | Number of rule executions |

### État des workflows / Workflow Status

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nombre de workflows déclenchés | Number of triggered workflows | Nombre de workflows déclenchés du jour | Number of workflows triggered today |
| Nombre de workflows clôturés | Number of closed workflows | Nombre de workflows clôturés  du jour | Number of workflows closed today |

### État des tâches utilisateur dans les workflows / Status of User Tasks in Workflows

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nombre de tâches utilisateur déclenchées | Number of user tasks triggered | Nombre de tâches utilisateur déclenchées du jour | Number of user tasks triggered today |
| Nombre de tâches utilisateur terminées | Number of completed user tasks | Nombre de tâches utilisateur terminées du jour | Number of completed user tasks today |

### État  de création et modification des clients / Customer Creation and Modification Status

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nombre de clients créés | Number of customers created | Nombre de clients créés | Number of customers created |
| Nombre de clients modifiées | Number of customers modified | Nombre de clients modifiées | Number of customers modified |

### Répartition des clients par Statut / Customer Distribution by Status

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Statut du client | Customer Status | Statut d’un client dans Reis KYC : Customer,Beneficial, Default,Pending,Blocked | Status of a customer in Reis KYC: Customer,Beneficial, Default,Pending,Blocked |
| Nombre | Number | Nombre de clients par statut | Number of customers per status |
| Pourcentage | Percentage | Pourcentage de clients par statut | Percentage of customers per status |

### Répartition des clients créés  par risque / Distribution of Created Customers by Risk Level

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| Nom du risque | Risk Name | Libellé du risque dans Reis KYC | Risk label in Reis KYC |
| Nombre | Number | Nombre de clients par risque | Number of customers per risk level |
| Pourcentage | Percentage | Pourcentage de clients par risque | Percentage of customers per risk level |

## Version 2 Additions

Fields added in V2 that are not in V1:

- **Statut**: Statut balayage
