# directory.py
# Loads the fictional directory and provides keyword search over it.
# Record is the base class for Organisation and Assignment, so both use cases share one set of fields for source and last-verified date.
# Records are loaded into classes rather than passed around as raw JSON, so the rest of the code cannot read a field that does not exist.
# Contact details shown to the administrator are only ever read from these records, never from model output.
# Keyword search lives here because it is plain matching over the same records, and it serves as both the fallback when no model is available and the comparison when evaluating the agent.
# The agent searches with this same keyword search, so any difference in the evaluation comes from how Gemma chooses queries and next steps, not from a better search engine.

import json
import re
from dataclasses import dataclass
from datetime import date, datetime

import config

# Path to the fictional directory file
DIRECTORY_FILE = config.PROJECT_ROOT / "data" / "directory.json"

# Common words that would match almost every record, so they are ignored when searching
STOP_WORDS = {
    "a", "an", "and", "the", "for", "of", "in", "at", "to", "on", "is", "are", "who", "whos", "what", "whats",
    "find", "get", "give", "me", "i", "need", "please", "can", "you", "show", "contact", "details", "number",
    "phone", "email", "dr", "doctor", "currently", "assigned", "with", "their", "our",
}


def tokenise(text):
    # Splits text into lower-case words
    # Possessive endings are removed so "Dr Murphy's registrar" matches "Dr Murphy" and "St Brigid's" matches "St Brigid"
    text = text.lower().replace("’", "'")
    text = re.sub(r"'s\b", "", text).replace("'", "")
    return re.findall(r"[a-z0-9]+", text)


@dataclass
class Record:
    # Fields shared by every directory record
    # last_verified is None when the directory holds no date for the record
    id: str
    record_type: str
    source: str
    last_verified: date | None
    verification_route: str

    def display_name(self):
        # Short name used in clarification questions and search results
        raise NotImplementedError

    def searchable_text(self):
        # The text keyword search matches against
        raise NotImplementedError

    def missing_fields(self):
        # Names of contact fields that are empty, so the record can be flagged as incomplete
        raise NotImplementedError

    def contact_lines(self):
        # Contact details formatted from the stored fields for display
        raise NotImplementedError

    def identity_key(self):
        # What makes two records describe the same thing, used to spot conflicting entries
        raise NotImplementedError

    def summary_for_model(self):
        # The fields Gemma is shown in a search result
        # Phone numbers and bleeps are left out because Gemma only needs to pick a record, and the display reads contact details from the record itself
        return {
            "id": self.id,
            "type": self.record_type,
            "name": self.display_name(),
            "missing": self.missing_fields(),
        }


@dataclass
class Organisation(Record):
    # An external organisation such as a nursing home, GP practice or therapy service
    name: str
    category: str
    area: str
    phone: str | None
    email: str | None

    def display_name(self):
        return f"{self.name} ({self.category}, {self.area})"

    def searchable_text(self):
        return f"{self.name} {self.category} {self.area}"

    def missing_fields(self):
        return [name for name in ("phone", "email") if getattr(self, name) is None]

    def contact_lines(self):
        return [
            f"Phone: {self.phone or 'not recorded'}",
            f"Email: {self.email or 'not recorded'}",
        ]

    def identity_key(self):
        # Two organisation records with the same name describe the same organisation
        return ("organisation", " ".join(tokenise(self.name)))


@dataclass
class Assignment(Record):
    # An internal staff assignment linking a consultant to their registrar
    consultant: str
    specialty: str
    ward: str
    registrar: str | None
    registrar_bleep: str | None

    def display_name(self):
        return f"{self.consultant} ({self.specialty}, {self.ward})"

    def searchable_text(self):
        return f"{self.consultant} {self.specialty} {self.ward} {self.registrar or ''}"

    def missing_fields(self):
        return [name for name in ("registrar", "registrar_bleep") if getattr(self, name) is None]

    def contact_lines(self):
        if self.registrar is None:
            return [f"Registrar for {self.consultant}: not recorded"]
        bleep = self.registrar_bleep or "not recorded"
        return [f"Registrar for {self.consultant}: {self.registrar} (bleep {bleep})"]

    def identity_key(self):
        # Two assignment records for the same consultant describe the same assignment
        return ("assignment", " ".join(tokenise(self.consultant)))


# Maps the "type" field in the JSON file to the class that represents it
RECORD_CLASSES = {"organisation": Organisation, "assignment": Assignment}


class Directory:
    # Holds every record from one directory export and searches them

    def __init__(self, records, exported_at):
        self.records = {record.id: record for record in records}
        self.exported_at = exported_at

    @classmethod
    def load(cls, path=DIRECTORY_FILE):
        # Reads the JSON file and builds a typed record for each entry
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        records = []
        for entry in data["records"]:
            entry = dict(entry)
            record_type = entry.pop("type")
            if record_type not in RECORD_CLASSES:
                raise ValueError(f"Unknown record type '{record_type}' for record {entry.get('id')}")

            # Dates are stored as text in the file and converted here so freshness can compare them
            last_verified = entry.pop("last_verified")
            entry["last_verified"] = date.fromisoformat(last_verified) if last_verified else None
            records.append(RECORD_CLASSES[record_type](record_type=record_type, **entry))

        exported_at = datetime.fromisoformat(data["exported_at"]) if data.get("exported_at") else None
        return cls(records, exported_at)

    def get(self, record_id):
        # Returns the record with this ID, or None if it does not exist
        return self.records.get(record_id)

    def conflicts_for(self, record):
        # Returns other records for the same organisation or consultant whose contact details differ
        # Duplicates like this happen when a hand-kept list and the main directory disagree, and neither can be trusted until someone checks
        return [
            other for other in self.records.values()
            if other.id != record.id
            and other.identity_key() == record.identity_key()
            and other.contact_lines() != record.contact_lines()
        ]

    def scored_search(self, query, kind=None, limit=5):
        # Keyword search: scores each record by how many distinct query words appear in it
        # kind can be "organisation" or "assignment" to search only one use case
        # Returns (score, record) pairs so callers can tell a clear winner from a tie
        query_words = {word for word in tokenise(query) if word not in STOP_WORDS}
        if not query_words:
            return []

        scored = []
        for record in self.records.values():
            if kind is not None and record.record_type != kind:
                continue
            record_words = set(tokenise(record.searchable_text()))
            score = len(query_words & record_words)
            if score > 0:
                scored.append((score, record))

        # Highest score first, then by ID so results are always in the same order
        scored.sort(key=lambda item: (-item[0], item[1].id))
        return scored[:limit]

    def search(self, query, kind=None, limit=5):
        # Same as scored_search but returns only the records
        return [record for _, record in self.scored_search(query, kind, limit)]
