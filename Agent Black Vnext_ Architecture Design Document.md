# Agent Black Vnext: Architecture Design Document

**Author:** Manus AI
**Date:** April 18, 2026

## 1. Executive Summary

Agent Black Vnext is a modernized, LLM-driven autonomous personal assistant designed to operate continuously, manage its own context, and execute complex, multi-step tasks. The legacy architecture suffered from "middleware bloat," where multiple AI agents (Summarizer, Detector, Executor) created high latency, token bloat, and conflicting states. 

Vnext embraces a **"Model-Native" philosophy**. It trusts the underlying LLM (e.g., Gemini 2.5/3.0) to handle reasoning, planning, and context natively, removing redundant pre-detectors and manual summarization layers. The new architecture focuses on a robust **Write-Manage-Read memory loop**, a **Scratchpad** for intermediate state, and a streamlined **Tool Execution Bus** to enable 24-hour autonomous operation.

## 2. Core Architectural Principles

1. **Model-Native Reasoning:** Eliminate middleware detectors. Feed the prompt directly to the LLM with its tools, allowing the model to plan and execute natively [1].
2. **State Machine Orchestration:** Use a clear state machine pattern (similar to LangGraph) where the Orchestrator manages the loop between the LLM, Tools, and Memory [2].
3. **Write-Manage-Read Memory:** Implement a multi-tiered memory system that the agent actively manages, rather than passively accumulating context [3].
4. **Scratchpad Context Management:** Provide the agent with a dedicated "scratchpad" tool to write and read intermediate thoughts, plans, and data, preventing context window overflow [4].
5. **Durable Autonomy:** Persist all state, tool calls, and memory to a database (SQLite) to allow for pause, resume, and crash recovery during long-running tasks.

## 3. System Architecture

The Vnext architecture is composed of three main pillars: the Core Orchestrator, the Memory Systems, and the Tool Capabilities.

![Agent Black Vnext Architecture](https://private-us-east-1.manuscdn.com/sessionFile/bbPrvxlvvYiqD2h29iMHLL/sandbox/1pvV1UC8ZjK6zpLgmNUwjM-images_1776580343560_na1fn_L2hvbWUvdWJ1bnR1L2FyY2hpdGVjdHVyZV9kaWFncmFt.png?Policy=eyJTdGF0ZW1lbnQiOlt7IlJlc291cmNlIjoiaHR0cHM6Ly9wcml2YXRlLXVzLWVhc3QtMS5tYW51c2Nkbi5jb20vc2Vzc2lvbkZpbGUvYmJQcnZ4bHZ2WWlxRDJoMjlpTUhMTC9zYW5kYm94LzFwdlYxVUM4WmpLNnpwTGdtTlV3ak0taW1hZ2VzXzE3NzY1ODAzNDM1NjBfbmExZm5fTDJodmJXVXZkV0oxYm5SMUwyRnlZMmhwZEdWamRIVnlaVjlrYVdGbmNtRnQucG5nIiwiQ29uZGl0aW9uIjp7IkRhdGVMZXNzVGhhbiI6eyJBV1M6RXBvY2hUaW1lIjoxNzk4NzYxNjAwfX19XX0_&Key-Pair-Id=K2HSFNDJXOU9YS&Signature=TZbFiKHnSKp1jDuKNrQR5w2f8ie7OsdU9CdEh9-Hp~Msusba8VSawHaDynHKhsRGMTKZVzjL8myzxu~Tb2K14-jvf5-AExrm~r1mSX22kbFHwtgfbvEPRzARHzSB3TVgKsndKLHkhHglwKdLvWHrBWl5ZpxkkARYCpVXvIomSk6rVMYBlj5h~PCTjNyr-fGqKNgErFb0cVKc~AAFxRdoiw2oPTo-k8ACY2cgjPf0GulY6z457SCcPgvD8~Fnoz-kSYi35AJwESMipqfjwkds-IHWpbHOj0F3RfUVhijNgt4wVsWxFRXEtNBQxyO8VO3LFX2tOJUkkhF5HYLIS6KaAA__)

### 3.1. The Core Orchestrator

The Orchestrator is the central loop of the agent. It is responsible for:
- Receiving user input and defining the overall goal.
- Fetching relevant context from the Memory Systems.
- Constructing the prompt and calling the LLM Engine.
- Parsing the LLM's response (text or tool calls).
- Routing tool calls to the Tool Execution Bus.
- Returning tool results back to the LLM for the next iteration.

This loop continues autonomously until the LLM determines the goal is achieved or a supervisor constraint (e.g., max steps, repeated failures) is hit.

### 3.2. Memory Systems

To achieve true long-term autonomy, Vnext implements a four-tier memory architecture [3]:

| Memory Tier | Description | Implementation |
| :--- | :--- | :--- |
| **Working Memory** | The immediate context window of the LLM. Ephemeral and limited. | Native LLM Context |
| **Scratchpad** | A mechanism to record intermediate results, plans, and notes outside the context window. | File-based (`scratchpad.md`) or State Object |
| **Episodic Memory** | Records of past experiences, sequences of actions, and outcomes. | SQLite Database (Events/Logs) |
| **Semantic Memory** | Distilled facts, user preferences, and long-term truths. | Vector Database or Curated Files (`MEMORY.md`) |

**The Scratchpad Pattern:**
When given a complex prompt (e.g., "Create a comprehensive research document..."), the LLM will first use a `write_scratchpad` tool to outline its plan (e.g., folder structure, placeholder files, research topics). As it progresses, it updates the scratchpad. This prevents the LLM from losing track of its plan if the context window fills up with research data [4].

### 3.3. Tool Execution Bus

The Tool Bus is a flat, streamlined registry of capabilities. Tools are designed to be single-purpose and semantic (e.g., `write_file`, `web_search`).

- **File Operations:** Create, read, update, and delete files and directories.
- **Web Research:** Perform rapid or detailed web searches to gather external information.
- **System Commands:** Execute terminal commands for environment setup and scripting.
- **Task Management:** Create and update Todo lists to track progress on complex goals.

## 4. Execution Flow Example

Consider the user prompt: *"Create a comprehensive research document about AI... Also create a folder structure to organize this information, generate multiple files..."*

1. **Initialization:** The Orchestrator creates a new session and sets the goal.
2. **Planning (Scratchpad):** The LLM receives the goal, realizes it's complex, and calls `write_scratchpad` to save a step-by-step plan (1. Create folders, 2. Create placeholders, 3. Research, 4. Write).
3. **Execution (Folders):** The LLM calls `run_terminal_command` to create the folder structure. The Tool Bus executes this and returns success.
4. **Execution (Placeholders):** The LLM calls `write_file` multiple times to create placeholder documents.
5. **Execution (Research):** The LLM calls `web_search` for specific AI topics. It reads the results and uses `write_file` to append the findings to the respective documents.
6. **Context Management:** If the context window grows too large, the Orchestrator relies on the LLM's native context caching. The LLM can also read its `scratchpad` to remember what step it is on.
7. **Completion:** The LLM verifies all steps in the scratchpad are complete, formulates a final response to the user, and signals the Orchestrator to end the loop.

## 5. Transitioning from Legacy to Vnext

To migrate from the current repository state to Vnext:

1. **Prune Middleware:** Delete `intelligent_task_detector.py`, `intelligent_context_summarizer.py`, and `kv_cache_optimizer.py`. Rely on the LLM's native capabilities.
2. **Simplify Core:** Refactor `core.py` and `orchestrator.py` to implement the clean loop described above, removing the initialization of redundant sub-systems.
3. **Implement Scratchpad:** Add explicit `read_scratchpad` and `write_scratchpad` tools to the Tool Bus.
4. **Flatten Tools:** Rename verbose tools (e.g., `file_write_file_enhanced`) to simple, semantic names (`write_file`).

## References

[1] Anthropic. "Building Effective AI Agents." https://www.anthropic.com/research/building-effective-agents
[2] Himanshu Sangshetti. "State-of-the-Art Autonomous Agent Architecture: Design Patterns and Best Practices." Medium, Feb 16, 2026. https://medium.com/@himanshusangshetty/state-of-the-art-autonomous-agent-architecture-design-patterns-and-best-practices-f456addd9f07
[3] Nick Lawson. "A Practical Guide to Memory for Autonomous LLM Agents." Towards Data Science, Apr 17, 2026. https://towardsdatascience.com/a-practical-guide-to-memory-for-autonomous-llm-agents/
[4] The LangChain Team. "Context Engineering." LangChain Blog, Jul 2, 2025. https://www.langchain.com/blog/context-engineering-for-agents
