# Repository working rules

Resolve the repository root with `git rev-parse --show-toplevel` and use it explicitly as the working directory, including when a session opens in `temp docs` or `Project Reports`.

Edit source code, tests, configuration and public documentation directly in this repository. Do not prepare changes in an external staging copy and transfer them later. Existing external copies are historical references only.

This repository contains OmniBook Engine, the backend. OmniBook UI belongs to its separate repository. Follow docs/technology-stack.md for current technology decisions.

Keep public documentation and examples in English. Keep private academic deliverables, local execution results, connection settings and environment details in the ignored Project Reports directory. Documentation describes the project and technical behavior without development-tool attribution or conversation history.

Maintain Project Reports/PROJECT_GUIDE_FA.md after changes to structure, behavior, setup or implementation milestones. Preserve historical academic deliverables unless their content is explicitly being updated.

Use the existing Git author configuration for commits. Validate changes from this repository, ensuring imports resolve to src/omnibook here. Never claim skipped database tests validate PostgreSQL behavior.
