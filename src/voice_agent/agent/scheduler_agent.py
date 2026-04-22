"""LangChain scheduler agent builder.

Creates a tool-calling ChatGroq (Llama via Groq) agent wrapped in an
AgentExecutor with ConversationBufferMemory. One executor is built per
WebSocket session so that chat memory is isolated.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from langchain_groq import ChatGroq
from langchain_classic.agents import AgentExecutor, create_tool_calling_agent
from langchain_classic.memory import ConversationBufferMemory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from voice_agent.agent.prompt_loader import load_yaml_prompt
from voice_agent.agent.tools import build_tools
from voice_agent.config import settings

if TYPE_CHECKING:
    from voice_agent.calendar.calendar_agent import CalendarAgent

logger = logging.getLogger(__name__)

_SCHEDULING_PROMPT_PATH = "prompts/scheduling_system.yaml"
_COMPANION_PROMPT_PATH = "prompts/companion_system.yaml"


def _resolve_prompt_path(relative: str) -> str:
    candidate = Path(relative)
    if candidate.exists():
        return str(candidate)
    here = Path(__file__).resolve()
    for parent in here.parents:
        trial = parent / relative
        if trial.exists():
            return str(trial)
    return relative


def build_agent(calendar_agent: "CalendarAgent") -> AgentExecutor:
    """Build a tool-calling AgentExecutor bound to the given CalendarAgent."""
    logger.info("SchedulerAgent: building with model=%s", settings.langchain_model)

    llm = ChatGroq(
        model=settings.langchain_model,
        groq_api_key=settings.groq_api_key,
        temperature=0,
        max_retries=1,
    )

    if settings.calendar_enabled:
        tools = build_tools(calendar_agent)
        prompt_path = _resolve_prompt_path(_SCHEDULING_PROMPT_PATH)
        logger.info("SchedulerAgent: calendar tools ENABLED")
    else:
        tools = []
        prompt_path = _resolve_prompt_path(_COMPANION_PROMPT_PATH)
        logger.info("SchedulerAgent: calendar tools DISABLED — companion mode")

    system_prompt = load_yaml_prompt(prompt_path)

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", system_prompt),
            MessagesPlaceholder("chat_history"),
            ("human", "{input}"),
            MessagesPlaceholder("agent_scratchpad"),
        ]
    )

    memory = ConversationBufferMemory(
        memory_key="chat_history",
        return_messages=True,
    )

    agent = create_tool_calling_agent(llm, tools, prompt)

    return AgentExecutor(
        agent=agent,
        tools=tools,
        memory=memory,
        verbose=True,
        max_iterations=5,
        handle_parsing_errors=True,
    )


def reset_memory(executor: AgentExecutor) -> None:
    """Clear conversation memory on an executor (e.g. on session restart)."""
    if executor.memory is not None:
        try:
            executor.memory.chat_memory.messages.clear()
        except AttributeError:  # pragma: no cover - alternate memory shapes
            executor.memory.clear()
