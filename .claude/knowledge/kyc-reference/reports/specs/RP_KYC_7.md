# RP_KYC_7 -- Liste des alertes KYC / KYC Alerts List

> Version: V1 | Date: 25/03/2024 | Type: Liste / List

## Configuration

| Element | FR | EN |
|---------|----|----|
| **Nom du rapport** | Liste des alertes KYC | KYC Alerts List |
| **Type** | Liste | List |
| **Parametres** | Identifiant du balayage de screening | Screening scan identifier |

## Champs de l'entete / Header Fields

| FR | EN |
|----|-----|
| Nom du rapport | Report name |
| Date de génération | Generation date |
| Identifiant du balayage de screening | Screening scan identifier |
| Date d’exécution du balayage de screening | Screening scan execution date |

## Champs a extraire / Fields to Extract

| Libelle FR | Libelle EN | Contenu FR | Contenu EN |
|------------|------------|------------|------------|
| ID KYC | KYC ID | Identifiant dans Reis KYC | Identifier in Reis KYC |
| ID système | System ID | Identifiant dans le système d’information Client | Identifier in the Client information system |
| Client | Client | Nom et prénom si Personne Physique Raison sociale si Personne Morale | Last name and first name if Individual Corporate name if Legal Entity |
| Type | Type | Type d’entité (PP/PM) | Entity type: PP/PM (Individual/Legal Entity) |
| Date de génération de la correspondance | Match Generation Date | Date de génération de la correspondance | Match generation date |
| Statut de traitement de correspondance | Match Processing Status | Traitée /non traitée | Processed / Not processed |
| Date de traitement de la correspondance | Match Processing Date | Date de traitement de la correspondance  (si traitée) | Match processing date (if processed) |
| Délai de traitement de la correspondance | Match Processing Time | Délai de traitement de la correspondance   (si traitée) | Match processing time (if processed) |
