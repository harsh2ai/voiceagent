"""Pydantic v2 models for WebSocket JSON message frames."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class TranscriptFrame(BaseModel):
    type: Literal["transcript"] = "transcript"
    text: str


class AgentResponseFrame(BaseModel):
    type: Literal["agent_response"] = "agent_response"
    text: str


class StatusFrame(BaseModel):
    type: Literal["status"] = "status"
    state: Literal["listening", "processing", "speaking", "idle"]


class EventCreatedFrame(BaseModel):
    type: Literal["event_created"] = "event_created"
    title: str
    link: str


class ErrorFrame(BaseModel):
    type: Literal["error"] = "error"
    message: str
