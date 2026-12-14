# Ward Directory Assistant

A Gemma-based assistant that helps ward administrators find external organisation contacts and internal registrar assignments, including during a directory outage.
It takes over the repetitive search-and-check work: rewording searches, checking whether a record is current, and spotting missing details and conflicting entries.
The administrator still verifies doubtful records and makes the final decision.
All directory data is fictional.

Built as an individual project for the Generative AI for Business module of the MSc in Business Analytics and AI for Management at Trinity College Dublin (December 2026).

![Streamlit interface answering "the nursing home in Bishopstown"](screenshots/streamlit_answer_bishopstown.png)

## Why

When a hospital's online directory goes down, ward administrators lose quick access to the contacts they need for discharges and transfers, such as nursing homes, GP practices and the registrar currently assigned to a consultant. They fall back on old lists, web searches and phone calls. Contact details also go out of date, and registrar assignments change at each staff rotation, so even a working directory can point to the wrong person.

This prototype tests whether a Gemma agent can make those lookups faster and safer, and whether it adds anything over plain keyword search. It keeps working during an outage by falling back from hosted Gemma to a local model and then to keyword search.

## Key findings

- No condition gave a wrong record as an answer in any of the 57 evaluation runs (19 cases × 3 conditions).
- Local Gemma got 17 of 19 cases right and keyword search 16 of 19. One case out of 19 is not evidence that the agent is better: Gemma fixed a misspelling and spotted a missing record, but asked for verification on a current record, while keyword search handled every descriptive request.
- Hosted Gemma got 12 of the 13 cases it completed. The other 6 failed with HTTP 503 errors from the API, which shows why the fallback matters.
- Recommendation: keyword search for clear requests, Gemma for misspelt or unclear ones, with local and keyword fallback kept for outages. A pilot on one ward would be needed to measure any real time saving.

## Screenshots

| Conflicting records | Stale assignment |
| --- | --- |
| ![Conflicting records for Lee Valley home care](screenshots/streamlit_conflict_lee_valley.png) | ![Registrar assignment verified before the last rotation](screenshots/streamlit_stale_hennessy.png) |

| Clarification (hosted Gemma) | Network outage (command line) |
| --- | --- |
| ![Asking which Dr Murphy was meant](screenshots/streamlit_clarification_dr_murphy_hosted.png) | ![Hosted Gemma unreachable, local Gemma answers](screenshots/cli_outage_oakview.png) |

## Quick start

Requires Python 3.10 or later (developed on 3.13). Run every command from the project folder (Windows PowerShell shown).

```text
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python main.py --mode keyword    Works straight away, with no model or API key
python main.py --test            Runs the 26 automated tests, with no model needed
streamlit run app.py             Web interface in the browser
```

Only `app.py` needs Streamlit. Everything else uses the Python standard library, so `main.py` also runs without the virtual environment.

## What the administrator sees

Every request ends in one of five outcomes, shown under a clear heading so a warning cannot be mistaken for a verified answer.

| Heading | When it appears |
|---|---|
| ANSWER | One record matches and it is fresh and complete. |
| CHECK BEFORE USING | The record is stale, has missing details or conflicts with another record. The message says who to call to confirm it. |
| WHICH DID YOU MEAN? | More than one record matches. The administrator picks one and code rechecks it. |
| OUT OF SCOPE | The request is a clinical question, which the assistant does not answer. |
| STOPPED SAFELY | The model gave an invalid reply or could not finish. The message points to the switchboard. |

## How it works

1. A scope check refuses clinical questions before any model sees them.
2. Gemma chooses one of four actions: `search_directory`, `ask_clarification`, `request_verification` or `final_answer`. A search sends the results back to Gemma, and the other three actions end the run.
3. Code checks every action before running it:
   - the reply must be valid JSON naming a known action
   - Gemma can only pick record IDs that a search returned in this run
   - a repeated search or more than 4 steps stops the run safely
4. Gemma sees only each record's ID, type, name, missing fields, freshness and conflicts, never phone numbers, emails or bleeps. Code builds every message from the stored record, so a contact detail cannot be invented.
5. Code decides what the administrator sees: if Gemma gives a final answer on a stale, incomplete or conflicting record, code turns it into a CHECK BEFORE USING outcome.
6. If hosted Gemma cannot be reached the assistant uses local Gemma, and if neither model is available it uses keyword search.

## Models and API key

| Model | Used for | Needs |
|---|---|---|
| Hosted Gemma 4 26B (`gemma-4-26b-a4b-it`) | First choice | A Gemini API key in `.env` |
| Local Gemma (`gemma4:e4b`) | Network outage | [Ollama](https://ollama.com) running, with `ollama pull gemma4:e4b` |
| Keyword search | Both models unavailable | Nothing |

To use hosted Gemma, copy `.env.example` to `.env` and add a Gemini API key.
The `.env` file is ignored by git and is not in this repository, so without your own key the assistant starts with local Gemma.

## Running

```text
streamlit run app.py            Web interface (choose the mode in the sidebar)

python main.py                  Hosted Gemma, then local Gemma, then keyword search
python main.py --mode hosted    Hosted Gemma, then keyword search
python main.py --mode local     Simulates a network outage: local Gemma, then keyword search
python main.py --mode keyword   Simulates both models being unavailable

python main.py --test                            Freshness, search and safeguard tests (no model needed)
python main.py --evaluate                        Evaluation with keyword search and local Gemma
python main.py --evaluate keyword local hosted   Evaluation with all three conditions
```

The same tests and evaluation can also be run directly:

```text
python -m unittest discover tests                                  Freshness, search and safeguard tests
python -m evaluation.evaluate --conditions keyword local hosted    Evaluation (--pause sets the wait between hosted cases)
python -m core.models                                              Type requests to either model and see raw replies
```

Try these requests: `the nursing home in Bishopstown`, `Lee Valley home care`, `Dr Murphy's registrar`, `registrar for Dr Hennessy`, `Okview nursing hom`.

## Testing and evaluation

The 26 unit tests in `tests/test_core.py` cover the freshness rules (6), directory search (6) and the safeguards (14), using a fake model so no real model is needed.

The evaluation runs 19 fictional requests (`evaluation/cases.json`) covering clear matches, typos, ambiguous names, stale, incomplete and conflicting records, missing records and an out-of-scope question.
Each run is saved in `results/` as a JSON file with every step and a Markdown summary, named after the conditions (for example `evaluation_keyword_local.md`).
Running the same conditions again replaces those files.

Saved results (11 Dec 2026):

| Condition | Correct | Wrong record given as answer | Incorrect | Model unavailable | Median time |
|---|---|---|---|---|---|
| Keyword search | 16 / 19 | 0 | 3 | 0 | 0.0 s |
| Local Gemma | 17 / 19 | 0 | 2 | 0 | 0.8 s |
| Hosted Gemma | 12 / 19 | 0 | 1 | 6 (HTTP 503) | 20.0 s |

## Project structure

```text
app.py                  Web interface (Streamlit)
main.py                 Runs the assistant from the command line, plus --test and --evaluate
requirements.txt        Streamlit, needed only for app.py
config.py               Settings: models, freshness limits, step limit, fallback contact
.env.example            Template for the Gemini API key
data/directory.json     Fictional directory records with an export date
core/directory.py       Records, conflict detection and keyword search
core/freshness.py       Freshness rules
core/models.py          Hosted Gemma (Gemini API), local Gemma (Ollama) and the run modes
core/outcomes.py        The kinds of outcome and the rules for what the administrator is shown
core/actions.py         The four actions Gemma can choose from, and reading Gemma's reply
core/agent.py           Scope check, system prompt, agent loop and fallback order
evaluation/cases.json   Fictional evaluation requests and expected outcomes
evaluation/evaluate.py  Compares the agent with keyword search
tests/test_core.py      Tests for freshness, search and safeguards
results/                Saved evaluation runs
screenshots/            Images used in this README
```

## Prototype assumptions and limitations

- Freshness limits (180 days for organisations, 90 days for assignments) and the staff rotation dates are assumptions, not hospital policy.
- Tests and the evaluation use a fixed date of 6 December 2026 so results are repeatable.
- The scope check is a word list, so a reworded clinical question can get past it and a directory request containing a word such as "treatment" can be refused.
- Code checks that a chosen record was returned and is current, but not that it is the one the administrator meant, so the administrator still checks the name shown.
- All names, phone numbers and email addresses are fictional, and no real patient or staff data was used.
