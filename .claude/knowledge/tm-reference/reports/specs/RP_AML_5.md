# RP_AML_5 -- Liste des transactions dépassant un seuil / List of Transactions Exceeding a Threshold

> Version: V1 | Date: 20/02/2024 | Type: Liste

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des transactions dépassant un seuil sur une période donnée | List of transactions exceeding a threshold over a given period |
| **Type** | Liste | List |
| **Paramètres** | Période à couvrir pour la date de l'opération de transaction; Montant seuil | Period to cover for transaction operation date; Threshold amount |

## Champs de l'entête / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Période | Period |
| Montant seuil | Threshold amount |

## Champs à extraire / Fields to Extract

| Libellé FR | Libellé EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d'information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique / Raison sociale si Personne Morale | Last name and first name if Individual / Corporate name if Legal Entity |
| Type | Type | Type d'entité: PP/PM | Entity type: PP/PM (Individual/Legal Entity) |
| ID transaction | Transaction ID | Identifiant de la transaction | Transaction identifier |
| Type opération | Operation Type | Type de l'opération | Type of operation |
| Nature de l'opération | Operation Nature | Nature de l'opération: credit/debit | Nature of operation: credit/debit |
| Date opération | Operation Date | Date de la transaction | Transaction date |
| Montant en devise nationale | Amount in National Currency | Le montant de la transaction en devise nationale | Transaction amount in national currency |
| Devise | Currency | Devise de la transaction | Transaction currency |
| Cash | Cash | oui/non | Yes/No |
| Contrat/Compte | Contract/Account | Numéro de contrat/compte | Contract/Account number |
