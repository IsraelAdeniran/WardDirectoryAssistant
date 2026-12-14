# models.py
# Clients for the two Gemma models used by the agent.
# ModelClient is the base class for HostedGemmaClient (Gemini API) and LocalGemmaClient (Ollama on this PC).
# Both clients take the same inputs and return the same ModelReply, so the agent can switch between them without any other changes.
# Run this file directly from the project folder to type requests to a model and see its raw replies: python -m core.models

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

import config


class ModelUnavailableError(Exception):
    # Raised when a model cannot give a reply
    # The agent catches this and moves on to the next model in the fallback order
    pass


@dataclass
class ModelReply:
    # The reply text plus what is needed to report on it later
    text: str
    model: str
    latency_ms: float
    attempts: int


class ModelClient:
    # Base class shared by both model clients
    # Each subclass provides its own name, availability check and way of sending a request

    name = "base"

    def is_available(self):
        # Returns True when the client has what it needs to send a request
        return True

    def send(self, system_prompt, messages):
        # Sends one request and returns the reply text
        # Each subclass must implement this for its own API
        raise NotImplementedError("Each model client must implement send()")

    def chat(self, system_prompt, messages):
        # Sends the conversation to the model and returns a ModelReply
        # Messages are a list of {"role": "user" or "model", "text": ...} dictionaries
        # A failed request is tried once more after a short wait, since hosted Gemma often returns brief high-demand errors
        if not self.is_available():
            raise ModelUnavailableError(f"{self.name} is not available")

        start_time = time.time()
        last_error = None

        for attempt in range(1, config.MAX_ATTEMPTS + 1):
            try:
                text = self.send(system_prompt, messages)
                latency_ms = (time.time() - start_time) * 1000
                return ModelReply(text=text, model=self.name, latency_ms=latency_ms, attempts=attempt)
            except (urllib.error.URLError, TimeoutError) as error:
                last_error = error
                if attempt < config.MAX_ATTEMPTS:
                    time.sleep(config.RETRY_WAIT_SECONDS)

        message = f"{self.name} did not reply after {config.MAX_ATTEMPTS} attempts: {last_error}"
        raise ModelUnavailableError(message)

    def post_json(self, url, body, headers):
        # Sends a JSON request and returns the decoded JSON response
        # Shared by both clients so the request code is only written once
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers},
        )
        with urllib.request.urlopen(request, timeout=config.REQUEST_TIMEOUT_SECONDS) as response:
            return json.load(response)


class HostedGemmaClient(ModelClient):
    # Sends requests to hosted Gemma 4 26B through the Gemini API

    name = "Hosted Gemma 4 26B"

    def __init__(self):
        self.url = f"{config.GEMINI_API_URL}/{config.HOSTED_MODEL}:generateContent"

    def is_available(self):
        # Hosted Gemma cannot be used without an API key
        return config.GEMINI_API_KEY is not None

    def send(self, system_prompt, messages):
        # Builds the request in the format the Gemini API expects
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": m["role"], "parts": [{"text": m["text"]}]} for m in messages],
            "generationConfig": {"temperature": config.TEMPERATURE},
        }

        # The key goes in a header so it never appears in a URL or log
        response = self.post_json(self.url, body, {"x-goog-api-key": config.GEMINI_API_KEY})

        # Thinking parts are skipped so only the final answer is returned
        parts = response.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


class LocalGemmaClient(ModelClient):
    # Sends requests to a Gemma model running locally through Ollama
    # This is the model used during an outage, since it needs no internet connection

    name = f"Local Gemma ({config.LOCAL_MODEL})"

    def send(self, system_prompt, messages):
        # Ollama uses "assistant" where the Gemini API uses "model"
        ollama_messages = [{"role": "system", "content": system_prompt}]
        for m in messages:
            role = "assistant" if m["role"] == "model" else "user"
            ollama_messages.append({"role": role, "content": m["text"]})

        body = {
            "model": config.LOCAL_MODEL,
            "messages": ollama_messages,
            "stream": False,
            "options": {"temperature": config.TEMPERATURE},
        }
        response = self.post_json(config.OLLAMA_URL, body, {})
        return response.get("message", {}).get("content", "").strip()


# The situations the assistant can be run in, shared by the command line and the web interface
MODES = {
    "auto": "Hosted Gemma, then local Gemma, then keyword search",
    "hosted": "Hosted Gemma, then keyword search",
    "local": "Local Gemma, then keyword search (simulates a network outage)",
    "keyword": "Keyword search only (simulates both models being unavailable)",
}


def build_clients(mode):
    # Returns the model clients for the chosen mode, in the order they are tried
    # Keyword search is not a client, since the agent falls back to it by itself when every client fails
    if mode == "auto":
        return [HostedGemmaClient(), LocalGemmaClient()]
    if mode == "hosted":
        return [HostedGemmaClient()]
    if mode == "local":
        return [LocalGemmaClient()]
    return []


if __name__ == "__main__":

    # Interactive test of either model — type a request and see the raw reply
    choice = input("Test which model? (h = hosted, l = local): ").strip().lower()
    client = LocalGemmaClient() if choice == "l" else HostedGemmaClient()

    # Short test instructions only, the full system prompt lives in agent.py
    test_prompt = "\n".join([
        "You are a ward directory agent. Choose one next action and reply with JSON only:",
        '{"action": "<action name>", "arguments": {...}}',
        'search_directory: {"query": "<text>", "kind": "organisation" or "assignment"}',
        'ask_clarification: {"question": "<text>", "record_ids": ["<id>", "<id>"]}',
        'request_verification: {"record_id": "<id>" or null, "reason": "<text>"}',
        'final_answer: {"record_id": "<id>"}',
    ])

    print(f"\nTesting {client.name}. Press Enter on an empty line to quit.\n")
    while True:
        request_text = input("Request: ").strip()
        if not request_text:
            break
        try:
            reply = client.chat(test_prompt, [{"role": "user", "text": request_text}])
            print(f"\nReply ({reply.latency_ms:.0f} ms, {reply.attempts} attempt(s)):\n{reply.text}\n")
        except ModelUnavailableError as error:
            print(f"\n{error}\n")
