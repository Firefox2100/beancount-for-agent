#!/usr/bin/env bash
# Dev instance of DSH for this plugin: its own profile (beancount-dev), its own port, detached from the shell that starts it.
# usage: scripts/dev.sh start|stop|restart|status|logs|url
# Dev runs keep their own DSH home (DSH_HOME, default ~/workspace/dsh-dev-home) and the release this package is developed
# against (DSH_DEVELOPMENT in dsh-compat.mjs, through npx), so ~/.dsh collects no dev profiles, throwaway workspaces or chats.
set -euo pipefail

profile=beancount-dev
port=38092
root=$(cd "$(dirname "$0")/.." && pwd)
state="$root/.dev"
pidfile="$state/dsh.pid"
logfile="$state/dsh.log"
mkdir -p "$state"
export DSH_HOME="${DSH_HOME:-$HOME/workspace/dsh-dev-home}"
mkdir -p "$DSH_HOME"
release=$(node --input-type=module -e "import { DSH_DEVELOPMENT } from '$root/scripts/dsh-compat.mjs'; process.stdout.write(DSH_DEVELOPMENT)")

running() { [[ -f $pidfile ]] && kill -0 "$(cat "$pidfile")" 2>/dev/null; }

case "${1:-status}" in
  start)
    if running; then echo "already running (pid $(cat "$pidfile")) at http://127.0.0.1:$port"; exit 0; fi
    if ss -ltn "sport = :$port" | grep -q LISTEN; then echo "port $port is taken by another process; not starting" >&2; exit 1; fi
    mkdir -p "$state/workspace"; cd "$state/workspace"
    setsid nohup npx --yes "@deepseek-ai/dsh@$release" --profile "$profile" --no-open --host 127.0.0.1 --port "$port" >>"$logfile" 2>&1 < /dev/null &
    echo $! >"$pidfile"
    echo "started pid $! (dsh $release, home $DSH_HOME); log: $logfile ; url: http://127.0.0.1:$port"
    ;;
  stop)
    if running; then kill "$(cat "$pidfile")"; echo "stopped pid $(cat "$pidfile")"; else echo "not running"; fi
    rm -f "$pidfile"
    ;;
  restart) "$0" stop; sleep 1; "$0" start ;;
  status)
    if running; then echo "running pid $(cat "$pidfile") at http://127.0.0.1:$port"; else echo "not running"; fi
    ;;
  logs) tail -n "${2:-100}" -f "$logfile" ;;
  url) echo "http://127.0.0.1:$port" ;;
  *) echo "usage: $0 start|stop|restart|status|logs|url" >&2; exit 2 ;;
esac
