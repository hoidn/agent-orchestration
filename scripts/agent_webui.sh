#!/usr/bin/env bash
# Open WebUI in front of interactive agent CLIs: starts scripts/agent_webui_proxy.py and an Open WebUI
# container, each in a window of the tmux session `service` on the socket `tmux -L $AGENT_WEBUI_NAME`.
# The agents' own tmux sessions live on the same socket. Guide: docs/agent_webui_proxy.md.
#
# usage: scripts/agent_webui.sh start|stop|status|passwd <email>
# Settings (environment, read at start): AGENT_WEBUI_NAME (agent-webui), AGENT_WEBUI_WORKSPACE_ROOT
# ($HOME/agent-webui-workspaces; each Open WebUI user gets one directory in it), AGENT_WEBUI_PORT (8770),
# WEBUI_HOST (127.0.0.1), WEBUI_PORT (8888), AGENT_WEBUI_IMAGE, and the proxy's own settings (see
# `configure` in the proxy).
# $AGENT_WEBUI_CONF/env (mode 600, created once) holds the proxy token and Open WebUI's secret key. A
# setting written there (`WEBUI_HOST=0.0.0.0`) is this instance's at every start and wins over the environment.
set -euo pipefail

NAME=${AGENT_WEBUI_NAME:-agent-webui}
CONF=${AGENT_WEBUI_CONF:-$HOME/.config/$NAME}
if [ -f "$CONF/env" ]; then set -a; . "$CONF/env"; set +a; fi
export AGENT_WEBUI_NAME=$NAME AGENT_WEBUI_PORT=${AGENT_WEBUI_PORT:-8770}
WEBUI_HOST=${WEBUI_HOST:-127.0.0.1}
WEBUI_PORT=${WEBUI_PORT:-8888}
IMAGE=${AGENT_WEBUI_IMAGE:-ghcr.io/open-webui/open-webui:main}
SELF=$(cd "$(dirname "$0")" && pwd)/$(basename "$0")
T=(tmux -L "$NAME")

secrets() {
  mkdir -p -m 700 "$CONF"
  [ -f "$CONF/env" ] || (umask 077; printf 'AGENT_WEBUI_TOKEN=%s\nWEBUI_SECRET_KEY=%s\n' \
    "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" >"$CONF/env")
  set -a; . "$CONF/env"; set +a
}

case "${1:-}" in
start)
  if "${T[@]}" has-session -t =service 2>/dev/null; then echo "$NAME is already running"; exit 0; fi
  # The windows get this shell's settings by name; the secrets are read from the file inside each window.
  mapfile -t SETTINGS < <(env | grep -E '^(AGENT_WEBUI|WEBUI)_[A-Z_]+=' | grep -v -E '^(AGENT_WEBUI_TOKEN|WEBUI_SECRET_KEY)=' | sed 's/^/-e\n/')
  podman volume create --ignore "$NAME-data" >/dev/null  # the proxy reads attached files from it
  (secrets)  # create the file once here: the two windows start together and would each write their own
  # A window whose command fails stays open, with its output, until Enter.
  Q=$(printf %q "$SELF")
  "${T[@]}" new-session -d -s service -n proxy "${SETTINGS[@]}" "$Q _proxy || read -r -p '[proxy exited; Enter closes] '"
  "${T[@]}" new-window -d -t =service: -n webui "${SETTINGS[@]}" "$Q _webui || read -r -p '[webui exited; Enter closes] '"
  echo "Open WebUI: http://$WEBUI_HOST:$WEBUI_PORT   (first visit: create the admin account)"
  echo "Watch:      tmux -L $NAME attach -t service     Agents: tmux -L $NAME ls"
  ;;
stop)  # the agents' sessions stay; `tmux -L $NAME kill-server` ends them too
  "${T[@]}" kill-session -t =service 2>/dev/null || true
  podman stop "$NAME" >/dev/null 2>&1 || true
  ;;
status)
  "${T[@]}" ls 2>/dev/null || echo "no tmux sessions on socket $NAME"
  curl -s -o /dev/null -w "proxy  :$AGENT_WEBUI_PORT -> %{http_code} (401 = up)\n" "http://127.0.0.1:$AGENT_WEBUI_PORT/v1/models" || true
  curl -s -o /dev/null -w "webui  :$WEBUI_PORT -> %{http_code}\n" "http://$WEBUI_HOST:$WEBUI_PORT/health" || true
  ;;
passwd)  # set an Open WebUI account's password; the page keeps only a hash, so a lost one cannot be read
  export EMAIL=${2:?usage: $0 passwd <email>}
  read -rs -p "New password for $EMAIL: " PW; echo; read -rs -p "Again: " PW2; echo
  [ -n "$PW" ] && [ "$PW" = "$PW2" ] || { echo "empty, or the two entries differ; nothing changed" >&2; exit 1; }
  export PW  # passed by name, so the password is not in a process listing
  podman exec -e EMAIL -e PW "$NAME" python -c '
import bcrypt, os, sqlite3
db = sqlite3.connect("/app/backend/data/webui.db", timeout=10)
changed = db.execute("update auth set password = ? where email = ?", (bcrypt.hashpw(os.environ["PW"].encode(), bcrypt.gensalt()).decode(), os.environ["EMAIL"])).rowcount
db.commit()
raise SystemExit(None if changed == 1 else "no account with that e-mail; nothing changed")'
  echo "password set for $EMAIL"
  ;;
_proxy)
  secrets
  AGENT_WEBUI_UPLOADS=$(podman volume inspect "$NAME-data" --format '{{.Mountpoint}}')/uploads
  export AGENT_WEBUI_UPLOADS
  exec python3 "$(dirname "$SELF")/agent_webui_proxy.py"
  ;;
_webui)
  secrets
  export OPENAI_API_KEY=$AGENT_WEBUI_TOKEN  # passed by name, so the token is not in a process listing
  # Host network: the container reaches the proxy on 127.0.0.1 and listens on $WEBUI_HOST itself.
  # ENABLE_PERSISTENT_CONFIG=false makes these values, not the admin page, the settings at each start.
  # The *_GENERATION switches stop Open WebUI's own background prompts (titles, tags, follow-ups),
  # which would otherwise be pasted into the agent as if the person had typed them.
  # AIOHTTP_CLIENT_TIMEOUT empty: no limit on the length of an agent's turn.
  exec podman run --rm --replace --name "$NAME" --network=host -v "$NAME-data:/app/backend/data" \
    -e HOST="$WEBUI_HOST" -e PORT="$WEBUI_PORT" -e WEBUI_SECRET_KEY -e OPENAI_API_KEY \
    -e OPENAI_API_BASE_URL="http://127.0.0.1:$AGENT_WEBUI_PORT/v1" \
    -e ENABLE_PERSISTENT_CONFIG=false -e ENABLE_OLLAMA_API=false -e ENABLE_FORWARD_USER_INFO_HEADERS=true \
    -e ENABLE_TITLE_GENERATION=false -e ENABLE_TAGS_GENERATION=false -e ENABLE_FOLLOW_UP_GENERATION=false \
    -e ENABLE_AUTOCOMPLETE_GENERATION=false -e ENABLE_SEARCH_QUERY_GENERATION=false \
    -e ENABLE_RETRIEVAL_QUERY_GENERATION=false -e ENABLE_EVALUATION_ARENA_MODELS=false \
    -e AIOHTTP_CLIENT_TIMEOUT= "$IMAGE"
  ;;
*)
  echo "usage: $0 start|stop|status|passwd <email>" >&2; exit 2
  ;;
esac
