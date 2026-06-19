#!/usr/bin/env bash
set -euo pipefail

REGION="${AWS_REGION:-ap-south-1}"
STACK_NAME="${STACK_NAME:-clouddesk-itsm}"

if ! command -v aws >/dev/null 2>&1; then
  echo "AWS CLI is not installed."
  exit 1
fi

aws cloudformation delete-stack \
  --region "$REGION" \
  --stack-name "$STACK_NAME"

echo "Delete requested for $STACK_NAME in $REGION."
echo "Check CloudFormation until DELETE_COMPLETE. RDS may create a final snapshot because the template protects data with Snapshot policy."
