#!/usr/bin/env python3
"""
template_suite.py  —  Template-conformity suite (C1–C12) of kyc-spec-checker
=============================================================================

Lineage: physical merge of `kyc-sfd-xlsx-checker/runner_hook.py` (v0.1.0).
The C1–C12 check logic is unchanged; only the plumbing differs:

  - the qcheck entry point is `run_suite(ctx)`, called by the
    `runner_hook.py` orchestrator (never directly by the engine);
  - the standalone CLI lives in `runner_hook.py`, not here;
  - the sibling `template_schema.py` is loaded by file path under a
    uniquely-prefixed module name so it can never collide with the legacy
    tool's `lib` package when both tools run in the same process.

Updates the Excel Checklist (entity × criterion grid) and returns the
canonical verdict dict for the template-conformity half of the v2 tool.

WHEN THE TEMPLATE CHANGES
--------------------------
C2–C10 read the schema derived from `data/Config_Template_KYC_V*.xlsx`
(highest version auto-picked). The SCHEMA DEFINITIONS section below is the
legacy fallback + the rules that are project policy rather than template
facts (C3 cardinalities, C8 regex patterns, ENTITY_ORDER, C11 FK rules).

REQUIREMENTS
------------
Python 3.8+  and  openpyxl   (pip install openpyxl)
"""

import importlib.util
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

TOOL_ID = "kyc-spec-checker"


def _sibling(name: str):
    """Load a sibling module from this lib/ folder by file path, under a
    unique module name. We deliberately avoid `from lib.x import y` and
    `sys.path` tricks: the legacy v1 tools also register a `lib` package
    (and top-level names like `sfd_crosscheck`) in sys.modules — a plain
    import could silently resolve to ANOTHER tool's copy of the file once
    both tools have run in the same qcheck session. v2 always loads its own.
    """
    unique = f"_kyc_spec_checker_{name}"
    mod = sys.modules.get(unique)
    if mod is None:
        path = Path(__file__).resolve().parent / f"{name}.py"
        spec = importlib.util.spec_from_file_location(unique, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[unique] = mod
        spec.loader.exec_module(mod)
    return mod


# =============================================================================
# SCHEMA DEFINITIONS
# This is the only section that needs updating when the template changes.
# =============================================================================

# ---------------------------------------------------------------------------
# C3  Minimum number of data rows per entity.
# ---------------------------------------------------------------------------
CARDINALITY: Dict[str, Tuple[int, str]] = {
    "NiveauRisque":          (3, "≥ 3 niveaux requis (RF, RM, RE minimum)"),
    "EntiteRisque":          (2, "≥ 1 entité PP + ≥ 1 entité PM"),
    "ScreeningList":         (1, "≥ 1 liste avec Activée = true"),
    "ScreeningField":        (2, "≥ 1 champ PP obligatoire + ≥ 1 champ PM obligatoire"),
    "RegleForçage":          (1, "≥ 1 règle (au minimum la règle sanctions)"),
    "TypeRelation":          (1, "≥ 1 type de relation défini"),
    "KYCFormField":          (2, "≥ 1 formulaire PP + ≥ 1 formulaire PM"),
    "WFFormField":           (1, "≥ 1 tâche de workflow définie"),
    "MailTemplate":          (1, "≥ 1 template de notification"),
    "WF_EER":                (1, "≥ 1 étape dans la séquence EER"),
    "BalayageKYC":           (1, "≥ 1 configuration de balayage active"),
    "RecertificationConfig": (1, "≥ 1 règle de recertification active"),
    "InitiationConfig":      (1, "≥ 1 étape d'initiation active"),
    "ReportingConfig":       (1, "≥ 1 rapport actif"),
    "Role":                  (1, "≥ 1 rôle défini"),
    "SectionAccess":         (1, "≥ 1 entrée dans la matrice d'accès"),
    # ── V1.1 extension (QA Lot D) — project policy, not template facts.
    # Tag and ReportForm carry no minimum: they are presence-optional
    # (see OPTIONAL_ENTITIES below).
    "ConfigurationList":          (1, "≥ 1 configuration de listes définie"),
    "ScreeningAction":            (1, "≥ 1 action de filtrage définie"),
    "Files":                      (1, "≥ 1 file de traitement définie"),
    "RegleFile":                  (1, "≥ 1 règle d'affectation de file"),
    "WF_Balayage":                (1, "≥ 1 étape dans le workflow de balayage"),
    "WFFormFieldBalayage":        (1, "≥ 1 champ de formulaire balayage"),
    "RecertificationRule":        (1, "≥ 1 règle de recertification"),
    "WF_Recertification":         (1, "≥ 1 étape dans le workflow de recertification"),
    "WFFormFieldRecertification": (1, "≥ 1 champ de formulaire recertification"),
    "RecertificationTrigger":     (1, "≥ 1 déclencheur (recertification événementielle)"),
    "WF_Initiation":              (1, "≥ 1 étape dans le workflow d'initiation"),
    "WFFormFieldInitiation":      (1, "≥ 1 champ de formulaire initiation"),
    "ReportField":                (1, "≥ 1 colonne de rapport définie"),
}

# ---------------------------------------------------------------------------
# C4  Primary-key column(s) per entity.
# Composite keys: the *combination* of listed columns must be unique.
# ---------------------------------------------------------------------------
KEYS: Dict[str, List[str]] = {
    "ScreeningList":         ["Liste"],
    "ScreeningField":        ["Champ", "Entity Type"],        # same field may exist for PP and PM
    "NiveauRisque":          ["Code"],
    "EntiteRisque":          ["API Key", "Entity Type"],      # same API key may exist for PP and PM
    "RegleForçage":          ["Priorité"],
    "TypeRelation":          ["Code"],
    "KYCFormField":          ["API Field", "Code KYC FORM"],  # unique within each form
    "WFFormField":           ["API Field", "Code KYC FORM"],
    # V1.1 form sheets (6.3 / 7.4 / 8.3): same per-form scope as their 4.2/5.2
    # siblings. Without these entries the key collapses to the template's
    # lone Unique=True column ['API Field'] and cross-form reuse of standard
    # fields (kyc_id, whole_name, …) is falsely flagged as a duplicate.
    "WFFormFieldBalayage":        ["API Field", "Code KYC FORM"],
    "WFFormFieldRecertification": ["API Field", "Code KYC FORM"],
    "WFFormFieldInitiation":      ["API Field", "Code KYC FORM"],
    "MailTemplate":          ["Code WF TASK"],
    "WF_EER":                ["Code Etape"],
    "BalayageKYC":           ["Code Balayage"],
    "RecertificationConfig": ["Code Recertif"],
    "InitiationConfig":      ["Code Etape"],
    "ReportingConfig":       ["Code Rapport"],
    "Role":                  ["Code Rôle"],
    "SectionAccess":         ["Section", "Sous-Section"],
}

# ---------------------------------------------------------------------------
# C5 / C6  Required fields per entity.
# Plain strings mean unconditionally required.
# Tuples ("dep_field", "dep_value") mean required only when dep_field == dep_value.
# ---------------------------------------------------------------------------
REQUIRED: Dict[str, List[Any]] = {
    "FicheProjet": [
        # Always required
        "Document", "Module", "Version", "Date",
        "Chef de Projet Vneuron", "Statut", "Client", "Pays",
        "Secteur d'activité", "Type de projet", "Mode d'integration", "Report",
        # Conditional
        ("Nombre d'entités",  "Type de projet", "GR"),
        ("Liste d'entités",   "Type de projet", "GR"),
    ],
    "ScreeningList": [
        "Liste", "Fournisseur", "Fréquence MAJ", "Activée",
        "Seuil Filtrage EER", "Seuil Balayage quotidien", "Seuil Balayage stock initial",
        ("Heure MAJ", "Fréquence MAJ", "Quotidienne"),
    ],
    "ScreeningField":        ["Champ", "Entity Type", "Type", "Obligatoire", "Activé"],
    "NiveauRisque":          ["Code", "Libellé", "valeurMin", "valeurMax", "Valeur", "Couleur"],
    "EntiteRisque":          ["Entité de Risque", "API Key", "Pondération",
                              "Entity Type", "Obligatoire", "Référence Valeurs"],
    "RegleForçage":          ["Condition", "Impact Statut", "Impact Valeur Risque",
                              "Appliqué à", "Priorité"],
    "TypeRelation":          ["Code", "Libellé", "Code Fiche KYC",
                              "Entity Type Client Principal", "Entity Type Relation"],
    "KYCFormField":          ["Code KYC FORM", "Field Name", "API Field",
                              "Field Type", "Data Type", "Multivaleur", "Required"],
    "WFFormField":           ["Code KYC FORM", "Field Name", "API Field",
                              "Field Type", "Data Type", "Multivaleur", "Required"],
    "MailTemplate":          ["Code WF TASK", "Mail Name", "Objet", "Contenu"],
    "WF_EER":                ["Code Etape", "Libellé", "Rôle", "Type Tâche", "Ordre"],
    "BalayageKYC":           ["Code Balayage", "Libellé", "Type Balayage",
                              "Scope Clients", "Fréquence Exec", "Recalcul Risque", "Actif",
                              ("Heure Exec", "Fréquence Exec", "Manuelle")],  # required unless Manual
    "RecertificationConfig": ["Code Recertif", "Niveau Risque", "Fréquence Revue (mois)",
                              "Rôle Initiateur", "Actif"],
    "InitiationConfig":      ["Code Etape", "Libellé", "Action Requise",
                              "Rôle Responsable", "Ordre", "Actif"],
    "ReportingConfig":       ["Code Rapport", "Libellé", "Type Rapport", "Actif"],
    "Role":                  ["Code Rôle", "Libellé Rôle", "Actif"],
    "SectionAccess":         ["Section", "Rôles"],
}

# ---------------------------------------------------------------------------
# C7  Expected data types per field.
# Only fields where a type error is meaningful are listed here.
# ---------------------------------------------------------------------------
TYPES: Dict[str, Dict[str, str]] = {
    "NiveauRisque": {
        "valeurMin": "integer", "valeurMax": "integer", "Valeur": "integer",
    },
    "EntiteRisque": {"Pondération": "integer"},
    "RegleForçage": {"Priorité": "integer"},
    "ScreeningList": {
        "Seuil Filtrage EER": "integer",
        "Seuil Balayage quotidien": "integer",
        "Seuil Balayage stock initial": "integer",
        "Activée": "boolean",
    },
    "ScreeningField": {"Obligatoire": "boolean", "Activé": "boolean"},
    "KYCFormField":   {"Required": "boolean", "Hidden": "boolean",
                       "Disabled": "boolean", "Multivaleur": "boolean"},
    "WFFormField":    {"Required": "boolean", "Hidden": "boolean",
                       "Disabled": "boolean", "Multivaleur": "boolean"},
    "WF_EER":         {"Ordre": "integer"},
    "BalayageKYC":    {"Recalcul Risque": "boolean", "Actif": "boolean"},
    "RecertificationConfig": {"Fréquence Revue (mois)": "integer", "Actif": "boolean"},
    "InitiationConfig":      {"Ordre": "integer", "Actif": "boolean"},
    "ReportingConfig":       {"Actif": "boolean"},
    "Role":                  {"Actif": "boolean"},
}

# ---------------------------------------------------------------------------
# C8  Format constraints (applied via regex at runtime).
# ---------------------------------------------------------------------------
FORMATS: Dict[str, Dict[str, str]] = {
    "FicheProjet":   {"Date": "YYYY-MM-DD"},
    "ScreeningList": {"Heure MAJ": "HH:MM"},
    "BalayageKYC":   {"Heure Exec": "HH:MM"},
}

FORMAT_PATTERNS: Dict[str, str] = {
    # A genuine Excel date cell (datetime at midnight) serialises as
    # "2026-03-06 00:00:00" — tolerate the midnight suffix; a non-midnight
    # time component still fails (real format deviation).
    "YYYY-MM-DD": r"^\d{4}-\d{2}-\d{2}( 00:00:00)?$",
    # Same for time cells: datetime.time(22, 0) serialises as "22:00:00" —
    # tolerate the zero-seconds suffix; non-zero seconds still fail.
    "HH:MM":      r"^\d{2}:\d{2}(:00)?$",
}

# ---------------------------------------------------------------------------
# C9  Enumeration references: field → set of valid values.
# Multi-value fields (separated by ";") are checked value by value.
# ---------------------------------------------------------------------------
ENUMS: Dict[str, Dict[str, Set[str]]] = {
    "ScreeningList": {
        "Fournisseur":    {"DowJones", "UN", "UE", "OFAC",
                           "LexisNexis", "ThomsonReuters", "ListePrivee"},
        "Fréquence MAJ":  {"Quotidienne", "Manuelle"},
    },
    "ScreeningField": {
        "Entity Type": {"PP", "PM", "OBNL"},
    },
    "EntiteRisque": {
        "Entity Type": {"PP", "PM", "OBNL"},
    },
    "RegleForçage": {
        "Impact Statut": {"Blocked", "Pending", "Customer", "None"},
    },
    "TypeRelation": {
        "Entity Type Client Principal": {"PP", "PM", "OBNL"},
        "Entity Type Relation":         {"PP", "PM", "OBNL"},
        "Obligatoire pour type de client principal": {"PP", "PM", "OBNL"},
    },
    "KYCFormField": {
        "Field Type": {"liste de valeurs", "case à cocher",
                       "champ libre", "auto calcule"},
        "Data Type":  {"string", "date", "integer", "boolean",
                       "long", "decimal", "double"},
    },
    "WFFormField": {
        "Field Type": {"liste de valeurs", "case à cocher",
                       "champ libre", "auto calcule"},
        "Data Type":  {"string", "date", "integer", "boolean",
                       "long", "decimal", "double"},
    },
    "WF_EER": {
        "Type Tâche": {"Humaine", "Système"},
    },
    "BalayageKYC": {
        "Type Balayage":   {"Stock", "NouveauxClients", "Ponctuel"},
        "Scope Clients":   {"Customer", "Beneficial", "Pending"},
        "Fréquence Exec":  {"Quotidienne", "Hebdomadaire", "Mensuelle",
                            "Annuelle", "Manuelle"},
    },
    "InitiationConfig": {
        "Action Requise": {"Validation", "Notification", "Import",
                           "Export", "CalculRisque", "Filtrage"},
    },
    "ReportingConfig": {
        "Type Rapport":         {"Liste", "Statistique"},
        "Fréquence Génération": {"Manuelle", "Quotidienne",
                                  "Hebdomadaire", "Mensuelle"},
        "Format Export":        {"PDF", "Excel", "CSV"},
    },
}

# Fields that accept multiple values separated by ";"
MULTI_VALUE_FIELDS: Set[str] = {
    "Entity Type", "Appliqué à", "Scope Clients", "Listes Activées",
    "Rôle", "Rôles", "Rôle Initiateur", "Rôle Validateur",
    "Destinataire Export", "Paramètres Génération",
    "Obligatoire pour type de client principal",
    # TypeRelation entity-type columns accept "PP;PM" composite values
    "Entity Type Client Principal", "Entity Type Relation",
    "Chef de Projet Vneuron", "Réglementation applicable",
    "Secteur d'activité", "Mode d'integration",
}

# ---------------------------------------------------------------------------
# C10  Numeric range constraints per entity: field → (min, max).
# ---------------------------------------------------------------------------
RANGES: Dict[str, Dict[str, Tuple[float, float]]] = {
    "ScreeningList": {
        "Seuil Filtrage EER":           (70, 100),
        "Seuil Balayage quotidien":     (70, 100),
        "Seuil Balayage stock initial": (70, 100),
    },
    "NiveauRisque": {
        "valeurMin": (0, 100),
        "valeurMax": (0, 100),
        "Valeur":    (0, 100),
    },
    "EntiteRisque":      {"Pondération": (1, 9999)},
    "WF_EER":            {"Ordre": (1, 9999), "Délai (jours)": (0, 9999)},
    "RecertificationConfig": {"Fréquence Revue (mois)": (1, 9999)},
    "InitiationConfig":  {"Ordre": (1, 9999)},
}

# ---------------------------------------------------------------------------
# C11  Cross-entity foreign-key rules.
# Each entry: (source_field, target_entity, target_key_column, separator_or_None)
# ---------------------------------------------------------------------------
CROSS_ENTITY_REFS: Dict[str, List[Tuple[str, str, str, Optional[str]]]] = {
    "TypeRelation": [
        ("Code Fiche KYC", "KYCFormField", "Code KYC FORM", ";"),
    ],
    "RegleForçage": [
        # "None" is a valid literal; all other values must exist in NiveauRisque
        ("Impact Valeur Risque", "NiveauRisque", "Code", None),
    ],
    "KYCFormField": [
        # Every KYC form code referenced in TypeRelation must exist here
    ],
    "RecertificationConfig": [
        ("Niveau Risque", "NiveauRisque", "Code", None),
        ("Code Formulaire", "KYCFormField", "Code KYC FORM", None),
    ],
    "BalayageKYC": [
        ("Listes Activées", "ScreeningList", "Liste", ";"),
    ],
    "SectionAccess": [
        ("Rôles", "Role", "Code Rôle", ";"),
    ],
    "WF_EER": [
        ("Rôle", "Role", "Code Rôle", ";"),
        ("Notification", "MailTemplate", "Code WF TASK", ";"),
    ],
    "RecertificationConfig": [
        ("Niveau Risque",   "NiveauRisque", "Code",           None),
        ("Rôle Initiateur", "Role",         "Code Rôle",      ";"),
        ("Rôle Validateur", "Role",         "Code Rôle",      ";"),
        ("Code Formulaire", "KYCFormField", "Code KYC FORM",  None),
    ],
    "InitiationConfig": [
        ("Rôle Responsable", "Role", "Code Rôle", ";"),
    ],
}

# ---------------------------------------------------------------------------
# C12  Which FicheProjet module flag must be active for each entity to be required.
# None = entity is always required, regardless of scope.
# A LIST means logical OR: the module is active when ANY of the listed flags
# is true. Lists start with the real ProjectInfo V1.1 flag names; legacy V2.2
# names are kept last for back-compat with old SFDs (QA Lot A — flag drift).
# ---------------------------------------------------------------------------
# Shared OR-lists (first names = real ProjectInfo V1.1 flags; legacy V2.2
# names kept last for back-compat). Business rule (validated): recertification
# entities are required when periodic OR event-driven recertification is on.
_RECERTIF_FLAGS: List[str] = ["Recertification periodique",
                              "Recertification evenementielle",
                              "Recertification"]           # legacy V2.2
_REPORT_FLAGS:   List[str] = ["Report", "Reportings"]      # V1.1, legacy V2.2

MODULE_FLAGS: Dict[str, Optional[Any]] = {
    "FicheProjet":           None,   # always required (None = no module gate)
    "ScreeningList":         "Filtrage clients",
    "ScreeningField":        "Filtrage clients",
    "NiveauRisque":          "Calcul de risque",
    "EntiteRisque":          "Calcul de risque",
    "RegleForçage":          "Calcul de risque",
    "TypeRelation":          "Entrée en Relation",
    "KYCFormField":          "Entrée en Relation",
    "WFFormField":           "Workflow décisionnel",
    "MailTemplate":          "Workflow post balayage",
    "WF_EER":                "Workflow décisionnel",
    "BalayageKYC":           "Balayage KYC",
    "RecertificationConfig": _RECERTIF_FLAGS,
    "InitiationConfig":      "Initiation",
    "ReportingConfig":       _REPORT_FLAGS,
    "Role":                  None,
    "SectionAccess":         None,
    # ── V1.1 extension (QA Lot B/D) — flag mapping per the QA plan:
    # WFScan* → Balayage KYC ; WFRecertification*/RecertificationRule/
    # Trigger → recertif flags ; WFInitiation* → Initiation ;
    # ReportField/Form → Report. The 2.x screening-block entities
    # (ConfigurationList, ScreeningAction, Queues, Tags) follow
    # 'Filtrage clients' — adjust here if the QA arbitrates otherwise.
    "ConfigurationList":          "Filtrage clients",
    "ScreeningAction":            "Filtrage clients",
    "Files":                      "Filtrage clients",
    "RegleFile":                  "Filtrage clients",
    "Tag":                        "Filtrage clients",
    "WF_Balayage":                "Balayage KYC",
    "WFFormFieldBalayage":        "Balayage KYC",
    "RecertificationRule":        _RECERTIF_FLAGS,
    "WF_Recertification":         _RECERTIF_FLAGS,
    "WFFormFieldRecertification": _RECERTIF_FLAGS,
    # Triggers only exist for EVENT-DRIVEN recertification — gating them on
    # the periodic flag would false-flag SFDs with periodic-only recertif.
    "RecertificationTrigger":     ["Recertification evenementielle",
                                   "Recertification"],     # legacy V2.2
    "WF_Initiation":              "Initiation",
    "WFFormFieldInitiation":      "Initiation",
    "ReportField":                _REPORT_FLAGS,
    "ReportForm":                 _REPORT_FLAGS,
}

# Entities whose PRESENCE is never mandatory (QA Lot D): Tags are optional
# screening metadata; ReportForm sheets only exist when a Report row
# references a generation form — dangling references are C11's job, not
# C1's. When the sheet IS present, every other criterion runs normally.
OPTIONAL_ENTITIES: Set[str] = {"Tag", "ReportForm"}

# Expected columns per entity (Entity column + all field columns).
# Used by C2 to verify column structure.
EXPECTED_COLUMNS: Dict[str, List[str]] = {
    "FicheProjet": [
        "Entity", "Field", "Valeur", "Type", "Format",
        "Separator", "Required", "Reference", "Description",
    ],
    "ScreeningList": [
        "Entity", "Liste", "Fournisseur", "Fréquence MAJ", "Heure MAJ",
        "Seuil Filtrage EER", "Seuil Balayage quotidien",
        "Seuil Balayage stock initial", "Activée",
    ],
    "ScreeningField": [
        "Entity", "Champ", "Entity Type", "Type", "Obligatoire", "Activé",
    ],
    "NiveauRisque": [
        "Entity", "Code", "Libellé", "valeurMin", "valeurMax", "Valeur", "Couleur",
    ],
    "EntiteRisque": [
        "Entity", "Entité de Risque", "API Key", "Pondération",
        "Entity Type", "Obligatoire", "Référence Valeurs",
    ],
    "RegleForçage": [
        "Entity", "Condition", "Impact Statut", "Impact Valeur Risque",
        "Appliqué à", "Priorité",
    ],
    "TypeRelation": [
        "Entity", "Code", "Libellé", "Code Fiche KYC",
        "Entity Type Client Principal", "Entity Type Relation",
        "Obligatoire pour type de client principal",
    ],
    "KYCFormField": [
        "Entity", "Code KYC FORM", "PANEL", "Field Name", "API Field",
        "Field Type", "Data Type", "Format", "Order", "Multivaleur",
        "Min_length", "Max_length", "Required", "Hidden", "Disabled",
        "Min_value", "Max_value", "Default Value", "Reference LOV",
    ],
    "WFFormField": [
        "Entity", "Code KYC FORM", "PANEL", "Field Name", "API Field",
        "Field Type", "Data Type", "Format", "Order", "Multivaleur",
        "Min_length", "Max_length", "Required", "Hidden", "Disabled",
        "Min_value", "Max_value", "Default Value", "Reference LOV",
    ],
    "MailTemplate": [
        "Entity", "Code WF TASK", "Mail Name", "Objet", "Contenu",
        "Destinataire", "CC",
    ],
    "WF_EER": [
        "Entity", "Code Etape", "Libellé", "Rôle", "Type Tâche",
        "Condition Déclenchement", "Transition Accepter", "Transition Rejeter",
        "Délai (jours)", "Notification", "Ordre",
    ],
    "BalayageKYC": [
        "Entity", "Code Balayage", "Libellé", "Type Balayage", "Scope Clients",
        "Fréquence Exec", "Heure Exec", "Listes Activées", "Recalcul Risque", "Actif",
    ],
    "RecertificationConfig": [
        "Entity", "Code Recertif", "Niveau Risque", "Fréquence Revue (mois)",
        "Rôle Initiateur", "Rôle Validateur", "Code Formulaire", "Actif",
    ],
    "InitiationConfig": [
        "Entity", "Code Etape", "Libellé", "Condition Déclenchement",
        "Action Requise", "Rôle Responsable", "Système Cible", "Ordre", "Actif",
    ],
    "ReportingConfig": [
        "Entity", "Code Rapport", "Libellé", "Type Rapport",
        "Paramètres Génération", "Fréquence Génération",
        "Destinataire Export", "Format Export", "Actif",
    ],
    "Role":         ["Entity", "Code Rôle", "Libellé Rôle", "Description", "Actif"],
    "SectionAccess":["Entity", "Section", "Sous-Section", "Description", "Rôles"],
}

# Canonical order of entities in the checklist (must match the checklist columns).
# The first 17 are the historical V2.2 grid; the 15 V1.1-only entities follow
# (QA Lot B — perimeter extension 17 → 32, appended at the END so the existing
# checklist columns never shift). LOV / LOV_List / RSK_List are deliberately
# NOT here — the LOV suite (Suite 2) owns that perimeter.
ENTITY_ORDER: List[str] = [
    "FicheProjet", "ScreeningList", "ScreeningField", "NiveauRisque",
    "EntiteRisque", "RegleForçage", "TypeRelation", "KYCFormField",
    "WFFormField", "MailTemplate", "WF_EER", "BalayageKYC",
    "RecertificationConfig", "InitiationConfig", "ReportingConfig",
    "Role", "SectionAccess",
    # ── V1.1 extension (internal names; V1.1 template names via alias) ──
    "ConfigurationList",            # 2.1 ConfigurationLists
    "ScreeningAction",              # 2.3 ScreeningActions
    "Files",                        # 2.5 Queues          (Queue)
    "RegleFile",                    # 2.6 QueueRules      (QueueRule)
    "Tag",                          # 2.7 Tags
    "WF_Balayage",                  # 6.2 WF_Scan         (WFScan)
    "WFFormFieldBalayage",          # 6.3 WF_Scan_Forms   (WFScanFormField)
    "RecertificationRule",          # 7.2 RecertificationRules
    "WF_Recertification",           # 7.3 WF_Recertification (WFRecertification)
    "WFFormFieldRecertification",   # 7.4 WF_Recertification_Forms
    "RecertificationTrigger",       # 7.5 RecertificationTriggers
    "WF_Initiation",                # 8.2 WF_Initiation   (WFInitiation)
    "WFFormFieldInitiation",        # 8.3 WF_Initiation_Forms
    "ReportField",                  # 9.2 Report_Fields
    "ReportForm",                   # 9.3 Report_Forms
]


# =============================================================================
# SFD DATA READER
# Reads the SFD file and maps entity names to their sheet data.
# Sheet discovery uses the "Entity" column rather than sheet names,
# so the plugin is resilient to sheet renaming.
# =============================================================================

def _norm_col(name: Any) -> str:
    """Column-name normalisation: trim + typographic apostrophe (’ U+2019)
    → straight quote, so template-declared names and SFD headers match
    regardless of which glyph the author typed (QA Lot B finding)."""
    return str(name).replace("’", "'").strip()


class SheetData:
    """Lightweight container for one SFD sheet."""

    def __init__(self, sheet_name: str, header: Dict[str, int], rows: List[tuple]):
        self.sheet_name = sheet_name
        self.header     = header    # column_name → column_index
        self.rows       = rows      # list of data tuples (section separators removed)

    def col(self, field: str) -> List[Any]:
        """Return all non-None values in a named column."""
        idx = self.header.get(field)
        if idx is None:
            return []
        return [r[idx] for r in self.rows if idx < len(r) and r[idx] is not None]

    def val(self, row: tuple, field: str) -> Any:
        """Return the value of a named field in a row tuple."""
        idx = self.header.get(field)
        return row[idx] if idx is not None and idx < len(row) else None


def read_sfd(path: str) -> Dict[str, SheetData]:
    """
    Load all entity sheets from the SFD.

    For each sheet that has an 'Entity' column, the function reads
    the distinct entity name from that column (e.g. 'ScreeningList').
    If exactly one entity name is found in the column, the sheet is
    indexed under that name.

    This strategy is deliberately independent of sheet names so that
    SFD files using old numbering (like '4.1a ScreeningLists') or new
    numbering ('2.1 ScreeningLists') are handled identically.
    """
    wb      = load_workbook(path, read_only=True)
    result  = {}

    for sname in wb.sheetnames:
        ws   = wb[sname]
        rows = [r for r in ws.iter_rows(values_only=True) if any(v for v in r)]
        if len(rows) < 2:
            continue

        # Build the header map from the first non-empty row
        hdr = {_norm_col(v): i for i, v in enumerate(rows[0]) if v is not None}
        if "Entity" not in hdr:
            continue   # not an entity sheet

        # Find the single entity name declared in the Entity column
        e_col  = hdr["Entity"]
        names  = {
            str(r[e_col]).strip()
            for r in rows[1:]
            if e_col < len(r) and r[e_col] is not None and str(r[e_col]).strip()
        }
        if len(names) != 1:
            continue   # ambiguous or empty — skip

        entity_name = names.pop()

        # Remove section-separator rows (rows with only one non-null value)
        data_rows = [r for r in rows[1:] if sum(1 for v in r if v is not None) > 1]

        result[entity_name] = SheetData(sname, hdr, data_rows)

    wb.close()
    return result


def read_fiche_projet(sfd_entities: Dict[str, SheetData]) -> Dict[str, Any]:
    """Extract Field → Valeur pairs from the FicheProjet entity sheet."""
    fp = sfd_entities.get("FicheProjet")
    if not fp:
        return {}
    field_idx  = fp.header.get("Field")
    valeur_idx = fp.header.get("Valeur")
    if field_idx is None or valeur_idx is None:
        return {}
    return {
        str(r[field_idx]).strip(): r[valeur_idx]
        for r in fp.rows
        if field_idx < len(r) and r[field_idx] is not None
    }


def read_lqt(sfd_path: str) -> Dict[str, Set[str]]:
    """
    Read all LQT_* and L_* reference tables from the SFD.
    Returns {sheet_name: set_of_codes}.
    """
    wb     = load_workbook(sfd_path, read_only=True)
    tables = {}
    for sname in wb.sheetnames:
        if not (sname.startswith("LQT_") or sname.startswith("L_")):
            continue
        ws   = wb[sname]
        rows = [r for r in ws.iter_rows(values_only=True) if any(v for v in r)]
        if len(rows) < 2:
            continue
        hdr = {str(v).strip(): i for i, v in enumerate(rows[0]) if v is not None}
        col = hdr.get("Code", 0)
        tables[sname] = {
            str(r[col]).strip()
            for r in rows[1:]
            if col < len(r) and r[col] is not None
        }
    wb.close()
    return tables


# =============================================================================
# CHECKLIST READER / WRITER
# Reads the checklist structure to map (entity, criterion) to cell addresses,
# then writes results into those cells.
# =============================================================================

class ChecklistIO:
    """
    Reads the checklist layout from rows 2 (entity headers) and 4+ (criteria),
    then exposes a write_result() method that targets the right cell.

    This keeps the checklist layout flexible: as long as the entity names in
    row 2 and the criterion IDs in column A are consistent with ENTITY_ORDER
    and the criteria list, the positions will be detected correctly.
    """

    HEADER_ROW     = 2   # entity names (merged across Statut + Commentaire)
    DATA_ROW_START = 4   # first criterion row
    CRIT_COL       = 1   # column A

    STATUS_STYLE = {
        "Conforme":     ("D5F5E3", "1E8449"),
        "Partiel":      ("FDEBD0", "784212"),
        "Non-conforme": ("FADBD8", "922B21"),
        "N/A":          (None,    "7F8C8D"),
    }

    def __init__(self, path: str):
        self.path = path
        self.wb   = load_workbook(path)
        self.ws   = self.wb["Checklist"]

        # Discover criteria: column A, rows 4+
        self._criteria: Dict[str, int] = {}   # criterion_id → row number
        row = self.DATA_ROW_START
        while True:
            val = self.ws.cell(row=row, column=self.CRIT_COL).value
            if not val:
                break
            self._criteria[str(val).strip()] = row
            row += 1

        # Discover entity columns: row 2, every 2 columns starting from E (col 5)
        self._entity_cols: Dict[str, int] = {}  # entity_name → statut_column_index
        col = 5   # column E
        while True:
            cell_val = self.ws.cell(row=self.HEADER_ROW, column=col).value
            if not cell_val:
                break
            # Cell content may be "EntityName\n1.1 SheetRef"
            name = str(cell_val).split("\n")[0].strip()
            if name:
                self._entity_cols[name] = col
            col += 2   # skip the Commentaire column

    def is_structural_na(self, entity: str, criterion: str) -> bool:
        """True if the cell was pre-set as structural N/A in the checklist."""
        if entity not in self._entity_cols or criterion not in self._criteria:
            return False
        row = self._criteria[criterion]
        col = self._entity_cols[entity]
        return self.ws.cell(row=row, column=col).value == "N/A"

    def write_result(self, entity: str, criterion: str,
                     status: str, note: str, dry_run: bool = False) -> None:
        """Write a status + note into the (entity, criterion) cell pair."""
        if entity not in self._entity_cols or criterion not in self._criteria:
            return
        row  = self._criteria[criterion]
        scol = self._entity_cols[entity]
        ccol = scol + 1

        if dry_run:
            return

        bg, fg = self.STATUS_STYLE.get(status, (None, "2C2C2A"))

        sc           = self.ws.cell(row=row, column=scol, value=status)
        sc.font      = Font(name="Calibri", size=9, bold=(status != "N/A"), color=fg)
        sc.alignment = Alignment(horizontal="center", vertical="center")
        if bg:
            sc.fill = PatternFill("solid", fgColor=bg)

        cc           = self.ws.cell(row=row, column=ccol, value=note or None)
        cc.font      = Font(name="Calibri", size=8, italic=True, color="555555")
        cc.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

    def stamp_run(self, template_name: str, sfd_name: str,
                  crit_fail: int = 0, crit_all: int = 0,
                  crit_pct: float = 0.0, global_verdict: str = "") -> None:
        """Write run metadata and criticality scores into the Récap sheet.

        The Récap carries an AUTHORED summary table (title in row 1, headers
        in row 3, one COUNTIFS row per entity from row 4). The legacy version
        of this method wrote into fixed cells A1/A3:B6 and destroyed the
        table's headers and first entity rows (QA finding). The metadata
        block is now appended BELOW the table — never over it.
        """
        try:
            ws_recap = self.wb["Récap"]
            ts = datetime.now().strftime("%Y-%m-%d %H:%M")
            start = (ws_recap.max_row or 0) + 2

            title = ws_recap.cell(row=start, column=1)
            title.value = "Métadonnées d'exécution (revue automatique)"
            title.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            title.fill = PatternFill("solid", fgColor="1B2631")

            rows = [
                ("Date d'exécution",                    ts),
                ("Template",                            template_name),
                ("SFD",                                 sfd_name),
                ("Criticité non-conforme (score)",      crit_fail),
                ("Criticité totale applicable (score)", crit_all),
                ("Taux de non-conformité (%)",          round(crit_pct, 1)),
                ("Verdict global",                      global_verdict),
            ]
            for i, (k, v) in enumerate(rows, start=start + 1):
                ws_recap.cell(row=i, column=1, value=k).font = \
                    Font(name="Calibri", size=10, bold=True)
                ws_recap.cell(row=i, column=2, value=v).font = \
                    Font(name="Calibri", size=10)

            # Colour the verdict cell
            verdict_colors = {
                "Conforme":  ("D5F5E3", "1E8449"),
                "Mineur":    ("FEF9E7", "9A7D0A"),
                "Majeur":    ("FDEBD0", "784212"),
                "Bloquant":  ("FADBD8", "922B21"),
            }
            bg, fg = verdict_colors.get(global_verdict, (None, "2C2C2C"))
            vc = ws_recap.cell(row=start + len(rows), column=2)
            vc.font = Font(name="Calibri", size=10, bold=True, color=fg)
            if bg:
                vc.fill = PatternFill("solid", fgColor=bg)
        except Exception:
            pass   # metadata is non-critical

    def save(self) -> None:
        self.wb.save(self.path)


# =============================================================================
# CHECK FUNCTIONS  C1 – C12
# Each function returns (status, note).
# status ∈ {"Conforme", "Partiel", "Non-conforme", "N/A"}
# =============================================================================

Result = Tuple[str, str]   # (status, note)


def _fp_value_items(sdata: SheetData) -> Dict[str, Any]:
    """FicheProjet parameters as {Field → Valeur}.

    FicheProjet is a KEY-VALUE sheet: its parameters (`Type de projet`,
    `Document`, …) are ROWS of the `Field` column, not column headers.
    C7/C8/C9/C10 use this map to validate parameter VALUES the same way
    they validate column values on regular entities (QA finding: the
    column-oriented scan silently skipped every FicheProjet constraint —
    e.g. `Type de projet='Nouveau déploiement'` ∉ LQT_ProjectType passed
    as Conforme)."""
    out: Dict[str, Any] = {}
    field_idx  = sdata.header.get("Field")
    valeur_idx = sdata.header.get("Valeur")
    if field_idx is None or valeur_idx is None:
        return out
    for row in sdata.rows:
        f = row[field_idx] if field_idx < len(row) else None
        if f is not None:
            out[_norm_col(f)] = row[valeur_idx] if valeur_idx < len(row) else None
    return out


def _flag(fp_flags: Dict, key: str) -> Any:
    """
    Look up a FicheProjet module flag by name, tolerating minor
    encoding differences (e.g. 'Workflow décisionnel' vs 'Workflow decisionnel').
    Returns the value, or None if not found.
    """
    # Exact match first
    if key in fp_flags:
        return fp_flags[key]
    # Accent-insensitive fallback via ASCII normalisation
    import unicodedata
    def norm(s: str) -> str:
        return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode()
    target = norm(key).lower()
    for k, v in fp_flags.items():
        if norm(str(k)).lower() == target:
            return v
    return None


def _flag_declared(fp_flags: Dict, key: str) -> bool:
    """True if the FicheProjet row for this flag exists at all (regardless of
    value) — distinguishes 'flag introuvable' from 'flag non renseigné'."""
    if key in fp_flags:
        return True
    import unicodedata
    def norm(s: str) -> str:
        return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode()
    target = norm(key).lower()
    return any(norm(str(k)).lower() == target for k in fp_flags)


def _module_flag_state(fp_flags: Dict, flags: Any) -> Tuple[str, str]:
    """Resolve a MODULE_FLAGS entry (str or list[str] = logical OR) against
    the FicheProjet flags. Returns (state, flag_label):

      state ∈ {"active", "inactive", "empty", "missing"}
        active   — at least one flag is True (flag_label = the matching flag)
        inactive — at least one flag is declared and ALL declared are False
        empty    — declared but value(s) empty (scope undecided)
        missing  — none of the names exists in FicheProjet

    flag_label is the flag name to use in messages (the matched/first
    declared name, or the preferred first name when missing).
    """
    names = [flags] if isinstance(flags, str) else list(flags or [])
    declared: List[Tuple[str, Any]] = []
    for name in names:
        if _flag_declared(fp_flags, name):
            declared.append((name, _flag(fp_flags, name)))

    for name, val in declared:
        if val is True:
            return "active", name
    if declared and all(val is False for _, val in declared):
        return "inactive", declared[0][0]
    if declared:
        # at least one declared with an empty / non-boolean value
        first_empty = next((n for n, v in declared if v is not False), declared[0][0])
        return "empty", first_empty
    return "missing", names[0] if names else "?"


def c1_presence(entity: str, sdata: Optional[SheetData],
                fp_flags: Dict) -> Result:
    """Does the entity sheet exist in the SFD and contain at least one data row?"""
    if sdata and sdata.rows:
        return "Conforme", f"Feuille présente ({sdata.sheet_name}, {len(sdata.rows)} ligne(s))."

    if entity in OPTIONAL_ENTITIES:
        return "N/A", ("Entité optionnelle — présence non exigée "
                       "(les références pendantes sont vérifiées par C11).")

    module = MODULE_FLAGS.get(entity)

    if module is None:
        return "Non-conforme", "Entité toujours requise mais absente du SFD."

    state, flag_name = _module_flag_state(fp_flags, module)
    if state == "inactive":
        return "N/A", f"Module '{flag_name}' non activé (FicheProjet = false)."
    if state == "active":
        return "Non-conforme", f"Feuille absente. Module '{flag_name}' est actif dans FicheProjet."
    if state == "empty":
        # Flag row exists but its Valeur is empty — scope undecided.
        return "Non-conforme", (
            f"Feuille absente et flag '{flag_name}' non renseigné dans FicheProjet "
            "(valeur vide — périmètre indéterminé)."
        )
    return "Non-conforme", f"Feuille absente. Flag '{flag_name}' introuvable dans FicheProjet."


def c2_columns(entity: str, sdata: SheetData, schema=None) -> Result:
    """Are all expected columns present?

    Source of `expected` columns:
      - if `schema` is provided (template-driven path) → schema.expected_columns[entity]
      - else → the legacy hardcoded EXPECTED_COLUMNS dict

    The "Entity" column is a Shape-A *format marker*, not a data column:
    V1.1 Shape-B client SFDs (sheet-prefix naming, e.g. "2.2 ScreeningLists")
    legitimately don't carry it. It is therefore required only when the sheet
    itself is Shape A (i.e. actually has an Entity column) and never counted
    as missing or extra.

    FicheProjet is special-cased: its sheet is key-value
    (Field/Valeur pairs), not a regular data table. The template's "Fields"
    for FicheProjet are *parameter names* (Document, Module, …) — they
    appear as VALUES in the Field column, not as column headers. So C2 for
    FicheProjet always uses the hardcoded structural columns
    [Entity, Field, Valeur, Type, Format, Separator, Required, Reference,
    Description]. The presence of each parameter row is C5/C6's job.
    """
    if entity == "FicheProjet":
        expected = EXPECTED_COLUMNS.get(entity, [])
    elif schema is not None and entity in schema.expected_columns:
        expected = list(schema.expected_columns[entity])
    else:
        expected = EXPECTED_COLUMNS.get(entity, [])

    if not expected:
        return "N/A", "Aucune définition de colonnes pour cette entité."

    if entity != "FicheProjet":
        expected = [c for c in expected if c != "Entity"]
        if "Entity" in sdata.header:
            expected = ["Entity"] + expected

    missing = [c for c in expected if c not in sdata.header]
    extra   = [c for c in sdata.header if c not in expected and c != "Entity"]

    if missing:
        return "Non-conforme", f"Colonnes manquantes : {missing}."
    if extra:
        return "Partiel", f"Structure conforme. Colonnes supplémentaires : {extra}."
    return "Conforme", f"Les {len(expected)} colonnes attendues sont présentes."


def c3_cardinality(entity: str, sdata: SheetData) -> Result:
    """Does the entity have the minimum required number of rows?"""
    if entity == "FicheProjet":
        return "N/A", "Entité à enregistrement unique — cardinalité non applicable."

    n    = len(sdata.rows)
    rule = CARDINALITY.get(entity)
    if rule is None:
        return "Conforme", f"{n} ligne(s) de données (pas de minimum défini)."

    minimum, desc = rule
    if n < minimum:
        return "Non-conforme", f"{n} ligne(s), minimum requis = {minimum}. {desc}."
    return "Conforme", f"{n} ligne(s) ≥ minimum {minimum}. {desc}."


def c4_uniqueness(entity: str, sdata: SheetData, schema=None) -> Result:
    """Are primary-key values unique (no duplicates)?

    Key source:
      - schema.keys[entity]  if non-empty (template Unique=true rows)
      - else KEYS[entity]    (legacy hardcoded — many entities still need this
                              because the V2.2 template's `Unique` column is
                              incompletely filled)
    """
    if entity == "FicheProjet":
        return "N/A", "Entité paramétrique — unicité assurée par design."

    # Union of (template Unique=true) ∪ (hardcoded KEYS). The V2.2 template's
    # Unique column doesn't yet declare composite keys (e.g. EntiteRisque is
    # ["API Key"] in the template but ["API Key", "Entity Type"] in code).
    # Until the template catches up, take the union — stricter than either,
    # never less strict.
    schema_keys = schema.keys.get(entity) if schema is not None else []
    legacy_keys = KEYS.get(entity) or []

    # V1.1 ScreeningLists carries one row per *sub-list* (Sous-liste) — the
    # V2.2 single-column key ["Liste"] would flag every sub-list of the same
    # provider as a duplicate. Use the natural V1.1 composite key when the
    # sheet has the V1.1 layout.
    if entity == "ScreeningList" and "Sous-liste" in sdata.header:
        legacy_keys = ["Configuration List", "Liste", "Sous-liste"]

    seen: Set[str] = set()
    key_cols: List[str] = []
    for c in legacy_keys + (schema_keys or []):
        if c not in seen:
            seen.add(c)
            key_cols.append(c)
    if not key_cols:
        return "N/A", "Aucune clé définie pour cette entité."

    # Ignore key columns the sheet doesn't carry (V1.1 vs V2.2 layout
    # differences) — verify uniqueness on the columns that DO exist.
    absent   = [c for c in key_cols if c not in sdata.header]
    key_cols = [c for c in key_cols if c in sdata.header]
    if not key_cols:
        return "N/A", f"Colonnes clés absentes : {absent}."

    seen: Set[tuple] = set()
    dups: List[tuple] = []
    for row in sdata.rows:
        key = tuple(
            str(sdata.val(row, c) or "").strip() for c in key_cols
        )
        if key in seen:
            dups.append(key)
        else:
            seen.add(key)

    if dups:
        sample = dups[:3]
        suffix = f" (+{len(dups)-3})" if len(dups) > 3 else ""
        return "Non-conforme", f"Doublons sur {key_cols} : {sample}{suffix}."
    return "Conforme", f"Unicité vérifiée sur {key_cols} ({len(seen)} valeur(s) distincte(s))."


def _required_rules_for(entity: str, schema) -> List[Any]:
    """Return a legacy-format `rules` list (strings = unconditional,
    3-tuples (field, dep_field, dep_value) = conditional) sourced from the
    template schema when present, else from the hardcoded REQUIRED dict."""
    if schema is None:
        return REQUIRED.get(entity, [])
    uncond = list(schema.required_unconditional.get(entity, []))
    cond   = schema.required_conditional.get(entity, {})
    if not uncond and not cond:
        return REQUIRED.get(entity, [])
    rules: List[Any] = list(uncond)
    for fname, (dep_field, op, dep_value) in cond.items():
        if op == "!=":
            rules.append((fname, dep_field, f"!={dep_value}"))
        else:
            rules.append((fname, dep_field, dep_value))
    return rules


def c5_c6_required(entity: str, sdata: SheetData, schema=None) -> Result:
    """
    C5 + C6 combined: are required fields filled?
    Unconditionally required fields are C5; conditional ones are C6.
    We run them together because they share the same data scan.
    """
    rules = _required_rules_for(entity, schema)
    if not rules:
        return "Conforme", "Aucune règle de champ obligatoire définie."

    # FicheProjet is key-value — check Valeur column
    if entity == "FicheProjet":
        return _c5_fiche_projet(sdata, rules)

    issues: List[str] = []

    for rule in rules:
        if isinstance(rule, str):
            # Unconditional required field
            fname = rule
            if fname not in sdata.header:
                issues.append(f"'{fname}' (colonne absente)")
                continue
            idx = sdata.header[fname]
            empty_rows = [
                i + 1 for i, r in enumerate(sdata.rows)
                if idx >= len(r) or r[idx] is None
            ]
            if empty_rows:
                s = empty_rows[:3]
                sfx = f" (+{len(empty_rows)-3})" if len(empty_rows) > 3 else ""
                issues.append(f"'{fname}' vide en ligne(s) {s}{sfx}")

        elif isinstance(rule, tuple) and len(rule) == 3:
            # Conditional: (field_name, dep_field, dep_value)
            fname, dep_field, dep_value = rule
            if fname not in sdata.header or dep_field not in sdata.header:
                continue
            fidx  = sdata.header[fname]
            didx  = sdata.header[dep_field]
            for i, row in enumerate(sdata.rows):
                dep_val = str(row[didx] or "").strip() if didx < len(row) else ""
                # For "Heure Exec": required when Fréquence != "Manuelle"
                if "!=" in str(dep_value):
                    negated = dep_value.replace("!=", "").strip()
                    triggered = (dep_val != negated and dep_val != "")
                else:
                    triggered = (dep_val == dep_value)
                if triggered:
                    tgt = row[fidx] if fidx < len(row) else None
                    if tgt is None or str(tgt).strip() == "":
                        issues.append(
                            f"'{fname}' vide à ligne {i+1} "
                            f"(condition '{dep_field}={dep_value}' satisfaite)"
                        )

    if not issues:
        return "Conforme", f"Tous les champs obligatoires sont renseignés ({len(rules)} règle(s))."
    ratio = len(issues) / max(len(rules), 1)
    status = "Non-conforme" if ratio >= 0.5 else "Partiel"
    return status, f"Champs obligatoires non remplis : {issues[:4]}."


def _c5_fiche_projet(sdata: SheetData, rules: List[Any]) -> Result:
    """Special case of C5 for FicheProjet (key-value rows).

    The Required column carries three kinds of values:
      - True / "true"            → unconditionally required (C5)
      - "<Field> = <Value>"      → required when the referenced FicheProjet
                                   field holds that value (C6) — e.g.
                                   "Module = KYC" makes every module-scope
                                   flag mandatory on a KYC SFD
      - "<Field> != <Value>"     → required unless the field holds that value
    """
    field_idx  = sdata.header.get("Field")
    valeur_idx = sdata.header.get("Valeur")
    req_idx    = sdata.header.get("Required")
    if field_idx is None or valeur_idx is None:
        return "Non-conforme", "Colonnes 'Field' ou 'Valeur' absentes de FicheProjet."

    # Field → Valeur map, to evaluate conditional Required expressions.
    fp_map: Dict[str, Any] = {}
    for row in sdata.rows:
        f = row[field_idx] if field_idx < len(row) else None
        if f is not None:
            fp_map[str(f).strip()] = row[valeur_idx] if valeur_idx < len(row) else None

    def _matches(cur: Any, want: str) -> bool:
        cur_s = "" if cur is None else str(cur).strip().lower()
        return cur_s == str(want).strip().lower()

    missing: List[str] = []
    cond_missing: List[str] = []
    for row in sdata.rows:
        req = row[req_idx] if req_idx is not None and req_idx < len(row) else None
        val = row[valeur_idx] if valeur_idx < len(row) else None
        fld = (str(row[field_idx]).strip()
               if field_idx < len(row) and row[field_idx] is not None else "?")
        empty = val is None or str(val).strip() == ""

        if req is True or str(req).strip().lower() == "true":
            if empty:
                missing.append(fld)
        elif isinstance(req, str) and "=" in req:
            if "!=" in req:
                dep_field, _, dep_value = req.partition("!=")
                triggered = not _matches(fp_map.get(dep_field.strip()), dep_value)
            else:
                dep_field, _, dep_value = req.partition("=")
                triggered = _matches(fp_map.get(dep_field.strip()), dep_value)
            if triggered and empty:
                cond_missing.append(f"'{fld}' (si {req.strip()})")

    if missing or cond_missing:
        parts = []
        if missing:
            parts.append(f"Required=true sans valeur : {missing[:5]}")
        if cond_missing:
            sfx = f" (+{len(cond_missing) - 5})" if len(cond_missing) > 5 else ""
            parts.append(f"conditionnels sans valeur : {cond_missing[:5]}{sfx}")
        return "Non-conforme", "Valeur manquante — " + " ; ".join(parts) + "."
    return "Conforme", "Tous les champs Required (inconditionnels et conditionnels) ont une valeur."


def c7_types(entity: str, sdata: SheetData, schema=None) -> Result:
    """Do field values match their declared data types?

    Type source: schema.field_types[entity] if non-empty (template-driven),
    else the legacy hardcoded TYPES dict. Only integer/boolean are actually
    enforced; string/date are accepted as-is (date format is C8's job).
    """
    if schema is not None and schema.field_types.get(entity):
        type_map = schema.field_types[entity]
    else:
        type_map = TYPES.get(entity, {})
    if not type_map:
        return "Conforme", "Aucune règle de type définie pour cette entité."

    issues: List[str] = []

    # FicheProjet is key-value: validate the Valeur of each Field row.
    if entity == "FicheProjet":
        fp = _fp_value_items(sdata)
        for fname, ftype in type_map.items():
            val = fp.get(_norm_col(fname))
            if val is None:
                continue
            if ftype == "integer":
                try:
                    int(str(val).split(".")[0])
                except ValueError:
                    issues.append(f"'{fname}'={val!r} (attendu: integer)")
            elif ftype == "boolean":
                if str(val).lower() not in ("true", "false", "1", "0"):
                    issues.append(f"'{fname}'={val!r} (attendu: boolean)")
        if not issues:
            return "Conforme", f"Types conformes sur {len(type_map)} champ(s) vérifié(s)."
        status = "Non-conforme" if len(issues) >= 3 else "Partiel"
        return status, f"Erreur(s) de type : {'; '.join(issues[:4])}."

    for fname, ftype in type_map.items():
        if fname not in sdata.header:
            continue
        idx = sdata.header[fname]
        for i, row in enumerate(sdata.rows):
            val = row[idx] if idx < len(row) else None
            if val is None:
                continue
            if ftype == "integer":
                try:
                    int(str(val).split(".")[0])
                except ValueError:
                    issues.append(f"'{fname}'={val!r} (attendu: integer, ligne {i+1})")
            elif ftype == "boolean":
                if str(val).lower() not in ("true", "false", "1", "0"):
                    issues.append(f"'{fname}'={val!r} (attendu: boolean, ligne {i+1})")

    if not issues:
        return "Conforme", f"Types conformes sur {len(type_map)} champ(s) vérifié(s)."
    status = "Non-conforme" if len(issues) >= 3 else "Partiel"
    return status, f"Erreur(s) de type : {'; '.join(issues[:4])}."


def c8_formats(entity: str, sdata: SheetData, schema=None) -> Result:
    """Do formatted fields respect their declared format (YYYY-MM-DD, HH:MM, …)?

    Format source: schema.format_codes[entity] if non-empty (template-driven),
    else the legacy hardcoded FORMATS dict. FORMAT_PATTERNS (regex per code)
    stays hardcoded — it's an interpretation rule, not a template fact.
    """
    if schema is not None and schema.format_codes.get(entity):
        fmt_map = schema.format_codes[entity]
    else:
        fmt_map = FORMATS.get(entity, {})
    if not fmt_map:
        return "N/A", "Aucun format imposé dans ce schéma d'entité."

    issues: List[str] = []

    # FicheProjet is key-value: validate the Valeur of each Field row.
    if entity == "FicheProjet":
        fp = _fp_value_items(sdata)
        for fname, fmt in fmt_map.items():
            val = fp.get(_norm_col(fname))
            if val is None:
                continue
            pattern = re.compile(FORMAT_PATTERNS.get(fmt, ".*"))
            if not pattern.match(str(val).strip()):
                issues.append(f"'{fname}'={val!r} (attendu: {fmt})")
        if not issues:
            return "Conforme", f"Formats vérifiés sur {len(fmt_map)} champ(s)."
        return "Non-conforme", f"Format non respecté : {'; '.join(issues[:4])}."

    for fname, fmt in fmt_map.items():
        if fname not in sdata.header:
            continue
        pattern = re.compile(FORMAT_PATTERNS.get(fmt, ".*"))
        idx     = sdata.header[fname]
        for i, row in enumerate(sdata.rows):
            val = row[idx] if idx < len(row) else None
            if val is not None and not pattern.match(str(val).strip()):
                issues.append(f"'{fname}'={val!r} (attendu: {fmt}, ligne {i+1})")

    if not issues:
        return "Conforme", f"Formats vérifiés sur {len(fmt_map)} champ(s)."
    return "Non-conforme", f"Format non respecté : {'; '.join(issues[:4])}."


_LIST_TARGET_RX = re.compile(
    r"^(?P<prefix>LQT|LOV|RSK)\s*\[\s*(?:Liste|List|Code)\s*=\s*(?P<name>[^\]]+)\s*\]$",
    re.IGNORECASE,
)


def _list_target_candidates(target: str) -> List[str]:
    """Translate a template `LIST:` Reference target into the extractor's
    lookup keys. V1.1 templates write `LQT[Liste=DocumentType]` while the
    extractor exposes that list as `LQT_DocumentType`; legacy plain targets
    (`LQT_DocumentType`, `DocumentType`) pass through with prefix fallbacks."""
    t = (target or "").strip()
    if not t:
        return []
    m = _LIST_TARGET_RX.match(t)
    if m:
        prefix = m.group("prefix").upper()
        name   = m.group("name").strip()
        return [f"{prefix}_{name}", name, t]
    return [t, f"LQT_{t}", f"LOV_{t}"]


def c9_lov(entity: str, sdata: SheetData, lqt: Dict[str, Set[str]], schema=None) -> Result:
    """Do field values appear in their declared enumeration or LQT table?

    Sources of valid values (merged):
      - schema.enums[entity]      — inline enum lists (Reference="a;b;c")
      - schema.list_refs[entity]  — Reference="LIST:<target>" lookups, where
        <target> is `LQT[Liste=X]` (V1.1) or a plain sheet name (legacy)
      - legacy hardcoded ENUMS    — fallback for entities not covered above

    Multi-value detection: schema.multi_value_fields[entity] ∪ legacy MULTI_VALUE_FIELDS.
    """
    # Build the effective {field → set(valid_values)} map.
    enum_map: Dict[str, Set[str]] = {}
    if schema is not None:
        for fname, vals in (schema.enums.get(entity) or {}).items():
            enum_map[fname] = set(vals)
        for fname, list_target in (schema.list_refs.get(entity) or {}).items():
            for cand in _list_target_candidates(list_target):
                if cand in lqt:
                    enum_map.setdefault(fname, set()).update(lqt[cand])
                    break
    if not enum_map:
        enum_map = ENUMS.get(entity, {})
    if not enum_map:
        return "Conforme", "Aucune contrainte LOV définie pour cette entité."

    issues: List[str] = []
    schema_multi: Set[str] = (schema.multi_value_fields.get(entity, set())
                              if schema is not None else set())

    # FicheProjet is key-value: validate the Valeur of each Field row
    # against its declared LOV (e.g. Type de projet ∈ LQT_ProjectType).
    if entity == "FicheProjet":
        fp = _fp_value_items(sdata)
        for fname, valid in enum_map.items():
            raw = fp.get(_norm_col(fname))
            if raw is None:
                continue
            is_multi    = (fname in MULTI_VALUE_FIELDS) or (fname in schema_multi)
            valid_lower = {_norm_col(v).lower() for v in valid}
            parts = ([p.strip() for p in str(raw).split(";") if p.strip()]
                     if is_multi else [str(raw).strip()])
            for part in parts:
                part_n = _norm_col(part).lower()
                if part and part_n != "none" and part_n not in valid_lower:
                    issues.append(f"'{fname}'='{part}'")
        if not issues:
            return "Conforme", "Toutes les valeurs sont dans les LOV déclarées."
        status = "Non-conforme" if len(issues) >= 3 else "Partiel"
        return status, f"Valeur(s) hors LOV : {'; '.join(issues[:5])}."

    for fname, valid in enum_map.items():
        if fname not in sdata.header:
            continue
        idx       = sdata.header[fname]
        is_multi  = (fname in MULTI_VALUE_FIELDS) or (fname in schema_multi)

        # Lowercase + apostrophe-normalised copy for tolerant matching
        valid_lower = {_norm_col(v).lower() for v in valid}

        for row in sdata.rows:
            raw = row[idx] if idx < len(row) else None
            if raw is None:
                continue
            parts = (
                [p.strip() for p in str(raw).split(";") if p.strip()]
                if is_multi
                else [str(raw).strip()]
            )
            for part in parts:
                # "None" is acceptable as a literal no-value marker
                part_n = _norm_col(part).lower()
                if part and part_n != "none" and part_n not in valid_lower:
                    issues.append(f"'{fname}'='{part}'")

    if not issues:
        return "Conforme", "Toutes les valeurs sont dans les LOV déclarées."
    status = "Non-conforme" if len(issues) >= 3 else "Partiel"
    return status, f"Valeur(s) hors LOV : {'; '.join(issues[:5])}."


def c10_ranges(entity: str, sdata: SheetData, schema=None) -> Result:
    """Are numeric values within their declared min/max bounds?

    Range source: schema.ranges[entity] if non-empty (template-driven),
    else the legacy hardcoded RANGES dict.
    """
    if schema is not None and schema.ranges.get(entity):
        range_map = schema.ranges[entity]
    else:
        range_map = RANGES.get(entity, {})
    if not range_map:
        return "N/A", "Aucune contrainte numérique définie pour cette entité."

    issues: List[str] = []

    # FicheProjet is key-value: validate the Valeur of each Field row.
    if entity == "FicheProjet":
        fp = _fp_value_items(sdata)
        for fname, (mn, mx) in range_map.items():
            val = fp.get(_norm_col(fname))
            if val is None:
                continue
            try:
                n = float(str(val).split(".")[0])
                if mn is not None and n < float(mn):
                    issues.append(f"'{fname}'={val} < min({mn})")
                elif mx is not None and n > float(mx):
                    issues.append(f"'{fname}'={val} > max({mx})")
            except (ValueError, TypeError):
                pass  # type errors are caught by C7
        if not issues:
            return "Conforme", f"Plages numériques respectées sur {len(range_map)} champ(s)."
        status = "Non-conforme" if len(issues) > 2 else "Partiel"
        return status, f"Hors bornes : {'; '.join(issues[:4])}."

    for fname, (mn, mx) in range_map.items():
        if fname not in sdata.header:
            continue
        idx = sdata.header[fname]
        for i, row in enumerate(sdata.rows):
            val = row[idx] if idx < len(row) else None
            if val is None:
                continue
            try:
                n = float(str(val).split(".")[0])
                # Template-derived bounds may be one-sided (Min or Max blank).
                if mn is not None and n < float(mn):
                    issues.append(f"'{fname}'={val} < min({mn}) ligne {i+1}")
                elif mx is not None and n > float(mx):
                    issues.append(f"'{fname}'={val} > max({mx}) ligne {i+1}")
            except (ValueError, TypeError):
                pass  # type errors are caught by C7

    # Special interval-coverage check for NiveauRisque
    if entity == "NiveauRisque" and not issues:
        return _c10_niveau_risque_coverage(sdata, issues)

    if not issues:
        return "Conforme", f"Plages numériques respectées sur {len(range_map)} champ(s)."
    status = "Non-conforme" if len(issues) > 2 else "Partiel"
    return status, f"Hors bornes : {'; '.join(issues[:4])}."


def _c10_niveau_risque_coverage(sdata: SheetData,
                                 issues: List[str]) -> Result:
    """Verify that the union of [valeurMin, valeurMax] intervals covers [0, 100]."""
    intervals = []
    for row in sdata.rows:
        try:
            lo = float(sdata.val(row, "valeurMin") or 0)
            hi = float(sdata.val(row, "valeurMax") or 0)
            intervals.append((lo, hi))
        except (TypeError, ValueError):
            pass

    if not intervals:
        return "Non-conforme", "Aucun intervalle de risque lisible."

    intervals.sort()
    prev_hi = 0.0
    gaps    = []
    for lo, hi in intervals:
        if lo > prev_hi + 0.001:
            gaps.append(f"[{prev_hi}, {lo}[")
        prev_hi = max(prev_hi, hi)
    if prev_hi < 100:
        gaps.append(f"[{prev_hi}, 100]")

    if gaps:
        return "Partiel", f"Couverture [0,100] incomplète — trous : {gaps}."
    return "Conforme", (
        "Plages numériques respectées. Couverture de [0, 100] complète."
    )


# Entities whose value lists belong to the LOV suite's perimeter (Suite 2:
# LOV:C2 / D3 etc.) — `LIST:` references targeting them are deliberately NOT
# re-checked by C11, to avoid double-reporting the same defect twice.
_LOV_DOMAIN_ENTITIES: Set[str] = {"LOV", "LOV_List", "RSK_List"}


def _schema_fk_rules(entity: str, schema) -> List[Tuple[str, str, str, Optional[str]]]:
    """Derive C11 FK rules from the template's `LIST:<sheet>` references
    (QA Lot C). Returns legacy-format tuples
    (field, target_entity_v22, target_key_column, separator).

    Resolution chain per reference:
      - skip `LQT[...]` / `LOV[...]` / `RSK[...]` bracket targets (enum
        lookups — C9's job) and targets in the LOV-suite perimeter;
      - target sheet name → V1.1 entity via schema.entity_sheets
        (the template's own sheet↔entity mapping) → V2.2 internal name
        via _V11_TO_V22_ENTITY_ALIAS (so it matches all_sdata keys);
      - target key column: template Unique (schema.keys) ▸ legacy KEYS
        ▸ first template column of the target entity;
      - separator ';' when the source field is multi-value (Separator
        declared in the template).

    `CROSS_ENTITY_REFS` stays as override/complement for FKs the template
    cannot express (e.g. the `None` literal tolerated on
    `Impact Valeur Risque`, or `Code Fiche KYC → KYCFormField` which has no
    LIST: reference in the V1.1 template).
    """
    rules: List[Tuple[str, str, str, Optional[str]]] = []
    if schema is None:
        return rules
    sheets = getattr(schema, "entity_sheets", None) or {}
    sheet_to_entity = {str(s).strip().lower(): e for e, s in sheets.items() if s}
    multi = schema.multi_value_fields.get(entity) or set()

    for fname, target in (schema.list_refs.get(entity) or {}).items():
        t = str(target).strip()
        if not t or _LIST_TARGET_RX.match(t):
            continue                                  # enum lookup → C9
        target_v11 = sheet_to_entity.get(t.lower())
        if not target_v11 or target_v11 in _LOV_DOMAIN_ENTITIES:
            continue                                  # unresolvable / LOV suite
        target_v22 = _V11_TO_V22_ENTITY_ALIAS.get(target_v11, target_v11)

        skeys = schema.keys.get(target_v11) or schema.keys.get(target_v22)
        if skeys:
            tkey = skeys[0]
        elif KEYS.get(target_v22):
            tkey = KEYS[target_v22][0]
        else:
            cols = schema.expected_columns.get(target_v11) or []
            tkey = cols[0] if cols else None
        if not tkey:
            continue

        sep = ";" if fname in multi else None
        rules.append((fname, target_v22, tkey, sep))
    return rules


def c11_cross_entity(entity: str, sdata: SheetData,
                     all_sdata: Dict[str, SheetData], schema=None) -> Result:
    """Do cross-entity foreign-key references resolve to existing values?

    Rules = template-derived `LIST:<sheet>` references (schema, QA Lot C)
    ∪ hardcoded CROSS_ENTITY_REFS. The hardcoded rule wins when both define
    one for the same source field (override semantics).
    """
    refs: List[Tuple[str, str, str, Optional[str]]] = list(CROSS_ENTITY_REFS.get(entity, []))
    hard_fields = {r[0] for r in refs}
    for rule in _schema_fk_rules(entity, schema):
        if rule[0] not in hard_fields:
            refs.append(rule)
    if not refs:
        return "Conforme", "Aucune dépendance inter-entités définie pour cette entité."

    issues: List[str] = []

    for fname, target_entity, target_key, sep in refs:
        if fname not in sdata.header:
            continue

        # Load the valid keys from the target entity sheet
        target = all_sdata.get(target_entity)
        if target is None:
            # Only a problem when the source column actually carries values —
            # an unused optional reference to an absent module is not a FK error.
            has_values = any(
                str(v).strip() and str(v).strip().lower() != "none"
                for v in sdata.col(fname)
            )
            if has_values:
                issues.append(
                    f"'{fname}' → entité '{target_entity}' absente du SFD."
                )
            continue

        if target_key not in target.header:
            # Same tolerance as for an absent target entity: only a problem
            # when the source column actually carries values.
            has_values = any(
                str(v).strip() and str(v).strip().lower() != "none"
                for v in sdata.col(fname)
            )
            if has_values:
                issues.append(
                    f"'{fname}' → colonne clé '{target_key}' absente de '{target_entity}'."
                )
            continue

        valid_keys = set(
            str(v).strip()
            for v in target.col(target_key)
            if v is not None
        )

        idx = sdata.header[fname]
        for i, row in enumerate(sdata.rows):
            raw = row[idx] if idx < len(row) else None
            if raw is None:
                continue
            parts = (
                [p.strip() for p in str(raw).split(sep) if p.strip()]
                if sep
                else [str(raw).strip()]
            )
            for part in parts:
                if part and part.lower() != "none" and part not in valid_keys:
                    issues.append(
                        f"'{fname}'='{part}' introuvable dans "
                        f"{target_entity}.{target_key}"
                    )

    if not issues:
        return "Conforme", "Cohérence inter-entités vérifiée."
    status = "Non-conforme" if len(issues) >= 2 else "Partiel"
    return status, "; ".join(str(i)[:80] for i in issues[:4]) + "."


def c12_scope(entity: str, sdata: Optional[SheetData],
              fp_flags: Dict, all_sdata: Dict[str, SheetData]) -> Result:
    """Is the entity present whenever its corresponding module flag is active?"""

    if entity == "FicheProjet":
        return _c12_fiche_projet(fp_flags, all_sdata)

    if entity in OPTIONAL_ENTITIES:
        if sdata and sdata.rows:
            return "Conforme", "Entité optionnelle présente."
        return "N/A", ("Entité optionnelle — présence non exigée "
                       "(les références pendantes sont vérifiées par C11).")

    module = MODULE_FLAGS.get(entity)

    if module is None:
        # Always required
        if sdata and sdata.rows:
            return "Conforme", "Entité toujours requise et présente."
        return "Non-conforme", "Entité toujours requise mais absente ou vide du SFD."

    state, flag_name = _module_flag_state(fp_flags, module)
    if state == "inactive":
        return "N/A", f"Module '{flag_name}' non activé dans FicheProjet."
    if state == "active":
        if sdata and sdata.rows:
            return "Conforme", (
                f"Module '{flag_name}' actif et entité présente "
                f"({len(sdata.rows)} ligne(s))."
            )
        return "Non-conforme", (
            f"Module '{flag_name}' actif dans FicheProjet "
            "mais entité absente ou vide du SFD."
        )
    if state == "empty":
        return "N/A", (f"Flag '{flag_name}' non renseigné dans FicheProjet "
                       "(valeur vide — cf. C5).")
    return "N/A", f"Flag '{flag_name}' non trouvé dans FicheProjet."


def _c12_fiche_projet(fp_flags: Dict,
                      all_sdata: Dict[str, SheetData]) -> Result:
    """For FicheProjet itself: verify every active module has entity data.

    Keys are the real ProjectInfo V1.1 flag names; the legacy V2.2 names
    (`Recertification`, `Reportings`) are kept as extra entries for
    back-compat — they simply never fire on V1.1 SFDs (QA Lot A).
    Presence-optional entities (OPTIONAL_ENTITIES: Tag, ReportForm) are
    deliberately not listed (QA Lot D).
    """
    _recertif_entities = ["RecertificationConfig", "RecertificationRule",
                          "WF_Recertification", "WFFormFieldRecertification"]
    checks = {
        "Filtrage clients":       ["ScreeningList", "ScreeningField",
                                   "ConfigurationList", "ScreeningAction",
                                   "Files", "RegleFile"],
        "Calcul de risque":       ["NiveauRisque", "EntiteRisque", "RegleForçage"],
        "Entrée en Relation":     ["TypeRelation", "KYCFormField"],
        "Workflow décisionnel":   ["WFFormField", "WF_EER"],
        "Workflow post balayage": ["MailTemplate"],
        "Balayage KYC":          ["BalayageKYC", "WF_Balayage",
                                  "WFFormFieldBalayage"],
        "Recertification periodique":     _recertif_entities,
        "Recertification evenementielle": _recertif_entities
                                          + ["RecertificationTrigger"],
        "Recertification":        _recertif_entities
                                  + ["RecertificationTrigger"],  # legacy V2.2
        "Initiation":             ["InitiationConfig", "WF_Initiation",
                                   "WFFormFieldInitiation"],
        "Report":                 ["ReportingConfig", "ReportField"],
        "Reportings":             ["ReportingConfig", "ReportField"],  # legacy V2.2
    }
    missing = []
    for module, entities in checks.items():
        flag = _flag(fp_flags, module)
        if flag is not True:
            continue
        for e in entities:
            sd = all_sdata.get(e)
            if sd is None or not sd.rows:
                missing.append(f"{module} → '{e}' absent")

    if not missing:
        return "Conforme", "Périmètre FicheProjet cohérent avec les feuilles présentes."
    return "Partiel", f"Modules actifs sans données : {'; '.join(missing[:4])}."


# =============================================================================
# ORCHESTRATOR
# =============================================================================

def run_checks(template_path: str, checklist_path: str,
               sfd_path: str, dry_run: bool = False) -> None:
    """
    Main entry point: load all three files, run C1–C12 for every entity,
    print a summary, and (unless dry_run) write results into the checklist.
    """

    print(f"\nKYC Conformity Checker")
    print(f"  Template  : {Path(template_path).name}")
    print(f"  Checklist : {Path(checklist_path).name}")
    print(f"  SFD       : {Path(sfd_path).name}")
    print(f"  Mode      : {'DRY RUN (no write)' if dry_run else 'LIVE (writing to checklist)'}")
    print()

    # --- Load data -----------------------------------------------------------
    print("Loading SFD entity sheets …", end=" ", flush=True)
    sfd_entities = read_sfd(sfd_path)
    fp_flags     = read_fiche_projet(sfd_entities)
    lqt_tables   = read_lqt(sfd_path)
    print(f"found {len(sfd_entities)} entity sheet(s).")

    print("Loading checklist layout …", end=" ", flush=True)
    chk = ChecklistIO(checklist_path)
    print(f"found {len(chk._criteria)} criteria, {len(chk._entity_cols)} entity column(s).")

    # Report any entities in the template schema but missing from the checklist
    unknown = [e for e in ENTITY_ORDER if e not in chk._entity_cols]
    if unknown:
        print(f"  ⚠  Entities in schema but not in checklist: {unknown}")

    # --- Run all checks ------------------------------------------------------
    print("\nRunning checks …\n")

    all_results: Dict[Tuple[str, str], Tuple[str, str]] = {}
    counters = {"Conforme": 0, "Partiel": 0, "Non-conforme": 0, "N/A": 0}

    for entity in ENTITY_ORDER:
        sdata = sfd_entities.get(entity)

        for criterion in chk._criteria:

            # Skip cells that are pre-set as structural N/A in the checklist
            if chk.is_structural_na(entity, criterion):
                all_results[(entity, criterion)] = ("N/A", "(structurel)")
                counters["N/A"] += 1
                continue

            # Dispatch to the correct check function
            absent = sdata is None or not sdata.rows

            try:
                if criterion == "C1":
                    status, note = c1_presence(entity, sdata, fp_flags)

                elif absent and criterion != "C12":
                    # No data to check — derive N/A or Non-conforme from C1
                    c1_status, _ = c1_presence(entity, sdata, fp_flags)
                    if c1_status == "N/A":
                        status, note = "N/A", "Module non activé — entité non requise."
                    else:
                        status, note = "N/A", "Non évaluable — feuille absente (cf. C1)."

                elif criterion == "C2":
                    status, note = c2_columns(entity, sdata)
                elif criterion == "C3":
                    status, note = c3_cardinality(entity, sdata)
                elif criterion == "C4":
                    status, note = c4_uniqueness(entity, sdata)
                elif criterion in ("C5", "C6"):
                    # Merged: C5 (unconditional) + C6 (conditional) run together
                    status, note = c5_c6_required(entity, sdata)
                elif criterion == "C7":
                    status, note = c7_types(entity, sdata)
                elif criterion == "C8":
                    status, note = c8_formats(entity, sdata)
                elif criterion == "C9":
                    status, note = c9_lov(entity, sdata, lqt_tables)
                elif criterion == "C10":
                    status, note = c10_ranges(entity, sdata)
                elif criterion == "C11":
                    status, note = c11_cross_entity(entity, sdata, sfd_entities)
                elif criterion == "C12":
                    status, note = c12_scope(entity, sdata, fp_flags, sfd_entities)
                else:
                    status, note = "N/A", "Critère non reconnu."

            except Exception as exc:
                status = "Partiel"
                note   = f"[ERREUR] {type(exc).__name__}: {exc}"

            all_results[(entity, criterion)] = (status, note)
            counters[status] = counters.get(status, 0) + 1

            # Write into checklist immediately
            chk.write_result(entity, criterion, status, note, dry_run=dry_run)

    # --- Summary table -------------------------------------------------------
    print(f"{'Entity':<26} {'B':>3} {'R':>3} {'O':>3}  Verdict")
    print("─" * 50)

    CRIT_LEVEL = {
        "C1": "B", "C2": "B", "C4": "B", "C5": "B",
        "C9": "B", "C11": "B",
        "C3": "M", "C6": "M", "C7": "M", "C10": "M", "C12": "M",
        "C8": "m",
    }
    CRIT_SCORE = {"B": 100, "M": 50, "m": 20}

    total_b = total_r = total_o = 0
    total_crit_fail = 0   # sum of scores for non-compliant/partial criteria
    total_crit_all  = 0   # sum of scores for all applicable (non-N/A) criteria

    for entity in ENTITY_ORDER:
        b = r = o = 0
        for crit, (status, _) in all_results.items():
            ename, criterion = crit
            if ename != entity:
                continue
            lv    = CRIT_LEVEL.get(criterion, "M")
            score = CRIT_SCORE.get(lv, 50)
            if status != "N/A":
                total_crit_all += score
            if status in ("Non-conforme", "Partiel"):
                if lv == "B": b += 1
                elif lv == "M": r += 1
                else: o += 1
                total_crit_fail += score
        total_b += b; total_r += r; total_o += o
        verdict = ("Bloquant" if b else ("Majeur" if r else ("Mineur" if o else "Conforme")))
        flag    = "★" if b else ("▲" if r else ("·" if o else "✓"))
        print(f"  {flag} {entity:<22} {b:>3} {r:>3} {o:>3}  {verdict}")

    print("─" * 50)
    print(f"  {'TOTAL':<24} {total_b:>3} {total_r:>3} {total_o:>3}")
    global_verdict = ("Bloquant" if total_b else
                      ("Majeur" if total_r else
                       ("Mineur" if total_o else "Conforme")))
    crit_pct = round(total_crit_fail / total_crit_all * 100, 1) if total_crit_all else 0.0
    print(f"\n  VERDICT GLOBAL : {global_verdict}")
    print(f"\n  Conforme={counters['Conforme']}  "
          f"Partiel={counters['Partiel']}  "
          f"Non-conforme={counters['Non-conforme']}  "
          f"N/A={counters['N/A']}")
    print(f"\n  Criticité non-conforme : {total_crit_fail} / {total_crit_all}"
          f"  ({crit_pct}%)  [Bloquant=100 | Majeur=50 | Mineur=20]")

    # Print all non-conformances for easy review
    print("\n══ Findings ══")
    for (entity, criterion), (status, note) in all_results.items():
        if status in ("Non-conforme", "Partiel"):
            lv    = CRIT_LEVEL.get(criterion, "M")
            score = CRIT_SCORE.get(lv, 50)
            print(f"  [{criterion}/{lv}/{score}] {entity:<24} → {status}")
            print(f"    {note[:130]}")

    # --- Save checklist ------------------------------------------------------
    if not dry_run:
        chk.stamp_run(
            Path(template_path).name, Path(sfd_path).name,
            crit_fail=total_crit_fail, crit_all=total_crit_all,
            crit_pct=crit_pct, global_verdict=global_verdict,
        )
        chk.save()
        print(f"\n✓ Checklist updated : {checklist_path}")
    else:
        print("\n(Dry-run mode — checklist not modified.)")


# ── qcheck dispatch entry (consumes ctx.args["sfd_data"]) ─────────────────
# The standalone CLI lives in the v2 runner_hook.py; this module only
# exposes `run_suite(ctx)` plus the console-oriented `run_checks(...)`.

def _pick_latest_template(data_dir: "Path") -> "Path | None":
    """Auto-discover the newest Config_Template_KYC_V*.xlsx in `data/`.

    Strategy: glob the canonical filename pattern, sort by version tuple
    extracted from the filename (e.g. V2_2 → (2, 2)), return the highest.
    Returns None if no match. The user can always override with --template.
    """
    candidates = list(data_dir.glob("Config_Template_KYC_V*.xlsx"))
    if not candidates:
        # Fallback: any Config_Template_KYC_*.xlsx (no V prefix)
        candidates = list(data_dir.glob("Config_Template_KYC_*.xlsx"))
    if not candidates:
        return None

    def _ver_key(p: "Path") -> tuple:
        nums = re.findall(r"\d+", p.stem)
        return tuple(int(n) for n in nums) if nums else (0,)

    candidates.sort(key=_ver_key)
    return candidates[-1]


# ── Internal naming convention (QA Lot E / G6) ────────────────────────────
# V1.1 template entity name → V2.2-era INTERNAL name. The whole check layer
# (ENTITY_ORDER, CARDINALITY, KEYS, REQUIRED, MODULE_FLAGS, CROSS_ENTITY_REFS,
# the canonical Checklist column headers and the verdict ids `C<n>:<Entité>`)
# is keyed off the V2.2-era internal names — kept on purpose so historical
# reports, expected-values overrides and consultant habits stay comparable
# across template generations. Translation happens once, at the
# extractor-output boundary (`_build_sfd_entities_from_extracted`) and on the
# derived schema (`_alias_schema_entities`).
#
# V1.1 entities with NO V2.2 counterpart (ConfigurationList, ScreeningAction,
# Tag, RecertificationRule, RecertificationTrigger, ReportField, ReportForm,
# and the *FormField variants below) PASS THROUGH unchanged and are fully
# checked — they are part of ENTITY_ORDER since QA Lot B. Only the LOV-domain
# entities (LOV, LOV_List, RSK_List) are deliberately not in ENTITY_ORDER:
# the LOV suite (Suite 2) owns that perimeter.
_V11_TO_V22_ENTITY_ALIAS: Dict[str, str] = {
    "ProjectInfo":                 "FicheProjet",
    "RiskLevel":                   "NiveauRisque",
    "RiskEntity":                  "EntiteRisque",
    # V1.1 BusinessRule == V2.2 RegleForçage (risk-forcing rules). The historic
    # "RegleMetier" mapping pointed at a name no check constant uses, so
    # BusinessRule sheets were silently never checked and C1:RegleForçage
    # false-flagged "sheet absent".
    "BusinessRule":                "RegleForçage",
    "RelationType":                "TypeRelation",
    "WFEER":                       "WF_EER",
    "WFEERFormField":              "WFFormField",
    "KYCScan":                     "BalayageKYC",
    "WFScan":                      "WF_Balayage",
    "WFScanFormField":             "WFFormFieldBalayage",
    "WFRecertification":           "WF_Recertification",
    "WFRecertificationFormField":  "WFFormFieldRecertification",
    "WFInitiation":                "WF_Initiation",
    "WFInitiationFormField":       "WFFormFieldInitiation",
    "Report":                      "ReportingConfig",
    "QueueRule":                   "RegleFile",
    "Queue":                       "Files",
}


def _alias_schema_entities(schema):
    """The template extractor keys entities by their V1.1 names (RiskLevel,
    RiskEntity, BusinessRule, …) but every check function queries the schema
    with the V2.2 internal name (NiveauRisque, EntiteRisque, RegleForçage).
    Duplicate each entity-keyed dict entry under its V2.2 alias so the
    template-driven path actually fires for renamed entities instead of
    silently falling back to the hardcoded legacy constants."""
    if schema is None:
        return None
    for attr in ("expected_columns", "required_unconditional",
                 "required_conditional", "field_types", "format_codes",
                 "enums", "list_refs", "multi_value_fields", "ranges", "keys",
                 "entity_sheets"):
        d = getattr(schema, attr, None)
        if not isinstance(d, dict):
            continue
        for v11, v22 in _V11_TO_V22_ENTITY_ALIAS.items():
            if v11 in d and v22 not in d:
                d[v22] = d[v11]
    return schema


def _build_sfd_entities_from_extracted(extracted: dict) -> Dict[str, "SheetData"]:
    """Adapter — rebuild the Dict[entity_name, SheetData] that the C1-C12
    check functions expect, from the qcheck extractor's YAML dict.

    The extractor (core/extractors/kyc_sfd.py) emits V1.1 entity names + rows
    as list-of-dicts keyed by raw column names. SheetData expects positional
    tuples + a {column_name: column_index} header map. This adapter performs
    BOTH conversions (V1.1→V2.2 entity-name alias + dict→tuple) without
    touching the C1-C12 check logic.
    """
    out: Dict[str, SheetData] = {}
    for entity_name, sheet in (extracted.get("entities") or {}).items():
        internal_name = _V11_TO_V22_ENTITY_ALIAS.get(entity_name, entity_name)
        source_sheet = sheet.get("source_sheet") or entity_name
        columns      = sheet.get("columns") or []
        header       = {_norm_col(col): i for i, col in enumerate(columns)}
        row_dicts    = sheet.get("rows") or []
        tuples       = [tuple(rd.get(col) for col in columns) for rd in row_dicts]
        out[internal_name] = SheetData(source_sheet, header, tuples)
    return out


def _build_lqt_from_extracted(extracted: dict) -> Dict[str, Set[str]]:
    """Adapter — rebuild Dict[lookup_sheet_name, Set[codes]] from the
    extractor's `lookups` section. Mirrors what read_lqt() returns.

    V1.1 emits a consolidated `LQT_Lists` (flat Liste/Code/Libellé table)
    plus per-Liste synthetic keys `LQT_<Liste>`. We skip the consolidated
    flat entry (its `rows` are all-domains-mixed, useless for C9) and keep
    only the per-domain views so legacy callers see the same shape they
    used to see from V2.2's individual LQT_<Domain> sheets.
    """
    out: Dict[str, Set[str]] = {}
    for name, lk in (extracted.get("lookups") or {}).items():
        if name == "LQT_Lists":
            continue   # flat consolidated view — use the synthetic LQT_<Liste> keys instead
        codes = {str(r.get("code")).strip()
                 for r in (lk.get("rows") or [])
                 if r.get("code") not in (None, "")}
        out[name] = codes
    return out


def _resolve_output_path(raw, default_path) -> str:
    """Resolve a user-supplied ``--output`` into a concrete file path.

    Accepts a full file path OR a directory — users often pass just the
    destination folder:
      • empty / None                          → ``default_path`` (auto location)
      • an existing dir, a trailing ``/``/``\\``,
        or a value with no file extension      → ``<folder>/<default basename>``
      • a full file path                       → used verbatim
    The parent directory is always created.
    """
    default_path = Path(default_path)
    if not raw:
        target = default_path
    else:
        p = Path(str(raw)).expanduser()
        raw_str = str(raw)
        if p.is_dir() or raw_str.endswith(("/", "\\")) or p.suffix == "":
            target = p / default_path.name
        else:
            target = p
    target.parent.mkdir(parents=True, exist_ok=True)
    return str(target)


def run_suite(ctx):
    """Template-conformity entry point, called by the runner_hook orchestrator.

    Prefers `ctx.args["sfd_data"]` (populated by the runner's extractor)
    over re-parsing the xlsx. Falls back to read_sfd()/read_lqt() if no
    extracted dict is present (back-compat for off-runner invocations).
    Returns the canonical verdict dict for this suite (the orchestrator
    merges it with the LOV suite and recomputes the global VERDICT).
    """
    import shutil
    import traceback
    from datetime import datetime

    tool_id = TOOL_ID
    a = ctx.args

    sfd_path = a.get("sfd")
    if not sfd_path:
        return {
            "tool": tool_id, "phase": "DEF",
            "checks": [{
                "id":          "INPUT",
                "status":      "ERROR",
                "expected":    "--sfd <path>.xlsx",
                "actual":      "missing — no SFD path provided",
                "criticality": "Bloquant",
            }],
        }

    DATA = Path(__file__).resolve().parent.parent / "data"   # lib/ → tool root
    if a.get("template"):
        template_path = a.get("template")
    else:
        _auto = _pick_latest_template(DATA)
        template_path = str(_auto) if _auto else str(DATA / "Config_Template_KYC_V1_1.xlsx")
    checklist_src = a.get("checklist") or str(DATA / "Checklist_Conformite_SFD_KYC.xlsx")
    dry_run       = bool(a.get("dry_run") or a.get("dry-run"))

    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    _default = ctx.outputs_dir_for(tool_id) / f"qcheck-report-{tool_id}-{stamp}.xlsx"
    output_path = _resolve_output_path(a.get("output"), _default)

    # Copy the canonical checklist into the output path so we never write
    # into the shipped template.
    if not dry_run:
        try:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(checklist_src, output_path)
        except Exception as e:
            return {
                "tool": tool_id, "phase": "DEF",
                "checks": [{
                    "id":          "IO:copy",
                    "status":      "ERROR",
                    "expected":    "copy canonical checklist to output",
                    "actual":      f"{type(e).__name__}: {e}",
                    "ecart":       traceback.format_exc(),
                    "criticality": "Bloquant",
                }],
            }
        checklist_to_open = output_path
    else:
        checklist_to_open = checklist_src

    # ── Load SFD + LQT (prefer extracted dict) ────────────────────────────
    try:
        extracted = a.get("sfd_data")
        if extracted:
            sfd_entities = _build_sfd_entities_from_extracted(extracted)
            lqt_tables   = _build_lqt_from_extracted(extracted)
        else:
            sfd_entities = read_sfd(sfd_path)
            lqt_tables   = read_lqt(sfd_path)
        fp_flags = read_fiche_projet(sfd_entities)
        chk      = ChecklistIO(checklist_to_open)

        # ── Template-driven schema (not yet consumed by C1-C12) ──────────
        # Extract Config_Template_KYC via the kyc_config_template profile
        # and derive validation rules. C1-C12 will migrate to read this
        # schema one by one in subsequent steps.
        _schema = None  # noqa: F841 — used after migrations
        try:
            from core.extractor import extract as _extract_template
            _build_schema = _sibling("template_schema").build_schema
            tpl_out_dir = ctx.config_dir / "extracted"
            tpl_data, _tpl_yaml = _extract_template(
                "kyc_config_template",
                template_path,
                out_dir=tpl_out_dir,
            )
            _schema = _alias_schema_entities(_build_schema(tpl_data))
        except Exception as _tpl_err:
            # Non-fatal: tool still works against hardcoded constants for now.
            _schema = None
            _schema_error = f"{type(_tpl_err).__name__}: {_tpl_err}"
        else:
            _schema_error = None
    except Exception as e:
        return {
            "tool": tool_id, "phase": "DEF",
            "checks": [{
                "id":          "LOAD",
                "status":      "ERROR",
                "expected":    "SFD + checklist load",
                "actual":      f"{type(e).__name__}: {e}",
                "ecart":       traceback.format_exc(),
                "criticality": "Bloquant",
            }],
        }

    # ── Run C1-C12 loop (orchestration mirrors run_checks) ────────────────
    all_results: Dict[Tuple[str, str], Tuple[str, str]] = {}
    counters = {"Conforme": 0, "Partiel": 0, "Non-conforme": 0, "N/A": 0}

    for entity in ENTITY_ORDER:
        sdata = sfd_entities.get(entity)
        for criterion in chk._criteria:
            if chk.is_structural_na(entity, criterion):
                all_results[(entity, criterion)] = ("N/A", "(structurel)")
                counters["N/A"] += 1
                continue

            absent = sdata is None or not sdata.rows
            try:
                if criterion == "C1":
                    status, note = c1_presence(entity, sdata, fp_flags)
                elif absent and criterion != "C12":
                    c1_status, _ = c1_presence(entity, sdata, fp_flags)
                    status = "N/A"
                    note = ("Module non activé — entité non requise." if c1_status == "N/A"
                            else "Non évaluable — feuille absente (cf. C1).")
                elif criterion == "C2":
                    status, note = c2_columns(entity, sdata, schema=_schema)
                elif criterion == "C3":
                    status, note = c3_cardinality(entity, sdata)
                elif criterion == "C4":
                    status, note = c4_uniqueness(entity, sdata, schema=_schema)
                elif criterion in ("C5", "C6"):
                    status, note = c5_c6_required(entity, sdata, schema=_schema)
                elif criterion == "C7":
                    status, note = c7_types(entity, sdata, schema=_schema)
                elif criterion == "C8":
                    status, note = c8_formats(entity, sdata, schema=_schema)
                elif criterion == "C9":
                    status, note = c9_lov(entity, sdata, lqt_tables, schema=_schema)
                elif criterion == "C10":
                    status, note = c10_ranges(entity, sdata, schema=_schema)
                elif criterion == "C11":
                    status, note = c11_cross_entity(entity, sdata, sfd_entities,
                                                    schema=_schema)
                elif criterion == "C12":
                    status, note = c12_scope(entity, sdata, fp_flags, sfd_entities)
                else:
                    status, note = "N/A", "Critère non reconnu."
            except Exception as exc:
                status, note = "Partiel", f"[ERREUR] {type(exc).__name__}: {exc}"

            all_results[(entity, criterion)] = (status, note)
            counters[status] = counters.get(status, 0) + 1
            chk.write_result(entity, criterion, status, note, dry_run=dry_run)

    # ── Severity summary ─────────────────────────────────────────────────
    CRIT_LEVEL = {
        "C1": "B", "C2": "B", "C4": "B", "C5": "B", "C9": "B", "C11": "B",
        "C3": "M", "C6": "M", "C7": "M", "C10": "M", "C12": "M",
        "C8": "m",
    }
    CRIT_SCORE = {"B": 100, "M": 50, "m": 20}
    LEVEL_TO_CRIT = {"B": "Bloquant", "M": "Majeur", "m": "Mineur"}

    total_b = total_r = total_o = 0
    crit_fail = crit_all = 0
    for (entity, criterion), (status, _) in all_results.items():
        lv    = CRIT_LEVEL.get(criterion, "M")
        score = CRIT_SCORE.get(lv, 50)
        if status != "N/A":
            crit_all += score
        if status in ("Non-conforme", "Partiel"):
            if lv == "B":   total_b += 1
            elif lv == "M": total_r += 1
            else:           total_o += 1
            crit_fail += score

    global_verdict = ("Bloquant" if total_b
                      else "Majeur" if total_r
                      else "Mineur" if total_o
                      else "Conforme")
    crit_pct = round(crit_fail / crit_all * 100, 1) if crit_all else 0.0

    # ── Persist the Excel checklist ──────────────────────────────────────
    if not dry_run:
        try:
            chk.stamp_run(Path(template_path).name, Path(sfd_path).name,
                          crit_fail=crit_fail, crit_all=crit_all,
                          crit_pct=crit_pct, global_verdict=global_verdict)
            chk.save()
        except Exception as e:
            all_results[("__io__", "save")] = ("Non-conforme",
                f"Échec écriture checklist: {type(e).__name__}: {e}")

    # ── Map to canonical verdict {tool, phase, checks: [...]} ────────────
    checks: List[dict] = []
    for (entity, criterion), (status, note) in all_results.items():
        if entity == "__io__":
            checks.append({
                "id":          f"IO:{criterion}",
                "status":      "ERROR",
                "expected":    "checklist saved",
                "actual":      note,
                "criticality": "Majeur",
            })
            continue
        crit = LEVEL_TO_CRIT.get(CRIT_LEVEL.get(criterion, "M"), "Majeur")
        qstatus = ("OK" if status == "Conforme"
                   else "NA" if status == "N/A"
                   else "KO")
        checks.append({
            "id":          f"{criterion}:{entity}",
            "status":      qstatus,
            "expected":    f"{criterion} conforme",
            "actual":      f"{status} — {(note or '')[:200]}",
            "criticality": crit,
        })

    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if global_verdict == "Conforme" else "KO",
        "expected":    "Conforme",
        "actual":      global_verdict,
        "criticality": global_verdict if global_verdict != "Conforme" else "OK",
    })

    return {
        "tool":   tool_id,
        "phase":  "DEF",
        "checks": checks,
        "meta": {
            "counters":         counters,
            "verdict_global":   global_verdict,
            "criticite_pct":    crit_pct,
            "criticite_fail":   crit_fail,
            "criticite_all":    crit_all,
            "checklist_path":   checklist_to_open if not dry_run else None,
            "template_path":    template_path,
            "sfd_path":         sfd_path,
        },
    }
