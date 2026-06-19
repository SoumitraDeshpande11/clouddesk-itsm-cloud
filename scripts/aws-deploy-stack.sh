#!/usr/bin/env bash
set -euo pipefail

REGION="${AWS_REGION:-ap-south-1}"
STACK_NAME="${STACK_NAME:-clouddesk-itsm}"
TEMPLATE_FILE="${TEMPLATE_FILE:-aws/clouddesk-infra.yaml}"
PROJECT_NAME="${PROJECT_NAME:-CloudDesk}"

if ! command -v aws >/dev/null 2>&1; then
  echo "AWS CLI is not installed."
  exit 1
fi

if ! aws sts get-caller-identity >/dev/null 2>&1; then
  echo "AWS CLI is not authenticated. Run aws configure, aws sso login, or export AWS credentials first."
  exit 1
fi

if [ "${KEY_NAME:-}" = "" ]; then
  echo "Set KEY_NAME to an existing EC2 key pair name."
  echo "Example: KEY_NAME=clouddesk-key SSH_CIDR=YOUR.IP.ADDR/32 DB_PASSWORD='StrongPass123!' bash scripts/aws-deploy-stack.sh"
  exit 1
fi

if [ "${DB_PASSWORD:-}" = "" ]; then
  echo "Set DB_PASSWORD to a strong RDS password."
  exit 1
fi

if [ "${SSH_CIDR:-}" = "" ]; then
  echo "Set SSH_CIDR to your public IP /32, for example 203.0.113.10/32."
  exit 1
fi

aws cloudformation validate-template \
  --region "$REGION" \
  --template-body "file://$TEMPLATE_FILE" >/dev/null

aws cloudformation deploy \
  --region "$REGION" \
  --stack-name "$STACK_NAME" \
  --template-file "$TEMPLATE_FILE" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    ProjectName="$PROJECT_NAME" \
    KeyName="$KEY_NAME" \
    SSHCidr="$SSH_CIDR" \
    DBPassword="$DB_PASSWORD"

aws cloudformation describe-stacks \
  --region "$REGION" \
  --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs" \
  --output table
