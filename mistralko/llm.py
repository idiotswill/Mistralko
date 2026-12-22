import json
import urllib.error
import urllib.request


class LLMError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _content_text(content):
    if isinstance(content, list):
        parts = []
        for chunk in content:
            if isinstance(chunk, dict):
                parts.append(str(chunk.get("text", "")))
            else:
                parts.append(str(chunk))
        return "".join(parts)
    return content


class MistralLLM:
    def __init__(self, api_key, model="mistral-large-latest", timeout=45, max_retries=1):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    def complete(self, messages, tools=None):
        payload = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
        last_error = None
        for _ in range(self.max_retries + 1):
            try:
                return self._post(payload)
            except LLMError as e:
                last_error = e
                if e.status is not None and e.status < 500:
                    break
            except (TimeoutError, OSError) as e:
                last_error = e
        raise LLMError(f"LLM request failed: {last_error}")

    def _post(self, payload):
        request = urllib.request.Request(
            "https://api.mistral.ai/v1/chat/completions",
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as e:
            raise LLMError(f"HTTP {e.code}: {e.read().decode()[:500]}", status=e.code)
        except urllib.error.URLError as e:
            raise TimeoutError(str(e.reason))
        message = data["choices"][0]["message"]
        tool_calls = [
            {
                "id": tc["id"],
                "name": tc["function"]["name"],
                "args": json.loads(tc["function"]["arguments"]),
            }
            for tc in message.get("tool_calls") or []
        ]
        return {"content": _content_text(message.get("content")), "tool_calls": tool_calls}


class ScriptedLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, messages, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        if not self.responses:
            raise LLMError("ScriptedLLM ran out of responses")
        return self.responses.pop(0)
