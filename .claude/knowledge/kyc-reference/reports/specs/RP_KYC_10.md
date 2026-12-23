# RP_KYC_10 -- Liste des clients à haut risque / High-Risk Client List

> Version: V1 | Date: 15/03/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des clients à haut risque | High-Risk Client List |
| **Type** | Liste | List |
| **Parametres** | Période à couvrir pour la date de calcul du risque client | Period to be covered for the client risk calculation date |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| — | Report name |
| — | Generation date |
| — | Period covered for the client risk calculation date |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d’information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique Raison sociale si Personne Morale | Last name and first name if Individual Corporate name if Legal Entity |
| Type | Type | Type d’entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Nationalité | Nationality | Nationalité du client | Nationality if Individual Country if Legal Entity |
| Agence | Branch | Agence à laquelle le client est affilié | Branch to which the client is affiliated |
| Taux du risque | Risk Score | Risque calculé | Calculated risk |
| Date | Date | Date de calcul du risque actuel | Date of the current risk calculation |
| PPE | PEP | Oui/Non | Yes/No |
| Taux du risque précédent | Previous Risk Score | Valeur du risque précédent | Value of the previous risk |
