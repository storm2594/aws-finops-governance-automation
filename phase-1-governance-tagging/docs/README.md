# Phase 1 — Governance Tagging Automation

## What It Does

Every time any supported AWS resource is **created**, a Lambda function fires
within seconds and automatically applies governance metadata tags to it.
Zero manual effort required.

## Tags Applied

| Tag | Example | Source |
|-----|---------|--------|
| `CreatedBy` | `premkumar` | CloudTrail `userIdentity` |
| `CreatedOn` | `2026-03-11` | Lambda execution time (UTC) |
| `Environment` | `dev` | Lambda environment variable |
| `Project` | `FinOpsAutomation` | Lambda environment variable |
| `OwnerTeam` | `DevOps` | Lambda environment variable |

## Architecture

```
User Creates Resource
        │
        ▼
   CloudTrail API Log
        │
        ▼
   EventBridge Rule
   (filters 60+ create events)
        │
        ▼
   Lambda Function
   (governance_tagger.py)
        │
        ├── EC2 → ec2:CreateTags
        ├── S3  → s3:PutBucketTagging
        ├── RDS → rds:AddTagsToResource
        └── ... (35+ services)
        │
        ▼
   Tags on Resource ✅
```

## Supported Services (60+ resource types)

| Category | Services |
|----------|---------|
| **Compute** | EC2 Instance, Volume, AMI, Snapshot, Security Group, VPC, Subnet, Internet Gateway, Route Table, ENI, NAT Gateway, VPC Endpoint, Transit Gateway, Elastic IP, Key Pair, Launch Template, Fleet, Capacity Reservation |
| **Containers** | ECS Cluster, Service, Task Definition; EKS Cluster, Node Group, Fargate Profile; ECR Repository |
| **Serverless** | Lambda Function |
| **Storage** | S3 Bucket, EFS Filesystem, FSx Filesystem |
| **Database** | RDS Instance & Cluster & Snapshots, DynamoDB Table, ElastiCache Cluster & Replication Group, Redshift Cluster, DocumentDB Cluster, Neptune Cluster |
| **Networking** | ALB/NLB/ELB, Target Group, CloudFront Distribution, Route53 Hosted Zone, API Gateway REST/HTTP |
| **Messaging** | SQS Queue, SNS Topic, Kinesis Stream, Firehose Delivery Stream, MSK Cluster, EventBridge Bus & Rule |
| **Security** | KMS Key, Secrets Manager Secret, WAF WebACL, IP Set, Rule Group |
| **DevOps** | CodeBuild Project, CodePipeline |
| **Analytics** | Glue Database/Table/Job/Crawler, Athena Workgroup, OpenSearch Domain, EMR Cluster |
| **ML** | SageMaker Notebook, Endpoint, Model, Training Job, Domain |
| **Management** | CloudFormation Stack, SSM Parameter, Batch Compute/Queue/Job Definition, Step Functions State Machine, AppSync GraphQL API, AWS Backup Plan & Vault |
| **IAM** | Role, User, Policy |

## Deployment

```bash
cd deploy
chmod +x *.sh
./deploy.sh phase-1
```

The script will automatically:
1. Fetch your AWS Account ID
2. Create a globally unique S3 bucket (`finops-deployment-{account-id}-{region}`)
3. Configure S3: no versioning, 7-day delete lifecycle
4. Package and upload the Lambda zip
5. Deploy the CloudFormation stack

## Testing

Create a test S3 bucket:
```bash
aws s3 mb s3://my-test-bucket-finops-verify-$(date +%s) --region us-east-1
```

Wait 20–30 seconds, then check tags:
```bash
aws s3api get-bucket-tagging --bucket <your-bucket-name>
```

Expected output:
```json
{
    "TagSet": [
        {"Key": "CreatedBy",   "Value": "premkumar"},
        {"Key": "CreatedOn",   "Value": "2026-03-11"},
        {"Key": "Environment", "Value": "dev"},
        {"Key": "Project",     "Value": "FinOpsAutomation"},
        {"Key": "OwnerTeam",   "Value": "DevOps"}
    ]
}
```

## Monitoring & Logs

CloudWatch Log Group:
```
/aws/lambda/finops-governance-tagger-dev
```

## Cleanup

```bash
aws cloudformation delete-stack \
    --stack-name finops-phase1-dev \
    --region us-east-1
```
