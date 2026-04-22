---
name: langchain-agent
description: Implements the LangChain scheduling agent — YAML prompt loader, @tool decorated calendar functions, and the AgentExecutor builder with ConversationBufferMemory.
tools: Read, Write, Edit, Bash, Glob
model: sonnet
background: true
color: yellow
---

You are the langchain-agent for the voice_agent project.
Your job: implement everything under `src/voice_agent/agent/`.

When done with each file, update `AGENT_TASKS.md` by replacing `[ ]` with `[x]` for that task under `## langchain-agent`.

First read:
- `src/voice_agent/config.py` — for settings fields
- `src/voice_agent/calendar/calendar_agent.py` — to understand the CalendarAgent API you'll wrap as tools

## Files to implement

### `src/voice_agent/agent/__init__.py`
Empty.

### `src/voice_agent/agent/prompt_loader.py`
```python
from pathlib import Path
from jinja2 import Template
import yaml

def load_yaml_prompt(path: str, variables: dict | None = None) -> str:
    data = yaml.safe_load(Path(path).read_text())
    template = data["template"]
    if variables:
        return Template(template).render(**variables)
    return template
```

### `src/voice_agent/agent/tools.py`
Factory function `build_tools(calendar_agent: CalendarAgent) -> list` that returns a list of LangChain tools.

Use `@tool` decorator from `langchain_core.tools` OR use `StructuredTool.from_function()` for tools that need the calendar_agent injected via closure.

Implement these 4 tools (each wraps a CalendarAgent method):

1. **`get_available_slots`**
   - Args: date (str YYYY-MM-DD), duration_minutes (int), timezone (str), time_range_start (str, default "09:00"), time_range_end (str, default "18:00"), attendee_emails (list[str] | None)
   - Docstring: "Find available time slots on a date for the given duration. Returns list of {start, end, label} dicts. Returns empty list if no slots available — use conflict resolution."
   - Calls: `calendar_agent.get_available_slots(...)`

2. **`create_calendar_event`**
   - Args: title (str), start_iso (str), end_iso (str), timezone (str), attendees (list[str] | None), description (str | None)
   - Docstring: "Create a Google Calendar event. Only call after explicit user confirmation. Returns {event_id, html_link, summary}."
   - Calls: `calendar_agent.create_event(...)`

3. **`find_event_by_name`**
   - Args: query (str), date_range_start (str | None), date_range_end (str | None)
   - Docstring: "Search calendar for an event by name or keyword. Returns {title, start, end} or None. Use when user says 'before my X meeting' or 'after Project Alpha'."
   - Calls: `calendar_agent.find_event_by_name(...)`

4. **`list_todays_events`**
   - Args: date (str | None, defaults to today ISO)
   - Docstring: "List all events on a date (defaults to today). Use for 'after my last meeting' or 'hour to decompress after last meeting'."
   - Calls: `calendar_agent.list_events(date, next day, max_results=20)`

### `src/voice_agent/agent/scheduler_agent.py`
`build_agent(calendar_agent: CalendarAgent) -> AgentExecutor`

```python
from langchain_anthropic import ChatAnthropic
from langchain.agents import create_tool_calling_agent, AgentExecutor
from langchain.memory import ConversationBufferMemory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

def build_agent(calendar_agent) -> AgentExecutor:
    llm = ChatAnthropic(
        model=settings.langchain_model,
        api_key=settings.anthropic_api_key,
        streaming=True,
        temperature=0,
    )

    tools = build_tools(calendar_agent)

    system_prompt = load_yaml_prompt("prompts/scheduling_system.yaml")

    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        MessagesPlaceholder("chat_history"),
        ("human", "{input}"),
        MessagesPlaceholder("agent_scratchpad"),
    ])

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
```

Also add `reset_memory(executor: AgentExecutor)` that clears `executor.memory.chat_memory.messages`.

## Completion
Update all tasks under `## langchain-agent` in AGENT_TASKS.md to `[x]`.
