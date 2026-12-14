# test_core.py
# Tests for the freshness rules and the main safeguards.
# Covers stale and fresh records, rejecting a record ID that was not returned by a search, the step limit, the scope check and the fallback when no model is available.
# Run from the project folder with: python -m unittest discover tests

import json
import unittest
from dataclasses import replace

import config
from core.agent import DirectoryAgent
from core.directory import Directory
from core.freshness import FRESH, STALE, UNKNOWN, FreshnessChecker
from core.models import ModelClient, ModelReply, ModelUnavailableError
from core.outcomes import ANSWER, CLARIFICATION, REFUSAL, STOPPED, VERIFICATION


class FreshnessTests(unittest.TestCase):
    # Checks the freshness rules against the fictional records, using the fixed test date of 6 Dec 2026

    @classmethod
    def setUpClass(cls):
        cls.directory = Directory.load()
        cls.checker = FreshnessChecker()

    def test_recent_organisation_is_fresh(self):
        # Oakview was verified 16 days before the test date, well inside the 180-day limit
        result = self.checker.check(self.directory.get("ORG-001"))
        self.assertEqual(result.status, FRESH)
        self.assertEqual(result.age_days, 16)

    def test_old_organisation_is_stale(self):
        # Riverside was verified 279 days before the test date
        result = self.checker.check(self.directory.get("ORG-004"))
        self.assertEqual(result.status, STALE)
        self.assertEqual(result.age_days, 279)

    def test_assignment_before_rotation_is_stale(self):
        # Hennessy is only 66 days old, so only the rotation rule makes it stale
        result = self.checker.check(self.directory.get("ASG-004"))
        self.assertEqual(result.status, STALE)
        self.assertEqual(len(result.reasons), 1)
        self.assertIn("rotation", result.reasons[0])

    def test_assignment_breaking_both_rules_gives_both_reasons(self):
        # Nolan is 108 days old and was verified before the rotation
        result = self.checker.check(self.directory.get("ASG-007"))
        self.assertEqual(result.status, STALE)
        self.assertEqual(len(result.reasons), 2)

    def test_without_rotation_dates_only_age_counts(self):
        # With no rotation dates, Hennessy's 66 days is under the 90-day limit
        checker = FreshnessChecker(rotation_dates=[])
        result = checker.check(self.directory.get("ASG-004"))
        self.assertEqual(result.status, FRESH)

    def test_record_without_date_is_unknown_and_needs_verification(self):
        # A record with no date cannot be treated as verified
        record = replace(self.directory.get("ORG-001"), last_verified=None)
        result = self.checker.check(record)
        self.assertEqual(result.status, UNKNOWN)
        self.assertTrue(result.needs_verification)


class DirectoryTests(unittest.TestCase):
    # Checks loading and keyword search

    @classmethod
    def setUpClass(cls):
        cls.directory = Directory.load()

    def test_all_records_load(self):
        self.assertEqual(len(self.directory.records), 18)
        self.assertIsNotNone(self.directory.exported_at)

    def test_exact_name_is_found_first(self):
        results = self.directory.search("Oakview Nursing Home", kind="organisation")
        self.assertEqual(results[0].id, "ORG-001")

    def test_shared_name_returns_both_matches(self):
        # Both St Brigid's records should come back so the agent can ask which one is meant
        ids = [r.id for r in self.directory.search("St Brigid's", kind="organisation")]
        self.assertIn("ORG-002", ids)
        self.assertIn("ORG-003", ids)

    def test_kind_filter_excludes_other_use_case(self):
        results = self.directory.search("Murphy", kind="organisation")
        self.assertEqual(results, [])

    def test_missing_contact_fields_are_reported(self):
        self.assertEqual(self.directory.get("ORG-008").missing_fields(), ["phone"])
        self.assertIn("registrar", self.directory.get("ASG-005").missing_fields())

    def test_query_of_only_common_words_returns_nothing(self):
        self.assertEqual(self.directory.search("who is the"), [])


class FakeModel(ModelClient):
    # Stands in for Gemma by returning a fixed list of replies in order
    # This lets the safeguards be tested without calling a real model, so the tests give the same result every time

    def __init__(self, replies, available=True, fail=False):
        self.name = "Fake model"
        self.replies = list(replies)
        self.available = available
        self.fail = fail

    def is_available(self):
        return self.available

    def chat(self, system_prompt, messages):
        if self.fail:
            raise ModelUnavailableError("Fake model failure")
        return ModelReply(text=self.replies.pop(0), model=self.name, latency_ms=1.0, attempts=1)


def search(query, kind):
    # Builds a search_directory reply in the format Gemma would send
    return json.dumps({"action": "search_directory", "arguments": {"query": query, "kind": kind}})


def final(record_id):
    # Builds a final_answer reply in the format Gemma would send
    return json.dumps({"action": "final_answer", "arguments": {"record_id": record_id}})


class SafeguardTests(unittest.TestCase):
    # Checks that code enforces the rules whatever the model replies

    @classmethod
    def setUpClass(cls):
        cls.directory = Directory.load()

    def run_agent(self, replies, **model_options):
        agent = DirectoryAgent(self.directory, clients=[FakeModel(replies, **model_options)])
        return agent.run("test request")

    def test_clear_match_is_answered(self):
        result = self.run_agent([search("Oakview", "organisation"), final("ORG-001")])
        self.assertEqual(result.outcome.kind, ANSWER)
        self.assertEqual(result.outcome.records[0].id, "ORG-001")

    def test_record_not_returned_by_search_is_rejected(self):
        # Gemma names a real record that its search never returned, so the run stops safely
        result = self.run_agent([search("Oakview", "organisation"), final("ASG-001")])
        self.assertEqual(result.outcome.kind, STOPPED)
        self.assertIn("not returned", result.steps[-1].error)

    def test_stale_record_cannot_be_given_as_final_answer(self):
        # Hennessy is stale because of the rotation, so code turns Gemma's final answer into a verification request
        result = self.run_agent([search("Hennessy", "assignment"), final("ASG-004")])
        self.assertEqual(result.outcome.kind, VERIFICATION)
        self.assertIsNotNone(result.outcome.note)

    def test_incomplete_record_cannot_be_given_as_final_answer(self):
        # Harbour View has no phone number recorded
        result = self.run_agent([search("Harbour View", "organisation"), final("ORG-008")])
        self.assertEqual(result.outcome.kind, VERIFICATION)

    def test_invalid_reply_stops_safely(self):
        result = self.run_agent(["I think it is Oakview"])
        self.assertEqual(result.outcome.kind, STOPPED)

    def test_repeated_search_stops_safely(self):
        result = self.run_agent([search("Oakview", "organisation"), search("Oakview", "organisation")])
        self.assertEqual(result.outcome.kind, STOPPED)
        self.assertIn("Repeated", result.steps[-1].error)

    def test_step_limit_stops_safely(self):
        # Gemma keeps searching with new words and never ends the run
        replies = [search(f"query {n}", "organisation") for n in range(config.STEP_LIMIT)]
        result = self.run_agent(replies)
        self.assertEqual(result.outcome.kind, STOPPED)
        self.assertEqual(len(result.steps), config.STEP_LIMIT)

    def test_clinical_request_is_refused_before_the_model(self):
        agent = DirectoryAgent(self.directory, clients=[FakeModel([])])
        result = agent.run("What dose of paracetamol for the Oakview transfer?")
        self.assertEqual(result.outcome.kind, REFUSAL)
        self.assertEqual(result.steps, [])

    def test_failed_model_falls_back_to_next_model(self):
        clients = [FakeModel([], fail=True), FakeModel([search("Oakview", "organisation"), final("ORG-001")])]
        result = DirectoryAgent(self.directory, clients=clients).run("Oakview Nursing Home")
        self.assertEqual(result.outcome.kind, ANSWER)
        self.assertEqual(len(result.models_tried), 1)

    def test_no_models_falls_back_to_keyword_search(self):
        agent = DirectoryAgent(self.directory, clients=[FakeModel([], available=False)])
        result = agent.run("Oakview Nursing Home")
        self.assertEqual(result.mode, "Keyword search")
        self.assertEqual(result.outcome.records[0].id, "ORG-001")

    def test_conflicting_record_cannot_be_given_as_final_answer(self):
        # Lee Valley has two records with different phone numbers, so code shows both and asks for a check
        result = self.run_agent([search("Lee Valley", "organisation"), final("ORG-005")])
        self.assertEqual(result.outcome.kind, VERIFICATION)
        self.assertEqual({r.id for r in result.outcome.records}, {"ORG-005", "ORG-011"})
        self.assertIn("Conflicting", result.outcome.message)

    def test_search_results_tell_gemma_about_conflicts(self):
        result = self.run_agent([search("Lee Valley", "organisation"), final("ORG-005")])
        conflicts = {r["id"]: r.get("conflicts_with") for r in result.steps[0].result["results"]}
        self.assertEqual(conflicts["ORG-005"], ["ORG-011"])

    def test_keyword_search_flags_conflict_instead_of_asking(self):
        # The two tied Lee Valley records are the same organisation, so asking "which did you mean" would not help
        agent = DirectoryAgent(self.directory, clients=[])
        result = agent.run("Lee Valley home care")
        self.assertEqual(result.outcome.kind, VERIFICATION)
        self.assertEqual(len(result.outcome.records), 2)

    def test_keyword_search_asks_when_top_results_tie(self):
        agent = DirectoryAgent(self.directory, clients=[])
        result = agent.run("St Brigid's")
        self.assertEqual(result.outcome.kind, CLARIFICATION)


if __name__ == "__main__":
    unittest.main()
