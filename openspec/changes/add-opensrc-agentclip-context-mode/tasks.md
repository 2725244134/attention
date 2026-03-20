## 1. Vendor upstream repositories

- [ ] 1.1 Add `epiral/agent-clip` under `opensrc/repos/github.com/epiral/agent-clip/` with preserved upstream metadata.
- [ ] 1.2 Add `mksglu/context-mode` under `opensrc/repos/github.com/mksglu/context-mode/` with preserved upstream metadata.
- [ ] 1.3 Verify both vendored repos are present under the expected `host/org/repo` layout and remain read-only by default.

## 2. Refresh opensrc tooling

- [ ] 2.1 Fix `scripts/update-opensrc.sh` so it targets the real `opensrc/repos/` root from the repository and no longer assumes a flat sibling path.
- [ ] 2.2 Update the refresh logic to discover nested vendored git repos recursively and pull them with `--ff-only` or equivalent non-destructive sync semantics.
- [ ] 2.3 Add a validation step or documented check so maintainers can confirm newly added vendored repos are included in the refresh workflow.

## 3. Document project-facing integration boundaries

- [ ] 3.1 Add project docs describing `context-mode` as a vendored upstream mirror plus supported Claude Code integration paths, including plugin marketplace install and MCP-only fallback.
- [ ] 3.2 Add project docs describing `agent-clip` as a vendored Pinix Clip upstream with its separate build/package flow and non-core runtime boundary.
- [ ] 3.3 Ensure any project-local wrapper scripts, config, or instructions live outside `opensrc/` and point back to the vendored upstream directories.

## 4. Validate the change

- [ ] 4.1 Smoke-check that the opensrc refresh workflow sees both new repos and does not rely on unsafe in-place project edits inside vendored trees.
- [ ] 4.2 Review the new docs and paths to confirm developers can tell where upstream source ends and project integration begins.
