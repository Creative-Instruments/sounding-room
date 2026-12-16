#!/usr/bin/env python3
"""Run SoundingRoom's crisis protocol with Concordia's simultaneous engine."""

import argparse
from collections.abc import Callable
from contextlib import ExitStack, suppress
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
from selectors import DefaultSelector, EVENT_READ, EVENT_WRITE
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
import time
from typing import TYPE_CHECKING
import zipfile

import crisis_game_master as crisis

if TYPE_CHECKING:
    import numpy as np

PROVIDERS = {
    "codex-subscription": (None, None, None),
    "claude-subscription": (None, None, None),
    "gemini": ("GOOGLE_API_KEY", "gemini-2.5-flash", "gemini-embedding-001"),
    "openai": ("OPENAI_API_KEY", "gpt-4.1-mini", "text-embedding-3-small"),
    "anthropic": ("ANTHROPIC_API_KEY", "claude-haiku-4-5-20251001", None),
    "ollama": ("OLLAMA_HOST", "llama3.1", "nomic-embed-text"),
}
PROVIDER_ATTEMPTS = 3
DEFAULT_MAX_TOKENS = 2048
DEFAULT_TEMPERATURE = 0.45
INSTALL = "Install power-mode dependencies with Python 3.12+ using pip install -r requirements-concordia.txt."


def load_concordia():
    try:
        from concordia.environment import engine
        from concordia.environment.engines import simultaneous
        from concordia.language_model import language_model
        from concordia.typing import entity
    except ImportError as exc:
        raise RuntimeError(f"Concordia could not be imported ({exc}). {INSTALL}") from exc
    return engine, simultaneous, entity, language_model


def hashing_vector(text, dimensions=256):
    """A stable signed vector for lexical similarity without model files."""
    vector = [0.0] * dimensions
    for token in re.findall(r"\w+", text.casefold()):
        digest = hashlib.sha256(token.encode()).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        vector[index] += 1.0 if digest[4] & 1 else -1.0
    magnitude = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / magnitude for value in vector]


def embedder_factory(provider, client=None, model=None) -> "Callable[[str], np.ndarray]":
    import numpy as np

    model = model or PROVIDERS[provider][2]

    def embed(text):
        if provider == "gemini":
            vector = client.models.embed_content(model=model, contents=text).embeddings[0].values
        elif provider == "openai":
            vector = client.embeddings.create(model=model, input=text).data[0].embedding
        elif provider == "ollama":
            vector = client.embed(model=model, input=text).embeddings[0]
        else:
            vector = hashing_vector(text)
        return np.asarray(vector, dtype=np.float32)

    return embed


class ChoiceSampler:
    """Implement Concordia's bounded, exact-choice protocol for text providers."""

    def sample_choice(self, prompt, responses, *, seed=None):
        if not responses:
            raise ValueError("sample_choice requires at least one response")
        choices = "\n".join(f"{index + 1}. {choice}" for index, choice in enumerate(responses))
        for attempt in range(3):
            sample = self.sample_text(
                f"{prompt}\n\n{choices}\nReturn only the number of your choice.",
                max_tokens=16, temperature=0, seed=None if seed is None else seed + attempt,
            ).strip()
            if re.fullmatch(r"[1-9]\d*", sample) and len(sample) <= len(str(len(responses))):
                index = int(sample) - 1
                if index < len(responses):
                    return index, responses[index], {"attempts": attempt + 1}
            if sample in responses:
                return responses.index(sample), sample, {"attempts": attempt + 1}
        raise self.invalid_response("Provider did not return a valid choice after 3 attempts")


def anthropic_adapter(language_model):
    """Define the Concordia subclass only after importing the optional base class."""

    class AnthropicLanguageModel(ChoiceSampler, language_model.LanguageModel):
        invalid_response = language_model.InvalidResponseError

        def __init__(self, client, model):
            self.client = client
            self.model = model

        def sample_text(self, prompt, *, max_tokens=5000, terminators=(), temperature=1.0,
                        top_p=0.95, top_k=64, timeout=60, seed=None):
            # Anthropic has no seed. Use one sampling control per request.
            reply = self.client.messages.create(
                model=self.model, max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}], timeout=timeout,
                **({"temperature": temperature} if temperature is not None else {}),
                **({"stop_sequences": list(terminators)} if terminators else {}),
            )
            return truncate("".join(block.text for block in reply.content if block.type == "text"),
                            terminators)

    return AnthropicLanguageModel


def truncate(text, terminators):
    for stop in terminators:
        if stop:
            text = text.split(stop, 1)[0]
    return text


class SubscriptionError(RuntimeError):
    """A sanitized error safe to show in a rehearsal diagnostic."""


class SubscriptionConfigurationError(SubscriptionError):
    """A configuration or safety failure that requires intervention."""


class JsonLineProcess:
    """Exchange newline-delimited JSON with one CLI under a shared deadline."""

    def __init__(self, argv, *, cwd, env, hint):
        if os.name != "posix":
            raise SubscriptionConfigurationError("Subscription providers require a macOS or Linux terminal")
        self.hint = hint
        self.buffer = bytearray()
        self.selector = DefaultSelector()
        try:
            self.process = subprocess.Popen(
                argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0, start_new_session=True,
            )
        except OSError as exc:
            self.selector.close()
            raise SubscriptionConfigurationError(f"Could not start {argv[0]}. {hint}") from exc
        try:
            self.stdin = self.process.stdin.fileno()
            self.stdout = self.process.stdout.fileno()
            os.set_blocking(self.stdin, False)
            os.set_blocking(self.stdout, False)
        except BaseException:
            self.close()
            raise

    def ready(self, fd, event, deadline):
        self.selector.register(fd, event)
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self.selector.select(remaining):
                raise TimeoutError("Timed out waiting for the subscription CLI")
        finally:
            self.selector.unregister(fd)

    def send(self, message, deadline):
        pending = memoryview((json.dumps(message) + "\n").encode("utf-8"))
        while pending:
            self.ready(self.stdin, EVENT_WRITE, deadline)
            try:
                pending = pending[os.write(self.stdin, pending):]
            except BlockingIOError:
                continue
            except OSError as exc:
                raise SubscriptionError(f"The subscription CLI stopped reading input. {self.hint}") from exc

    def receive(self, deadline):
        while time.monotonic() < deadline:
            end = self.buffer.find(b"\n")
            if end >= 0:
                frame = bytes(self.buffer[:end])
                del self.buffer[:end + 1]
                if not frame.strip():
                    continue
                try:
                    message = json.loads(frame)
                except ValueError as exc:
                    raise SubscriptionError(f"The CLI returned invalid JSON. {self.hint}") from exc
                if not isinstance(message, dict):
                    raise SubscriptionError(f"The CLI returned an invalid message. {self.hint}")
                return message
            self.ready(self.stdout, EVENT_READ, deadline)
            try:
                chunk = os.read(self.stdout, 65536)
            except BlockingIOError:
                continue
            if not chunk:
                raise SubscriptionError(f"The subscription CLI exited before replying. {self.hint}")
            self.buffer.extend(chunk)
            if len(self.buffer) > 16 * 1024 * 1024:
                raise SubscriptionError("The subscription CLI exceeded the JSON message size limit")
        raise TimeoutError("Timed out waiting for the subscription CLI")

    def close(self):
        self.selector.close()
        process = self.process
        process.stdin.close()
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=2)
        finally:
            # Terminate any remaining worker in the CLI's process group too.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            process.stdout.close()


TEXT_ONLY = "You generate plain text for independent requests in a crisis rehearsal."


class SubscriptionLanguageModel(ChoiceSampler):
    """Serialize Concordia worker calls and own the warm CLI's lifetime."""

    def __init__(self, model):
        self.model = model
        self.resolved_model = None
        self.lock = Lock()
        self.process = None
        self.workspace = None
        self.closed = False
        self.configuration_error = None

    def confirm_model(self, model):
        if not isinstance(model, str) or not model:
            raise SubscriptionError("The subscription CLI did not report its text model")
        if self.resolved_model and model != self.resolved_model:
            raise SubscriptionConfigurationError(
                "The CLI resolved a different text model from the one recorded for this rehearsal"
            )
        self.resolved_model = model

    def sample_text(self, prompt, *, max_tokens=5000, terminators=(), temperature=1.0,
                    top_p=0.95, top_k=64, timeout=120, seed=None):
        with self.lock:
            if self.closed:
                raise SubscriptionError("The subscription model is closed")
            if self.configuration_error is not None:
                raise SubscriptionConfigurationError(self.configuration_error)
            deadline = time.monotonic() + timeout
            # The CLI protocols do not expose sampling controls or a hard token cap.
            # A fixed prefix also keeps caller text from being parsed as a slash command.
            request = f"Keep your response within {max_tokens} tokens.\n\n{prompt}"
            try:
                if self.process is None:
                    self.workspace = TemporaryDirectory(prefix="soundingroom-concordia-")
                    self.start(deadline)
                result = self.generate(request, deadline)
            except SubscriptionConfigurationError as exc:
                self.configuration_error = str(exc)
                self.stop()
                raise
            except BaseException:
                # A retry starts with a clean stream after a timeout or protocol error.
                self.stop()
                raise
            return truncate(result, terminators)

    def stop(self):
        try:
            if self.process is not None:
                self.process.close()
        finally:
            self.process = None
            if self.workspace is not None:
                self.workspace.cleanup()
                self.workspace = None

    def close(self):
        with self.lock:
            self.closed = True
            self.stop()


class CodexSubscriptionLanguageModel(SubscriptionLanguageModel):
    hint = "Use a current Codex CLI, sign in to ChatGPT with codex login, and check model access."

    def start(self, deadline):
        # The empty working directory avoids project configuration. Disable
        # tool families and local hooks even if the user's global config enables them.
        argv = ["codex", "app-server", "--listen", "stdio://"]
        for feature in (
            "shell_tool", "unified_exec", "plugins", "hooks", "apps", "browser_use",
            "computer_use", "view_image", "image_generation", "memories", "multi_agent",
            "multi_agent_v2", "goals", "remote_control", "skill_mcp_dependency_install",
            "code_mode", "code_mode_only",
        ):
            argv.extend(("--disable", feature))
        for value in (
            'web_search="disabled"', 'model_provider="openai"', 'forced_login_method="chatgpt"',
            "project_doc_max_bytes=0", "thread_unload_delay_secs=1", "notify=[]",
        ):
            argv.extend(("-c", value))
        env = {k: v for k, v in os.environ.items() if k not in {
            "OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL",
        }}
        cwd = self.workspace.name
        self.process = JsonLineProcess(argv, cwd=cwd, env=env, hint=self.hint)
        self.request_id = 0
        self.rpc("initialize", {
            "clientInfo": {"name": "soundingroom", "version": "2.0.0"},
            "capabilities": {"experimentalApi": True},
        }, deadline)
        self.process.send({"method": "initialized"}, deadline)
        account = self.rpc("account/read", {"refreshToken": False}, deadline).get("account")
        if not isinstance(account, dict) or account.get("type") != "chatgpt":
            raise SubscriptionConfigurationError(f"Codex is not signed in with ChatGPT. {self.hint}")
        config = self.rpc("config/read", {"cwd": cwd, "includeLayers": False}, deadline)["config"]
        # Codex merges an empty MCP map into the configured map. Disable each
        # entry explicitly, then verify the thread's actual MCP inventory.
        self.disabled_mcp = {name: {"enabled": False} for name in config.get("mcp_servers") or {}}

    def read_event(self, deadline):
        event = self.process.receive(deadline)
        if "id" in event and "method" in event:
            # Never service approval, tool, auth, or any other server request.
            raise SubscriptionConfigurationError("Codex made an unexpected client request in text-only mode")
        if event.get("method") == "mcpServer/startupStatus/updated":
            raise SubscriptionConfigurationError("Codex attempted to start MCP in text-only mode")
        if event.get("method") in ("item/started", "item/completed"):
            item_type = event.get("params", {}).get("item", {}).get("type")
            if item_type not in ("userMessage", "agentMessage", "reasoning"):
                raise SubscriptionConfigurationError("Codex returned a non-text item in text-only mode")
        return event

    def rpc(self, method, params, deadline, on_event=None):
        self.request_id += 1
        request_id = self.request_id
        self.process.send({"id": request_id, "method": method, "params": params}, deadline)
        while True:
            event = self.read_event(deadline)
            if event.get("id") == request_id:
                if not isinstance(event.get("result"), dict):
                    raise SubscriptionError(f"Codex rejected {method}. {self.hint}")
                return event["result"]
            if on_event is not None:
                on_event(event)

    def generate(self, prompt, deadline):
        model = self.model or self.resolved_model
        thread = self.rpc("thread/start", {
            **({"model": model} if model else {}),
            "modelProvider": "openai", "ephemeral": True, "sandbox": "read-only",
            "approvalPolicy": "never", "environments": [], "dynamicTools": [],
            "baseInstructions": TEXT_ONLY, "developerInstructions": TEXT_ONLY,
            "config": {"mcp_servers": self.disabled_mcp},
        }, deadline)
        if (thread.get("approvalPolicy") != "never"
                or thread.get("sandbox") != {"type": "readOnly", "networkAccess": False}
                or thread.get("modelProvider") != "openai"
                or thread.get("thread", {}).get("ephemeral") is not True):
            raise SubscriptionConfigurationError("Codex did not confirm an ephemeral read-only thread")
        self.confirm_model(thread.get("model"))
        thread_id = thread["thread"]["id"]
        cursor = None
        while True:
            inventory = self.rpc("mcpServerStatus/list", {"threadId": thread_id, "cursor": cursor}, deadline)
            if any(server.get("runtimeStatus") != "disabled" or server.get("tools")
                   for server in inventory["data"]):
                raise SubscriptionConfigurationError("Codex did not confirm that MCP was disabled")
            cursor = inventory.get("nextCursor")
            if not cursor:
                break

        messages = []
        completion = {}

        def collect(event):
            params = event.get("params", {})
            if params.get("threadId") != thread_id:
                return
            if event.get("method") == "item/completed":
                item = params["item"]
                if item["type"] == "agentMessage":
                    messages.append((params["turnId"], item))
            elif event.get("method") == "turn/completed":
                completion.update(params["turn"])

        turn = self.rpc("turn/start", {
            "threadId": thread_id, "environments": [],
            "input": [{"type": "text", "text": prompt, "text_elements": []}],
        }, deadline, on_event=collect)["turn"]["id"]
        while completion.get("id") != turn:
            collect(self.read_event(deadline))
        if completion.get("status") != "completed":
            raise SubscriptionError(f"Codex could not complete the turn. {self.hint}")
        answers = [item for turn_id, item in messages if turn_id == turn]
        if not answers:
            raise SubscriptionError("Codex returned no text")
        final = [item for item in answers if item.get("phase") == "final_answer"]
        self.rpc("thread/unsubscribe", {"threadId": thread_id}, deadline)
        return (final or answers)[-1]["text"]


class ClaudeSubscriptionLanguageModel(SubscriptionLanguageModel):
    hint = "Use a current Claude Code CLI, sign in with claude auth login, and check model access."

    def start(self, deadline):
        argv = [
            "claude", "--print", "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--safe-mode", "--restricted", "--no-chrome", "--no-session-persistence",
            "--tools", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--permission-mode", "dontAsk", "--permission-prompts", "none", "--system-prompt", TEXT_ONLY,
        ]
        model = self.model or self.resolved_model
        if model:
            argv.extend(("--model", model))
        env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE" and not k.startswith((
            "ANTHROPIC_", "CLAUDE_CODE_USE_", "CLAUDE_CODE_SKIP_", "CLAUDE_CODE_SIMPLE",
            "CLAUDE_CODE_OAUTH_SCOPES", "CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR",
        ))}
        self.process = JsonLineProcess(argv, cwd=self.workspace.name, env=env, hint=self.hint)
        self.session = None

    def query(self, prompt, deadline, *, reset):
        self.process.send({
            "type": "user", "session_id": "", "parent_tool_use_id": None,
            "message": {"role": "user", "content": [{"type": "text", "text": prompt}]},
        }, deadline)
        reset_seen = False
        verified_session = None
        while True:
            event = self.process.receive(deadline)
            kind = event.get("type")
            if kind == "control_request":
                raise SubscriptionConfigurationError("Claude requested tool permission in text-only mode")
            if kind == "conversation_reset":
                if not reset or (self.session and event.get("session_id") != self.session):
                    raise SubscriptionError("Claude reset an unexpected session")
                reset_seen = True
            if kind == "system" and event.get("subtype") == "init":
                if (event.get("tools") != [] or event.get("mcp_servers") != []
                        or event.get("apiKeySource") != "none"):
                    raise SubscriptionConfigurationError("Claude did not confirm text-only subscription mode")
                self.confirm_model(event.get("model"))
                verified_session = event.get("session_id")
            if kind == "assistant" and any(
                block.get("type") not in ("text", "thinking", "redacted_thinking")
                for block in event.get("message", {}).get("content", [])
            ):
                raise SubscriptionConfigurationError("Claude returned a non-text item in text-only mode")
            if kind == "result":
                if event.get("subtype") != "success" or event.get("is_error") is not False:
                    raise SubscriptionError(f"Claude could not complete the request. {self.hint}")
                if not verified_session or event.get("session_id") != verified_session:
                    raise SubscriptionError("Claude returned a result from an unverified session")
                result = event.get("result")
                if reset:
                    if not reset_seen or result != "" or verified_session == self.session:
                        raise SubscriptionError("Claude did not confirm a fresh conversation after /clear")
                    self.session = verified_session
                elif self.session != verified_session or not isinstance(result, str) or not result.strip():
                    raise SubscriptionError("Claude returned no text from the expected conversation")
                return result

    def generate(self, prompt, deadline):
        # The built-in /clear runs locally. Verify the reset before writing any
        # stakeholder content, including on first use, and wait for its result.
        self.query("/clear", deadline, reset=True)
        return self.query(prompt, deadline, reset=False)


SUBSCRIPTION_MODELS = {
    "codex-subscription": CodexSubscriptionLanguageModel,
    "claude-subscription": ClaudeSubscriptionLanguageModel,
}


def provider_client(provider):
    if provider in SUBSCRIPTION_MODELS:
        return None
    key_name = PROVIDERS[provider][0]
    value = os.environ.get(key_name)
    if not value:
        raise ValueError(f"Set {key_name} for {provider} power mode or use --dry-run")
    if provider == "gemini":
        from google import genai
        from google.genai import types
        return genai.Client(api_key=value, http_options=types.HttpOptions(timeout=60_000))
    if provider == "openai":
        from openai import OpenAI
        return OpenAI(api_key=value, timeout=60, max_retries=0)
    if provider == "anthropic":
        from anthropic import Anthropic
        return Anthropic(api_key=value, timeout=60, max_retries=0)
    from ollama import Client
    return Client(host=value, timeout=60)


def provider_model(language_model, provider, client, model):
    if provider in SUBSCRIPTION_MODELS:
        adapter = SUBSCRIPTION_MODELS[provider]

        class ConcordiaSubscriptionModel(adapter, language_model.LanguageModel):
            invalid_response = language_model.InvalidResponseError

        return ConcordiaSubscriptionModel(model)
    if provider == "anthropic":
        return anthropic_adapter(language_model)(client, model)

    class ProviderLanguageModel(ChoiceSampler, language_model.LanguageModel):
        invalid_response = language_model.InvalidResponseError

        def sample_text(self, prompt, *, max_tokens=5000, terminators=(), temperature=1.0,
                        top_p=0.95, top_k=64, timeout=60, seed=None):
            messages = [{"role": "user", "content": prompt}]
            if provider == "gemini":
                from google.genai import types

                config = types.GenerateContentConfig(
                    max_output_tokens=max_tokens, temperature=temperature,
                    top_p=top_p if temperature is not None else None,
                    top_k=top_k if temperature is not None else None, seed=seed,
                    http_options=types.HttpOptions(timeout=int(timeout * 1_000)),
                    thinking_config=(types.ThinkingConfig(thinking_budget=0) if model in
                                     ("gemini-2.5-flash", "gemini-2.5-flash-lite") else None),
                )
                text = client.models.generate_content(model=model, contents=prompt, config=config).text
            elif provider == "openai":
                reply = client.chat.completions.create(
                    model=model, messages=messages, max_completion_tokens=max_tokens,
                    timeout=timeout,
                    **({"temperature": temperature, "top_p": top_p} if temperature is not None else {}),
                    **({"seed": seed} if seed is not None else {}),
                )
                text = reply.choices[0].message.content
            else:
                options = {"num_predict": max_tokens}
                if temperature is not None:
                    options.update(temperature=temperature, top_p=top_p, top_k=top_k)
                if seed is not None:
                    options["seed"] = seed
                text = client.chat(model=model, messages=messages, options=options).message.content
            return truncate(text or "", terminators)

    return ProviderLanguageModel()


def with_recalled_signals(packet, embed):
    if not packet["ripple"]:
        return packet
    context = " ".join([
        packet["stakeholder"]["profile"],
        *(memory["rationale"] for memory in packet["memory"]),
    ])
    query = tuple(map(float, embed(context)))
    query_norm = math.hypot(*query)

    def relevance(signal):
        vector = tuple(map(float, embed(signal["text"])))
        if len(query) != len(vector):
            raise ValueError("Inconsistent embedding dimensions in Stage 3")
        magnitude = query_norm * math.hypot(*vector)
        return sum(a * b for a, b in zip(query, vector)) / magnitude if magnitude else 0.0

    # Preserve every routed signal while bringing the most relevant to the top.
    return {**packet, "ripple": sorted(packet["ripple"], key=relevance, reverse=True)}


def retry_provider(call):
    for attempt in range(PROVIDER_ATTEMPTS):
        try:
            return call()
        except SubscriptionConfigurationError:
            raise
        except Exception:
            if attempt == PROVIDER_ATTEMPTS - 1:
                raise
            time.sleep(0.5 * 2 ** attempt)


def run_concordia_batch(
    modules, model, embed, packets, prompt, *, record,
    max_tokens=DEFAULT_MAX_TOKENS, temperature=DEFAULT_TEMPERATURE,
):
    """Use a real Concordia Game Master and stakeholder entities for one round."""
    engine, simultaneous, entity, _ = modules
    output = entity.OutputType

    class Stakeholder(entity.EntityWithLogging):
        def __init__(self, name, packet):
            self._name = name
            self.packet = packet
            self.observation = ""
            self.row = None
            self.error = None

        @property
        def name(self):
            return self._name

        def observe(self, observation):
            self.observation = observation

        def act(self, action_spec):
            def react():
                raw = model.sample_text(
                    f"{prompt}\n\n{action_spec.call_to_action}\n\n{self.observation}",
                    max_tokens=max_tokens, temperature=temperature,
                ).strip()
                fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, flags=re.DOTALL)
                return crisis.reaction_row(json.loads(fenced[1] if fenced else raw), self.packet, None)

            try:
                row = retry_provider(react)
                record(row)
                self.row = row
            except Exception as exc:
                # The engine ordinarily logs and swallows entity failures.
                self.error = exc
            return self.name

        def get_last_log(self):
            return {"reaction_json": json.dumps(self.row, ensure_ascii=False)}

    class GameMaster(entity.Entity):
        name = "Crisis Game Master"

        def observe(self, observation):
            pass

        def act(self, action_spec):
            if action_spec.output_type == output.NEXT_ACTING:
                return ",".join(observations)
            if action_spec.output_type == output.NEXT_ACTION_SPEC:
                return engine.action_spec_to_string(
                    entity.free_action_spec(call_to_action="Return one crisis reaction JSON object.")
                )
            if action_spec.output_type == output.MAKE_OBSERVATION:
                return observations[action_spec.call_to_action]
            if action_spec.output_type == output.TERMINATE:
                return entity.BINARY_OPTIONS["negative"]
            if action_spec.output_type == output.RESOLVE:
                return "Round recorded"
            raise ValueError(f"Unknown Concordia action {action_spec.output_type}")

    observations = {}
    for index, packet in enumerate(packets):
        try:
            observation = with_recalled_signals(packet, embed)
        except Exception as exc:
            raise RuntimeError(
                f"{packet['packet_id']}: signal recall failed ({type(exc).__name__})"
            ) from exc
        observations[f"seat{index}"] = json.dumps(observation, ensure_ascii=False)
    stakeholders = [Stakeholder(name, packet) for name, packet in zip(observations, packets)]
    log = []
    simultaneous.Simultaneous(call_to_make_observation="{name}").run_loop(
        game_masters=[GameMaster()], entities=stakeholders, max_steps=1, log=log,
    )
    for stakeholder, packet in zip(stakeholders, packets):
        packet_id = packet["packet_id"]
        if stakeholder.error is not None:
            error = stakeholder.error
            detail = str(error) if isinstance(error, SubscriptionError) else type(error).__name__
            raise RuntimeError(
                f"{packet_id}: provider call failed ({detail})"
            ) from error
        if stakeholder.row is None:
            raise RuntimeError(f"{packet_id}: Concordia did not complete this reaction")


def dry_reaction(packet):
    """Deterministic fixture output to exercise the contract offline."""
    stage = packet["stage"]
    press = packet["stakeholder"]["group"] == "skeptical_journalists"
    exposed = packet["statement"] is not None
    share = packet["can_share_publicly"] and press
    question = "When is the next verified update?"
    if stage == 3 and packet["ripple"]:
        first_signal = packet["ripple"][0]
        if first_signal["kind"] == "press_question":
            question = first_signal["text"]
    return {
        "packet_id": packet["packet_id"],
        "stance": "reassured" if exposed else "mixed",
        "action": "reassured_neutral" if exposed else "ask_tough_questions",
        "rationale": "Fixture response for the rehearsal plumbing.",
        "headline": "Fixture headline" if press and stage == 1 else "",
        "quote_post": "",
        "follow_up_question": question if stage == 3 or share else "",
        "answer_to_prepare": "Confirm the timing and owner of the next update." if stage == 3 else "",
        "share_publicly": share,
        "flags": [],
    }


def execute(
    state, *, modules=None, model=None, embed=None, batch_size=8,
    checkpoint_path=None, settings=None, resume=False,
    max_tokens=DEFAULT_MAX_TOKENS, temperature=DEFAULT_TEMPERATURE,
):
    prompt = (Path(__file__).resolve().parent.parent / "agents/stakeholder-stage-prompt.md").read_text(
        encoding="utf-8"
    )
    subscription = isinstance(model, SubscriptionLanguageModel)
    if subscription:
        prompt += (
            "\nApply only the instructions for the packet's current stage. Set flags to [] "
            "unless stage is 2 and the statement is visible. Set share_publicly to false "
            "when can_share_publicly is false.\n"
        )
    identity = {
        "run_id": state["run_id"], "settings": settings or {},
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
    }
    pending = {}
    if resume:
        saved = crisis.require_object(crisis.read_json(checkpoint_path), "checkpoint")
        if saved.get("schema_version") != "crisis-concordia-checkpoint-v1" or saved.get("identity") != identity:
            raise ValueError("Checkpoint does not match this rehearsal and provider configuration")
        state = saved["state"]
        pending = crisis.require_object(saved["pending"], "checkpoint pending reactions")
        if subscription and saved.get("resolved_model") is not None:
            model.confirm_model(saved["resolved_model"])
    elif checkpoint_path is not None and checkpoint_path.exists():
        raise ValueError(f"Checkpoint already exists at {checkpoint_path}. Use --resume or choose another output path.")

    def persist():
        if checkpoint_path is not None:
            crisis.write_json(checkpoint_path, {
                "schema_version": "crisis-concordia-checkpoint-v1",
                "identity": identity, "state": state, "pending": pending,
                **({"resolved_model": model.resolved_model} if subscription else {}),
            })

    write_lock = Lock()

    def record(row):
        with write_lock:
            pending[row["packet_id"]] = row
            persist()

    if state["dry_run"]:
        embed = hashing_vector
    elif embed is not None:
        provider_embed = embed
        embed = lru_cache(maxsize=2048)(lambda value: retry_provider(lambda: provider_embed(value)))

    persist()
    while state["completed_stage"] < 3:
        packets = crisis.stage_packets(state)
        expected = {packet["packet_id"] for packet in packets}
        if pending.keys() - expected:
            raise ValueError("Checkpoint contains pending reactions outside the current stage")
        unfinished = [packet for packet in packets if packet["packet_id"] not in pending]
        if state["dry_run"]:
            for packet in unfinished:
                record(dry_reaction(with_recalled_signals(packet, embed)))
        else:
            for start in range(0, len(unfinished), batch_size):
                run_concordia_batch(
                    modules, model, embed, unfinished[start:start + batch_size], prompt,
                    record=record, max_tokens=max_tokens, temperature=temperature,
                )
        crisis.ingest(state, [pending[packet["packet_id"]] for packet in packets])
        pending.clear()
        persist()
    return crisis.aggregate(state)


def optional_temperature(value):
    if value.casefold() == "none":
        return None
    temperature = float(value)
    if not 0 <= temperature <= 2:
        raise argparse.ArgumentTypeError("temperature must be between 0 and 2, or none")
    return temperature


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    crisis.add_input_arguments(parser)
    parser.add_argument("--output", required=True)
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--model", help="Override the provider's default text model")
    parser.add_argument("--embedding-model")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="Maximum tokens per reaction")
    parser.add_argument("--temperature", type=optional_temperature, default=DEFAULT_TEMPERATURE,
                        help="Sampling temperature, or none to omit optional sampling controls")
    parser.add_argument("--resume", action="store_true", help="Resume the checkpoint for this output")
    parser.add_argument("--plan-only", action="store_true", help="Print planned provider calls and exit")
    parser.add_argument("--dry-run", action="store_true", help="Export a fixture report without dependencies or keys")
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= 32:
        parser.error("--batch-size must be between 1 and 32")
    if args.max_tokens < 1:
        parser.error("--max-tokens must be positive")
    if not args.provider and not args.dry_run and not args.plan_only:
        parser.error("--provider is required for a live Concordia rehearsal")
    try:
        state = crisis.initialize_from_args(args, engine=crisis.ENGINE_CONCORDIA, dry_run=args.dry_run)
        uses_embedding_api = args.provider in ("gemini", "openai", "ollama") and not args.dry_run
        embedded = 7 * state["plan"]["calls_by_stage"][2] if uses_embedding_api else 0
        text_calls = 0 if args.dry_run else state["plan"]["planned_calls"]
        print(json.dumps({
            **state["plan"], "planned_provider_text_calls": text_calls,
            "maximum_provider_text_calls": text_calls * PROVIDER_ATTEMPTS,
            "maximum_provider_embedding_calls": embedded * PROVIDER_ATTEMPTS,
        }), file=sys.stderr, flush=True)
        if args.plan_only:
            return 0
        output_path = Path(args.output).resolve()
        checkpoint_path = output_path.with_name(output_path.name + ".checkpoint.json")
        inputs = (args.brief, args.roster, args.panel, args.panel_group_map)
        protected = {output_path, checkpoint_path.resolve(), Path(str(checkpoint_path) + ".lock").resolve()}
        if any(Path(path).resolve() in protected for path in inputs if path):
            raise ValueError("Output must be separate from the inputs")
        provider = args.provider
        text_model = args.model or (PROVIDERS[provider][1] if provider else None)
        embedding_model = args.embedding_model or (PROVIDERS[provider][2] if provider else None)
        settings = {
            "provider": provider, "model": text_model, "embedding_model": embedding_model,
            "temperature": args.temperature, "max_tokens": args.max_tokens,
        }
        with crisis.state_write(checkpoint_path), ExitStack() as resources:
            adapters = {}
            if not args.dry_run:
                modules = load_concordia()
                client = provider_client(provider)
                model = provider_model(modules[3], provider, client, text_model)
                if provider in SUBSCRIPTION_MODELS:
                    resources.callback(model.close)
                adapters = {
                    "modules": modules, "model": model,
                    "embed": embedder_factory(provider, client, embedding_model),
                }
            report = execute(
                state, batch_size=args.batch_size, checkpoint_path=checkpoint_path, settings=settings,
                resume=args.resume, max_tokens=args.max_tokens, temperature=args.temperature, **adapters,
            )
            crisis.write_json(output_path, report)
            checkpoint_path.unlink()
    except ImportError:
        print(f"Crisis Simulator: A provider dependency could not be imported. {INSTALL}", file=sys.stderr)
        return 1
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        print(f"Crisis Simulator: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
