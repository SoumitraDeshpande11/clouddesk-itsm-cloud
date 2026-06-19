#!/usr/bin/env bash
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo bash scripts/install-cloudwatch-agent.sh"
  exit 1
fi

if command -v apt >/dev/null 2>&1; then
  apt update
  apt install -y wget
  wget -q https://s3.amazonaws.com/amazoncloudwatch-agent/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb -O /tmp/amazon-cloudwatch-agent.deb
  dpkg -i /tmp/amazon-cloudwatch-agent.deb
elif command -v dnf >/dev/null 2>&1; then
  dnf install -y amazon-cloudwatch-agent
else
  echo "Unsupported Linux package manager"
  exit 1
fi

cat > /opt/aws/amazon-cloudwatch-agent/bin/config.json <<'JSON'
{
  "metrics": {
    "metrics_collected": {
      "cpu": {
        "measurement": ["cpu_usage_idle", "cpu_usage_user", "cpu_usage_system"],
        "metrics_collection_interval": 60
      },
      "mem": {
        "measurement": ["mem_used_percent"],
        "metrics_collection_interval": 60
      },
      "disk": {
        "measurement": ["used_percent"],
        "resources": ["*"],
        "metrics_collection_interval": 60
      }
    }
  },
  "logs": {
    "logs_collected": {
      "files": {
        "collect_list": [
          {
            "file_path": "/var/log/nginx/access.log",
            "log_group_name": "clouddesk-nginx-access",
            "log_stream_name": "{instance_id}"
          },
          {
            "file_path": "/var/log/nginx/error.log",
            "log_group_name": "clouddesk-nginx-error",
            "log_stream_name": "{instance_id}"
          },
          {
            "file_path": "/opt/clouddesk/logs/system-health.log",
            "log_group_name": "clouddesk-system-health",
            "log_stream_name": "{instance_id}"
          }
        ]
      }
    }
  }
}
JSON

/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
  -a fetch-config \
  -m ec2 \
  -c file:/opt/aws/amazon-cloudwatch-agent/bin/config.json \
  -s

systemctl --no-pager status amazon-cloudwatch-agent
