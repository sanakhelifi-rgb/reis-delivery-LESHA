"""aml_vocab — the ONE place AML SFD labels become REIS integers.

WHY THIS FILE EXISTS
====================
The same three columns of `5.4 Queues` used to be mapped twice, differently:

    sfd_to_csv.py      _QUEUE_ALERT_STATUS = {"active": 0, "completed": 1}
                       _QUEUE_SUB_STATUS   = {"for verification": 2, "completed": 4}
    inject-aml-queues  ALERT_STATUS        = {"pending": 0, "completed": 1}
                       ALERT_SUB_STATUS    = {"pending": 2, "completed": 4}

Same integers, different labels. The injector's keys came from ONE client's
early SFD, which used vocabulary the Olfa template does not offer. The result:
an SFD written to the template — i.e. one that passes `qcheck` — hard-aborted
on the first queue row, while an SFD the injector accepted failed `qcheck`.

The template is the contract. A consultant fills the Olfa SFD, whose cells are
constrained by the template's own LOV, and `aml-spec-checker` validates against
exactly that list. So THE TEMPLATE LOV IS THE CANONICAL VOCABULARY HERE, and
everything else is an alias at best.

HOW A VALUE IS TRUSTED
======================
Every mapping carries provenance, because "we saw this integer once" and "we
know what this label means" are different claims:

    VERIFIED   the label/integer pair is confirmed — a live row whose meaning is
               independently corroborated (docs, the UI, or a decompiled read).
    LEGACY     a label no longer offered by the template. Accepted so an older
               SFD reports instead of crashing, but always reported so it gets
               corrected at source rather than quietly living forever.
    UNGROUNDED the label is valid per the template, but WHICH integer REIS
               stores for it has never been confirmed here. Never guessed:
               `resolve()` returns it as ungrounded and the caller must ask the
               consultant (and record the answer by promoting it below).

Callers must not paper over UNGROUNDED. `sfd_to_csv` reports it and carries the
label through unchanged; `inject-aml-queues` stops and asks, and for a queue
that already exists it may keep the installed value rather than overwrite it.

ADDING A GROUNDED VALUE
=======================
Promote an entry to VERIFIED only with a source in the comment — the Confluence
page id + version, the UI screen, or the query that proves it. "It matched the
one install we had" is not grounding: that install may have been configured
from the same wrong SFD. Exactly that circularity produced this file.
"""
from __future__ import annotations

VERIFIED = "verified"
LEGACY = "legacy"
UNGROUNDED = "ungrounded"


class Term:
    """One label -> stored value, with why we believe it."""

    __slots__ = ("value", "status", "source", "canonical")

    def __init__(self, value, status, source, canonical=None):
        self.value = value
        self.status = status
        self.source = source
        # For a LEGACY alias: the template label the consultant should use.
        self.canonical = canonical

    def __repr__(self):  # pragma: no cover - debugging aid
        return f"Term({self.value!r}, {self.status}, {self.source!r})"


def _k(label):
    """Compare labels case- and whitespace-insensitively. Accents are NOT
    stripped: the template writes 'État d'alerte sortante' values in English,
    and a stray accent belongs in a report, not silently normalised away."""
    return " ".join(str(label or "").split()).strip().lower()


# ---------------------------------------------------------------------------
# 5.4 Queues -> batch_queues.exiting_alert_status
# Template LOV: Active;Completed
# ---------------------------------------------------------------------------
ALERT_STATUS = {
    # Grounded: commands/config-queues.md records (Active 0, Completed 1) read
    # off the live batch_queues table, and platform trap AML-29 turns on the
    # same reading — a hand-off queue MUST NOT exit COMPLETED(1), and the KYC
    # maker queue that correctly hands off carries 0.
    "active":    Term(0, VERIFIED, "config-queues.md + platform-traps AML-29"),
    "completed": Term(1, VERIFIED, "config-queues.md + platform-traps AML-29"),
    # Not a template value. One early SFD used it where the template says
    # 'Active'; the integer it produced (0) was right, the word was not.
    "pending":   Term(0, LEGACY, "pre-template SFD vocabulary", canonical="Active"),
}

# ---------------------------------------------------------------------------
# 5.4 Queues -> batch_queues.exiting_alert_sub_status
# Template LOV: new;in progress;for verification;completed;escalated
# ---------------------------------------------------------------------------
ALERT_SUB_STATUS = {
    "for verification": Term(2, VERIFIED, "config-queues.md; AML-29 'both analyst queues exit 0/2'"),
    "completed":        Term(4, VERIFIED, "config-queues.md"),
    # Valid per the template and confirmed as UI values by Confluence
    # RKYC5/993263648 v22, which lists exactly: new, in progress, for
    # verification, completed, escalated. Their INTEGERS are still unconfirmed.
    #
    # Do not read them off that list's order. Position would give completed=3,
    # and completed is 4. The order that fits both known values is
    #   new 0 · in progress 1 · for verification 2 · escalated 3 · completed 4
    # i.e. COMPLETED last as the terminal state — a hypothesis worth testing
    # first in the UI, NOT a mapping to ship. Confirm one, promote one.
    "new":              Term(None, UNGROUNDED, "UI value per RKYC5/993263648; integer unconfirmed (hypothesis 0)"),
    "in progress":      Term(None, UNGROUNDED, "UI value per RKYC5/993263648; integer unconfirmed (hypothesis 1)"),
    "escalated":        Term(None, UNGROUNDED, "UI value per RKYC5/993263648; integer unconfirmed (hypothesis 3)"),
    "pending":          Term(2, LEGACY, "pre-template SFD vocabulary",
                             canonical="for verification"),
}

# ---------------------------------------------------------------------------
# 5.4 Queues -> batch_queues.finish_button_mode
# Template LOV: Enable Button During Processing
#               Enable Button After Processing Completion
#               Enabled after processing editable tasks
#
# GROUNDED 2026-09-01 against Confluence "Adding a queue" (space RKYC5, page
# 993263648, v22), the queue-configuration screen reference. It documents the
# field as "the activation mode of the finish button" with exactly two values:
#   Enable Button During Processing           finish at any point
#   Enable Button After Processing Completion finish only once all matches are
#                                             confirmed or declined
# The same page grounds Exiting alert status and sub-status below, and its lists
# match the Olfa template LOV word for word — which is why the template is the
# canonical vocabulary in this file.
#
# The integers are 1-BASED, from the live table: across all 10 queues only 1 and
# 2 occur, and all FOUR REIS-seeded `Default` queues (one per case type, product
# not config) carry 1. A 0-based enum would put a 0 on at least one seeded row.
# The one queue set to 2 is the KYC maker queue, which must process every match
# before finishing — exactly "After Processing Completion".
#
# CAUTION — the reference install's AML rows are NOT evidence for any of this.
# They were written by the legacy label below, which this map proves was mapped
# to the WRONG integer: "after processing all alerts" means "after processing
# completion" (2), and it injected 1 ("during processing"). Re-injecting those
# queues from a corrected SFD will therefore CHANGE them, deliberately. It only
# affects when the Finish button lights up (trap AML-29 cleared this column as a
# routing cause) — but say so before injecting, do not let it look like drift.
# ---------------------------------------------------------------------------
FINISH_BUTTON_MODE = {
    "enable button during processing":           Term(1, VERIFIED, "Confluence RKYC5/993263648 v22 + seeded-default distribution"),
    "enable button after processing completion": Term(2, VERIFIED, "Confluence RKYC5/993263648 v22 + KYC maker queue"),
    # A third label the AML template offers and the KYC screen does not document
    # ("tasks" is the case-based wording, "matches" the screening one). By
    # position it would be 3, but no install here carries a 3 and no page
    # documents it, so it is NOT assumed. Confirm on the AML queue screen.
    "enabled after processing editable tasks":   Term(None, UNGROUNDED,
                                                      "AML template LOV; absent from the KYC screen reference"),
    # Legacy label from a pre-template SFD, recorded with the integer it ACTUALLY
    # produced (1) so an old SFD round-trips to what is already installed instead
    # of aborting. That integer contradicts the label's own meaning — see above.
    "enable button after processing all alerts": Term(1, LEGACY,
                                                      "pre-template SFD; produced 1, but the label means 2",
                                                      canonical="Enable Button After Processing Completion"),
    "enable button after processing one alert":  Term(2, LEGACY,
                                                      "inherited with the above; never observed on an install",
                                                      canonical="Enable Button During Processing"),
}

# ---------------------------------------------------------------------------
# 5.7 CaseTaskAccessModes -> case_config_task_permission_level.permission_level
# Template LOV: Visible and Editable;View Only
# A STRING column, not an integer — verified on the live install.
# ---------------------------------------------------------------------------
ACCESS_MODE = {
    "visible and editable": Term("EDIT", VERIFIED, "live case_config_task_permission_level"),
    "view only":            Term("VIEW", VERIFIED, "live case_config_task_permission_level"),
}

# ---------------------------------------------------------------------------
# LQT_Lists[CaseType_AML] -> (batch_queues.case_type, batch_queues.type)
# The SFD carries the short code; REIS stores the long name plus a type ordinal.
# KYC/TFS are here because a queue chain can name them, not because the AML SFD
# declares them.
# ---------------------------------------------------------------------------
CASE_TYPES = {
    "tm":  Term(("TRANSACTION_MONITORING_ALERT", 1), VERIFIED, "live batch_queues"),
    "ds":  Term(("DS_ALERT", 4), VERIFIED, "live batch_queues"),
    "kyc": Term(("KYC_SCREENING_ALERT", 0), VERIFIED, "live batch_queues"),
    "tfs": Term(("TFS_ALERT", 2), VERIFIED, "live batch_queues"),
}

TABLES = {
    "exiting_alert_status":     ("Statut de l'alerte sortante", ALERT_STATUS),
    "exiting_alert_sub_status": ("État d'alerte sortante", ALERT_SUB_STATUS),
    "finish_button_mode":       ("Mode du bouton terminer", FINISH_BUTTON_MODE),
    "access_mode":              ("Access Mode", ACCESS_MODE),
    "case_type":                ("Type", CASE_TYPES),
}


class Resolution:
    """What `resolve()` hands back. Truthy only when the value is usable."""

    __slots__ = ("field", "label", "value", "status", "message")

    def __init__(self, field, label, value, status, message):
        self.field = field
        self.label = label
        self.value = value
        self.status = status
        self.message = message

    @property
    def usable(self):
        """True when a value may be written. UNGROUNDED and unknown are not."""
        return self.status in (VERIFIED, LEGACY) and self.value is not None

    def __bool__(self):
        return self.usable


def resolve(field, label, blank_ok=True):
    """Resolve one SFD cell for `field` (a key of TABLES).

    Never raises on bad input and never guesses: the caller decides whether an
    unusable resolution is a warning (generation) or a hard stop (injection).
    That split is deliberate — generation should show the consultant EVERY
    problem in one pass, and only injection actually writes.
    """
    if field not in TABLES:
        raise KeyError(f"aml_vocab: unknown field '{field}'. "
                       f"Known: {', '.join(sorted(TABLES))}")
    column, table = TABLES[field]
    key = _k(label)

    if not key:
        if blank_ok:
            return Resolution(field, label, None, VERIFIED, "")
        return Resolution(field, label, None, "missing",
                          f"'{column}' is empty and is required.")

    term = table.get(key)
    if term is None:
        canonical = [lbl for lbl, t in table.items() if t.status != LEGACY]
        return Resolution(
            field, label, None, "unknown",
            f"'{column}' has value '{label}', which is not a value this template "
            f"offers. Valid: {', '.join(sorted(canonical))}. Fix it in the SFD — "
            f"do not map it here.")

    if term.status == UNGROUNDED:
        return Resolution(
            field, label, None, UNGROUNDED,
            f"'{column}' = '{label}' is a valid template value, but the integer "
            f"REIS stores for it has never been confirmed on a REIS install. "
            f"Confirm it in the queue admin UI, then record it in "
            f"scripts/aml_vocab.py with its source. Refusing to guess.")

    if term.status == LEGACY:
        hint = (f" The template now calls this '{term.canonical}'; "
                f"correct the SFD so it stays qcheck-clean."
                if term.canonical else
                " It is not a value this template offers; correct the SFD.")
        return Resolution(
            field, label, term.value, LEGACY,
            f"'{column}' = '{label}' is legacy vocabulary.{hint}")

    return Resolution(field, label, term.value, VERIFIED, "")


def canonical_labels(field):
    """The labels a consultant may legitimately put in the SFD for `field`."""
    _, table = TABLES[field]
    return sorted(lbl for lbl, t in table.items() if t.status != LEGACY)
