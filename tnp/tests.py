import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from .etl.dataset_query import (
    DatasetQueryError,
    execute_dataset_query,
    plan_dataset_query,
)
from .models import WarehouseDataset, WarehouseRecord


class DatasetQueryTests(TestCase):
    def setUp(self):
        self.dataset = WarehouseDataset.objects.create(
            filename="arbitrary.csv",
            columns=["department", "amount", "status"],
            stored_rows=5,
        )
        self.rows = [
            {"department": "CSE", "amount": "100", "status": "Active"},
            {"department": "CSE", "amount": "200", "status": "Active"},
            {"department": "ECE", "amount": "50", "status": "Inactive"},
            {"department": "ECE", "amount": None, "status": "Active"},
            {"department": "=HYPERLINK(\"https://example.test\")", "amount": "10", "status": "Active"},
        ]
        WarehouseRecord.objects.bulk_create([
            WarehouseRecord(dataset=self.dataset, row_number=index, data=row)
            for index, row in enumerate(self.rows, start=1)
        ])

    def test_filter_and_aggregate_operate_on_arbitrary_columns(self):
        result = execute_dataset_query(self.dataset, {
            "operation": "aggregate",
            "filter": {"column": "status", "operator": "eq", "value": "active"},
            "metric": "average",
            "field": "amount",
            "limit": 20,
        })

        self.assertEqual(result["columns"], ["Metric", "Result"])
        self.assertEqual(result["rows"], [["Average of amount", "103.333"]])

    def test_group_by_sums_and_sorts_by_result(self):
        result = execute_dataset_query(self.dataset, {
            "operation": "group",
            "filter": None,
            "metric": "sum",
            "field": "amount",
            "group_by": "department",
            "limit": 20,
        })

        self.assertEqual(result["rows"][0], ["CSE", "300"])
        self.assertEqual(result["rows"][1], ["ECE", "50"])

    def test_sort_returns_top_rows_without_nulls_displacing_results(self):
        result = execute_dataset_query(self.dataset, {
            "operation": "sort",
            "filter": None,
            "field": "amount",
            "direction": "descending",
            "limit": 2,
        })

        self.assertEqual([row[1] for row in result["rows"]], ["200", "100"])
        self.assertEqual(result["summary"], "Showing 2 of 5 matching rows.")

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="test-model")
    def test_gemini_receives_schema_and_question_but_not_dataset_rows(self):
        payload = {
            "operation": "filter",
            "filter": {"column": "status", "operator": "eq", "value": "Active"},
            "limit": 10,
            "explanation": "Show active records.",
        }
        response_body = {
            "candidates": [{
                "content": {"parts": [{"text": json.dumps(payload)}]}
            }]
        }
        response = type("Response", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *_args: None,
            "read": lambda self: json.dumps(response_body).encode("utf-8"),
        })()
        with patch("tnp.etl.dataset_query.urlopen", return_value=response) as mocked_urlopen:
            plan = plan_dataset_query(self.dataset, "Show active records")

        request = mocked_urlopen.call_args.args[0]
        request_body = json.loads(request.data)
        prompt = request_body["contents"][0]["parts"][0]["text"]
        self.assertEqual(plan["operation"], "filter")
        self.assertIn("department", prompt)
        self.assertNotIn("HYPERLINK", prompt)
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
        self.assertEqual(request.full_url, "https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent")

    @override_settings(GEMINI_API_KEY="", AI_PROVIDER="")
    def test_missing_ai_provider_uses_local_query_planner(self):
        plan = plan_dataset_query(self.dataset, "Show first 5 rows")
        self.assertEqual(plan["operation"], "filter")
        self.assertEqual(plan["limit"], 5)

    def test_invalid_model_columns_are_rejected(self):
        with self.assertRaisesMessage(DatasetQueryError, "valid filter column"):
            from .etl.dataset_query import _validate_plan

            _validate_plan({
                "operation": "filter",
                "filter": {"column": "missing", "operator": "eq", "value": "x"},
            }, set(self.dataset.columns))


class DatasetQueryViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="warehouse-admin",
            password="test-password",
            is_staff=True,
        )
        self.dataset = WarehouseDataset.objects.create(
            filename="arbitrary.csv",
            columns=["department", "status"],
            stored_rows=1,
        )
        WarehouseRecord.objects.create(
            dataset=self.dataset,
            row_number=1,
            data={"department": "=1+1", "status": "Active"},
        )
        self.client.force_login(self.user)

    @override_settings(GEMINI_API_KEY="test-key")
    @patch("tnp.views.plan_dataset_query")
    def test_dataset_question_renders_result(self, mocked_plan):
        mocked_plan.return_value = {
            "operation": "filter",
            "filter": {"column": "status", "operator": "eq", "value": "Active"},
            "limit": 20,
            "explanation": "Show active records.",
        }
        response = self.client.post("/tnp/ask/", {
            "dataset_id": str(self.dataset.pk),
            "question": "Show active rows",
            "action": "analyze",
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Showing 1 of 1 matching rows.")
        self.assertContains(response, "Show active records.")

    @override_settings(GEMINI_API_KEY="test-key")
    @patch("tnp.views.plan_dataset_query")
    def test_export_streams_filtered_rows_and_neutralizes_formulas(self, mocked_plan):
        mocked_plan.return_value = {
            "operation": "filter",
            "filter": {"column": "status", "operator": "eq", "value": "Active"},
            "limit": 20,
            "explanation": "",
        }
        response = self.client.post("/tnp/ask/", {
            "dataset_id": str(self.dataset.pk),
            "question": "Export active rows",
            "action": "export",
            "plan_token": __import__("django.core.signing", fromlist=["dumps"]).dumps({
                "dataset_id": self.dataset.pk,
                "question": "Export active rows",
                "plan": mocked_plan.return_value,
            }, salt="dataset-query-export"),
        })

        self.assertTrue(response.streaming)
        content = b"".join(response.streaming_content).decode("utf-8-sig")
        self.assertIn("'=1+1,Active", content)

    def test_non_staff_users_cannot_use_dataset_analysis(self):
        regular_user = get_user_model().objects.create_user(
            username="student",
            password="test-password",
        )
        self.client.force_login(regular_user)

        response = self.client.get("/tnp/ask/")

        self.assertEqual(response.status_code, 302)
