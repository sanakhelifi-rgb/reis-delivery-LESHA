# RP_KYC_5 -- Liste des personnes sanctionnées / Sanctioned Persons List

> Version: V1 | Date: 20/02/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des personnes sanctionnées | Sanctioned Persons List |
| **Type** | Liste | List |
| **Parametres** | Période à couvrir pour la date d’activation du statut sanctionné | Period to cover for sanctioned status activation date |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Période couverte pour la date d’activation du statut sanctionné | Period covered for sanctioned status activation date |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d’information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique Raison sociale si Personne Morale | Last name and first name if Individual Corporate name if Legal Entity |
| Type | Type | Type d’entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Date de création sur Reis | Nationality | Date d’entrée en relation du client (date de création sur Reis) | Nationality if Individual Country if Legal Entity |
| Date Sanctionné | Branch | Date d’activation du flag sanctionné | Branch to which the client is affiliated |
| Statut du client | Creation Date on Reis | Customer / Pending / Blocked | Client relationship start date (creation date on Reis) |
| — | Sanctioned Date | — | Sanctioned flag activation date |
| — | Client Status | — | Customer / Pending / Blocked |
