"""Supabase authentication and per-user chat persistence."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from supabase import create_client

if TYPE_CHECKING:
    from supabase import Client


def is_configured() -> bool:
    return bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_ANON_KEY"))


def create_supabase_client() -> Client:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_ANON_KEY must be configured.")
    return create_client(url, key)


def sign_in(client: Client, email: str, password: str) -> Any:
    return client.auth.sign_in_with_password({"email": email.strip(), "password": password})


def sign_up(client: Client, email: str, password: str) -> Any:
    return client.auth.sign_up({"email": email.strip(), "password": password})


def sign_out(client: Client) -> None:
    client.auth.sign_out()


def list_conversations(client: Client) -> list[dict[str, Any]]:
    response = (
        client.table("conversations")
        .select("id,title,created_at,updated_at")
        .order("updated_at", desc=True)
        .execute()
    )
    return response.data or []


def create_conversation(client: Client, user_id: str, first_message: str) -> dict[str, Any]:
    title = " ".join(first_message.split())[:64] or "New conversation"
    response = (
        client.table("conversations")
        .insert({"user_id": user_id, "title": title})
        .execute()
    )
    if not response.data:
        raise RuntimeError("Supabase did not return the new conversation.")
    return response.data[0]


def load_messages(client: Client, conversation_id: str) -> list[dict[str, Any]]:
    response = (
        client.table("chat_messages")
        .select("id,role,content,created_at")
        .eq("conversation_id", conversation_id)
        .order("created_at")
        .order("id")
        .execute()
    )
    return response.data or []


def save_message(
    client: Client,
    conversation_id: str,
    user_id: str,
    role: str,
    content: str,
) -> None:
    client.table("chat_messages").insert(
        {
            "conversation_id": conversation_id,
            "user_id": user_id,
            "role": role,
            "content": content,
        }
    ).execute()
    client.table("conversations").update(
        {"updated_at": datetime.now(timezone.utc).isoformat()}
    ).eq(
        "id", conversation_id
    ).execute()
