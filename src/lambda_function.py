"""Simple AWS Lambda Notes application backed by DynamoDB."""

import os
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

ALLOWED_ACTIONS = ("create", "get", "list", "update", "delete")
MAX_TITLE_LENGTH = 200
MAX_CONTENT_LENGTH = 5000


def get_table():
    """Return the DynamoDB table used to store notes."""
    table_name = os.environ.get("TABLE_NAME", "Notes")
    dynamodb = boto3.resource("dynamodb")
    return dynamodb.Table(table_name)


def utc_now():
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def success(data, status_code=200):
    """Build a successful JSON-style response."""
    return {
        "statusCode": status_code,
        "status": "success",
        "data": data,
    }


def error(message, status_code=400):
    """Build an error JSON-style response."""
    return {
        "statusCode": status_code,
        "status": "error",
        "message": message,
    }


def read_string(event, field, required=True, max_length=None):
    """
    Read and validate a string field from the event.

    Returns (value, error_message). error_message is None when valid.
    """
    if field not in event or event[field] is None:
        if required:
            return None, f"'{field}' is required."
        return None, None

    value = event[field]
    if not isinstance(value, str):
        return None, f"'{field}' must be a string."

    value = value.strip()
    if required and value == "":
        return None, f"'{field}' cannot be empty."

    if max_length is not None and len(value) > max_length:
        return None, f"'{field}' must be at most {max_length} characters."

    return value, None


def create_note(event, table):
    """Create a new note and save it in DynamoDB."""
    title, err = read_string(
        event, "title", required=True, max_length=MAX_TITLE_LENGTH
    )
    if err:
        return error(err, 400)

    content, err = read_string(
        event, "content", required=False, max_length=MAX_CONTENT_LENGTH
    )
    if err:
        return error(err, 400)
    if content is None:
        content = ""

    now = utc_now()
    note = {
        "note_id": str(uuid.uuid4()),
        "title": title,
        "content": content,
        "created_at": now,
        "updated_at": now,
    }
    table.put_item(Item=note)
    return success(note, 201)


def get_note(event, table):
    """Fetch one note by note_id."""
    note_id, err = read_string(event, "note_id", required=True)
    if err:
        return error(err, 400)

    result = table.get_item(Key={"note_id": note_id})
    item = result.get("Item")
    if not item:
        return error("Note not found.", 404)
    return success(item)


def list_notes(table):
    """Return all notes in the table."""
    result = table.scan()
    items = result.get("Items", [])
    return success({"notes": items, "count": len(items)})


def update_note(event, table):
    """Update the title and/or content of an existing note."""
    note_id, err = read_string(event, "note_id", required=True)
    if err:
        return error(err, 400)

    has_title = "title" in event and event["title"] is not None
    has_content = "content" in event and event["content"] is not None
    if not has_title and not has_content:
        return error("Provide 'title' and/or 'content' to update.", 400)

    title = None
    content = None

    if has_title:
        title, err = read_string(
            event, "title", required=True, max_length=MAX_TITLE_LENGTH
        )
        if err:
            return error(err, 400)

    if has_content:
        content, err = read_string(
            event, "content", required=False, max_length=MAX_CONTENT_LENGTH
        )
        if err:
            return error(err, 400)
        if content is None:
            content = ""

    existing = table.get_item(Key={"note_id": note_id}).get("Item")
    if not existing:
        return error("Note not found.", 404)

    if title is not None:
        existing["title"] = title
    if has_content:
        existing["content"] = content
    existing["updated_at"] = utc_now()

    table.put_item(Item=existing)
    return success(existing)


def delete_note(event, table):
    """Delete a note by note_id."""
    note_id, err = read_string(event, "note_id", required=True)
    if err:
        return error(err, 400)

    existing = table.get_item(Key={"note_id": note_id}).get("Item")
    if not existing:
        return error("Note not found.", 404)

    table.delete_item(Key={"note_id": note_id})
    return success({"note_id": note_id, "deleted": True})


def lambda_handler(event, context):
    """
    Entry point for AWS Lambda.

    Expected event example:
    {
        "action": "create",
        "title": "My note",
        "content": "Hello"
    }
    """
    if not isinstance(event, dict):
        return error("Event must be a JSON object.", 400)

    action, err = read_string(event, "action", required=True)
    if err:
        return error(err, 400)

    action = action.lower()
    if action not in ALLOWED_ACTIONS:
        return error(
            "Invalid action. Use one of: create, get, list, update, delete.",
            400,
        )

    try:
        table = get_table()
        if action == "create":
            return create_note(event, table)
        if action == "get":
            return get_note(event, table)
        if action == "list":
            return list_notes(table)
        if action == "update":
            return update_note(event, table)
        return delete_note(event, table)
    except ClientError:
        return error("A database error occurred. Please try again later.", 500)
    except Exception:
        return error("An unexpected error occurred.", 500)
