# Legacy Universal Agent recovery review

Reviewed the original `SPIDER-Android-main.zip` archive without copying the SPIDER Android application or the personal `USER_PROFILE.md`.

## Recovered source map
- `team.py`: five coding specialists (Atlas, Pixel, Forge, Sentinel, Skeptic), all legacy `Admin/` command modes, independent proposals, cross-review/rebuttals, Atlas synthesis, free-first Gemini/Qwen/Groq/OpenRouter routing and cooldown handling.
- `assistant.py`: four assistant specialists (Mira, Scout, Echo, Verity), SearXNG, Bengali/English Wikipedia, optional YouTube Data API and iTunes catalog sources, source-link filtering and a review/synthesis stage.
- `agent.py`: bounded coding loop, repository file tools, path resolution, file-size limits, non-default-branch check and a fixed set of project test commands.
- `tests/test_agent_safety.py`: 22 offline tests covering command routing, assistant source behavior, repository path boundaries, symlink escapes and provider cooldown/fallback behavior.
- `TEAM_DESIGN.md`, `AGENT_RULES.md`, `README.md`, `ROADMAP.md`, `requirements.txt`: design and operating rules. The runtime uses the Python standard library only.

## Verification performed
- Original legacy offline suite: **22/22 passed** when extracted under the expected `UNIVERSAL_AGENT/` directory structure.
- Python syntax compilation: passed for the three runtime modules and tests.
- No provider keys were configured and no live model/API call was attempted.

## Security findings before migration
The existing runtime has useful protections (bounded model steps, bounded file size, repository path resolution, symlink-escape rejection, fixed check commands, read-only mode removes the write tool, and no paid-provider fallback). However, its file tools do not yet consistently block `.env`, credentials or the private `USER_PROFILE.md` from listing/reading/writing. Its test runner executes project-defined build/test scripts and therefore must run in an isolated worker without production secrets.

Before enabling or migrating this runtime:
1. Harden list/read/write path checks for secret files and personal profile data; preserve a separate internal profile-loading path outside Git.
2. Run checks in a disposable, network-restricted worker with no provider secrets exposed to project scripts.
3. Enforce authenticated user/workspace identity, owner approvals and branch-scoped writes on the server.
4. Add limits for request size, output, concurrency, runtime, file count and network access.
5. Keep provider adapters server-side and re-verify current free-tier eligibility before enabling any provider.

The source is intentionally not marked as live or connected. The current TypeScript orchestration/security foundation remains the active implementation until this migration checklist is satisfied.
