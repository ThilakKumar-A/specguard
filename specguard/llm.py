"""Optional Claude integration. Everything in SpecGuard works offline; Claude adds
root-cause analysis / plans and plain-language spec enrichment when credentials exist."""
from __future__ import annotations

import json
import re


class LLMUnavailable(RuntimeError):
    pass


class ClaudeClient:
    def __init__(self, model: str = "claude-opus-5-5", effort: str = "high"):
        try:
            import anthropic  # noqa: F401
        except ImportError as e:
            raise LLMUnavailable("Install the SDK to use Claude: pip install anthropic") from e
        import anthropic
        self._anthropic = anthropic
        try:
            self.client = anthropic.Anthropic()
        except Exception as e:  # missing credentials
            raise LLMUnavailable(f"Claude credentials not configured ({e}). Run `ant auth login` or set ANTHROPIC_API_KEY.") from e
        self.model, self.effort = model, effort

    def complete(self, system: str, prompt: str) -> str:
        a = self._anthropic
        try:
            resp = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, system=system,
                output_config={"effort": self.effort},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                messages=[{"role": "user", "content": prompt}])
        except a.AuthenticationError as e:
            raise LLMUnavailable("Claude rejected the credentials") from e
        except a.RateLimitError as e:
            raise LLMUnavailable("Claude rate limit reached; retry later") from e
        except a.APIStatusError as e:
            raise LLMUnavailable(f"Claude API error {e.status_code}: {e.message}") from e
        except a.APIConnectionError as e:
            raise LLMUnavailable("Could not reach the Claude API") from e
        if resp.stop_reason == "refusal":
            raise LLMUnavailable("Claude declined this request")
        return "".join(b.text for b in resp.content if b.type == "text")


def extract_json(text: str) -> dict:
    """Parse the first JSON object in a model reply (tolerates ``` fences and prose)."""
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in model output")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unterminated JSON object in model output")


ENRICH_SYSTEM = """You turn rules extracted from source code into clear expected-behaviour statements that a product
manager can approve. For each rule id you receive, write one plain-English sentence describing the business
behaviour (who/what/when/outcome). Do not add behaviour that the evidence does not show.
Respond with JSON only: {"rules": {"<rule id>": "<sentence>"}}"""


def enrich_rules(client, spec: dict, ids: list[str], batch: int = 40) -> dict[str, str]:
    """Plain-language wording for proposed rules. Unknown ids in the reply are ignored."""
    out = {}
    for i in range(0, len(ids), batch):
        chunk = {rid: {"observed": spec["rules"][rid]["observed"], "code": spec["rules"][rid]["code"],
                       "feature": spec["rules"][rid]["feature"]} for rid in ids[i:i + batch]}
        data = extract_json(client.complete(ENRICH_SYSTEM, json.dumps(chunk, indent=1)))
        for rid, sentence in (data.get("rules") or {}).items():
            if rid in chunk and isinstance(sentence, str) and sentence.strip():
                out[rid] = sentence.strip()[:300]
    return out
