#!/bin/bash -p
set +x  # first: no trace of the key or the account name, whatever the caller set (bash -x, SHELLOPTS, BASH_ENV)
# Download and prepare MLE-bench competitions with the owner's Kaggle token, and search what they gave for the
# account name (family plan M10, ruling R-j; Tasks 10a and 10). The one command of this line that reads the token.
# It gives the benchmark's tool the token's directory and nothing else; it reads kaggle.json itself only for the
# account name, which it keeps in this shell: never exported, never in a child's arguments, never printed or stored.
# Privileged mode (-p) ignores SHELLOPTS, BASHOPTS and BASH_ENV from the environment when run by its own name.
#
#   KAGGLE_CONFIG_DIR=<token dir> fetch.sh <slug>...
#   KAGGLE_CONFIG_DIR=<token dir> fetch.sh --search <absolute dir>...
#
# For each slug it removes ~/mle-cache/prepared/.clean-<slug>, runs `~/lh-cache/mle/venv/bin/python -I -m
# mlebench.cli prepare -c <slug> --data-dir ~/mle-cache/prepared` (the benchmark's own environment, never a program
# found on PATH), then searches ~/mle-cache/prepared/<slug> for the account name, and prints one fixed line,
# `<slug>: done`, `<slug>: rules not accepted or download failed` or `<slug>: no room` (the lower free space of the
# data directory and the token directory unreadable or under the ladder's 20 GB floor; the tool is not started), or
# the search's report in place of `done`. Only after `done` is the empty mark ~/mle-cache/prepared/.clean-<slug>
# written, which qualify.sh requires of real prepared data. --search searches each directory given (the build
# contexts, before an image is built from them) and prints `<dir>: no account name` or its report; it removes the
# empty sibling mark `<dir>.clean` before each directory's search and writes it only after `no account name`, and
# qualify.sh requires both contexts' marks with nothing under a context changed since. Exit 0 when every slug is done
# or no directory holds the name, 1 otherwise.
#
# The search runs under LC_ALL=C (the whole script does; the tool gets the caller's LC_ALL back): every file whose
# path below the searched directory or whose content holds the name, compared without regard to ASCII case (grep -r,
# which follows no link below the directory and reads no device). A searched directory that is a link is refused.
# Its report is `<label>: account name found in <n> files` and one indented line per file, its path below the
# directory with each component that holds the name replaced whole by `[account name]`, or `<label>: account name
# search failed` (a file or directory that could not be read). The label is the slug or the directory as given. A
# report drops the competition. Every search ends with the fixed line NOT_SEARCHED below.
#
# The tool runs with every KAGGLE_* variable unset but KAGGLE_CONFIG_DIR (so the client reads kaggle.json from the
# token directory and nothing else steers it), in a new session with standard input from /dev/null (no terminal
# to read or write, so the rules question gets end of file), with its working and temporary directories inside the
# token directory, no core dumps, and its standard output and error in <token dir>/fetch-<slug>.log, made afresh
# with mode 600 and never over a regular file that is there (noclobber: one put back after the removal is not
# written, the tool is not started and the slug fails). A non-regular file at the destination, or a link to one
# wherever it lies, is outside what noclobber protects: it is opened, and the tool's output goes to it.
# The pane sees only the fixed lines and the search's reports. INT, TERM or HUP stops the tool's process group with
# fetch.sh (TERM, then KILL after 3 seconds; exit 130).
#
# Refuses (exit 2, one line on stderr, nothing started): KAGGLE_CONFIG_DIR unset, empty or relative, or not the
# token directory's own path (a link anywhere in it, `.` or `..`); a token directory that is not a directory of
# mode 700 or lies inside a git repository (or git cannot tell); a kaggle.json that is not a regular file of mode
# 600 with one link (a symbolic link or a second hard link included), or does not hold exactly one "username", of
# letters, digits, `.`, `_` and `-`, or holds a backslash anywhere (a JSON escape); a tmp in the token directory that is a link; with --search, no directory or one
# that is not an absolute path to a directory or is a link; else no benchmark python, no slug, a name that is not a
# slug, or a directory at a slug's log path. The checks run inside the token directory, on the paths then used.
set -u
umask 077
ulimit -c 0
caller_lc=${LC_ALL-}
export LC_ALL=C
NOT_SEARCHED="  not searched: the inside of compressed archives, and text in encodings other than ASCII and UTF-8 (UTF-16 among them)"

refuse() { echo "fetch.sh: $1" >&2; exit 2; }

trim() { local p=$1; while [[ $p == ?*/ ]]; do p=${p%/}; done; printf '%s' "$p"; }  # <path>: no trailing slash

found=()  # the last search's files, by their paths below the searched directory
search() {  # <dir>: the files under dir whose path below it or whose content holds the name, into found; 1 if unreadable
  local root all hits path rc
  root=$(trim "$1")
  found=()
  [ ! -L "$root" ] || return 1
  mapfile -d '' -t all < <(find "$root" -mindepth 1 -print0 2>/dev/null)
  wait $! || return 1
  # The name reaches grep through a pipe (a builtin's output), never through its arguments or its environment.
  mapfile -d '' -t hits < <(grep -rilZF -f <(printf '%s\n' "$name") -- "$root" 2>/dev/null)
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

shown() {  # <path below a searched directory>: each component that holds the name replaced whole; no newline
  local part out=
  local -a parts
  IFS=/ read -r -d '' -a parts < <(printf '%s' "$1")
  for part in "${parts[@]}"; do
    [[ ${part,,} == *"$name"* ]] && part="[account name]"
    out+=${out:+/}${part//$'\n'/?}
  done
  printf '%s' "$out"
}

report() {  # <label> <dir>: the search's report on the pane; 0 (and nothing printed) when the name is not found
  local path
  search "$2" || { echo "$1: account name search failed"; return 1; }
  [ ${#found[@]} -gt 0 ] || return 0
  echo "$1: account name found in ${#found[@]} files"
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

# The account name, lower-cased; the file's text is dropped at once.
IFS= read -r -d '' json < kaggle.json
rest=${json//\"username\"/}
# No backslash: a JSON escape could spell a second "username" (username) that Python's json reads and this
# count does not see.
[[ $json != *\\* ]] && [ $(( (${#json} - ${#rest}) / 10 )) = 1 ] \
  && [[ $json =~ \"username\"[[:space:]]*:[[:space:]]*\"([A-Za-z0-9._-]+)\" ]] \
  || { unset json rest; refuse "kaggle.json does not hold exactly one account name of the expected form, or holds a backslash"; }
name=${BASH_REMATCH[1],,}
unset json rest
[[ x =~ x ]]  # BASH_REMATCH no longer holds the name
set -C  # noclobber: a log or a mark is created afresh or not at all

if [ "${1:-}" = --search ]; then
  shift
  [ $# -gt 0 ] || refuse "no directory named to search"
  for d; do
    [[ $d == /* ]] && [ -d "$d" ] && [ ! -L "$(trim "$d")" ] \
      || refuse "a directory to search is not an absolute path to a directory, or is a link"
  done
  status=0
  for d; do
    mark=$(trim "$d").clean
    rm -f -- "$mark"  # a mark from an earlier search says nothing of this one
    if ! report "$d" "$d"; then
      status=1
    elif : 2>/dev/null >"$mark"; then
      echo "$d: no account name"
    else
      echo "$d: the clean mark could not be written"; status=1
    fi
    echo "$NOT_SEARCHED"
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
status=0
for slug; do
  mark=$data/.clean-$slug
  rm -f -- "$mark"  # a mark from an earlier run says nothing of this one
  free=$(df --output=avail -B1 -- "$data" "$dir" 2>/dev/null | tail -n +2 | sort -n | head -n 1)
  if ! [[ $free =~ ^[0-9]+$ ]] || [ "$free" -lt "$floor" ]; then
    echo "$slug: no room"; status=1; continue
  fi
  log=fetch-$slug.log
  rm -f -- "$log"  # a link or an open file left in its place receives nothing
  # setsid: the tool leads its own session and process group, with no controlling terminal; $! is its pid. Standard
  # error goes to /dev/null first, so a log that cannot be created puts no shell line on the pane.
  LC_ALL=$caller_lc setsid "$python" -I -m mlebench.cli prepare -c "$slug" --data-dir "$data" \
    </dev/null 2>/dev/null >"$log" 2>&1 &
  pid=$!
  if ! wait "$pid" 2>/dev/null; then
    echo "$slug: rules not accepted or download failed"; status=1; pid=; continue
  fi
  pid=
  if ! report "$slug" "$data/$slug"; then
    status=1
  elif : 2>/dev/null >"$mark"; then
    echo "$slug: done"
  else
    echo "$slug: the clean mark could not be written"; status=1
  fi
  echo "$NOT_SEARCHED"
done
exit "$status"
