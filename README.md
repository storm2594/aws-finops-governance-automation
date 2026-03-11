# AWS FinOps Governance & Cost Attribution Automation

Automated AWS governance tagging and cost attribution platform built entirely
on serverless AWS services. No EC2, no idle costs, no manual tagging.

---

## What This Does

Every time an AWS resource is **created** or **modified**, a Lambda function
automatically applies governance metadata tags to it. Later (Phase 3), a daily
job will attach actual cost data to each resource.

### Tags You Will See on Every Resource

| Tag | Example | Applied By |
|-----|---------|------------|
| `CreatedBy` | `premkumar` | Phase 1 |
| `CreatedOn` | `2026-03-11` | Phase 1 |
| `Environment` | `dev` | Phase 1 |
| `Project` | `FinOpsAutomation` | Phase 1 |
| `OwnerTeam` | `DevOps` | Phase 1 |
| `UpdatedBy` | `premkumar` | Phase 2 |
| `UpdatedOn` | `2026-03-12` | Phase 2 |
| `CostYesterday` | `3.20` | Phase 3 (coming later) |
| `CostMonthToDate` | `5.60` | Phase 3 (coming later) |
| `CostLastUpdated` | `2026-03-12` | Phase 3 (coming later) |

---

## Phases

| Phase | Status | Description |
|-------|--------|-------------|
| [Phase 1](./phase-1-governance-tagging/docs/README.md) | ✅ Ready | Auto-tag resources at creation |
| [Phase 2](./phase-2-update-tracking/docs/README.md) | ✅ Ready | Update tags when resources are modified |
| Phase 3 | 🔜 Pending CUR setup | Daily cost attribution via Athena |

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                     Phase 1 & 2                         │
│                                                         │
│  Resource Created/Modified                              │
│          │                                              │
│          ▼                                              │
│     CloudTrail  ──►  EventBridge  ──►  Lambda           │
│                                          │              │
│                                          ▼              │
│                                   Tags Applied          │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│                     Phase 3 (later)                     │
│                                                         │
│  CUR ──► S3 ──► Athena ──► Lambda ──► Cost Tags         │
└─────────────────────────────────────────────────────────┘
```

---

## Supported AWS Services

### Phase 1 — Creation Events (30+ services)

| Category | Services |
|----------|---------|
| Compute | EC2, Lambda, ECS, EKS, Batch, Lightsail |
| Storage | S3, EBS, EFS, FSx, Glacier |
| Database | RDS, DynamoDB, ElastiCache, Redshift, DocumentDB, Neptune, Keyspaces |
| Networking | VPC, Subnet, Security Group, ELB/ALB/NLB, CloudFront, Route53, API Gateway |
| Messaging | SQS, SNS, EventBridge, Kinesis, MSK |
| Security | KMS, Secrets Manager, WAF, Shield |
| DevOps | CodeBuild, CodePipeline, CodeDeploy |
| Analytics | Glue, Athena, EMR, OpenSearch |
| ML | SageMaker |
| Management | CloudFormation, Systems Manager |

### Phase 2 — Modification Events
Same services — tracks updates to existing resources.

---

## Repository Structure

```
aws-finops-governance-automation/
├── README.md
│
├── phase-1-governance-tagging/
│   ├── lambda/
│   │   └── governance_tagger.py       # Lambda function code
│   ├── cloudformation/
│   │   └── template.yaml              # Infrastructure as Code
│   └── docs/
│       └── README.md                  # Phase 1 documentation
│
├── phase-2-update-tracking/
│   ├── lambda/
│   │   └── update_tracker.py          # Lambda function code
│   ├── cloudformation/
│   │   └── template.yaml              # Infrastructure as Code
│   └── docs/
│       └── README.md                  # Phase 2 documentation
│
└── deploy/
    ├── deploy.sh                      # Master deployment script
    ├── deploy-phase1.sh               # Phase 1 deployer
    └── deploy-phase2.sh               # Phase 2 deployer
```

---

## Quick Start

### Prerequisites

- AWS CLI installed and configured (`aws configure`)
- Admin-level IAM permissions
- Bash shell (Linux / macOS / WSL)

### Deploy Phase 1

```bash
cd deploy
chmod +x *.sh
./deploy.sh phase-1
```

### Deploy Phase 2

```bash
./deploy.sh phase-2
```

### Deploy Both at Once

```bash
./deploy.sh all
```

The scripts will automatically:
1. Create a globally unique S3 bucket using your AWS Account ID
2. Package and upload Lambda functions
3. Deploy CloudFormation stacks
4. Print all created resource ARNs

---

## Configuration

Default tag values hardcoded in deploy scripts:

| Variable | Default |
|----------|---------|
| `ENVIRONMENT` | `dev` |
| `PROJECT` | `FinOpsAutomation` |
| `OWNER_TEAM` | `DevOps` |
| `AWS_REGION` | `us-east-1` |

To override for a specific deployment:

```bash
ENVIRONMENT=prod PROJECT=MyApp ./deploy.sh phase-1
```

---

## Branching Strategy

```
main
├── phase-1   (merged) ── Governance Tagging
├── phase-2   (merged) ── Update Tracking
└── phase-3   (coming)  ── Cost Attribution
```

---

## Phase 3 Prerequisites (when ready)

Before starting Phase 3 you must:

1. Go to AWS Billing Console → Cost & Usage Reports
2. Create a new report with:
   - Resource IDs enabled
   - Hourly granularity
   - Parquet format
   - Athena integration enabled
3. Wait 24 hours for first data delivery
4. Come back and run `./deploy.sh phase-3`
