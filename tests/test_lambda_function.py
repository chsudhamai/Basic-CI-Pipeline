"""Unit tests for the Notes Lambda. DynamoDB is mocked (no AWS needed)."""

from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from src.lambda_function import lambda_handler


def fake_table():
    """Create a mock DynamoDB table object."""
    return MagicMock()


def run_handler(event, table):
    """Call lambda_handler with DynamoDB replaced by a mock table."""
    with patch("src.lambda_function.get_table", return_value=table):
        return lambda_handler(event, context=None)


def sample_note():
    return {
        "note_id": "note-123",
        "title": "Shopping list",
        "content": "Milk",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def test_event_must_be_an_object():
    table = fake_table()
    response = run_handler("not-a-dict", table)
    assert response["statusCode"] == 400
    assert response["status"] == "error"


def test_missing_action_returns_400():
    table = fake_table()
    response = run_handler({"title": "Hello"}, table)
    assert response["statusCode"] == 400
    assert "action" in response["message"]


def test_invalid_action_returns_400():
    table = fake_table()
    response = run_handler({"action": "archive"}, table)
    assert response["statusCode"] == 400
    assert "Invalid action" in response["message"]


def test_create_note_success():
    table = fake_table()
    event = {
        "action": "create",
        "title": "  Meeting  ",
        "content": "Discuss CI pipeline",
    }
    response = run_handler(event, table)

    assert response["statusCode"] == 201
    assert response["status"] == "success"
    note = response["data"]
    assert note["title"] == "Meeting"
    assert note["content"] == "Discuss CI pipeline"
    assert "note_id" in note
    assert "created_at" in note
    table.put_item.assert_called_once()


def test_create_note_without_content_uses_empty_string():
    table = fake_table()
    response = run_handler({"action": "create", "title": "Idea"}, table)
    assert response["statusCode"] == 201
    assert response["data"]["content"] == ""


def test_create_note_requires_title():
    table = fake_table()
    response = run_handler({"action": "create"}, table)
    assert response["statusCode"] == 400
    assert "title" in response["message"]
    table.put_item.assert_not_called()


def test_create_note_rejects_empty_title():
    table = fake_table()
    response = run_handler({"action": "create", "title": "   "}, table)
    assert response["statusCode"] == 400
    table.put_item.assert_not_called()


def test_create_note_rejects_non_string_title():
    table = fake_table()
    response = run_handler({"action": "create", "title": 123}, table)
    assert response["statusCode"] == 400
    assert "string" in response["message"]


def test_create_note_rejects_long_title():
    table = fake_table()
    event = {"action": "create", "title": "x" * 201}
    response = run_handler(event, table)
    assert response["statusCode"] == 400
    assert "200" in response["message"]


def test_get_note_success():
    table = fake_table()
    note = sample_note()
    table.get_item.return_value = {"Item": note}

    response = run_handler({"action": "get", "note_id": "note-123"}, table)

    assert response["statusCode"] == 200
    assert response["data"] == note
    table.get_item.assert_called_once_with(Key={"note_id": "note-123"})


def test_get_note_not_found():
    table = fake_table()
    table.get_item.return_value = {}
    response = run_handler({"action": "get", "note_id": "missing"}, table)
    assert response["statusCode"] == 404
    assert response["message"] == "Note not found."


def test_get_note_requires_note_id():
    table = fake_table()
    response = run_handler({"action": "get"}, table)
    assert response["statusCode"] == 400
    assert "note_id" in response["message"]


def test_list_notes_success():
    table = fake_table()
    notes = [sample_note()]
    table.scan.return_value = {"Items": notes}

    response = run_handler({"action": "list"}, table)

    assert response["statusCode"] == 200
    assert response["data"]["count"] == 1
    assert response["data"]["notes"] == notes
    table.scan.assert_called_once()


def test_list_notes_when_table_is_empty():
    table = fake_table()
    table.scan.return_value = {}
    response = run_handler({"action": "list"}, table)
    assert response["statusCode"] == 200
    assert response["data"]["count"] == 0
    assert response["data"]["notes"] == []


def test_update_note_success():
    table = fake_table()
    note = sample_note()
    table.get_item.return_value = {"Item": note}

    response = run_handler(
        {
            "action": "update",
            "note_id": "note-123",
            "title": "Updated title",
            "content": "Updated content",
        },
        table,
    )

    assert response["statusCode"] == 200
    assert response["data"]["title"] == "Updated title"
    assert response["data"]["content"] == "Updated content"
    table.put_item.assert_called_once()


def test_update_note_requires_fields_to_change():
    table = fake_table()
    response = run_handler({"action": "update", "note_id": "note-123"}, table)
    assert response["statusCode"] == 400
    assert "title" in response["message"]
    table.put_item.assert_not_called()


def test_update_note_not_found():
    table = fake_table()
    table.get_item.return_value = {}
    response = run_handler(
        {"action": "update", "note_id": "missing", "title": "New"},
        table,
    )
    assert response["statusCode"] == 404
    table.put_item.assert_not_called()


def test_delete_note_success():
    table = fake_table()
    table.get_item.return_value = {"Item": sample_note()}

    response = run_handler({"action": "delete", "note_id": "note-123"}, table)

    assert response["statusCode"] == 200
    assert response["data"]["deleted"] is True
    table.delete_item.assert_called_once_with(Key={"note_id": "note-123"})


def test_delete_note_not_found():
    table = fake_table()
    table.get_item.return_value = {}
    response = run_handler({"action": "delete", "note_id": "missing"}, table)
    assert response["statusCode"] == 404
    table.delete_item.assert_not_called()


def test_dynamodb_client_error_returns_500():
    table = fake_table()
    table.scan.side_effect = ClientError(
        {
            "Error": {
                "Code": "InternalServerError",
                "Message": "boom",
            }
        },
        "Scan",
    )
    response = run_handler({"action": "list"}, table)
    assert response["statusCode"] == 500
    assert "database" in response["message"].lower()
def test_ci_failure_demo():
    assert 1 == 2
