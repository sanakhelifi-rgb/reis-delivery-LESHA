# RP_KYC_4 -- Liste des PPE / PEP List

> Version: V1 | Date: 20/02/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des PPE | PEP List |
| **Type** | Liste | List |
| **Parametres** | Période à couvrir pour la date d’activation du flag PPE | Period to cover for PEP flag activation date |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Période couverte pour la date d’activation du flag PPE | Period covered for PEP flag activation date |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d’information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique Raison sociale si Personne Morale | Last name and first name if Individual Corporate name if Legal Entity |
| Type | Type | Type de l’entité (PP/PM) | Entity type: PP/PM (Individual/Legal Entity) |
| Nationalité | Nationality | Nationalité du client | Nationality if Individual Country if Legal Entity |
| Agence | Branch | Agence à laquelle le client est affilié | Branch to which the client is affiliated |
| Date de création sur Reis | Creation Date on Reis | Date d’entrée en relation du client (date de création sur Reis) | Client relationship start date (creation date on Reis) |
| Date PPE | PEP Date | Date d’activation du statut PPE | PEP status activation date |
| Statut du client | Client Status | Customer / Pending / Blocked | Customer / Pending / Blocked |
