#!/bin/sh
# TennisBot Board Web Service Manager
# Install/remove/restart the board_web service on RK3576.
# Supports TUI (interactive) and CLI (command-line) modes.

set -e

SERVICE_NAME="board_web"
INIT_SCRIPT="/etc/init.d/S99${SERVICE_NAME}"
SERVICE_DIR="/userdata/board_web"
PID_FILE="/var/run/board_web.pid"
LOG_FILE="/var/log/board_web.log"
PYTHON="/userdata/python/bin/python3"
SERVER_SCRIPT="${SERVICE_DIR}/run_server.py"

RED="\033[0;31m"
GREEN="\033[0;32m"
YELLOW="\033[0;33m"
CYAN="\033[0;36m"
BOLD="\033[1m"
RESET="\033[0m"

is_running() {
    if [ -f "$PID_FILE" ]; then
        pid=$(cat "$PID_FILE" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            return 0
        fi
        rm -f "$PID_FILE"
    fi
    pgrep -f "run_server.py" >/dev/null 2>&1
}

is_installed() {
    [ -x "$INIT_SCRIPT" ]
}

get_pid() {
    if [ -f "$PID_FILE" ]; then
        pid=$(cat "$PID_FILE" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            echo "$pid"
            return 0
        fi
    fi
    pgrep -f "run_server.py" 2>/dev/null | head -1
}

get_uptime() {
    pid=$1
    if [ -z "$pid" ]; then
        echo "N/A"
        return
    fi
    start_sec=$(awk '{print $22}' /proc/$pid/stat 2>/dev/null | cut -d. -f1)
    if [ -z "$start_sec" ]; then
        echo "N/A"
        return
    fi
    boot_time=$(cat /proc/stat | grep btime | awk '{print $2}')
    now=$(date +%s)
    elapsed=$((now - boot_time - start_sec / $(getconf CLK_TCK 2>/dev/null || echo 100)))
    if [ "$elapsed" -lt 0 ]; then elapsed=0; fi
    h=$((elapsed / 3600))
    m=$(( (elapsed % 3600) / 60 ))
    s=$((elapsed % 60))
    printf "%dh%dm%ds" "$h" "$m" "$s"
}

get_port() {
    pid=$1
    if [ -z "$pid" ]; then
        echo "N/A"
        return
    fi
    ss -tlnp 2>/dev/null | grep "$pid" | awk '{print $4}' | grep -oE '[0-9]+$' | head -1
    if [ $? -ne 0 ]; then
        netstat -tlnp 2>/dev/null | grep "$pid" | awk '{print $4}' | grep -oE '[0-9]+$' | head -1
    fi
}

do_start() {
    if is_running; then
        echo "Already running (PID $(get_pid))"
        return 0
    fi
    export PATH="/userdata/python/bin:$PATH"
    export LD_LIBRARY_PATH="/userdata/python/lib:${LD_LIBRARY_PATH:-}"
    export TENNISBOT_APP_ROOT="$SERVICE_DIR"
    mkdir -p /userdata/recordings /tmp/board_web_snapshots /userdata/calibration/charuco_pairs
    nohup "$PYTHON" "$SERVER_SCRIPT" >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 1
    if is_running; then
        echo "Started (PID $(get_pid))"
        return 0
    else
        echo "Failed to start. Check $LOG_FILE"
        rm -f "$PID_FILE"
        return 1
    fi
}

do_stop() {
    if ! is_running; then
        echo "Not running"
        rm -f "$PID_FILE"
        return 0
    fi
    pid=$(get_pid)
    kill -INT "$pid" 2>/dev/null || kill "$pid" 2>/dev/null
    for i in 1 2 3 4 5; do
        if ! kill -0 "$pid" 2>/dev/null; then
            rm -f "$PID_FILE"
            echo "Stopped"
            return 0
        fi
        sleep 1
    done
    kill -9 "$pid" 2>/dev/null
    rm -f "$PID_FILE"
    echo "Force killed"
}

do_restart() {
    echo "Stopping..."
    do_stop
    sleep 1
    echo "Starting..."
    do_start
}

do_status() {
    echo ""
    echo "${BOLD}=== TennisBot Board Web Service ===${RESET}"
    echo ""

    if is_installed; then
        echo "  Installed:  ${GREEN}Yes${RESET} ($INIT_SCRIPT)"
    else
        echo "  Installed:  ${RED}No${RESET}"
    fi

    if is_running; then
        pid=$(get_pid)
        echo "  Running:    ${GREEN}Yes${RESET} (PID $pid)"
        echo "  Uptime:     $(get_uptime $pid)"
        port=$(get_port "$pid")
        echo "  Port:       ${port:-N/A}"
    else
        echo "  Running:    ${RED}No${RESET}"
    fi

    echo "  Log:        $LOG_FILE"
    echo "  Service dir: $SERVICE_DIR"
    echo ""
}

do_install() {
    if is_installed; then
        echo "Already installed ($INIT_SCRIPT)"
        return 0
    fi

    cat > "$INIT_SCRIPT" << 'INITEOF'
#!/bin/sh

SERVICE_DIR="/userdata/board_web"
PID_FILE="/var/run/board_web.pid"
LOG_FILE="/var/log/board_web.log"
PYTHON="/userdata/python/bin/python3"
SERVER_SCRIPT="${SERVICE_DIR}/run_server.py"

case "$1" in
  start)
    if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      echo "board_web already running"
      exit 0
    fi
    export PATH="/userdata/python/bin:$PATH"
    export LD_LIBRARY_PATH="/userdata/python/lib:${LD_LIBRARY_PATH:-}"
    export TENNISBOT_APP_ROOT="$SERVICE_DIR"
    mkdir -p /userdata/recordings /tmp/board_web_snapshots /userdata/calibration/charuco_pairs
    nohup "$PYTHON" "$SERVER_SCRIPT" >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    echo "board_web started"
    ;;
  stop)
    if [ -f "$PID_FILE" ]; then
      kill -INT "$(cat "$PID_FILE")" 2>/dev/null
      rm -f "$PID_FILE"
    fi
    pkill -f "run_server.py" 2>/dev/null
    echo "board_web stopped"
    ;;
  restart)
    "$0" stop
    sleep 1
    "$0" start
    ;;
  *)
    echo "Usage: $0 {start|stop|restart}"
    exit 1
    ;;
esac
INITEOF

    chmod +x "$INIT_SCRIPT"
    echo "Installed $INIT_SCRIPT"
}

do_uninstall() {
    if ! is_installed; then
        echo "Not installed"
        return 0
    fi
    if is_running; then
        echo "Stopping service..."
        do_stop
    fi
    rm -f "$INIT_SCRIPT"
    echo "Uninstalled $INIT_SCRIPT"
}

show_tui() {
    while true; do
        clear
        echo "${BOLD}${CYAN}"
        echo "  ╔══════════════════════════════════════╗"
        echo "  ║   TennisBot Board Web Service Mgr   ║"
        echo "  ╚══════════════════════════════════════╝"
        echo "${RESET}"

        if is_running; then
            echo "  Status: ${GREEN}● Running${RESET} (PID $(get_pid))"
        else
            echo "  Status: ${RED}○ Stopped${RESET}"
        fi

        if is_installed; then
            echo "  Boot:   ${GREEN}Enabled${RESET}"
        else
            echo "  Boot:   ${YELLOW}Disabled${RESET}"
        fi
        echo ""
        echo "  ${BOLD}1${RESET}) Start service"
        echo "  ${BOLD}2${RESET}) Stop service"
        echo "  ${BOLD}3${RESET}) Restart service"
        echo "  ${BOLD}4${RESET}) Install (enable boot autostart)"
        echo "  ${BOLD}5${RESET}) Uninstall (disable boot autostart)"
        echo "  ${BOLD}6${RESET}) View log (last 20 lines)"
        echo "  ${BOLD}q${RESET}) Quit"
        echo ""
        printf "  ${BOLD}Choice:${RESET} "
        read choice
        case "$choice" in
            1) echo ""; do_start; sleep 1;;
            2) echo ""; do_stop; sleep 1;;
            3) echo ""; do_restart; sleep 1;;
            4) echo ""; do_install; sleep 1;;
            5) echo ""; do_uninstall; sleep 1;;
            6) echo ""; if [ -f "$LOG_FILE" ]; then tail -20 "$LOG_FILE"; else echo "No log file"; fi; sleep 2;;
            q|Q) clear; exit 0;;
            *) echo "Invalid choice"; sleep 1;;
        esac
    done
}

usage() {
    echo "Usage: $0 {start|stop|restart|status|install|uninstall}"
    echo ""
    echo "Commands:"
    echo "  start      Start the board_web service"
    echo "  stop       Stop the board_web service"
    echo "  restart    Restart the board_web service"
    echo "  status     Show service status"
    echo "  install    Install init.d script for boot autostart"
    echo "  uninstall  Remove init.d script (disable boot autostart)"
    echo ""
    echo "Run without arguments for interactive TUI."
}

if [ $# -eq 0 ]; then
    show_tui
else
    case "$1" in
        start)     do_start;;
        stop)      do_stop;;
        restart)   do_restart;;
        status)    do_status;;
        install)   do_install;;
        uninstall) do_uninstall;;
        -h|--help) usage;;
        *)         echo "Unknown command: $1"; usage; exit 1;;
    esac
fi
