#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ -d "$REPO_DIR/app" ] && [ -d "$REPO_DIR/database" ]; then
  DEFAULT_HOME="$REPO_DIR"
else
  DEFAULT_HOME="/opt/clouddesk"
fi

APP_DIR="${CLOUDDESK_HOME:-$DEFAULT_HOME}"
DB_PATH="${CLOUDDESK_DB:-$APP_DIR/data/clouddesk.sqlite3}"
BACKUP_DIR="$APP_DIR/backups"
DATE="$(date +%F_%H-%M-%S)"
S3_BUCKET="${CLOUDDESK_BACKUP_BUCKET:-}"
DB_ENGINE="${CLOUDDESK_DB_ENGINE:-sqlite}"

mkdir -p "$BACKUP_DIR"

if [ "$DB_ENGINE" = "mysql" ]; then
  if ! command -v mysqldump >/dev/null 2>&1; then
    echo "mysqldump is required for CLOUDDESK_DB_ENGINE=mysql"
    exit 1
  fi
  BACKUP_FILE="$BACKUP_DIR/clouddesk_mysql_$DATE.sql"
  MYSQL_PWD="${CLOUDDESK_MYSQL_PASSWORD:-appStrongPassword}" mysqldump \
    -h "${CLOUDDESK_MYSQL_HOST:-127.0.0.1}" \
    -P "${CLOUDDESK_MYSQL_PORT:-3306}" \
    -u "${CLOUDDESK_MYSQL_USER:-clouddesk_app}" \
    "${CLOUDDESK_MYSQL_DATABASE:-clouddesk_itsm}" > "$BACKUP_FILE"
else
  if [ ! -f "$DB_PATH" ]; then
    echo "Database not found at $DB_PATH"
    exit 1
  fi
  BACKUP_FILE="$BACKUP_DIR/clouddesk_sqlite_$DATE.db"
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "$DB_PATH" ".backup '$BACKUP_FILE'"
  else
    cp "$DB_PATH" "$BACKUP_FILE"
  fi
fi
gzip "$BACKUP_FILE"

echo "Created backup: $BACKUP_FILE.gz"

if [ -n "$S3_BUCKET" ] && command -v aws >/dev/null 2>&1; then
  aws s3 cp "$BACKUP_FILE.gz" "$S3_BUCKET/db/"
  echo "Uploaded backup to $S3_BUCKET/db/"
fi

find "$BACKUP_DIR" -type f \( -name "clouddesk_sqlite_*.db.gz" -o -name "clouddesk_mysql_*.sql.gz" \) -mtime +7 -delete
