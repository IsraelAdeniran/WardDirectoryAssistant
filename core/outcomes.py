# outcomes.py
# What a run can end with, and how each kind of outcome is built.
# Every message shown to the administrator is written here by code from the stored records, so Gemma's own wording never decides what contact details or warnings appear.
# The Gemma actions, the keyword fallback and the interfaces all use these builders, so every route presents results in exactly the same way.
# A record is only shown as an answer when it is fresh, complete and not contradicted by another record.

from dataclasses import dataclass, field

import config

# The kinds of outcome a run can end with
ANSWER = "answer"
CLARIFICATION = "clarification"
VERIFICATION = "verification"
REFUSAL = "refusal"
STOPPED = "stopped"

# Headings shown above each kind of outcome, shared by the command line and the web interface
HEADINGS = {
    ANSWER: "ANSWER",
    VERIFICATION: "CHECK BEFORE USING",
    CLARIFICATION: "WHICH DID YOU MEAN?",
    REFUSAL: "OUT OF SCOPE",
    STOPPED: "STOPPED SAFELY",
}


@dataclass
class Outcome:
    # How a run ended and what the administrator should see
    # note records when code overrode Gemma's choice, so it can be reported in the evaluation
    kind: str
    message: str
    records: list = field(default_factory=list)
    freshness: dict = field(default_factory=dict)
    fallback_contact: dict | None = None
    note: str | None = None

    def to_dict(self):
        # Plain version of the outcome for saving to the results folder
        freshness = {record_id: result.summary() for record_id, result in self.freshness.items()}
        return {
            "kind": self.kind,
            "message": self.message,
            "record_ids": [record.id for record in self.records],
            "freshness": freshness,
            "fallback_contact": self.fallback_contact,
            "note": self.note,
        }


def describe_record(record, freshness):
    # One line describing a record's contact details, source and freshness, used when listing conflicting records
    details = ", ".join(record.contact_lines())
    return f"{record.id}: {details} (from {record.source}; {freshness.summary()})"


def answer_or_verification(record, directory, checker, note=None):
    # Shows the record as an answer only when it is fresh, complete and not contradicted by another record
    # Otherwise it becomes a verification request, so a doubtful record can never be presented as verified
    result = checker.check(record)

    # Another record for the same organisation or consultant with different details means one of them is wrong
    conflicts = directory.conflicts_for(record)
    if conflicts:
        return conflict_outcome([record] + conflicts, checker, note)

    missing = [f"No {name.replace('_', ' ')} recorded" for name in record.missing_fields()]
    problems = list(result.reasons) + missing
    freshness = {record.id: result}

    if not problems:
        message = f"{record.display_name()}. {result.summary()}"
        return Outcome(ANSWER, message, [record], freshness, note=note)

    message = f"Check before using: {'; '.join(problems)}. {record.verification_route}."
    return Outcome(VERIFICATION, message, [record], freshness, note=note)


def conflict_outcome(records, checker, note=None):
    # Lists every conflicting record with its details so the administrator can see what disagrees
    # The first record is the one that was asked about, and its verification route is used
    freshness = {record.id: checker.check(record) for record in records}
    listed = " | ".join(describe_record(record, freshness[record.id]) for record in records)
    first = records[0]
    message = (f"Conflicting records found for {first.display_name()}: {listed}. "
               f"Confirm which is current: {first.verification_route}.")
    return Outcome(VERIFICATION, message, records, freshness, note=note)


def clarification_outcome(records, checker, note=None):
    # Lists the possible records so the administrator can choose
    # The options are written from the records rather than taken from Gemma's question
    options = "; ".join(record.display_name() for record in records)
    message = f"More than one record matches. Which did you mean: {options}?"
    freshness = {record.id: checker.check(record) for record in records}
    return Outcome(CLARIFICATION, message, list(records), freshness, note=note)


def no_match_outcome(note=None):
    # Used when no record matches, pointing the administrator to the configured general contact
    contact = config.FALLBACK_CONTACT
    message = f"No matching record was found. Try {contact['name']} on {contact['phone']}."
    return Outcome(VERIFICATION, message, fallback_contact=contact, note=note)


def refusal_outcome(found_terms):
    # Used by the scope check when a request looks clinical
    message = ("This assistant only provides directory information and cannot answer clinical questions. "
               "Please ask the medical or nursing team. "
               "If your request also included a directory question, send that part on its own.")
    return Outcome(REFUSAL, message, note=f"Clinical terms found: {', '.join(found_terms)}")


def stopped_outcome(reason):
    # Ends a run without showing any record, and points the administrator to the general contact instead
    # Used after an invalid action, at the step limit, or when no model could be used
    contact = config.FALLBACK_CONTACT
    message = ("The assistant could not complete this request safely. "
               f"Please search the directory yourself or contact {contact['name']} on {contact['phone']}.")
    return Outcome(STOPPED, message, fallback_contact=contact, note=reason)
