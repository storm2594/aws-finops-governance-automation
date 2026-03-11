# Phase 2 — Resource Update Tracking

## What It Does

Every time any supported AWS resource is **modified**, a Lambda function fires
and updates the `UpdatedBy` and `UpdatedOn` tags on that resource automatically.

## Tags Updated

| Tag | Example | Source |
|-----|---------|--------|
| `UpdatedBy` | `premkumar` | CloudTrail `userIdentity` |
| `UpdatedOn` | `2026-03-12` | Lambda execution time (UTC) |

These two tags are added on top of the Phase 1 governance tags — they do not
overwrite `CreatedBy` or `CreatedOn`.

## Architecture

```
User Modifies Resource
        │
        ▼
   CloudTrail API Log
        │
        ▼
   EventBridge Rule
   (filters 80+ modify events)
        │
        ▼
   Lambda Function
   (update_tracker.py)
        │
        ▼
   UpdatedBy / UpdatedOn
   Tags Updated ✅
```

## Tracked Modify Events (sample)

| Service | Events Tracked |
|---------|---------------|
| EC2 | Start, Stop, Reboot, Terminate, ModifyAttribute, ModifyVolume, SG changes, VPC/Subnet/Transit Gateway modifications |
| S3 | PutBucketPolicy, Versioning, Encryption, ACL, CORS, Logging, Notification, Replication, Lifecycle, PublicAccessBlock |
| RDS | Modify, Reboot, Start, Stop (instances and clusters) |
| DynamoDB | UpdateTable, TTL, GlobalTable, ContinuousBackups |
| Lambda | UpdateFunctionCode, UpdateFunctionConfiguration, URL config, Concurrency |
| ECS/EKS | UpdateCluster, UpdateService, UpdateNodegroup |
| ... | 35+ services total |

## Deployment

```bash
cd deploy
chmod +x *.sh
./deploy.sh phase-2
```

## Testing

```bash
# Stop an EC2 instance
aws ec2 stop-instances --instance-ids <instance-id>

# Wait ~30 seconds, then check tags
aws ec2 describe-tags \
    --filters "Name=resource-id,Values=<instance-id>" \
    --query "Tags[?Key=='UpdatedBy' || Key=='UpdatedOn']"
```

## How Phase 1 and Phase 2 Work Together

After both phases are deployed, any EC2 instance will show:

```
CreatedBy   = premkumar      ← set by Phase 1 at creation
CreatedOn   = 2026-03-10     ← set by Phase 1 at creation
Environment = dev            ← set by Phase 1 at creation
Project     = FinOpsAutomation
OwnerTeam   = DevOps

UpdatedBy   = premkumar      ← updated by Phase 2 on every change
UpdatedOn   = 2026-03-12     ← updated by Phase 2 on every change
```

## Monitoring & Logs

```
/aws/lambda/finops-update-tracker-dev
```

## Cleanup

```bash
aws cloudformation delete-stack \
    --stack-name finops-phase2-dev \
    --region us-east-1
```
