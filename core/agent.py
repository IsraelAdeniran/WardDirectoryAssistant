# agent.py
# The scope check, the system prompt and the agent loop.
# The scope check runs before Gemma and refuses requests that look clinical, since the assistant is only for directory information.
# The agent loop lets Gemma choose one action at a time and see the result of each search before choosing again.
# A step limit stops the loop safely if Gemma keeps searching without reaching an answer.
# Every step is recorded so each run can be saved and explained afterwards.
# If hosted Gemma fails the agent moves to local Gemma, and if both fail it falls back to keyword search.

import json
import time
from dataclasses import dataclass, field

import config
from core.actions import ACTIONS, InvalidActionError, RunContext, parse_action
from core.directory import tokenise
from core.freshness import FreshnessChecker
from core.models import HostedGemmaClient, LocalGemmaClient, ModelUnavailableError
from core.outcomes import (
    Outcome, answer_or_verification, clarification_outcome, no_match_outcome,
    refusal_outcome, stopped_outcome,
)

# Instructions sent to Gemma at the start of every run
# Kept short because every step resends them, and hosted Gemma limits the number of input tokens per minute
SYSTEM_PROMPT = "\n".join([
    "You help a hospital ward administrator find either an external organisation's contact details "
    "or the registrar assigned to a consultant.",
    "You can only learn about records by searching. Never invent record IDs, names or contact details.",
    'Reply with one JSON object only, with no other text: {"action": "<action name>", "arguments": {...}}',
    "",
    "Actions:",
    *[f"- {action.description}" for action in ACTIONS.values()],
    "",
    "How to choose:",
    "- Start with search_directory. "
    "Use kind organisation for external services and assignment for consultants and registrars.",
    "- If the request is misspelt or descriptive, "
    "search with the words most likely to appear in a name, category, area or specialty.",
    "- If a search finds nothing useful, you may try one different search.",
    "- If more than one result could be what the administrator means, use ask_clarification.",
    "- If the matching record is stale, has missing details or has conflicts_with listed, "
    "use request_verification with its ID.",
    "- If nothing matches after searching, use request_verification with record_id null.",
    "- Use final_answer only when one result clearly matches the request.",
])


@dataclass
class Step:
    # One action chosen by Gemma, with what happened when code checked and ran it
    number: int
    model: str
    reply_text: str
    latency_ms: float
    action: str | None = None
    arguments: dict | None = None
    result: dict | None = None
    error: str | None = None


@dataclass
class RunResult:
    # Everything about one request, saved so the run can be checked and explained afterwards
    request: str
    mode: str
    outcome: Outcome
    steps: list = field(default_factory=list)
    models_tried: list = field(default_factory=list)
    total_ms: float = 0.0

    def to_dict(self):
        return {
            "request": self.request,
            "mode": self.mode,
            "outcome": self.outcome.to_dict(),
            "steps": [step.__dict__ for step in self.steps],
            "models_tried": self.models_tried,
            "total_ms": round(self.total_ms),
        }


class ScopeChecker:
    # Refuses requests that look clinical before Gemma sees them
    # A simple word list is used on purpose: it is predictable and easy to test, though it can miss questions phrased in other ways

    def __init__(self, clinical_terms=config.CLINICAL_TERMS):
        self.clinical_terms = [term.lower() for term in clinical_terms]

    def check(self, request):
        # Returns a refusal outcome if the request contains a clinical term, otherwise None
        # Terms are matched as whole words so "dose" does not match inside another word
        padded = f" {' '.join(tokenise(request))} "
        found = [term for term in self.clinical_terms if f" {term} " in padded]
        return refusal_outcome(found) if found else None


class KeywordAssistant:
    # Answers requests with plain keyword search and no AI model
    # Used when neither Gemma model is available, and as the comparison when evaluating the agent

    name = "Keyword search"

    def __init__(self, directory, checker):
        self.directory = directory
        self.checker = checker

    def answer(self, request):
        # Searches with the administrator's exact words and returns an outcome
        scored = self.directory.scored_search(request)
        if not scored:
            return no_match_outcome()

        # If several records share the top score, keyword search cannot tell them apart, so it asks the administrator
        top_score = scored[0][0]
        tied = [record for score, record in scored if score == top_score]
        # Tied records that describe the same organisation or consultant are a conflict, not a choice, so they are checked as one
        same_thing = len({record.identity_key() for record in tied}) == 1
        if len(tied) > 1 and not same_thing:
            return clarification_outcome(tied, self.checker)
        return answer_or_verification(tied[0], self.directory, self.checker)


class DirectoryAgent:
    # Runs a request through the scope check, then Gemma, then keyword search if no model is available

    def __init__(self, directory, clients=None, checker=None, scope_checker=None, keyword_fallback=True):
        self.directory = directory
        self.checker = checker or FreshnessChecker()
        self.scope_checker = scope_checker or ScopeChecker()

        # Models are tried in this order: hosted first for normal operation, local for when hosted Gemma cannot be reached
        self.clients = clients if clients is not None else [HostedGemmaClient(), LocalGemmaClient()]
        self.keyword = KeywordAssistant(directory, self.checker)

        # The evaluation switches this off so a model failure is recorded as a failure rather than hidden by keyword search
        self.keyword_fallback = keyword_fallback

    def run(self, request):
        start_time = time.time()

        def finish(mode, outcome, steps=None, models_tried=None):
            # Wraps up the run with the total time taken
            elapsed_ms = (time.time() - start_time) * 1000
            return RunResult(request, mode, outcome, steps or [], models_tried or [], elapsed_ms)

        # Step 1: refuse clinical requests before any model sees them
        refusal = self.scope_checker.check(request)
        if refusal is not None:
            return finish("Scope check", refusal)

        # Step 2: try each Gemma model in turn
        models_tried = []
        for client in self.clients:
            if not client.is_available():
                models_tried.append({"model": client.name, "error": "Not available"})
                continue
            try:
                outcome, steps = self.run_with_model(client, request)
                return finish(client.name, outcome, steps, models_tried)
            except ModelUnavailableError as error:
                # The model failed part-way through, so the whole request is retried with the next model
                models_tried.append({
                    "model": client.name,
                    "error": str(error),
                    "steps_before_failure": len(error.steps),
                })

        # Step 3: no model could be used, so fall back to keyword search unless the fallback is switched off
        if not self.keyword_fallback:
            return finish("Unavailable", stopped_outcome("No model was available"), models_tried=models_tried)
        return finish(self.keyword.name, self.keyword.answer(request), models_tried=models_tried)

    def run_with_model(self, client, request):
        # The agent loop: Gemma picks an action, code checks and runs it, and only search results go back to Gemma
        context = RunContext(self.directory, self.checker)
        messages = [{"role": "user", "text": f"Request: {request}"}]
        steps = []

        for number in range(1, config.STEP_LIMIT + 1):
            try:
                reply = client.chat(SYSTEM_PROMPT, messages)
            except ModelUnavailableError as error:
                # Keep the steps taken so far so they can be reported
                error.steps = steps
                raise

            step = Step(number, client.name, reply.text, round(reply.latency_ms))
            steps.append(step)

            # Code checks the reply before anything runs, and stops safely if it is not a valid action
            try:
                name, arguments = parse_action(reply.text)
                step.action, step.arguments = name, arguments
                if name not in ACTIONS:
                    raise InvalidActionError(f"Unknown action: {name}")
                action = ACTIONS[name]
                action.validate(arguments, context)
            except InvalidActionError as error:
                step.error = str(error)
                return stopped_outcome(f"Invalid action at step {number}: {error}"), steps

            # Ending actions produce the outcome the administrator sees
            if action.ends_run:
                return action.run(arguments, context), steps

            # A search result goes back to Gemma so it can choose the next action
            step.result = action.run(arguments, context)
            messages.append({"role": "model", "text": reply.text})
            results_text = f"Search results: {json.dumps(step.result)}\nChoose the next action."
            messages.append({"role": "user", "text": results_text})

        return stopped_outcome(f"Reached the step limit of {config.STEP_LIMIT} without an answer"), steps
