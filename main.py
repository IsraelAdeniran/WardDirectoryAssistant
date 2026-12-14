# main.py
# Entry point for the ward directory assistant.
# Starts the assistant from the command line so an administrator can type a request and see the matching contact or staff assignment.
# Shows which model is in use and when the directory was exported, so the administrator always knows what the answer is based on.
# The --mode option simulates the different situations, for example --mode local for a network outage where hosted Gemma cannot be reached.
#
# Run from the project folder:
#     python main.py                 hosted Gemma, then local Gemma, then keyword search
#     python main.py --mode local    outage: local Gemma, then keyword search
#     python main.py --mode keyword  no model available: keyword search only
#     python main.py --test          run the automated tests (no model needed)
#     python main.py --evaluate      run the evaluation cases with keyword search and local Gemma
#     python main.py --evaluate keyword local hosted   choose which conditions to evaluate

import argparse
import sys

import config
from core.agent import DirectoryAgent
from core.directory import Directory
from core.freshness import format_date
from core.models import MODES, build_clients
from core.outcomes import ANSWER, CLARIFICATION, HEADINGS, answer_or_verification


def print_banner(directory, agent, mode):
    # Shows what the answers will be based on before the administrator types anything
    exported = directory.exported_at
    export_text = f"{format_date(exported)} at {exported:%H:%M}" if exported else "unknown"
    print("=" * 70)
    print("Ward Directory Assistant (fictional data)")
    print(f"Mode: {MODES[mode]}")
    print(f"Directory copy exported: {export_text}")
    print(f"Freshness checked as of: {format_date(agent.checker.today)}")
    print("Type a request, or press Enter on an empty line to quit.")
    print("=" * 70)


def print_steps(result):
    # Shows each action Gemma chose, so the agent's reasoning path is visible
    for step in result.steps:
        if step.error:
            print(f"  Step {step.number}: invalid action, stopped ({step.error})")
            continue
        arguments = step.arguments
        detail = arguments.get("query") or arguments.get("record_id") or arguments.get("record_ids")
        found = f", found {len(step.result['results'])} record(s)" if step.result else ""
        print(f"  Step {step.number}: {step.action} ({detail}){found} [{step.latency_ms} ms]")

    for attempt in result.models_tried:
        print(f"  {attempt['model']} could not be used: {attempt['error'][:100]}")


def print_record(record, outcome):
    # Prints contact details from the stored record, with its source and freshness
    print(f"  {record.display_name()}")
    for line in record.contact_lines():
        print(f"    {line}")
    print(f"    Source: {record.source}")
    if record.id in outcome.freshness:
        print(f"    {outcome.freshness[record.id].summary()}")


def print_outcome(outcome):
    # Shows the outcome under a clear heading so a warning cannot be mistaken for a verified answer
    print(f"\n[{HEADINGS[outcome.kind]}]")
    if outcome.kind == CLARIFICATION:
        for number, record in enumerate(outcome.records, start=1):
            print(f"  {number}. {record.display_name()}")
        return

    if outcome.kind == ANSWER:
        print_record(outcome.records[0], outcome)
        return

    print(f"  {outcome.message}")
    for record in outcome.records:
        print_record(record, outcome)


def ask_for_choice(outcome, directory, agent):
    # After a clarification, lets the administrator pick one of the listed records by number
    # Code selects the record directly and rechecks it, so Gemma is not needed for this step
    choice = input("\nType the number of the record you meant, or press Enter to skip: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(outcome.records):
        return
    record = outcome.records[int(choice) - 1]
    print_outcome(answer_or_verification(record, directory, agent.checker))


def run_tests():
    # Runs the freshness, search and safeguard tests in the tests folder, which need no model
    # Returns True if every test passed
    # Imported here so the assistant itself does not depend on the test tools
    import unittest

    tests_dir = config.PROJECT_ROOT / "tests"
    suite = unittest.TestLoader().discover(str(tests_dir), top_level_dir=str(config.PROJECT_ROOT))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return result.wasSuccessful()


def main():
    parser = argparse.ArgumentParser(description="Ward directory assistant (fictional data)")
    parser.add_argument("--mode", choices=MODES.keys(), default="auto", help="which models to use")

    # Only one of these can be chosen, and each runs instead of the assistant
    extra = parser.add_mutually_exclusive_group()
    extra.add_argument("--test", action="store_true", help="run the automated tests and exit")
    extra.add_argument("--evaluate", nargs="*", choices=config.EVALUATION_CONDITIONS, metavar="CONDITION",
                       help="run the evaluation cases (default: keyword local) and exit")
    args = parser.parse_args()

    if args.test:
        # The exit code tells scripts and PyCharm whether the tests passed
        sys.exit(0 if run_tests() else 1)

    if args.evaluate is not None:
        # Imported here so normal use of the assistant does not need the evaluation folder
        from evaluation.evaluate import run_evaluation

        # --evaluate on its own uses the default conditions
        run_evaluation(args.evaluate or config.EVALUATION_DEFAULT)
        return

    directory = Directory.load()
    agent = DirectoryAgent(directory, clients=build_clients(args.mode))
    print_banner(directory, agent, args.mode)

    while True:
        request = input("\nRequest: ").strip()
        if not request:
            break

        result = agent.run(request)
        print(f"\nAnswered by: {result.mode} ({result.total_ms / 1000:.1f} s)")
        print_steps(result)
        print_outcome(result.outcome)

        if result.outcome.kind == CLARIFICATION:
            ask_for_choice(result.outcome, directory, agent)


if __name__ == "__main__":
    main()
