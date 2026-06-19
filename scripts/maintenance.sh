#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${CLOUDDESK_HOME:-/opt/clouddesk}"
LOG_DIR="$APP_DIR/logs"
LOG_FILE="$LOG_DIR/system-health.log"

mkdir -p "$LOG_DIR"

{
  echo "===== $(date '+%F %T') ====="
  uptime || true
  if command -v free >/dev/null 2>&1; then
    free -h
  elif command -v vm_stat >/dev/null 2>&1; then
    vm_stat
  fi
  df -h / || true
  systemctl is-active clouddesk 2>/dev/null || true
  systemctl is-active nginx 2>/dev/null || true
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' 2>/dev/null || true
  curl -fsS http://127.0.0.1:${CLOUDDESK_PORT:-8080}/health || true
  echo
} >> "$LOG_FILE"

tail -n 20 "$LOG_FILE"
