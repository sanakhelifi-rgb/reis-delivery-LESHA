# RP_AML_10 -- Liste des clients sous surveillance AML / List of Clients Under AML Surveillance

> Version: V1 | Date: 02/05/2024 | Type: Liste

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des clients sous surveillance AML | List of clients under AML surveillance |
| **Type** | Liste | List |

## Prérequis / Prerequisites

| FR | EN |
|----|-----|
| Module Reis AML activé | Reis AML module activated |
| Mise sous surveillance AML configurée dans le workflow de traitement des alertes AML | AML surveillance configured in the AML alert processing workflow |
| Champ de mise sous surveillance AML configuré sur les fiches KYC des clients | AML surveillance field configured on client KYC profiles |

## Champs de l'entête / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Liste des clients sous surveillance AML | List of clients under AML surveillance |

## Champs à extraire / Fields to Extract

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d'information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique / Raison sociale si Personne Morale | Last name and first name if Individual / Corporate name if Legal Entity |
| Type | Type | Type d'entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| Nationalité | Nationality | Nationalité du client | Nationality if Individual / Country if Legal Entity |
| Agence | Branch | Agence à laquelle le client est affilié | Branch to which the client is affiliated |
| Date de création sur Reis | Creation Date on Reis | Date de création du client sur Reis | Client creation date on Reis |
| Date d'entrée en relation | Relationship Start Date | Date d'entrée en relation (si champ existant sur les fiches KYC) | Relationship start date (if field exists on KYC profiles) |
| Date | Date | Date de mise sous surveillance | Date placed under surveillance |
