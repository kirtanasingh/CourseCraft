import json
import logging
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.base import BaseAgent, AgentError, _parse_json_object
from app.schemas.aap_context import AAPContext, CourseMeta


class DummyAgent(BaseAgent):
    name = "DummyAgent"
    def run(self, context: AAPContext) -> AAPContext:
        return context


class TestJSONParsingAndRecovery(unittest.TestCase):
    def test_unescaped_quote_recovery(self):
        """Verify that a JSON string with unescaped internal quotes is safely
        repaired by _parse_json_object fallback instead of crashing the agent."""
        bad_json = '{"objectives": ["Understand "supervised" learning algorithms", "Evaluate model accuracy"]}'
        
        with self.assertLogs("app.agents.base", level="WARNING") as cm:
            result = _parse_json_object(bad_json)
        
        self.assertIn("objectives", result)
        self.assertEqual(len(result["objectives"]), 2)
        self.assertIn("supervised", result["objectives"][0])
        self.assertTrue(any("Repaired malformed JSON" in log for log in cm.output))

    def test_unclosed_array_recovery(self):
        """Verify that an unclosed array right before a closing brace
        (the exact A3 failure mode: '...applications."}') is repaired."""
        bad_json = '{"objectives": ["Obj 1", "Obj 2", "Obj 3"}'
        
        with self.assertLogs("app.agents.base", level="WARNING") as cm:
            result = _parse_json_object(bad_json)
        
        self.assertIn("objectives", result)
        self.assertEqual(len(result["objectives"]), 3)
        self.assertEqual(result["objectives"][2], "Obj 3")

    def test_fenced_markdown_and_preamble(self):
        """Verify that markdown code fences and explanatory text are stripped."""
        text = (
            "Here is the course objectives JSON:\n"
            "```json\n"
            '{"objectives": ["Objective 1", "Objective 2"]}\n'
            "```\n"
            "Please review."
        )
        result = _parse_json_object(text)
        self.assertEqual(result, {"objectives": ["Objective 1", "Objective 2"]})

    def test_truncated_json_triggers_retry_and_token_increase(self):
        """Verify that when the LLM response is truncated (finish_reason='length'),
        call_llm catches it, increases max_completion_tokens, and retries."""
        agent = DummyAgent()
        
        # Attempt 1: truncated output with finish_reason='length'
        choice1 = MagicMock()
        choice1.finish_reason = "length"
        choice1.message.content = '{"objectives": ["Incomplete objective'
        resp1 = MagicMock()
        resp1.choices = [choice1]
        
        # Attempt 2: complete valid JSON
        choice2 = MagicMock()
        choice2.finish_reason = "stop"
        choice2.message.content = '{"objectives": ["Complete objective 1", "Complete objective 2"]}'
        resp2 = MagicMock()
        resp2.choices = [choice2]
        
        with patch("app.agents.base.request_groq_completion", side_effect=[resp1, resp2]) as mock_request:
            result = agent.call_llm(
                system_prompt="System instructions",
                user_prompt="User input",
                json_mode=True,
                max_retries=2,
                max_completion_tokens=1000,
            )
            
            self.assertEqual(mock_request.call_count, 2)
            # First call used initial max_completion_tokens (1000)
            first_call_tokens = mock_request.call_args_list[0].kwargs["max_completion_tokens"]
            self.assertEqual(first_call_tokens, 1000)
            # Second call used increased max_completion_tokens (1500)
            second_call_tokens = mock_request.call_args_list[1].kwargs["max_completion_tokens"]
            self.assertEqual(second_call_tokens, 1500)
            
            self.assertEqual(result, {"objectives": ["Complete objective 1", "Complete objective 2"]})

    def test_irrecoverable_failure_raises_agent_error_with_raw_response(self):
        """Verify that if all retries fail, call_llm raises AgentError containing
        the real error and raw response, without returning mock objectives."""
        agent = DummyAgent()
        
        choice = MagicMock()
        choice.finish_reason = "stop"
        choice.message.content = "Totally invalid non-json text"
        resp = MagicMock()
        resp.choices = [choice]
        
        with patch("app.agents.base.request_groq_completion", return_value=resp):
            with self.assertRaises(AgentError) as cm:
                agent.call_llm(
                    system_prompt="System",
                    user_prompt="User",
                    json_mode=True,
                    max_retries=1,
                )
            
            err_msg = str(cm.exception)
            self.assertIn("LLM call failed after 2 attempts", err_msg)
            self.assertIn("Raw model response:", err_msg)
            self.assertIn("Totally invalid non-json text", err_msg)


if __name__ == "__main__":
    unittest.main()
