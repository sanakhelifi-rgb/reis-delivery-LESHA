# RP_KYC_9 -- Liste des balayages exécutés / List of KYC Executed Scans

> Version: V1 | Date: 25/03/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des balayages exécutés | List of KYC Executed Scans |
| **Type** | Liste | List |
| **Parametres** | Période à couvrir pour les dates de lancement des balayages | Period to cover for scan launch dates |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Période à couvrir pour les dates de lancement des balayages | Period to cover for scan launch dates |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID | ID | Identifiant du balayage | Scan identifier |
| Date et heure de début | Start Date and Time | date et heure de début  d’exécution du balayage | Scan execution start date and time |
| Date et heure de fin | End Date and Time | date et heure de début  d’exécution du balayage | Scan execution end date and time |
| Type de balayage | Scan Type | Balayage de la base clients / Balayage des nouveaux clients | Client database scan / New clients scan |
| Listes de surveillance | Watchlists | Listes de surveillance configurées | Configured watchlists |
| Types de clients | Client Types | Types de clients configurés | Configured client types |
| Seuil | Threshold | Seuil de correspondance minimal configuré | Configured minimum match threshold |
| Avec calcul de risque | With Risk Calculation | oui/non | Yes/No |
| Avec re-calcul de risque | With Risk Re-calculation | oui/non | Yes/No |
| Sans recherche dans les listes | Without List Search | oui/non | Yes/No |
| Nombre de clients balayés | Number of Clients Scanned | Nombre de clients balayés | Number of clients scanned |
| Nombre de correspondances | Number of Matches | Nombre de correspondances trouvées | Number of matches found |
| Nombre de clients ayant des correspondances | Number of Clients with Matches | Nombre de clients ayant des correspondances trouvées | Number of clients with matches found |
| Avancement du traitement des correspondances | Match Processing Progress | Nombre de correspondances traitées par rapport au total des correspondances remontées | Number of matches processed versus total matches identified |
