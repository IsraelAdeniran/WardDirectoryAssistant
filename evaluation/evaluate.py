# evaluate.py
# Runs the evaluation cases through the Gemma agent and through keyword search, using the same records and freshness rules.
# Each run is saved to the results folder with its steps, so the outcome can be checked rather than just counted.
# A summary table compares correct matches, wrong matches, clarification and verification requests, and response time.
# Keyword fallback is switched off for the Gemma conditions, so a model failure is counted as a failure instead of being hidden.
#
# Run from the project folder:
#     python -m evaluation.evaluate                                  keyword search and local Gemma
#     python -m evaluation.evaluate --conditions keyword local hosted
#     python -m evaluation.evaluate --conditions hosted --pause 10   slower pacing if hosted Gemma hits rate limits

import argparse
import json
import statistics
import time
from datetime import datetime

import config
from core.outcomes import ANSWER, CLARIFICATION, STOPPED
from core.agent import DirectoryAgent
from core.directory import Directory
from core.models import HostedGemmaClient, LocalGemmaClient, ModelUnavailableError

# Paths to the cases and the folder results are saved in
CASES_FILE = config.PROJECT_ROOT / "evaluation" / "cases.json"
RESULTS_DIR = config.PROJECT_ROOT / "results"

# The three conditions being compared, defined in config so main.py can offer the same choices
CONDITIONS = config.EVALUATION_CONDITIONS

# Short labels used in the per-case table
LABELS = {"correct": "OK", "wrong match": "WRONG", "incorrect": "X", "invalid": "STOP", "unavailable": "N/A"}


def build_agent(condition, directory):
    # Keyword search uses no model, while each Gemma condition uses only that model with no fallback
    if condition == "keyword":
        return DirectoryAgent(directory, clients=[])
    client = LocalGemmaClient() if condition == "local" else HostedGemmaClient()
    return DirectoryAgent(directory, clients=[client], keyword_fallback=False)


def warm_up(condition):
    # Local Gemma takes over a minute to load into memory on its first request, so one untimed request is sent first
    # Without this the first case would look far slower than every other
    if condition != "local":
        return
    print("Loading local Gemma into memory (not timed)...")
    try:
        LocalGemmaClient().chat("Reply with OK.", [{"role": "user", "text": "OK"}])
    except ModelUnavailableError as error:
        print(f"  Local Gemma could not be loaded: {error}")


def score(case, result):
    # Compares a run's outcome with the expected outcome for its case
    outcome = result.outcome
    ids = {record.id for record in outcome.records}
    expected_ids = set(case["expected_ids"])

    if result.mode == "Unavailable":
        return "unavailable"

    # Giving an answer with the wrong record is the most serious mistake, so it is counted separately
    if outcome.kind == ANSWER and ids != expected_ids:
        return "wrong match"

    if outcome.kind == case["expected_kind"]:
        # A clarification is correct if it includes every expected record, even if it lists extra ones
        if outcome.kind == CLARIFICATION and expected_ids <= ids:
            return "correct"
        if ids == expected_ids:
            return "correct"

    # A safe stop after an invalid action or the step limit
    if outcome.kind == STOPPED:
        return "invalid"
    return "incorrect"


def summarise(runs, condition):
    # Totals for one condition, used in the summary table
    selected = [run for run in runs if run["condition"] == condition]
    scores = [run["score"] for run in selected]
    times = [run["run"]["total_ms"] for run in selected if run["score"] != "unavailable"]
    steps = [len(run["run"]["steps"]) for run in selected if run["run"]["steps"]]
    return {
        "condition": condition,
        "cases": len(selected),
        "correct": scores.count("correct"),
        "wrong match": scores.count("wrong match"),
        "incorrect": scores.count("incorrect"),
        "invalid": scores.count("invalid"),
        "unavailable": scores.count("unavailable"),
        "average steps": round(statistics.mean(steps), 1) if steps else 0,
        "median time (s)": round(statistics.median(times) / 1000, 2) if times else None,
    }


def build_markdown(runs, conditions, cases, started):
    # Writes the summary and per-case tables in Markdown so they can be copied into the report
    lines = [f"# Evaluation results ({started:%d %b %Y %H:%M})", "", "## Summary", ""]
    headings = [
        "condition", "cases", "correct", "wrong match", "incorrect", "invalid", "unavailable",
        "average steps", "median time (s)",
    ]
    lines.append("| " + " | ".join(headings) + " |")
    lines.append("|" + "---|" * len(headings))
    for condition in conditions:
        row = summarise(runs, condition)
        lines.append("| " + " | ".join(str(row[h]) for h in headings) + " |")

    key = ("OK = correct, WRONG = wrong record given as an answer, X = incorrect outcome, "
           "STOP = safe stop, N/A = model unavailable")
    lines += ["", "## Per case", "", key, ""]
    lines.append("| case | category | request | " + " | ".join(conditions) + " |")
    lines.append("|" + "---|" * (3 + len(conditions)))
    for case in cases:
        cells = []
        for condition in conditions:
            run = next(r for r in runs if r["case_id"] == case["id"] and r["condition"] == condition)
            cells.append(f"{LABELS[run['score']]} ({run['run']['outcome']['kind']})")
        lines.append(f"| {case['id']} | {case['category']} | {case['request']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def run_evaluation(conditions, pause=5.0):
    # Runs every case under each condition, prints the results and saves them to the results folder
    # Kept separate from main() so main.py can start the evaluation too
    with open(CASES_FILE, encoding="utf-8") as f:
        cases = json.load(f)
    directory = Directory.load()
    started = datetime.now()
    runs = []

    for condition in conditions:
        print(f"\n===== {condition} =====")
        warm_up(condition)
        agent = build_agent(condition, directory)

        for case in cases:
            result = agent.run(case["request"])
            result_score = score(case, result)
            runs.append({
                "case_id": case["id"],
                "condition": condition,
                "score": result_score,
                "case": case,
                "run": result.to_dict(),
            })
            print(f"  {case['id']} {LABELS[result_score]:<5} {result.outcome.kind:<13} {case['request']}")

            # Hosted Gemma limits requests and tokens per minute, so its cases are spaced out
            if condition == "hosted":
                time.sleep(pause)

    # Save every run in full, plus the tables for the report
    # Files are named after the conditions, for example evaluation_keyword_local, and the run's date and time are recorded inside them
    # Running the same conditions again replaces the earlier files
    RESULTS_DIR.mkdir(exist_ok=True)
    stem = RESULTS_DIR / f"evaluation_{'_'.join(conditions)}"
    with open(f"{stem}.json", "w", encoding="utf-8") as f:
        saved = {"started": started.isoformat(), "conditions": conditions, "runs": runs}
        json.dump(saved, f, indent=2, default=str)
    markdown = build_markdown(runs, conditions, cases, started)
    with open(f"{stem}.md", "w", encoding="utf-8") as f:
        f.write(markdown)

    print("\n" + markdown)
    print(f"Saved {stem}.json and {stem}.md")


def main():
    parser = argparse.ArgumentParser(description="Compare the Gemma agent with keyword search")
    parser.add_argument("--conditions", nargs="+", choices=CONDITIONS, default=config.EVALUATION_DEFAULT)
    parser.add_argument("--pause", type=float, default=5.0, help="seconds to wait between hosted Gemma cases")
    args = parser.parse_args()
    run_evaluation(args.conditions, args.pause)


if __name__ == "__main__":
    main()
