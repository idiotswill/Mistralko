import unittest

from mistralko.llm import LLMError, MistralLLM, _content_text


class ContentTextTest(unittest.TestCase):
    def test_list_chunks_joined(self):
        chunks = [{"type": "text", "text": "Hello "}, {"type": "text", "text": "world"}]
        self.assertEqual(_content_text(chunks), "Hello world")

    def test_string_passthrough(self):
        self.assertEqual(_content_text("hi"), "hi")

    def test_none_passthrough(self):
        self.assertIsNone(_content_text(None))


class MistralLLMRetryTest(unittest.TestCase):
    def make_llm(self, behaviors):
        llm = MistralLLM("test-key", max_retries=1)
        calls = []

        def fake_post(payload):
            calls.append(payload)
            behavior = behaviors.pop(0)
            if isinstance(behavior, Exception):
                raise behavior
            return behavior

        llm._post = fake_post
        return llm, calls

    def test_success_first_attempt(self):
        llm, calls = self.make_llm([{"content": "hi", "tool_calls": []}])
        result = llm.complete([{"role": "user", "content": "yo"}])
        self.assertEqual(result["content"], "hi")
        self.assertEqual(len(calls), 1)

    def test_timeout_retried_then_succeeds(self):
        llm, calls = self.make_llm([
            TimeoutError("timed out"),
            {"content": "hi", "tool_calls": []},
        ])
        result = llm.complete([{"role": "user", "content": "yo"}])
        self.assertEqual(result["content"], "hi")
        self.assertEqual(len(calls), 2)

    def test_persistent_timeout_raises_llm_error(self):
        llm, calls = self.make_llm([TimeoutError("a"), TimeoutError("b")])
        with self.assertRaises(LLMError):
            llm.complete([{"role": "user", "content": "yo"}])
        self.assertEqual(len(calls), 2)

    def test_client_error_not_retried(self):
        llm, calls = self.make_llm([LLMError("bad key", status=401)])
        with self.assertRaises(LLMError):
            llm.complete([{"role": "user", "content": "yo"}])
        self.assertEqual(len(calls), 1)

    def test_server_error_is_retried(self):
        llm, calls = self.make_llm([
            LLMError("oops", status=500),
            {"content": "hi", "tool_calls": []},
        ])
        result = llm.complete([{"role": "user", "content": "yo"}])
        self.assertEqual(result["content"], "hi")
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
