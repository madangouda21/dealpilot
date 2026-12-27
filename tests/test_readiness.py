import unittest

from readiness import DEMO_OPPORTUNITIES, analyze_opportunity
from server import _parse_mcp_response, _sign_headers


class ReadinessTests(unittest.TestCase):
    def test_complete_opportunity_scores_one_hundred(self):
        result = analyze_opportunity(DEMO_OPPORTUNITIES[0])
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["status"], "Ready for review")
        self.assertEqual(result["gaps"], [])

    def test_missing_fields_show_actionable_gaps_and_weights_sum_to_one_hundred(self):
        result = analyze_opportunity(DEMO_OPPORTUNITIES[1])
        self.assertEqual(result["score"], 35)
        self.assertEqual(result["status"], "Early stage")
        self.assertEqual(len(result["gaps"]), 5)
        self.assertEqual(sum(check["weight"] for check in result["checks"]), 100)
        self.assertTrue(all(check["suggestion"] for check in result["checks"] if not check["passed"]))

    def test_invalid_or_zero_monthly_value_does_not_pass(self):
        opportunity = {"estimatedMonthlyRevenue": "not-a-number"}
        result = analyze_opportunity(opportunity)
        value_check = next(check for check in result["checks"] if check["key"] == "value")
        self.assertFalse(value_check["passed"])

    def test_mcp_json_and_event_stream_responses_are_parsed(self):
        message = {"jsonrpc": "2.0", "id": 1, "result": {"tools": []}}
        self.assertEqual(_parse_mcp_response('data: {"jsonrpc":"2.0","id":1,"result":{"tools":[]}}'), message)
        self.assertEqual(_parse_mcp_response('{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}'), message)

    def test_sigv4_headers_include_temporary_session_token(self):
        headers = _sign_headers(
            b"{}",
            {
                "access_key": "AKIAEXAMPLE",
                "secret_key": "example-secret",
                "session_token": "example-session",
            },
        )
        self.assertIn("x-amz-security-token", headers)
        self.assertIn("Signature=", headers["Authorization"])
        self.assertNotIn("example-secret", headers["Authorization"])


if __name__ == "__main__":
    unittest.main()
