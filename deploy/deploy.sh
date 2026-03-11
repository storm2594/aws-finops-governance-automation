#!/usr/bin/env bash
# =============================================================================
# deploy.sh — Master Deployment Script
# AWS FinOps Governance & Cost Attribution Automation
#
# Usage:
#   ./deploy.sh phase-1
#   ./deploy.sh phase-2
#   ./deploy.sh all
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Colours ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log_info()    { echo -e "${BLUE}[INFO]${NC}    $*"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $*"; }
log_warn()    { echo -e "${YELLOW}[WARN]${NC}    $*"; }
log_error()   { echo -e "${RED}[ERROR]${NC}   $*" >&2; }

# ── Hardcoded defaults ────────────────────────────────────────────────────────
export AWS_REGION="${AWS_REGION:-us-east-1}"
export ENVIRONMENT="${ENVIRONMENT:-dev}"
export PROJECT="${PROJECT:-FinOpsAutomation}"
export OWNER_TEAM="${OWNER_TEAM:-DevOps}"

# ── Validate AWS CLI ──────────────────────────────────────────────────────────
if ! command -v aws &>/dev/null; then
    log_error "AWS CLI is not installed. Please install it first."
    exit 1
fi

# ── Resolve AWS Account ID and generate unique S3 bucket name ─────────────────
log_info "Resolving AWS identity..."
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export DEPLOYMENT_BUCKET="finops-deployment-${ACCOUNT_ID}-${AWS_REGION}"
log_info "Account ID     : $ACCOUNT_ID"
log_info "Deployment bucket: $DEPLOYMENT_BUCKET"

# ── Main ──────────────────────────────────────────────────────────────────────
PHASE="${1:-}"

if [[ -z "$PHASE" ]]; then
    log_error "No phase specified."
    echo ""
    echo "Usage: $0 <phase-1|phase-2|all>"
    exit 1
fi

echo ""
echo "=========================================================="
echo "  AWS FinOps Governance & Cost Attribution Automation"
echo "  Target   : $PHASE"
echo "  Account  : $ACCOUNT_ID"
echo "  Region   : $AWS_REGION"
echo "  Env      : $ENVIRONMENT"
echo "  Bucket   : $DEPLOYMENT_BUCKET"
echo "=========================================================="
echo ""

case "$PHASE" in
    phase-1)
        bash "$SCRIPT_DIR/deploy-phase1.sh"
        ;;
    phase-2)
        bash "$SCRIPT_DIR/deploy-phase2.sh"
        ;;
    all)
        bash "$SCRIPT_DIR/deploy-phase1.sh"
        bash "$SCRIPT_DIR/deploy-phase2.sh"
        ;;
    *)
        log_error "Unknown phase: $PHASE"
        echo "Valid options: phase-1, phase-2, all"
        exit 1
        ;;
esac

log_success "Deployment of [$PHASE] completed successfully!"
