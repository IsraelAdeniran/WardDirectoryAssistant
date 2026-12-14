# actions.py
# The four actions Gemma can choose from, and the code that reads Gemma's reply.
# Action is the base class for SearchDirectory, AskClarification, RequestVerification and FinalAnswer.
# Each action checks its own arguments before it runs, so a badly formed reply from Gemma is caught here instead of causing an error later.
# Record IDs are checked against the records returned by earlier searches, so Gemma cannot select a record it was never shown.
# Only SearchDirectory returns a result to Gemma, while the other three actions end the run with an outcome built in outcomes.py.

import json
from dataclasses import dataclass, field

from core.outcomes import (
    ANSWER, VERIFICATION, answer_or_verification, clarification_outcome, no_match_outcome,
)


class InvalidActionError(Exception):
    # Raised when Gemma's reply is not a valid action, so the agent can stop safely
    pass


@dataclass
class RunContext:
    # What the actions need to know during one run
    # returned_ids holds every record ID that a search has shown to Gemma so far
    directory: object
    checker: object
    returned_ids: set = field(default_factory=set)
    searches_done: set = field(default_factory=set)


def parse_action(text):
    # Turns Gemma's reply into an action name and arguments
    # Gemma sometimes wraps its JSON in code fences or adds text around it, so only the part between the first { and the last } is read
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise InvalidActionError("The reply did not contain a JSON object")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as error:
        raise InvalidActionError(f"The reply was not valid JSON: {error}") from error

    well_formed = (isinstance(data, dict)
                   and isinstance(data.get("action"), str)
                   and isinstance(data.get("arguments"), dict))
    if not well_formed:
        raise InvalidActionError('The reply must have the form {"action": ..., "arguments": {...}}')
    return data["action"], data["arguments"]


class Action:
    # Base class for the four actions
    # description is the line shown to Gemma in the system prompt

    name = "base"
    description = ""
    ends_run = True

    def validate(self, arguments, context):
        # Raises InvalidActionError if the arguments are missing, the wrong type or refer to records Gemma was not shown
        raise NotImplementedError

    def run(self, arguments, context):
        # Carries out the action after it has been validated
        raise NotImplementedError

    def check_returned(self, record_id, context):
        # Shared safeguard: a record can only be selected if a search returned it during this run
        if record_id not in context.returned_ids:
            raise InvalidActionError(f"Record {record_id} was not returned by any search in this run")


class SearchDirectory(Action):
    name = "search_directory"
    description = ('search_directory: {"query": "<words to search for>", '
                   '"kind": "organisation" or "assignment"} — search the directory and see the results')
    ends_run = False

    def validate(self, arguments, context):
        query, kind = arguments.get("query"), arguments.get("kind")
        if not isinstance(query, str) or not query.strip():
            raise InvalidActionError("search_directory needs a non-empty query")
        if kind not in ("organisation", "assignment"):
            raise InvalidActionError('search_directory needs kind "organisation" or "assignment"')

        # Repeating the same search would give the same results, so it is treated as the agent being stuck
        if (query.strip().lower(), kind) in context.searches_done:
            raise InvalidActionError(f"Repeated the same search: {query} ({kind})")

    def run(self, arguments, context):
        # Searches, remembers which records Gemma has now seen, and returns a short summary for Gemma
        query, kind = arguments["query"].strip(), arguments["kind"]
        context.searches_done.add((query.lower(), kind))
        records = context.directory.search(query, kind)
        context.returned_ids.update(record.id for record in records)
        results = [self.summarise(record, context) for record in records]
        return {"query": query, "kind": kind, "results": results}

    def summarise(self, record, context):
        # What Gemma is told about one search result: no contact details, but its freshness and any conflicts
        summary = record.summary_for_model()
        summary["freshness"] = context.checker.check(record).summary()

        # Gemma is told about conflicting records so it can ask for verification instead of picking one
        conflicts = context.directory.conflicts_for(record)
        if conflicts:
            summary["conflicts_with"] = [other.id for other in conflicts]
        return summary


class AskClarification(Action):
    name = "ask_clarification"
    description = ('ask_clarification: {"question": "<question for the administrator>", '
                   '"record_ids": ["<id>", "<id>"]} — when more than one returned record could be meant')

    def validate(self, arguments, context):
        record_ids = arguments.get("record_ids")
        if not isinstance(record_ids, list) or len(set(record_ids)) < 2:
            raise InvalidActionError("ask_clarification needs at least two different record IDs")
        for record_id in record_ids:
            self.check_returned(record_id, context)

    def run(self, arguments, context):
        # dict.fromkeys removes repeated IDs while keeping Gemma's order
        unique_ids = dict.fromkeys(arguments["record_ids"])
        records = [context.directory.get(record_id) for record_id in unique_ids]
        return clarification_outcome(records, context.checker)


class RequestVerification(Action):
    name = "request_verification"
    description = ('request_verification: {"record_id": "<id>" or null, "reason": "<why>"}'
                   " — when the record is stale or incomplete, or null when nothing matches")

    def validate(self, arguments, context):
        record_id = arguments.get("record_id")
        if record_id is not None:
            self.check_returned(record_id, context)

    def run(self, arguments, context):
        # Gemma's reason is kept in the saved steps, but the message shown is written from the record itself
        record_id = arguments.get("record_id")
        if record_id is None:
            return no_match_outcome()

        record = context.directory.get(record_id)
        outcome = answer_or_verification(record, context.directory, context.checker)

        # If the record is actually fresh and complete, it is still shown as needing a check because Gemma asked for one
        if outcome.kind == ANSWER:
            outcome.kind = VERIFICATION
            outcome.message = f"Gemma asked for this record to be checked. {record.verification_route}."
        return outcome


class FinalAnswer(Action):
    name = "final_answer"
    description = ('final_answer: {"record_id": "<id>"}'
                   " — when one returned record clearly matches the request")

    # Saved with the outcome when code overrides Gemma's choice
    OVERRIDE_NOTE = ("Gemma chose final_answer, but code changed it to a verification request "
                     "because the record is stale, incomplete or conflicting")

    def validate(self, arguments, context):
        record_id = arguments.get("record_id")
        if not isinstance(record_id, str):
            raise InvalidActionError("final_answer needs a record_id")
        self.check_returned(record_id, context)

    def run(self, arguments, context):
        # Code decides whether the record can be shown as an answer, whatever Gemma chose
        record = context.directory.get(arguments["record_id"])
        outcome = answer_or_verification(record, context.directory, context.checker)
        if outcome.kind == VERIFICATION:
            outcome.note = self.OVERRIDE_NOTE
        return outcome


# Every action Gemma may choose, looked up by name
ACTIONS = {
    action.name: action
    for action in (SearchDirectory(), AskClarification(), RequestVerification(), FinalAnswer())
}
