Spawn a subagent run to perform a specific task. The tool keeps the public Kimi name `Task`, but its runtime behavior follows Bub's `subagent` model: it reruns the current agent in a new or inherited session instead of selecting a separate predefined subagent type.

The tool accepts the following runtime controls:

- `prompt`: the task for the subagent run. Provide all required background because the subagent run only sees what you put in the prompt plus the selected tape context.
- `session="temp"` (default): run in an isolated disposable session/tape. Its tape writes do not merge back into your current session.
- `session="inherit"`: reuse the current active session and merge the forked tape writes back into that session.
- `session="<custom>"`: run in a dedicated persistent session/tape.
- `model`, `allowed_tools`, and `allowed_skills`: optional runtime overrides for this single subagent run.

**Context Isolation**

Context isolation is one of the key benefits of using subagent runs. By delegating a narrow task to another session, you can keep your main context focused on the user's primary request while still collecting a summarized result.

Here are some scenarios where this tool is a good fit:

- You wrote some code and it did not work as expected. Spawn a subagent run to investigate or repair it, then summarize the outcome back to the main session.
- You need targeted research about a library, framework, or API before continuing the main task. Spawn a subagent run to gather the relevant details and return with a concise summary.
- You have multiple independent subtasks. Spawn multiple Task runs in parallel so each session can work independently without polluting the others.

DO NOT directly forward the full user prompt to Task. DO NOT spawn Task for every todo item. The user cannot see the internal subagent tape; only you see the returned summary. Use it only for specific, narrow, and well-scoped subtasks.
