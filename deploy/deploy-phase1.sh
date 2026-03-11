#!/usr/bin/env bash
# =============================================================================
# deploy-phase1.sh — Deploy Phase 1: Governance Tagging Automation
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
PHASE_DIR="$ROOT_DIR/phase-1-governance-tagging"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log_info()    { echo -e "${BLUE}[Phase-1]${NC} $*"; }
log_success() { echo -e "${GREEN}[Phase-1]${NC} $*"; }
log_warn()    { echo -e "${YELLOW}[Phase-1]${NC} $*"; }
log_error()   { echo -e "${RED}[Phase-1]${NC} $*" >&2; }

# ── Variables ─────────────────────────────────────────────────────────────────
# These are exported by deploy.sh — set defaults here if running standalone
AWS_REGION="${AWS_REGION:-us-east-1}"
ENVIRONMENT="${ENVIRONMENT:-dev}"
PROJECT="${PROJECT:-FinOpsAutomation}"
OWNER_TEAM="${OWNER_TEAM:-DevOps}"

if [[ -z "${ACCOUNT_ID:-}" ]]; then
    ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
fi
if [[ -z "${DEPLOYMENT_BUCKET:-}" ]]; then
    DEPLOYMENT_BUCKET="finops-deployment-${ACCOUNT_ID}-${AWS_REGION}"
fi

STACK_NAME="finops-phase1-${ENVIRONMENT}"
S3_KEY="phase-1/governance_tagger.zip"

# Use the lambda folder itself as the zip output location (always writable)
ZIP_FILE="$PHASE_DIR/lambda/governance_tagger_${ENVIRONMENT}.zip"

# ── Cross-platform zip function ───────────────────────────────────────────────
# Converts Git Bash /c/Users/... paths to C:/Users/... for Python on Windows
to_native_path() {
    local p="$1"
    # If path starts with /c/ or /d/ etc — convert to Windows style
    if [[ "$p" =~ ^/([a-zA-Z])/(.*) ]]; then
        echo "${BASH_REMATCH[1]}:/${BASH_REMATCH[2]}"
    else
        echo "$p"
    fi
}

create_zip() {
    local zip_path
    local source_file
    zip_path="$(to_native_path "$1")"
    source_file="$(to_native_path "$2")"

    if command -v zip &>/dev/null; then
        zip -j "$1" "$2"
    elif command -v python3 &>/dev/null; then
        python3 -c "
import zipfile, os
src = r'$source_file'
dst = r'$zip_path'
with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
    z.write(src, os.path.basename(src))
print('Zipped via python3: ' + dst)
"
    elif command -v python &>/dev/null; then
        python -c "
import zipfile, os
src = r'$source_file'
dst = r'$zip_path'
with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
    z.write(src, os.path.basename(src))
print('Zipped via python: ' + dst)
"
    else
        log_error "Neither 'zip' nor 'python' found. Please install one of them."
        exit 1
    fi
}

log_info "Starting Phase 1 deployment..."
log_info "Stack         : $STACK_NAME"
log_info "Bucket        : $DEPLOYMENT_BUCKET"
log_info "Region        : $AWS_REGION"

# ── Step 1: Create S3 bucket if it does not exist ────────────────────────────
log_info "Checking S3 deployment bucket..."

if aws s3api head-bucket --bucket "$DEPLOYMENT_BUCKET" --region "$AWS_REGION" 2>/dev/null; then
    log_info "S3 bucket already exists: $DEPLOYMENT_BUCKET"
else
    log_info "Creating S3 bucket: $DEPLOYMENT_BUCKET"

    if [[ "$AWS_REGION" == "us-east-1" ]]; then
        aws s3api create-bucket \
            --bucket "$DEPLOYMENT_BUCKET" \
            --region "$AWS_REGION"
    else
        aws s3api create-bucket \
            --bucket "$DEPLOYMENT_BUCKET" \
            --region "$AWS_REGION" \
            --create-bucket-configuration LocationConstraint="$AWS_REGION"
    fi

    log_success "S3 bucket created: $DEPLOYMENT_BUCKET"

    # Block all public access
    log_info "Blocking public access on S3 bucket..."
    aws s3api put-public-access-block \
        --bucket "$DEPLOYMENT_BUCKET" \
        --public-access-block-configuration \
          "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"

    # Disable versioning (as required)
    log_info "Ensuring versioning is disabled..."
    aws s3api put-bucket-versioning \
        --bucket "$DEPLOYMENT_BUCKET" \
        --versioning-configuration Status=Suspended

    # Apply 7-day lifecycle policy
    log_info "Applying 7-day lifecycle delete policy..."
    aws s3api put-bucket-lifecycle-configuration \
        --bucket "$DEPLOYMENT_BUCKET" \
        --lifecycle-configuration '{
            "Rules": [
                {
                    "ID": "delete-after-7-days",
                    "Status": "Enabled",
                    "Filter": {"Prefix": ""},
                    "Expiration": {"Days": 7},
                    "NoncurrentVersionExpiration": {"NoncurrentDays": 1},
                    "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}
                }
            ]
        }'

    log_success "S3 bucket configured with 7-day lifecycle policy"
fi

# ── Step 2: Package Lambda ────────────────────────────────────────────────────
log_info "Packaging Lambda function..."
create_zip "$ZIP_FILE" "$PHASE_DIR/lambda/governance_tagger.py"
log_success "Lambda packaged: $ZIP_FILE"

# ── Step 3: Upload Lambda to S3 ───────────────────────────────────────────────
log_info "Uploading Lambda to s3://${DEPLOYMENT_BUCKET}/${S3_KEY}"
aws s3 cp "$ZIP_FILE" "s3://${DEPLOYMENT_BUCKET}/${S3_KEY}" \
    --region "$AWS_REGION"
log_success "Lambda uploaded to S3"

# ── Step 4: Deploy CloudFormation stack ───────────────────────────────────────
log_info "Deploying CloudFormation stack: $STACK_NAME"
aws cloudformation deploy \
    --template-file "$PHASE_DIR/cloudformation/template.yaml" \
    --stack-name "$STACK_NAME" \
    --region "$AWS_REGION" \
    --capabilities CAPABILITY_NAMED_IAM \
    --parameter-overrides \
        Environment="$ENVIRONMENT" \
        Project="$PROJECT" \
        OwnerTeam="$OWNER_TEAM" \
        DeploymentBucket="$DEPLOYMENT_BUCKET" \
        LambdaS3Key="$S3_KEY" \
    --no-fail-on-empty-changeset

log_success "CloudFormation stack deployed: $STACK_NAME"

# ── Step 5: Print outputs ─────────────────────────────────────────────────────
log_info "Stack outputs:"
aws cloudformation describe-stacks \
    --stack-name "$STACK_NAME" \
    --region "$AWS_REGION" \
    --query "Stacks[0].Outputs" \
    --output table 2>/dev/null || true

echo ""
log_success "Phase 1 deployment complete!"
echo ""
echo "  ✅ Lambda   : finops-governance-tagger-${ENVIRONMENT}"
echo "  ✅ Rule     : finops-governance-tagging-${ENVIRONMENT}"
echo "  ✅ IAM Role : finops-governance-tagger-role-${ENVIRONMENT}"
echo "  ✅ S3 Bucket: ${DEPLOYMENT_BUCKET}"
echo ""
echo "  Test: Create any AWS resource and check its tags after ~30 seconds."
echo "  Logs: /aws/lambda/finops-governance-tagger-${ENVIRONMENT}"
echo ""