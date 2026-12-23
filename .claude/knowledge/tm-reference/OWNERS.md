# OWNERS - Responsables du Référentiel AML

Ce fichier définit les responsables (owners) de chaque composant du référentiel AML.

---

## 🏛️ Gouvernance Globale

| Rôle | Responsabilité |
|------|----------------|
| **Product Owner AML** | Validation fonctionnelle des scénarios |
| **Tech Lead AML** | Validation technique DSL et schémas |
| **Compliance Officer** | Validation réglementaire |

---

## 📁 Responsabilités par Domaine

| Dossier | Owner | Approbation requise |
|---------|-------|---------------------|
| `01_governance/` | Product Owner | Tech Lead |
| `02_referentiels/core/` | Tech Lead | Compliance |
| `02_referentiels/business/` | Product Owner | Tech Lead |
| `02_referentiels/specialized/` | Expert Métier | Compliance |
| `03_data_mapping/` | Tech Lead | Product Owner |
| `04_scenarios/lot1_cash/` | Expert AML Cash | Compliance + Tech Lead |
| `04_scenarios/lot2_transactions/` | Expert AML TX | Compliance + Tech Lead |
| `04_scenarios/specialized/` | Expert Métier | Compliance + Tech Lead |
| `05_thresholds/` | Expert AML | Compliance (obligatoire) |
| `06_tests/` | QA Lead | Tech Lead |
| `07_documentation/` | Tech Lead | - |
| `08_tools/` | Tech Lead | DevOps |

---

## 🔐 Matrice d'Approbation

| Type de Changement | Owner | + Compliance | + Tech Lead |
|-------------------|:-----:|:------------:|:-----------:|
| Nouveau scénario | ✅ | ✅ | ✅ |
| Modification scénario | ✅ | ✅ | - |
| Modification seuil | ✅ | ✅ | - |
| Nouveau référentiel | ✅ | ✅ | ✅ |
| Modification schéma | ✅ | ✅ | ✅ |

---

**Dernière mise à jour** : 2024-12-19
**Source** : Migration depuis INDICATEURS_CATALOGUE_V3__Lot_1.xlsx
