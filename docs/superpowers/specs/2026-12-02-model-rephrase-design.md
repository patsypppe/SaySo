# Understanding other wording with a model

Approved by the owner on 2026-12-02. First step of Milestone 3.

## Why

The same command can be said many ways, and the rules router only knows a few. The owner
wants a model to handle the rest, using their own provider rather than an Anthropic key.
This replaces spec section 6's choice of provider and SDK for this step.

## Goals

- Exact commands stay instant, free and local.
- Other wording runs one of the existing fixed commands, or nothing.

## Non-goals

The multi-step agent, reading the screen, menus and clicking (later in Milestone 3). The
key entry window in spec section 10 (settings come from `.env` for now).

## Approaches considered

| Approach | Good | Bad | Result |
| --- | --- | --- | --- |
| Model translates wording into a fixed command | Small; reuses the router and every safety rule; sends no screen content | Only does what SaySo already does | **Chosen** |
| Full agent with tools | Does new things | Much larger; sends screen content | Later |
| Local model | Private, free | The owner chose a hosted provider | Not now |

## Design

- Only a `no_match` transcript goes to the model, with installed app names and site names.
- The model answers with one command in a fixed form, or `NONE`. The answer goes through
  `route()` again, so every rule still applies.
- The model can never produce typing. A search query may only use words that were said.
- A new press abandons the model call at once. A late answer is ignored.
- OpenAI-compatible `chat/completions` over HTTPS, standard library only, no redirects.
  Default model `glm-5.3-flash`. Time limit `agent_request_timeout_s`.
- `API_KEY`, `API_BASE_URL`, `MODEL` are imported from `.env` with
  `SaySo import-env <path>`: the key goes to the macOS Keychain (never plain text), the
  other two to `config.json` (`agent_base_url`, `agent_model`). No base URL means the
  model is off.
- Logs record that the model was asked, the outcome and the time. No words.

## Tasks

1. Prompt, answer parsing and guards (`brain/rephrase.py`).
2. HTTP client (`brain/model_client.py`).
3. Key storage and `import-env` (`storage/keys.py`, `storage/config.py`, `cli.py`).
4. Controller and command flow with a `THINKING` state.
5. App wiring, menu and overlay, bundle, owner checks.

Each is test-first with fake model and Keychain. Check the real provider with made-up
phrases at the end.
