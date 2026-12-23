# Changelog - AML Reference Framework

Toutes les modifications notables de ce projet sont documentées dans ce fichier.

Le format est basé sur [Keep a Changelog](https://keepachangelog.com/fr/1.0.0/),
et ce projet adhère au [Versionnement Sémantique](https://semver.org/lang/fr/).

---

## [1.1.0] - 2025-01-15 - Module Intégration Client

### Ajouté

#### Module Intégration (09_integration/)
- **Contrats de data mapping**
  - `CONTRAT_DATAMAPPING_TRANSACTION.yaml` - Contrat officiel pour les transactions
  - `CONTRAT_DATAMAPPING_CONTRACT.yaml` - Contrat officiel pour les contrats/comptes
  
- **Templates client**
  - `TEMPLATE_CLIENT_MAPPING.yaml` - Template à remplir par le client
  - Templates de mapping référentiels (6 fichiers CSV)
    - Direction, Channel, Instrument Type
    - Transaction Type, Contract Type, Contract Status

- **Configuration des transformations**
  - `TRANSFORMATION_CONFIG.yaml` - Règles de transformation standards
  - Conversion de dates, montants, booléens
  - Dérivation automatique is_cash, operation_nature

- **Outils**
  - `validate_client_mapping.py` - Validation du mapping client
  - `generate_mapping_job.py` - Génération de la config du job ETL

- **Documentation**
  - `INTEGRATION_GUIDE.md` - Guide complet du processus d'intégration
  - Workflow détaillé, checklists, exemples

### Objectif
Industrialiser le processus de mapping des données client pour:
- Formaliser le contrat de données
- Simplifier la collecte du mapping client
- Automatiser la génération des jobs ETL
- Réduire les erreurs d'intégration

---

## [1.0.0] - 2024-12-19 - Version Initiale (V0)

### Source
- Migration depuis: `INDICATEURS_CATALOGUE_V3__Lot_1.xlsx`

### Ajouté

#### Scénarios (30 au total)
- **Lot 1 - Cash (16 scénarios)**
  - Esp_CM - Cumul mensuel dépôts espèces avec ratio
  - Esp_CH_DR - Cumul hebdo dépôts/retraits espèces
  - Esp_CH_D - Cumul hebdo dépôts espèces
  - Esp_CH_R - Cumul hebdo retraits espèces
  - Esp_CH_DR_PTH - Cumul hebdo vs moyenne habituelle
  - Esp_CJ_DR - Cumul journalier dépôts/retraits
  - Esp_CJ_DR_D - Cumul journalier dépôts
  - Esp_CJ_DR_R - Cumul journalier retraits
  - Esp_CJ_DR_agences - Cumul journalier multi-agences
  - Esp_CH_DR_Reg - Cumul hebdo réglementaire
  - Esp_CH_D_Reg - Cumul hebdo dépôts réglementaire
  - Esp_CH_R_Reg - Cumul hebdo retraits réglementaire
  - Esp_CM_DR - Cumul mensuel dépôts/retraits
  - Esp_U_DR - Transaction unitaire espèces
  - Esp_CM_DR_New - Nouveau client cumul mensuel
  - Esp_CM_DR_agences - Cumul mensuel multi-agences

- **Lot 2 - Transactions (8 scénarios)**
  - Grd_CH_CD - Cumul hebdo grosses transactions
  - Grd_CM_CD - Cumul mensuel grosses transactions
  - Grd_U_CD - Transaction unitaire importante
  - Grd_CM_C - Cumul mensuel créditeurs vs PTH
  - Grd_U_NewCustomer - Nouveau client grosse transaction
  - Grd_U_NewAccount - Nouveau compte grosse transaction
  - Grd_U_FluxCD - Flux crédit/débit anormal
  - Grd_U_PTH - Transaction vs profil habituel

- **Autres scénarios (6)**
  - Int_U_PaysRE - Transaction pays à risque élevé
  - Int_U_PaysGAFI - Transaction pays GAFI
  - Int_CM_Fract - Fractionnement international
  - SuiviS - Suivi sanctions
  - MvmtRapidGrd_Depot_C - Mouvement rapide dépôt
  - Dorm_U - Compte dormant

- **Investment Banking (3 + config)**
  - IB_SUKUK_HIGH_VALUE
  - IB_MURABAHA_CUMUL
  - IB_INTERNAL_TRANSFER_LAYERING

#### Référentiels (14 fichiers)
- **Core (5)**
  - REF_CURRENCIES.csv (121 devises)
  - REF_DIRECTION.csv (CREDIT/DEBIT)
  - REF_OPERATION_NATURE.csv (DOMESTIC/INTERNATIONAL)
  - REF_PERIODICITY.csv (4 périodicités)

- **Business (8)**
  - REF_PRODUCT_TYPE.csv (80 types de produits)
  - REF_CONTRACT_TYPE.csv (11 types)
  - REF_CONTRACT_STATUS.csv (10 statuts)
  - REF_ACCOUNT_STATUS.csv (5 statuts)
  - REF_CHANNEL.csv (8 canaux)
  - REF_INSTRUMENT_TYPE.csv (11 instruments)
  - REF_TRANSACTION_TYPE.csv (63 types)
  - REF_OPERATION_TYPE.csv (63 types)
  - REF_USAGE.csv (2 usages)

- **Specialized (1)**
  - REF_FINANCIAL_INSTRUMENT.csv (35 instruments financiers)

#### Data Mapping (2 schémas)
- SCHEMA_CONTRACT.yaml (32 champs)
- SCHEMA_TRANSACTION.yaml (29 champs)

#### Seuils
- THRESHOLDS_DEFAULT.yaml (45 seuils consolidés)

### Notes de Migration
- Les champs `field0`, `field1`, `field2` sont conservés pour rétrocompatibilité
- Mapping legacy documenté dans SCHEMA_TRANSACTION.yaml
- Tous les scénarios validés syntaxiquement

---

## Types de changements

- `Ajouté` pour les nouvelles fonctionnalités
- `Modifié` pour les changements de fonctionnalités existantes
- `Déprécié` pour les fonctionnalités qui seront supprimées
- `Supprimé` pour les fonctionnalités supprimées
- `Corrigé` pour les corrections de bugs
- `Sécurité` pour les vulnérabilités
