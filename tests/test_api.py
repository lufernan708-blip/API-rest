import unittest

from pydantic import ValidationError
from app.main import app
from app.schemas.auth import UserRead
from app.schemas.segurado import StatusRecenseadoUpdate


class ApiRouteTests(unittest.TestCase):
    def test_existing_and_requested_routes_are_registered(self) -> None:
        paths = app.openapi()["paths"]

        self.assertIn("/health", paths)
        self.assertIn("/api/v1/segurados", paths)
        self.assertIn("/api/v1/segurados/{segurado_id}", paths)
        self.assertIn("/api/v1/recenseados", paths)
        self.assertIn("/api/v1/recenseados/{id}/status", paths)
        responses = paths["/api/v1/recenseados/{id}/status"]["patch"]["responses"]
        self.assertIn("200", responses)
        self.assertIn("404", responses)
        self.assertIn("422", responses)

    def test_pagination_uses_the_requested_query_contract(self) -> None:
        parameters = app.openapi()["paths"]["/api/v1/segurados"]["get"]["parameters"]
        limit = next(parameter for parameter in parameters if parameter["name"] == "limit")

        self.assertEqual(limit["schema"]["default"], 10)
        self.assertEqual(limit["schema"]["maximum"], 100)

    def test_user_response_does_not_expose_password_hash(self) -> None:
        self.assertNotIn("password_hash", UserRead.model_fields)

    def test_invalid_status_is_rejected_by_request_schema(self) -> None:
        with self.assertRaises(ValidationError):
            StatusRecenseadoUpdate.model_validate({"status": "invalido"})
