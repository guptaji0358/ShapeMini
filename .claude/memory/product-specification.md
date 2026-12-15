# Product Specification — Chat Mode (agreed requirements)

Source: user-provided specification, establishing the foundation. Treat these as accepted product direction unless a decision in `decisions/` changes them.

## Core experience

Users interact with one intelligent AI agent through a conversational interface. The agent can:

- Generate 3D models from text prompts.
- Generate 3D models from one or more reference images.
- Combine images and text instructions.
- Modify existing 3D models through conversation.
- Operate Blender through actual visual interaction (mouse, keyboard, screenshots).
- Use programmatic tools (e.g. Blender Python API) when appropriate.
- Observe actual results via screenshots and rendered frames.
- Evaluate its own work and iteratively correct mistakes.
- Save and export editable 3D projects.

## Hybrid image-to-3D generation

The agent chooses dynamically between:

1. Dedicated AI image-to-3D generation models.
2. Direct Blender reconstruction and modelling.
3. Hybrid: AI-generated geometry refined in Blender.

The user manages one agent, not several disconnected generation tools.

## Agent loop

Continuous cycle: **OBSERVE → REASON → PLAN → ACT → VERIFY → ITERATE**.

The agent must observe real Blender results, interact with the GUI when appropriate, use terminal/programmatic tools when appropriate, inspect screenshots, detect visual and structural problems, correct them, and continue until the task is complete or user input is required.

Explicit constraint: this is **not** a conventional script-generating chatbot. Blender Python is one tool, not the whole architecture.

## User control

- Autonomous agent execution.
- Manual user takeover, pause, resume, and interruption.

## Visual feedback

- Custom 3D viewport independent of Blender's UI.
- Live model updates.
- Screenshot history.
- Agent activity timeline.
- Visual progress evidence.
- Session recording and video playback.
- Final rendered previews.

## Additional requirements

Cloud and local AI model support; provider-independent agent runtime; CLI-like tool execution; computer-use and visual interaction; filesystem and asset management; process communication and task orchestration; custom viewport independent of Blender UI.

See [architecture.md](architecture.md) and [technology-decisions.md](technology-decisions.md) for how these are realised.
