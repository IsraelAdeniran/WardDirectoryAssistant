# config.py
# Shared settings for the ward directory assistant.
# Holds the model names, freshness rules, fixed test date and fallback contact, and loads the Gemini API key from a local .env file if one exists.

import os
from pathlib import Path

# Path to the project root so other files can be found from anywhere
PROJECT_ROOT = Path(__file__).resolve().parent


def load_env_file(path):
    # Reads KEY=VALUE lines from a .env file into the environment
    # Variables that are already set are not overwritten
    # A missing file is ignored so the app still runs without one
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        # Skip blank lines, comments and anything that is not KEY=VALUE
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file(PROJECT_ROOT / ".env")

# Gemini API key for hosted Gemma — None when no key is set
# Without a key, hosted Gemma is treated as unavailable
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or None

# ---- Models ----

# Hosted Gemma model ID on the Gemini API, confirmed with the project key on 6 Dec 2026
HOSTED_MODEL = "gemma-4-26b-a4b-it"

# Base address of the Gemini API
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Local Gemma model run through Ollama, used when hosted Gemma cannot be reached
LOCAL_MODEL = "gemma4:e4b"

# Address of the Ollama server running on this PC
OLLAMA_URL = "http://localhost:11434/api/chat"

# Seconds to wait for a single reply before giving up on that attempt
REQUEST_TIMEOUT_SECONDS = 120

# Each model gets two attempts before the agent moves to the next model
# The second attempt covers the short high-demand errors seen from hosted Gemma during testing
MAX_ATTEMPTS = 2

# Seconds to wait between the two attempts
RETRY_WAIT_SECONDS = 5

# Temperature kept at 0 so the same request gives the most consistent reply
TEMPERATURE = 0.0

# ---- Agent ----

# Maximum number of actions Gemma can take in one run before the agent stops safely
STEP_LIMIT = 4

# Words that suggest a clinical question rather than a directory request
# The scope check refuses any request containing one of these
CLINICAL_TERMS = [
    "dose", "dosage", "medication", "prescribe", "diagnosis", "symptom", "treatment", "side effect",
]

# ---- Freshness ----

# Organisation contacts are treated as stale after this many days without being verified
# This is a prototype assumption, not hospital policy, and a directory owner would need to confirm it
ORGANISATION_MAX_AGE_DAYS = 180

# Staff assignments change more often, so they are treated as stale sooner
# Set to 90 days so the rotation rule below does most of the work, while this limit is a backstop if rotation dates are missing or out of date
ASSIGNMENT_MAX_AGE_DAYS = 90

# Fictional staff rotation dates — an assignment last verified before the most recent rotation is treated as stale
# The HSE says many NCHDs move up to four times a year but gives no local dates, so a hospital would supply these
ROTATION_DATES = ["2026-01-12", "2026-04-13", "2026-07-13", "2026-10-12"]

# Fixed date used in tests and evaluation so results are the same on every run
# A deployed version would use today's date instead
TEST_TODAY = "2026-12-06"

# ---- Fallback ----

# General contact shown when no matching record is found
# Fictional, like all directory data in this project
FALLBACK_CONTACT = {"name": "Hospital switchboard", "phone": "021 000 0000"}

# ---- Evaluation ----

# The conditions the evaluation can compare, kept here so main.py and evaluate.py share one list
EVALUATION_CONDITIONS = ["keyword", "local", "hosted"]

# The conditions used when none are chosen, since hosted Gemma is often busy and is better run on its own
EVALUATION_DEFAULT = ["keyword", "local"]
