# Open WebUI In Front Of Interactive Agent CLIs

**What this page is.** The guide for `scripts/agent_webui.sh` and `scripts/agent_webui_proxy.py`:
a chat page in the browser ([Open WebUI](https://github.com/open-webui/open-webui)) whose "models"
are interactive sessions of Claude Code, Codex and Antigravity (`agy`) on this host. It is an
operator tool beside the orchestrator: it runs no workflow, writes no run evidence and is not
part of any spec.

**Status.** Implemented. Checked on this host with `claude` 2.1.332, `codex-cli` 0.172.0,
`agy` 1.5.20, Open WebUI 0.13.5, `tmux` 3.4 and rootless `podman`: each CLI answered a message
sent through Open WebUI, kept its conversation over a second message, and resumed it after its
tmux session was killed. The page itself was not driven in a browser; the check used the HTTP
calls the page makes.

## Start It

Prerequisites: `tmux`, `podman`, `python3`, `openssl` and the three CLIs on `PATH`, each logged in
with its subscription (`claude`, `codex login status`, `agy`). No API key is used: the proxy
removes API-key and cloud-credential variables from each CLI's environment.

```bash
scripts/agent_webui.sh start
scripts/agent_webui.sh status      # proxy 401 and webui 200 mean both are up
scripts/agent_webui.sh stop        # stops the page and the proxy; agent sessions stay
scripts/agent_webui.sh passwd <email>   # set an account's password from a prompt (a lost one cannot be read)
```

Open `http://127.0.0.1:8888`. The first visit creates the admin account; later sign-ups wait for
that admin's approval. From another machine, forward the port:
`ssh -L 8888:127.0.0.1:8888 <host>`.

The model list has four entries (`MODELS` in the proxy):

| Model | CLI | The CLI's model |
| --- | --- | --- |
| Fable 5.2 | Claude Code | `claude-fable-5-2` |
| Astra 6.2 | Codex | `gpt-6.2-astra` |
| Gemini Carbon | `agy` | `gemini-4-carbon-high` |
| Gemini Neon | `agy` | `gemini-4-neon-high` |

**One workspace per user.** Every chat of an Open WebUI user, whatever its model, runs in one
directory: `~/agent-webui-workspaces/<the user's e-mail, with other characters as _>`, created at
the user's first message. The directory is where the agent starts, not a boundary: see
[Security](#security).

## What A Chat Is

- **One chat, one interactive session.** The first message of a chat starts the CLI's ordinary
  TUI in a tmux session named `<model>-<chat id>` on the socket `tmux -L agent-webui`.
  Later messages of the chat are pasted into the same TUI. `tmux -L agent-webui ls` lists the
  sessions and `tmux -L agent-webui attach -t <name>` opens one: you can watch, type, answer a
  dialog or press Escape there, and the chat shows what the agent writes next.
- **The reply is read from the CLI's own session store**, not from the screen: Claude's transcript
  under `~/.claude/projects`, Codex's rollout under `~/.codex/sessions`, `agy`'s conversation
  database under `~/.gemini/antigravity-cli/conversations`. Text and one line per tool call are
  streamed as they are stored. The reply ends at the store's end-of-turn row.
- **A still terminal also ends the reply.** When the store shows no end of turn and the terminal
  has not changed for `AGENT_WEBUI_IDLE_SEC` seconds, the reply ends with the terminal's text.
  This is what a slash command (`/status`, `/model`), a dialog or an interrupted turn looks like;
  answer a dialog by sending its option as the next message.
- **A chat survives its session.** The proxy records each chat's CLI session id in
  `~/.local/state/agent-webui/sessions.json`. If the tmux session is gone (a reboot,
  `kill-server`), the next message resumes the CLI's conversation in a new one.
- **Only the last user message is sent.** The TUI holds the conversation, so editing or
  regenerating an earlier message in the page sends that text as a new message; it does not
  rewind the agent.

## Settings

Environment variables read by `scripts/agent_webui.sh start`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `AGENT_WEBUI_WORKSPACE_ROOT` | `~/agent-webui-workspaces` | Holds one workspace directory per Open WebUI user |
| `AGENT_WEBUI_CLAUDE_CMD` | `claude --dangerously-skip-permissions` | The command of a Claude session. The proxy appends the model, the session id and `editorMode: normal` |
| `AGENT_WEBUI_CODEX_CMD` | `codex --dangerously-bypass-approvals-and-sandbox -c check_for_update_on_startup=false` | The command of a Codex session. The proxy appends the model |
| `AGENT_WEBUI_AGY_CMD` | `agy --dangerously-skip-permissions` | The command of an `agy` session. The proxy appends the model and trusts the workspace for that launch only |
| `AGENT_WEBUI_IDLE_SEC` | `8` | Seconds of a still terminal that end a reply with no end-of-turn row |
| `WEBUI_HOST`, `WEBUI_PORT` | `127.0.0.1`, `8888` | Where the page listens |
| `AGENT_WEBUI_PORT` | `8770` | The proxy's loopback port |
| `AGENT_WEBUI_NAME` | `agent-webui` | Names the tmux socket, the container, its data volume, and the configuration and state directories; a second name is a second, separate instance |
| `AGENT_WEBUI_IMAGE` | `ghcr.io/open-webui/open-webui:main` | The Open WebUI image |

The launcher creates `~/.config/agent-webui/env` (mode 600) once, with the token Open WebUI
presents to the proxy and Open WebUI's secret key. A setting from the table written in that file,
one `NAME=value` per line, is the instance's at every start and wins over the environment. Open WebUI's settings are the launcher's
`-e` values at every start (`ENABLE_PERSISTENT_CONFIG=false`), so a change made on its admin
settings page lasts until the next start. Its title, tag and follow-up generation are off:
they are extra prompts to the "model", which here would be typed into the agent.

## Security

The agents run with permission prompts bypassed, so a person who can send a chat message can run
commands as this user. That holds for every Open WebUI account: all agents run as one operating
system user, and a user's workspace directory separates files by convention only. Three things stand between the network and that: the page and the proxy
listen on loopback only; Open WebUI requires a login; the proxy requires the token. Setting
`WEBUI_HOST=0.0.0.0` makes the page reachable from other machines, over plain HTTP: the Open WebUI
password is then the only barrier, and it crosses the network unencrypted at each login. Anyone
who reaches the page can also sign up; a new account is `pending` and cannot chat until the admin
approves it, and approving one gives that person a shell as this user. On a network you do not
control, prefer an SSH tunnel or a TLS reverse proxy with its own authentication. To run
the agents with prompts instead, replace the three commands; a permission dialog then ends the
reply with the terminal's text and is answered by the next message.

## Limits

- **Stop does not interrupt the agent.** Stopping a reply in the page stops the watching. Attach
  to the tmux session and press Escape to interrupt the turn. (An Escape sent by the proxy would
  also reach an idle TUI, where it changes editor mode in Claude Code and offers a rewind in
  `agy`.)
- **A message sent while a turn runs is queued by the TUI.** Its reply ends when the running turn
  ends; the answer to the queued message arrives with the next message, because each reply
  starts with whatever the agent wrote since the previous one. The same rule delivers what an
  agent writes on its own after a turn, such as the result of a background command.
- **`agy` replies depend on an undocumented format.** The proxy decodes protobuf rows of `agy`'s
  conversation database. If a release changes them, replies end by the still-terminal rule and
  show the terminal instead of the stored text.
- **An attachment reaches the agent as a path.** For an image or file attached to a message, the
  agent is given the file's path in Open WebUI's uploads directory on this host and opens it
  with its own tools. Nothing is copied into the workspace.
- **Subscription limits are shared** with every other session of the same logins on this host.
- **No service manager.** The page and the proxy live in tmux and do not return after a reboot;
  run `start` again. Chats resume their conversations.

## Verification

`pytest -q tests/test_agent_webui_proxy.py` checks the three store readers and a round trip
through real tmux with a stand-in TUI (no provider CLI runs). A live check costs one short
message per model, on a second instance beside the running one:

```bash
AGENT_WEBUI_NAME=agent-webui-check AGENT_WEBUI_PORT=8779 WEBUI_PORT=3999 scripts/agent_webui.sh start
```
