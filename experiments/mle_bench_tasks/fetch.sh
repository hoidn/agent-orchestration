#!/usr/bin/env bash
# Download and prepare MLE-bench competitions with the owner's Kaggle token, and search what they gave for the
# account name (family plan M10, ruling R-j; Tasks 10a and 10). The one command of this line that reads the token.
# It gives the benchmark's tool the token's directory and nothing else; it reads kaggle.json itself only for the
# account name, which it keeps in this shell: never exported, never in a child's arguments, never printed or stored.
#
#   KAGGLE_CONFIG_DIR=<token dir> fetch.sh <slug>...
#   KAGGLE_CONFIG_DIR=<token dir> fetch.sh --search <absolute dir>...
#
# For each slug it runs `~/lh-cache/mle/venv/bin/python -I -m mlebench.cli prepare -c <slug> --data-dir
# ~/mle-cache/prepared` (the benchmark's own environment, never a program found on PATH), then searches
# ~/mle-cache/prepared/<slug> for the account name, and prints one fixed line, `<slug>: done`, `<slug>: rules not
# accepted or download failed` or `<slug>: no room` (the lower free space of the data directory and the token
# directory unreadable or under the ladder's 20 GB floor; the tool is not started), or the search's report in place
# of `done`. --search searches each directory given (the build contexts, before an image is built from them) and
# prints `<dir>: no account name` or its report. Exit 0 when every slug is done or no directory holds the name, 1
# otherwise.
#
# The search: every file whose path below the searched directory or whose content holds the name, compared without
# regard to case (ASCII; grep -r, which follows no link below the directory and reads no device). Its report is
# `<label>: account name found in <n> files` and one indented line per file, its path below the directory, or
# `<label>: account name search failed` (a file or directory that could not be read). A report drops the
# competition. Every printed label and path has each occurrence of the name replaced by `[account name]`. Not
# searched: the inside of a compressed archive (the benchmark unpacks the download into raw/, which is searched).
#
# The tool runs with every KAGGLE_* variable unset but KAGGLE_CONFIG_DIR (so the client reads kaggle.json from the
# token directory and nothing else steers it), in a new session with standard input from /dev/null (no terminal
# to read or write, so the rules question gets end of file), with its working and temporary directories inside the
# token directory, no core dumps, and its standard output and error in <token dir>/fetch-<slug>.log, made afresh
# with mode 600 and never over a file that is there (noclobber: one put back after the removal is not written, the
# tool is not started and the slug fails). The pane sees only the fixed lines and the search's reports. INT, TERM
# or HUP stops the tool's process group with fetch.sh (TERM, then KILL after 3 seconds; exit 130).
#
# Refuses (exit 2, one line on stderr, nothing started): KAGGLE_CONFIG_DIR unset, empty or relative, or not the
# token directory's own path (a link anywhere in it, `.` or `..`); a token directory that is not a directory of
# mode 700 or lies inside a git repository (or git cannot tell); a kaggle.json that is not a regular file of mode
# 600 with one link (a symbolic link or a second hard link included), or holds no "username" of letters, digits,
# `.`, `_` and `-`; a tmp in the token directory that is a link; with --search, no directory or one that is not an
# absolute path to a directory; else no benchmark python, no slug, a name that is not a slug, or a directory at a
# slug's log path. The checks run inside the token directory, on the paths then used.
set -u
umask 077
ulimit -c 0

refuse() { echo "fetch.sh: $1" >&2; exit 2; }

found=()  # the last search's files, by their paths below the searched directory
search() {  # <dir>: the files under dir whose path below it or whose content holds the name, into found; 1 if unreadable
  local root=${1%/} all hits path rc
  found=()
  mapfile -d '' -t all < <(find "$root" -mindepth 1 -print0 2>/dev/null)
  wait $! || return 1
  # The name reaches grep through a pipe (a builtin's output), never through its arguments or its environment.
  mapfile -d '' -t hits < <(LC_ALL=C grep -rilZF -f <(printf '%s\n' "$name") -- "$root" 2>/dev/null)
  wait $!; rc=$?
  [ $rc -le 1 ] || return 1
  for path in "${all[@]}"; do
    path=${path#"$root"/}
    [[ ${path,,} != *"$name"* ]] || hits+=("$root/$path")
  done
  local -A seen=()
  for path in "${hits[@]}"; do seen[${path#"$root"/}]=1; done
  found=("${!seen[@]}")
}

shown() { local s=${1//$glob/[account name]}; printf '%s' "${s//$'\n'/?}"; }  # <text>: the name replaced

report() {  # <label> <dir>: the search's report on the pane; 0 (and nothing printed) when the name is not found
  local path
  search "$2" || { echo "$(shown "$1"): account name search failed"; return 1; }
  [ ${#found[@]} -gt 0 ] || return 0
  echo "$(shown "$1"): account name found in ${#found[@]} files"
  for path in "${found[@]}"; do echo "  $(shown "$path")"; done
  return 1
}

dir=${KAGGLE_CONFIG_DIR:-}
dir=${dir%/}
[[ $dir == /* ]] || refuse "KAGGLE_CONFIG_DIR is not set to an absolute path"
cd -P -- "$dir" 2>/dev/null || refuse "cannot enter the token directory"
[ "$(pwd -P)" = "$dir" ] || refuse "KAGGLE_CONFIG_DIR is not the token directory's own path (a link, . or ..)"
[ "$(stat -c '%a %F' -- .)" = "700 directory" ] || refuse "the token directory is not a directory of mode 700"
[ "$(stat -c '%a %F %h' -- kaggle.json 2>/dev/null)" = "600 regular file 1" ] \
  || refuse "kaggle.json is not a regular file of mode 600 with one link"
git rev-parse >/dev/null 2>&1; [ $? -eq 128 ] || refuse "the token directory is inside a git repository, or git cannot tell"
[ ! -L tmp ] || refuse "tmp in the token directory is a link"

# The account name, lower-cased, and a case-blind pattern of it for shown(); the file's text is dropped at once.
IFS= read -r -d '' json < kaggle.json
[[ $json =~ \"username\"[[:space:]]*:[[:space:]]*\"([A-Za-z0-9._-]+)\" ]] \
  || { unset json; refuse "kaggle.json holds no account name of the expected form"; }
name=${BASH_REMATCH[1],,}
unset json
[[ x =~ x ]]  # BASH_REMATCH no longer holds the name
glob=
for ((i = 0; i < ${#name}; i++)); do c=${name:i:1}; glob+="[$c${c^^}]"; done

if [ "${1:-}" = --search ]; then
  shift
  [ $# -gt 0 ] || refuse "no directory named to search"
  for d; do [[ $d == /* ]] && [ -d "$d" ] || refuse "a directory to search is not an absolute path to a directory"; done
  status=0
  for d; do
    if report "$d" "$d"; then echo "$(shown "$d"): no account name"; else status=1; fi
  done
  exit "$status"
fi

python=$HOME/lh-cache/mle/venv/bin/python
[ -f "$python" ] && [ -x "$python" ] || refuse "the benchmark's python (~/lh-cache/mle/venv/bin/python) is missing"
[ $# -gt 0 ] || refuse "no competition named"
for slug; do
  [[ $slug =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || refuse "a name that is not a competition slug"
  [ ! -d "fetch-$slug.log" ] || [ -L "fetch-$slug.log" ] || refuse "a directory stands at a log path in the token directory"
done

data=$HOME/mle-cache/prepared
mkdir -p -- "$data" tmp 2>/dev/null || refuse "cannot create the data or temporary directory"
unset "${!KAGGLE_@}"
export KAGGLE_CONFIG_DIR=$dir TMPDIR=$dir/tmp

floor=20000000000  # the ladder's free-disk floor, 20 GB (family plan M9)
pid=
stop() {
  if [ -n "$pid" ]; then
    kill -TERM -- "-$pid" 2>/dev/null
    sleep 3
    kill -KILL -- "-$pid" 2>/dev/null
  fi
  exit 130
}
trap stop INT TERM HUP
set -C  # noclobber: the log is created afresh or not at all
status=0
for slug; do
  free=$(df --output=avail -B1 -- "$data" "$dir" 2>/dev/null | tail -n +2 | sort -n | head -n 1)
  if ! [[ $free =~ ^[0-9]+$ ]] || [ "$free" -lt "$floor" ]; then
    echo "$slug: no room"; status=1; continue
  fi
  log=fetch-$slug.log
  rm -f -- "$log"  # a link or an open file left in its place receives nothing
  # setsid: the tool leads its own session and process group, with no controlling terminal; $! is its pid. Standard
  # error goes to /dev/null first, so a log that cannot be created puts no shell line on the pane.
  setsid "$python" -I -m mlebench.cli prepare -c "$slug" --data-dir "$data" </dev/null 2>/dev/null >"$log" 2>&1 &
  pid=$!
  if ! wait "$pid" 2>/dev/null; then
    echo "$slug: rules not accepted or download failed"; status=1
  elif report "$slug" "$data/$slug"; then
    echo "$slug: done"
  else
    status=1
  fi
  pid=
done
exit "$status"
