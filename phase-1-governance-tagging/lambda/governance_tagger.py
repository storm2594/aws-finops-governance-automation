"""
Phase 1 - Governance Tagging Lambda
=====================================
Triggered by EventBridge when a new AWS resource is created via CloudTrail.
Automatically applies governance metadata tags to the newly created resource.

Tags Applied:
    CreatedBy   - IAM user or role that created the resource
    CreatedOn   - Date of creation (YYYY-MM-DD)
    Environment - Deployment environment (dev / staging / prod)
    Project     - Project name
    OwnerTeam   - Team responsible for this resource

Supported Services:
    Compute     : EC2, Lambda, ECS, EKS, Batch
    Storage     : S3, EFS, FSx
    Database    : RDS, DynamoDB, ElastiCache, Redshift, DocumentDB, Neptune
    Networking  : VPC, Subnet, Security Group, ELB, ALB, NLB, CloudFront,
                  Route53, API Gateway
    Messaging   : SQS, SNS, EventBridge Bus, Kinesis, MSK
    Security    : KMS, Secrets Manager, WAF
    DevOps      : CodeBuild, CodePipeline
    Analytics   : Glue, Athena Workgroup, EMR, OpenSearch
    ML          : SageMaker
    Management  : CloudFormation, SSM Parameter
"""

import json
import os
import boto3
from datetime import datetime, timezone
from botocore.exceptions import ClientError

# ---------------------------------------------------------------------------
# Environment variables — set via CloudFormation
# ---------------------------------------------------------------------------
ENVIRONMENT = os.environ.get("ENVIRONMENT", "dev")
PROJECT     = os.environ.get("PROJECT", "FinOpsAutomation")
OWNER_TEAM  = os.environ.get("OWNER_TEAM", "DevOps")
AWS_REGION  = os.environ.get("AWS_REGION", "us-east-1")


# ---------------------------------------------------------------------------
# CloudTrail eventName → internal handler key
# ---------------------------------------------------------------------------
EVENT_HANDLER_MAP = {

    # ── EC2 ─────────────────────────────────────────────────────────────────
    "RunInstances":              "ec2_instance",
    "CreateVolume":              "ec2_volume",
    "CreateSecurityGroup":       "ec2_security_group",
    "CreateVpc":                 "ec2_vpc",
    "CreateSubnet":              "ec2_subnet",
    "CreateInternetGateway":     "ec2_internet_gateway",
    "CreateRouteTable":          "ec2_route_table",
    "CreateNetworkInterface":    "ec2_network_interface",
    "CreateNatGateway":          "ec2_nat_gateway",
    "CreateVpcEndpoint":         "ec2_vpc_endpoint",
    "CreateTransitGateway":      "ec2_transit_gateway",
    "AllocateAddress":           "ec2_elastic_ip",
    "CreateImage":               "ec2_ami",
    "CreateSnapshot":            "ec2_snapshot",
    "CreateKeyPair":             "ec2_key_pair",
    "CreatePlacementGroup":      "ec2_placement_group",
    "CreateLaunchTemplate":      "ec2_launch_template",
    "CreateFleet":               "ec2_fleet",
    "CreateCapacityReservation": "ec2_capacity_reservation",

    # ── S3 ───────────────────────────────────────────────────────────────────
    "CreateBucket":              "s3_bucket",

    # ── RDS ──────────────────────────────────────────────────────────────────
    "CreateDBInstance":          "rds_db_instance",
    "CreateDBCluster":           "rds_db_cluster",
    "CreateDBSubnetGroup":       "rds_subnet_group",
    "CreateDBParameterGroup":    "rds_parameter_group",
    "CreateDBSnapshot":          "rds_db_snapshot",
    "CreateDBClusterSnapshot":   "rds_cluster_snapshot",

    # ── DynamoDB ─────────────────────────────────────────────────────────────
    "CreateTable":               "dynamodb_table",
    "CreateBackup":              "dynamodb_backup",

    # ── Lambda ───────────────────────────────────────────────────────────────
    "CreateFunction20150331":    "lambda_function",
    "CreateEventSourceMapping":  "lambda_event_source",

    # ── ECS ──────────────────────────────────────────────────────────────────
    "CreateCluster":             "ecs_cluster",
    "CreateService":             "ecs_service",
    "RegisterTaskDefinition":    "ecs_task_definition",

    # ── EKS ──────────────────────────────────────────────────────────────────
    "CreateCluster":             "eks_cluster",
    "CreateNodegroup":           "eks_nodegroup",
    "CreateFargateProfile":      "eks_fargate_profile",

    # ── ElastiCache ──────────────────────────────────────────────────────────
    "CreateCacheCluster":        "elasticache_cluster",
    "CreateReplicationGroup":    "elasticache_replication_group",
    "CreateCacheSubnetGroup":    "elasticache_subnet_group",

    # ── Redshift ─────────────────────────────────────────────────────────────
    "CreateCluster":             "redshift_cluster",
    "CreateClusterSubnetGroup":  "redshift_subnet_group",
    "CreateClusterSnapshot":     "redshift_snapshot",

    # ── ELB / ALB / NLB ──────────────────────────────────────────────────────
    "CreateLoadBalancer":        "elbv2_load_balancer",
    "CreateTargetGroup":         "elbv2_target_group",

    # ── CloudFront ───────────────────────────────────────────────────────────
    "CreateDistribution":        "cloudfront_distribution",
    "CreateDistributionWithTags":"cloudfront_distribution",

    # ── Route 53 ─────────────────────────────────────────────────────────────
    "CreateHostedZone":          "route53_hosted_zone",

    # ── API Gateway ──────────────────────────────────────────────────────────
    "CreateRestApi":             "apigateway_rest_api",
    "CreateApi":                 "apigatewayv2_api",
    "CreateStage":               "apigateway_stage",

    # ── SQS ──────────────────────────────────────────────────────────────────
    "CreateQueue":               "sqs_queue",

    # ── SNS ──────────────────────────────────────────────────────────────────
    "CreateTopic":               "sns_topic",

    # ── Kinesis ──────────────────────────────────────────────────────────────
    "CreateStream":              "kinesis_stream",
    "CreateDeliveryStream":      "firehose_delivery_stream",

    # ── MSK ──────────────────────────────────────────────────────────────────
    "CreateCluster":             "msk_cluster",
    "CreateClusterV2":           "msk_cluster",

    # ── EventBridge ──────────────────────────────────────────────────────────
    "CreateEventBus":            "events_bus",
    "CreateRule":                "events_rule",

    # ── KMS ──────────────────────────────────────────────────────────────────
    "CreateKey":                 "kms_key",

    # ── Secrets Manager ──────────────────────────────────────────────────────
    "CreateSecret":              "secretsmanager_secret",

    # ── WAF ──────────────────────────────────────────────────────────────────
    "CreateWebACL":              "waf_web_acl",
    "CreateIPSet":               "waf_ip_set",
    "CreateRuleGroup":           "waf_rule_group",

    # ── EFS ──────────────────────────────────────────────────────────────────
    "CreateFileSystem":          "efs_filesystem",

    # ── FSx ──────────────────────────────────────────────────────────────────
    "CreateFileSystem":          "fsx_filesystem",

    # ── CodeBuild ────────────────────────────────────────────────────────────
    "CreateProject":             "codebuild_project",

    # ── CodePipeline ─────────────────────────────────────────────────────────
    "CreatePipeline":            "codepipeline_pipeline",

    # ── Glue ─────────────────────────────────────────────────────────────────
    "CreateDatabase":            "glue_database",
    "CreateTable":               "glue_table",
    "CreateJob":                 "glue_job",
    "CreateCrawler":             "glue_crawler",

    # ── Athena ───────────────────────────────────────────────────────────────
    "CreateWorkGroup":           "athena_workgroup",
    "CreateNamedQuery":          "athena_named_query",

    # ── OpenSearch ───────────────────────────────────────────────────────────
    "CreateDomain":              "opensearch_domain",

    # ── EMR ──────────────────────────────────────────────────────────────────
    "RunJobFlow":                "emr_cluster",

    # ── SageMaker ────────────────────────────────────────────────────────────
    "CreateNotebookInstance":    "sagemaker_notebook",
    "CreateEndpoint":            "sagemaker_endpoint",
    "CreateModel":               "sagemaker_model",
    "CreateTrainingJob":         "sagemaker_training_job",
    "CreateDomain":              "sagemaker_domain",

    # ── DocumentDB ───────────────────────────────────────────────────────────
    "CreateDBCluster":           "docdb_cluster",
    "CreateDBInstance":          "docdb_instance",

    # ── Neptune ──────────────────────────────────────────────────────────────
    "CreateDBCluster":           "neptune_cluster",
    "CreateDBInstance":          "neptune_instance",

    # ── CloudFormation ───────────────────────────────────────────────────────
    "CreateStack":               "cloudformation_stack",

    # ── SSM ──────────────────────────────────────────────────────────────────
    "PutParameter":              "ssm_parameter",

    # ── IAM ──────────────────────────────────────────────────────────────────
    "CreateRole":                "iam_role",
    "CreateUser":                "iam_user",
    "CreateGroup":               "iam_group",
    "CreatePolicy":              "iam_policy",

    # ── Batch ────────────────────────────────────────────────────────────────
    "CreateComputeEnvironment":  "batch_compute_environment",
    "CreateJobQueue":            "batch_job_queue",
    "RegisterJobDefinition":     "batch_job_definition",

    # ── Step Functions ───────────────────────────────────────────────────────
    "CreateStateMachine":        "stepfunctions_state_machine",
    "CreateActivity":            "stepfunctions_activity",

    # ── AppSync ──────────────────────────────────────────────────────────────
    "CreateGraphqlApi":          "appsync_graphql_api",

    # ── ECR ──────────────────────────────────────────────────────────────────
    "CreateRepository":          "ecr_repository",

    # ── Backup ───────────────────────────────────────────────────────────────
    "CreateBackupPlan":          "backup_plan",
    "CreateBackupVault":         "backup_vault",
}


# ---------------------------------------------------------------------------
# Lambda Handler
# ---------------------------------------------------------------------------

def lambda_handler(event, context):
    print(f"Event received: {json.dumps(event)}")

    detail            = event.get("detail", {})
    event_name        = detail.get("eventName", "")
    user_identity     = detail.get("userIdentity", {})
    response_elements = detail.get("responseElements") or {}
    request_params    = detail.get("requestParameters") or {}
    region            = detail.get("awsRegion", AWS_REGION)
    event_source      = detail.get("eventSource", "")

    handler_key = EVENT_HANDLER_MAP.get(event_name)
    if not handler_key:
        print(f"No handler mapped for event: {event_name} — skipping")
        return {"statusCode": 200, "body": "Event not mapped"}

    created_by = resolve_identity(user_identity)
    created_on = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    tags = {
        "CreatedBy":   created_by,
        "CreatedOn":   created_on,
        "Environment": ENVIRONMENT,
        "Project":     PROJECT,
        "OwnerTeam":   OWNER_TEAM,
    }

    print(f"Applying tags for event={event_name} handler={handler_key} created_by={created_by}")

    try:
        HANDLERS[handler_key](response_elements, request_params, tags, region)
        print(f"Tags applied successfully via handler: {handler_key}")
        return {"statusCode": 200, "body": f"Tags applied via {handler_key}"}
    except Exception as e:
        print(f"ERROR in handler {handler_key}: {str(e)}")
        raise


# ---------------------------------------------------------------------------
# Identity Resolution
# ---------------------------------------------------------------------------

def resolve_identity(user_identity: dict) -> str:
    """Extract the most meaningful identity string from CloudTrail."""
    id_type = user_identity.get("type", "")

    if id_type == "IAMUser":
        return user_identity.get("userName", "unknown-iam-user")

    elif id_type == "AssumedRole":
        # arn:aws:sts::ACCOUNT:assumed-role/ROLE_NAME/SESSION_NAME
        arn = user_identity.get("arn", "")
        parts = arn.split("/")
        # Return SESSION_NAME (last part) — usually the actual username
        return parts[-1] if len(parts) >= 3 else arn

    elif id_type == "Root":
        return "root"

    elif id_type == "AWSService":
        return user_identity.get("invokedBy", "aws-service")

    elif id_type == "SAMLUser":
        return user_identity.get("userName", "saml-user")

    elif id_type == "WebIdentityUser":
        return user_identity.get("userName", "web-identity-user")

    elif id_type == "FederatedUser":
        principal = user_identity.get("principalId", "")
        return principal.split(":")[-1] if ":" in principal else principal

    return user_identity.get("principalId", "unknown")


# ---------------------------------------------------------------------------
# Helper: Generic ARN-based tagging (Resource Groups Tagging API)
# Works for any resource that accepts ARN-based tagging
# ---------------------------------------------------------------------------

def tag_by_arn(arn: str, tags: dict, region: str):
    """Tag any resource using its ARN via Resource Groups Tagging API."""
    client = boto3.client("resourcegroupstaggingapi", region_name=region)
    tag_list = [{"Key": k, "Value": v} for k, v in tags.items()]
    client.tag_resources(ResourceARNList=[arn], Tags=tags)
    print(f"Tagged via ARN: {arn}")


# ---------------------------------------------------------------------------
# EC2 Handlers
# ---------------------------------------------------------------------------

def _ec2_tag(resource_ids: list, tags: dict, region: str):
    if not resource_ids:
        print("No EC2 resource IDs to tag")
        return
    ec2 = boto3.client("ec2", region_name=region)
    ec2_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    ec2.create_tags(Resources=resource_ids, Tags=ec2_tags)
    print(f"EC2 tagged: {resource_ids}")


def handle_ec2_instance(resp, req, tags, region):
    ids = [i["instanceId"] for i in
           resp.get("instancesSet", {}).get("items", [])
           if "instanceId" in i]
    _ec2_tag(ids, tags, region)


def handle_ec2_volume(resp, req, tags, region):
    vol_id = resp.get("volumeId")
    if vol_id:
        _ec2_tag([vol_id], tags, region)


def handle_ec2_security_group(resp, req, tags, region):
    sg_id = resp.get("groupId")
    if sg_id:
        _ec2_tag([sg_id], tags, region)


def handle_ec2_vpc(resp, req, tags, region):
    vpc_id = resp.get("vpc", {}).get("vpcId")
    if vpc_id:
        _ec2_tag([vpc_id], tags, region)


def handle_ec2_subnet(resp, req, tags, region):
    subnet_id = resp.get("subnet", {}).get("subnetId")
    if subnet_id:
        _ec2_tag([subnet_id], tags, region)


def handle_ec2_internet_gateway(resp, req, tags, region):
    igw_id = resp.get("internetGateway", {}).get("internetGatewayId")
    if igw_id:
        _ec2_tag([igw_id], tags, region)


def handle_ec2_route_table(resp, req, tags, region):
    rtb_id = resp.get("routeTable", {}).get("routeTableId")
    if rtb_id:
        _ec2_tag([rtb_id], tags, region)


def handle_ec2_network_interface(resp, req, tags, region):
    eni_id = resp.get("networkInterface", {}).get("networkInterfaceId")
    if eni_id:
        _ec2_tag([eni_id], tags, region)


def handle_ec2_nat_gateway(resp, req, tags, region):
    ngw_id = resp.get("natGateway", {}).get("natGatewayId") or \
             resp.get("NatGateway", {}).get("NatGatewayId")
    if ngw_id:
        _ec2_tag([ngw_id], tags, region)


def handle_ec2_vpc_endpoint(resp, req, tags, region):
    endpoint_id = resp.get("vpcEndpoint", {}).get("vpcEndpointId")
    if endpoint_id:
        _ec2_tag([endpoint_id], tags, region)


def handle_ec2_transit_gateway(resp, req, tags, region):
    tgw_id = resp.get("transitGateway", {}).get("transitGatewayId")
    if tgw_id:
        _ec2_tag([tgw_id], tags, region)


def handle_ec2_elastic_ip(resp, req, tags, region):
    alloc_id = resp.get("allocationId")
    if alloc_id:
        _ec2_tag([alloc_id], tags, region)


def handle_ec2_ami(resp, req, tags, region):
    image_id = resp.get("imageId")
    if image_id:
        _ec2_tag([image_id], tags, region)


def handle_ec2_snapshot(resp, req, tags, region):
    snap_id = resp.get("snapshotId")
    if snap_id:
        _ec2_tag([snap_id], tags, region)


def handle_ec2_key_pair(resp, req, tags, region):
    key_id = resp.get("keyPairId")
    if key_id:
        _ec2_tag([key_id], tags, region)


def handle_ec2_placement_group(resp, req, tags, region):
    pg_id = resp.get("placementGroup", {}).get("groupId")
    if pg_id:
        _ec2_tag([pg_id], tags, region)


def handle_ec2_launch_template(resp, req, tags, region):
    lt_id = resp.get("launchTemplate", {}).get("launchTemplateId")
    if lt_id:
        _ec2_tag([lt_id], tags, region)


def handle_ec2_fleet(resp, req, tags, region):
    fleet_id = resp.get("fleetId")
    if fleet_id:
        _ec2_tag([fleet_id], tags, region)


def handle_ec2_capacity_reservation(resp, req, tags, region):
    cr_id = resp.get("capacityReservation", {}).get("capacityReservationId")
    if cr_id:
        _ec2_tag([cr_id], tags, region)


# ---------------------------------------------------------------------------
# S3 Handler
# ---------------------------------------------------------------------------

def handle_s3_bucket(resp, req, tags, region):
    bucket_name = req.get("bucketName")
    if not bucket_name:
        print("S3: could not determine bucket name")
        return
    s3 = boto3.client("s3", region_name=region)
    tag_set = [{"Key": k, "Value": v} for k, v in tags.items()]
    s3.put_bucket_tagging(Bucket=bucket_name, Tagging={"TagSet": tag_set})
    print(f"S3 tagged: {bucket_name}")


# ---------------------------------------------------------------------------
# RDS Handlers
# ---------------------------------------------------------------------------

def _rds_tag(arn: str, tags: dict, region: str):
    rds = boto3.client("rds", region_name=region)
    rds_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    rds.add_tags_to_resource(ResourceName=arn, Tags=rds_tags)
    print(f"RDS tagged: {arn}")


def handle_rds_db_instance(resp, req, tags, region):
    arn = (resp.get("dBInstance") or {}).get("dBInstanceArn") or \
          (resp.get("createDBInstanceResponse", {})
               .get("createDBInstanceResult", {})
               .get("dBInstance", {})
               .get("dBInstanceArn"))
    if arn:
        _rds_tag(arn, tags, region)
    else:
        print("RDS: could not determine DB instance ARN")


def handle_rds_db_cluster(resp, req, tags, region):
    arn = (resp.get("dBCluster") or {}).get("dBClusterArn")
    if arn:
        _rds_tag(arn, tags, region)


def handle_rds_subnet_group(resp, req, tags, region):
    arn = (resp.get("dBSubnetGroup") or {}).get("dBSubnetGroupArn")
    if arn:
        _rds_tag(arn, tags, region)


def handle_rds_parameter_group(resp, req, tags, region):
    arn = (resp.get("dBParameterGroup") or {}).get("dBParameterGroupArn")
    if arn:
        _rds_tag(arn, tags, region)


def handle_rds_db_snapshot(resp, req, tags, region):
    arn = (resp.get("dBSnapshot") or {}).get("dBSnapshotArn")
    if arn:
        _rds_tag(arn, tags, region)


def handle_rds_cluster_snapshot(resp, req, tags, region):
    arn = (resp.get("dBClusterSnapshot") or {}).get("dBClusterSnapshotArn")
    if arn:
        _rds_tag(arn, tags, region)


# ---------------------------------------------------------------------------
# DynamoDB Handlers
# ---------------------------------------------------------------------------

def handle_dynamodb_table(resp, req, tags, region):
    arn = (resp.get("tableDescription") or {}).get("tableArn")
    if not arn:
        print("DynamoDB: could not determine table ARN")
        return
    ddb = boto3.client("dynamodb", region_name=region)
    ddb_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    ddb.tag_resource(ResourceArn=arn, Tags=ddb_tags)
    print(f"DynamoDB tagged: {arn}")


def handle_dynamodb_backup(resp, req, tags, region):
    arn = (resp.get("backupDetails") or {}).get("backupArn")
    if arn:
        ddb = boto3.client("dynamodb", region_name=region)
        ddb_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ddb.tag_resource(ResourceArn=arn, Tags=ddb_tags)
        print(f"DynamoDB backup tagged: {arn}")


# ---------------------------------------------------------------------------
# Lambda Handlers
# ---------------------------------------------------------------------------

def handle_lambda_function(resp, req, tags, region):
    arn = resp.get("functionArn")
    if not arn:
        print("Lambda: could not determine function ARN")
        return
    lmb = boto3.client("lambda", region_name=region)
    lmb.tag_resource(Resource=arn, Tags=tags)
    print(f"Lambda tagged: {arn}")


def handle_lambda_event_source(resp, req, tags, region):
    # Event source mappings don't support tagging — log and skip
    print("Lambda event source mapping: tagging not supported, skipping")


# ---------------------------------------------------------------------------
# ECS Handlers
# ---------------------------------------------------------------------------

def handle_ecs_cluster(resp, req, tags, region):
    arn = (resp.get("cluster") or {}).get("clusterArn")
    if arn:
        ecs = boto3.client("ecs", region_name=region)
        ecs_tags = [{"key": k, "value": v} for k, v in tags.items()]
        ecs.tag_resource(resourceArn=arn, tags=ecs_tags)
        print(f"ECS cluster tagged: {arn}")


def handle_ecs_service(resp, req, tags, region):
    arn = (resp.get("service") or {}).get("serviceArn")
    if arn:
        ecs = boto3.client("ecs", region_name=region)
        ecs_tags = [{"key": k, "value": v} for k, v in tags.items()]
        ecs.tag_resource(resourceArn=arn, tags=ecs_tags)
        print(f"ECS service tagged: {arn}")


def handle_ecs_task_definition(resp, req, tags, region):
    arn = (resp.get("taskDefinition") or {}).get("taskDefinitionArn")
    if arn:
        ecs = boto3.client("ecs", region_name=region)
        ecs_tags = [{"key": k, "value": v} for k, v in tags.items()]
        ecs.tag_resource(resourceArn=arn, tags=ecs_tags)
        print(f"ECS task definition tagged: {arn}")


# ---------------------------------------------------------------------------
# EKS Handlers
# ---------------------------------------------------------------------------

def handle_eks_cluster(resp, req, tags, region):
    arn = (resp.get("cluster") or {}).get("arn")
    if arn:
        eks = boto3.client("eks", region_name=region)
        eks.tag_resource(resourceArn=arn, tags=tags)
        print(f"EKS cluster tagged: {arn}")


def handle_eks_nodegroup(resp, req, tags, region):
    arn = (resp.get("nodegroup") or {}).get("nodegroupArn")
    if arn:
        eks = boto3.client("eks", region_name=region)
        eks.tag_resource(resourceArn=arn, tags=tags)
        print(f"EKS nodegroup tagged: {arn}")


def handle_eks_fargate_profile(resp, req, tags, region):
    arn = (resp.get("fargateProfile") or {}).get("fargateProfileArn")
    if arn:
        eks = boto3.client("eks", region_name=region)
        eks.tag_resource(resourceArn=arn, tags=tags)
        print(f"EKS fargate profile tagged: {arn}")


# ---------------------------------------------------------------------------
# ElastiCache Handlers
# ---------------------------------------------------------------------------

def handle_elasticache_cluster(resp, req, tags, region):
    arn = (resp.get("cacheCluster") or {}).get("arn") or \
          (resp.get("cacheCluster") or {}).get("cacheClusterArn")
    if arn:
        ec = boto3.client("elasticache", region_name=region)
        ec_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ec.add_tags_to_resource(ResourceName=arn, Tags=ec_tags)
        print(f"ElastiCache cluster tagged: {arn}")


def handle_elasticache_replication_group(resp, req, tags, region):
    arn = (resp.get("replicationGroup") or {}).get("arn")
    if arn:
        ec = boto3.client("elasticache", region_name=region)
        ec_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ec.add_tags_to_resource(ResourceName=arn, Tags=ec_tags)
        print(f"ElastiCache replication group tagged: {arn}")


def handle_elasticache_subnet_group(resp, req, tags, region):
    # ElastiCache subnet groups do not support tagging directly
    print("ElastiCache subnet group: tagging not supported, skipping")


# ---------------------------------------------------------------------------
# Redshift Handlers
# ---------------------------------------------------------------------------

def handle_redshift_cluster(resp, req, tags, region):
    cluster_id = (resp.get("cluster") or {}).get("clusterIdentifier")
    if not cluster_id:
        print("Redshift: could not determine cluster identifier")
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:redshift:{region}:{account_id}:cluster:{cluster_id}"
    rs = boto3.client("redshift", region_name=region)
    rs_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    rs.create_tags(ResourceName=arn, Tags=rs_tags)
    print(f"Redshift cluster tagged: {arn}")


def handle_redshift_subnet_group(resp, req, tags, region):
    sg_name = (resp.get("clusterSubnetGroup") or {}).get("clusterSubnetGroupName")
    if not sg_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:redshift:{region}:{account_id}:subnetgroup:{sg_name}"
    rs = boto3.client("redshift", region_name=region)
    rs_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    rs.create_tags(ResourceName=arn, Tags=rs_tags)
    print(f"Redshift subnet group tagged: {arn}")


def handle_redshift_snapshot(resp, req, tags, region):
    snap_id = (resp.get("snapshot") or {}).get("snapshotIdentifier")
    if not snap_id:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:redshift:{region}:{account_id}:snapshot:*/{snap_id}"
    rs = boto3.client("redshift", region_name=region)
    rs_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    rs.create_tags(ResourceName=arn, Tags=rs_tags)
    print(f"Redshift snapshot tagged: {arn}")


# ---------------------------------------------------------------------------
# ELB / ALB / NLB Handlers
# ---------------------------------------------------------------------------

def handle_elbv2_load_balancer(resp, req, tags, region):
    lbs = (resp.get("loadBalancers") or [])
    if not lbs:
        print("ELBv2: no load balancers in response")
        return
    elbv2 = boto3.client("elbv2", region_name=region)
    for lb in lbs:
        arn = lb.get("loadBalancerArn")
        if arn:
            elbv2_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
            elbv2.add_tags(ResourceArns=[arn], Tags=elbv2_tags)
            print(f"ELBv2 load balancer tagged: {arn}")


def handle_elbv2_target_group(resp, req, tags, region):
    tgs = (resp.get("targetGroups") or [])
    if not tgs:
        return
    elbv2 = boto3.client("elbv2", region_name=region)
    for tg in tgs:
        arn = tg.get("targetGroupArn")
        if arn:
            elbv2_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
            elbv2.add_tags(ResourceArns=[arn], Tags=elbv2_tags)
            print(f"ELBv2 target group tagged: {arn}")


# ---------------------------------------------------------------------------
# CloudFront Handler
# ---------------------------------------------------------------------------

def handle_cloudfront_distribution(resp, req, tags, region):
    dist = resp.get("distribution") or resp.get("Distribution") or {}
    arn  = dist.get("aRN") or dist.get("ARN")
    if not arn:
        print("CloudFront: could not determine distribution ARN")
        return
    cf = boto3.client("cloudfront", region_name="us-east-1")  # CloudFront is global
    cf_tags = {"Items": [{"Key": k, "Value": v} for k, v in tags.items()]}
    cf.tag_resource(Resource=arn, Tags=cf_tags)
    print(f"CloudFront distribution tagged: {arn}")


# ---------------------------------------------------------------------------
# Route 53 Handler
# ---------------------------------------------------------------------------

def handle_route53_hosted_zone(resp, req, tags, region):
    zone = resp.get("hostedZone") or {}
    zone_id = zone.get("id", "").split("/")[-1]
    if not zone_id:
        print("Route53: could not determine hosted zone ID")
        return
    r53 = boto3.client("route53")  # Route53 is global
    r53_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    r53.change_tags_for_resource(
        ResourceType="hostedzone",
        ResourceId=zone_id,
        AddTags=r53_tags
    )
    print(f"Route53 hosted zone tagged: {zone_id}")


# ---------------------------------------------------------------------------
# API Gateway Handlers
# ---------------------------------------------------------------------------

def handle_apigateway_rest_api(resp, req, tags, region):
    api_id = resp.get("id")
    if not api_id:
        print("API Gateway (v1): could not determine API ID")
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:apigateway:{region}::/restapis/{api_id}"
    apigw = boto3.client("apigateway", region_name=region)
    apigw.tag_resource(resourceArn=arn, tags=tags)
    print(f"API Gateway REST API tagged: {arn}")


def handle_apigatewayv2_api(resp, req, tags, region):
    api_id = resp.get("apiId")
    if not api_id:
        return
    arn = f"arn:aws:apigateway:{region}::/apis/{api_id}"
    apigwv2 = boto3.client("apigatewayv2", region_name=region)
    apigwv2.tag_resource(ResourceArn=arn, Tags=tags)
    print(f"API Gateway v2 tagged: {arn}")


def handle_apigateway_stage(resp, req, tags, region):
    # Stages inherit tags from the API — skip to avoid complexity
    print("API Gateway stage: skipping (inherits from API)")


# ---------------------------------------------------------------------------
# SQS Handler
# ---------------------------------------------------------------------------

def handle_sqs_queue(resp, req, tags, region):
    queue_url = resp.get("queueUrl")
    if not queue_url:
        print("SQS: could not determine queue URL")
        return
    sqs = boto3.client("sqs", region_name=region)
    sqs.tag_queue(QueueUrl=queue_url, Tags=tags)
    print(f"SQS queue tagged: {queue_url}")


# ---------------------------------------------------------------------------
# SNS Handler
# ---------------------------------------------------------------------------

def handle_sns_topic(resp, req, tags, region):
    arn = resp.get("topicArn")
    if not arn:
        print("SNS: could not determine topic ARN")
        return
    sns = boto3.client("sns", region_name=region)
    for k, v in tags.items():
        sns.tag_resource(ResourceArn=arn, Tags=[{"Key": k, "Value": v}])
    print(f"SNS topic tagged: {arn}")


# ---------------------------------------------------------------------------
# Kinesis / Firehose Handlers
# ---------------------------------------------------------------------------

def handle_kinesis_stream(resp, req, tags, region):
    stream_arn = (resp.get("streamDescription") or {}).get("streamARN")
    if not stream_arn:
        # Try to build ARN from stream name
        stream_name = req.get("streamName")
        if stream_name:
            account_id = boto3.client("sts").get_caller_identity()["Account"]
            stream_arn = f"arn:aws:kinesis:{region}:{account_id}:stream/{stream_name}"
    if stream_arn:
        kinesis = boto3.client("kinesis", region_name=region)
        k_tags = {k: v for k, v in tags.items()}
        kinesis.add_tags_to_stream(StreamARN=stream_arn, Tags=k_tags)
        print(f"Kinesis stream tagged: {stream_arn}")


def handle_firehose_delivery_stream(resp, req, tags, region):
    stream_arn = (resp.get("deliveryStreamARN") or
                  resp.get("DeliveryStreamARN"))
    if not stream_arn:
        return
    fh = boto3.client("firehose", region_name=region)
    fh_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    fh.tag_delivery_stream(DeliveryStreamName=stream_arn.split("/")[-1],
                           Tags=fh_tags)
    print(f"Firehose delivery stream tagged: {stream_arn}")


# ---------------------------------------------------------------------------
# MSK Handler
# ---------------------------------------------------------------------------

def handle_msk_cluster(resp, req, tags, region):
    arn = resp.get("clusterArn") or \
          (resp.get("clusterInfo") or {}).get("clusterArn")
    if arn:
        msk = boto3.client("kafka", region_name=region)
        msk.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"MSK cluster tagged: {arn}")


# ---------------------------------------------------------------------------
# EventBridge Handlers
# ---------------------------------------------------------------------------

def handle_events_bus(resp, req, tags, region):
    arn = resp.get("eventBusArn")
    if arn:
        eb = boto3.client("events", region_name=region)
        eb_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        eb.tag_resource(ResourceARN=arn, Tags=eb_tags)
        print(f"EventBridge bus tagged: {arn}")


def handle_events_rule(resp, req, tags, region):
    arn = resp.get("ruleArn")
    if arn:
        eb = boto3.client("events", region_name=region)
        eb_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        eb.tag_resource(ResourceARN=arn, Tags=eb_tags)
        print(f"EventBridge rule tagged: {arn}")


# ---------------------------------------------------------------------------
# KMS Handler
# ---------------------------------------------------------------------------

def handle_kms_key(resp, req, tags, region):
    key_id = (resp.get("keyMetadata") or {}).get("keyId")
    if not key_id:
        print("KMS: could not determine key ID")
        return
    kms = boto3.client("kms", region_name=region)
    kms_tags = [{"TagKey": k, "TagValue": v} for k, v in tags.items()]
    kms.tag_resource(KeyId=key_id, Tags=kms_tags)
    print(f"KMS key tagged: {key_id}")


# ---------------------------------------------------------------------------
# Secrets Manager Handler
# ---------------------------------------------------------------------------

def handle_secretsmanager_secret(resp, req, tags, region):
    arn = resp.get("aRN") or resp.get("ARN")
    if not arn:
        print("Secrets Manager: could not determine secret ARN")
        return
    sm = boto3.client("secretsmanager", region_name=region)
    sm_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    sm.tag_resource(SecretId=arn, Tags=sm_tags)
    print(f"Secrets Manager secret tagged: {arn}")


# ---------------------------------------------------------------------------
# WAF Handlers
# ---------------------------------------------------------------------------

def _waf_tag(arn: str, tags: dict, region: str):
    wafv2 = boto3.client("wafv2", region_name=region)
    waf_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    wafv2.tag_resource(ResourceARN=arn, Tags=waf_tags)
    print(f"WAFv2 resource tagged: {arn}")


def handle_waf_web_acl(resp, req, tags, region):
    summary = resp.get("summary") or {}
    arn = summary.get("aRN") or summary.get("ARN")
    if arn:
        _waf_tag(arn, tags, region)


def handle_waf_ip_set(resp, req, tags, region):
    summary = resp.get("summary") or {}
    arn = summary.get("aRN") or summary.get("ARN")
    if arn:
        _waf_tag(arn, tags, region)


def handle_waf_rule_group(resp, req, tags, region):
    summary = resp.get("summary") or {}
    arn = summary.get("aRN") or summary.get("ARN")
    if arn:
        _waf_tag(arn, tags, region)


# ---------------------------------------------------------------------------
# EFS Handler
# ---------------------------------------------------------------------------

def handle_efs_filesystem(resp, req, tags, region):
    fs_id = resp.get("fileSystemId") or resp.get("FileSystemId")
    if not fs_id:
        print("EFS: could not determine filesystem ID")
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:elasticfilesystem:{region}:{account_id}:file-system/{fs_id}"
    efs = boto3.client("efs", region_name=region)
    efs_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    efs.tag_resource(ResourceId=fs_id, Tags=efs_tags)
    print(f"EFS filesystem tagged: {fs_id}")


# ---------------------------------------------------------------------------
# FSx Handler
# ---------------------------------------------------------------------------

def handle_fsx_filesystem(resp, req, tags, region):
    fs = resp.get("fileSystem") or {}
    arn = fs.get("resourceARN")
    if arn:
        fsx = boto3.client("fsx", region_name=region)
        fsx_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        fsx.tag_resource(ResourceARN=arn, Tags=fsx_tags)
        print(f"FSx filesystem tagged: {arn}")


# ---------------------------------------------------------------------------
# CodeBuild Handler
# ---------------------------------------------------------------------------

def handle_codebuild_project(resp, req, tags, region):
    arn = (resp.get("project") or {}).get("arn")
    if arn:
        cb = boto3.client("codebuild", region_name=region)
        cb_tags = [{"key": k, "value": v} for k, v in tags.items()]
        cb.update_project(name=arn.split(":")[-1],
                          tags=cb_tags)
        print(f"CodeBuild project tagged: {arn}")


# ---------------------------------------------------------------------------
# CodePipeline Handler
# ---------------------------------------------------------------------------

def handle_codepipeline_pipeline(resp, req, tags, region):
    # CodePipeline returns pipeline metadata on create
    arn = (resp.get("pipeline") or {}).get("pipelineArn") or \
          (resp.get("pipelineMetadata") or {}).get("pipelineArn")
    if not arn:
        # Build ARN from pipeline name
        name = (resp.get("pipeline") or {}).get("name")
        if name:
            account_id = boto3.client("sts").get_caller_identity()["Account"]
            arn = f"arn:aws:codepipeline:{region}:{account_id}:{name}"
    if arn:
        cp = boto3.client("codepipeline", region_name=region)
        cp_tags = [{"key": k, "value": v} for k, v in tags.items()]
        cp.tag_resource(resourceArn=arn, tags=cp_tags)
        print(f"CodePipeline tagged: {arn}")


# ---------------------------------------------------------------------------
# Glue Handlers
# ---------------------------------------------------------------------------

def handle_glue_database(resp, req, tags, region):
    db_name = req.get("databaseInput", {}).get("name") or req.get("name")
    if not db_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:glue:{region}:{account_id}:database/{db_name}"
    glue = boto3.client("glue", region_name=region)
    glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
    print(f"Glue database tagged: {arn}")


def handle_glue_table(resp, req, tags, region):
    db_name    = req.get("databaseName")
    table_name = (req.get("tableInput") or {}).get("name") or req.get("name")
    if not db_name or not table_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:glue:{region}:{account_id}:table/{db_name}/{table_name}"
    glue = boto3.client("glue", region_name=region)
    glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
    print(f"Glue table tagged: {arn}")


def handle_glue_job(resp, req, tags, region):
    job_name = req.get("name")
    if not job_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:glue:{region}:{account_id}:job/{job_name}"
    glue = boto3.client("glue", region_name=region)
    glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
    print(f"Glue job tagged: {arn}")


def handle_glue_crawler(resp, req, tags, region):
    crawler_name = req.get("name")
    if not crawler_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:glue:{region}:{account_id}:crawler/{crawler_name}"
    glue = boto3.client("glue", region_name=region)
    glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
    print(f"Glue crawler tagged: {arn}")


# ---------------------------------------------------------------------------
# Athena Handlers
# ---------------------------------------------------------------------------

def handle_athena_workgroup(resp, req, tags, region):
    wg_name = req.get("name")
    if not wg_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:athena:{region}:{account_id}:workgroup/{wg_name}"
    athena = boto3.client("athena", region_name=region)
    athena_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    athena.tag_resource(ResourceARN=arn, Tags=athena_tags)
    print(f"Athena workgroup tagged: {arn}")


def handle_athena_named_query(resp, req, tags, region):
    # Named queries don't support tagging — skip
    print("Athena named query: tagging not supported, skipping")


# ---------------------------------------------------------------------------
# OpenSearch Handler
# ---------------------------------------------------------------------------

def handle_opensearch_domain(resp, req, tags, region):
    arn = (resp.get("domainStatus") or {}).get("aRN") or \
          (resp.get("domainStatus") or {}).get("ARN")
    if arn:
        os_client = boto3.client("opensearch", region_name=region)
        os_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        os_client.add_tags(ARN=arn, TagList=os_tags)
        print(f"OpenSearch domain tagged: {arn}")


# ---------------------------------------------------------------------------
# EMR Handler
# ---------------------------------------------------------------------------

def handle_emr_cluster(resp, req, tags, region):
    cluster_id = resp.get("jobFlowId")
    if not cluster_id:
        print("EMR: could not determine cluster ID")
        return
    emr = boto3.client("emr", region_name=region)
    emr_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    emr.add_tags(ResourceId=cluster_id, Tags=emr_tags)
    print(f"EMR cluster tagged: {cluster_id}")


# ---------------------------------------------------------------------------
# SageMaker Handlers
# ---------------------------------------------------------------------------

def _sagemaker_tag(arn: str, tags: dict, region: str):
    sm = boto3.client("sagemaker", region_name=region)
    sm_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    sm.add_tags(ResourceArn=arn, Tags=sm_tags)
    print(f"SageMaker resource tagged: {arn}")


def handle_sagemaker_notebook(resp, req, tags, region):
    arn = resp.get("notebookInstanceArn")
    if arn:
        _sagemaker_tag(arn, tags, region)


def handle_sagemaker_endpoint(resp, req, tags, region):
    arn = resp.get("endpointArn")
    if arn:
        _sagemaker_tag(arn, tags, region)


def handle_sagemaker_model(resp, req, tags, region):
    arn = resp.get("modelArn")
    if arn:
        _sagemaker_tag(arn, tags, region)


def handle_sagemaker_training_job(resp, req, tags, region):
    arn = resp.get("trainingJobArn")
    if arn:
        _sagemaker_tag(arn, tags, region)


def handle_sagemaker_domain(resp, req, tags, region):
    arn = resp.get("domainArn")
    if arn:
        _sagemaker_tag(arn, tags, region)


# ---------------------------------------------------------------------------
# DocumentDB Handlers (reuse RDS client — same API)
# ---------------------------------------------------------------------------

def handle_docdb_cluster(resp, req, tags, region):
    handle_rds_db_cluster(resp, req, tags, region)


def handle_docdb_instance(resp, req, tags, region):
    handle_rds_db_instance(resp, req, tags, region)


# ---------------------------------------------------------------------------
# Neptune Handlers (reuse RDS client — same API)
# ---------------------------------------------------------------------------

def handle_neptune_cluster(resp, req, tags, region):
    handle_rds_db_cluster(resp, req, tags, region)


def handle_neptune_instance(resp, req, tags, region):
    handle_rds_db_instance(resp, req, tags, region)


# ---------------------------------------------------------------------------
# CloudFormation Handler
# ---------------------------------------------------------------------------

def handle_cloudformation_stack(resp, req, tags, region):
    stack_id = resp.get("stackId")
    if not stack_id:
        print("CloudFormation: could not determine stack ID")
        return
    cfn = boto3.client("cloudformation", region_name=region)
    # Get existing tags and merge
    try:
        stacks = cfn.describe_stacks(StackName=stack_id)["Stacks"]
        existing = {t["Key"]: t["Value"] for t in stacks[0].get("Tags", [])}
    except Exception:
        existing = {}
    existing.update(tags)
    cfn_tags = [{"Key": k, "Value": v} for k, v in existing.items()]
    cfn.update_stack(
        StackName=stack_id,
        UsePreviousTemplate=True,
        Tags=cfn_tags,
        Capabilities=["CAPABILITY_NAMED_IAM", "CAPABILITY_AUTO_EXPAND"]
    )
    print(f"CloudFormation stack tagged: {stack_id}")


# ---------------------------------------------------------------------------
# SSM Handler
# ---------------------------------------------------------------------------

def handle_ssm_parameter(resp, req, tags, region):
    param_name = req.get("name")
    if not param_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:ssm:{region}:{account_id}:parameter/{param_name.lstrip('/')}"
    ssm = boto3.client("ssm", region_name=region)
    ssm_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    ssm.add_tags_to_resource(ResourceType="Parameter",
                             ResourceId=param_name,
                             Tags=ssm_tags)
    print(f"SSM parameter tagged: {param_name}")


# ---------------------------------------------------------------------------
# IAM Handlers
# ---------------------------------------------------------------------------

def handle_iam_role(resp, req, tags, region):
    arn = (resp.get("role") or {}).get("arn")
    if not arn:
        return
    iam = boto3.client("iam")
    iam_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    role_name = arn.split("/")[-1]
    iam.tag_role(RoleName=role_name, Tags=iam_tags)
    print(f"IAM role tagged: {role_name}")


def handle_iam_user(resp, req, tags, region):
    user_name = (resp.get("user") or {}).get("userName")
    if not user_name:
        return
    iam = boto3.client("iam")
    iam_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    iam.tag_user(UserName=user_name, Tags=iam_tags)
    print(f"IAM user tagged: {user_name}")


def handle_iam_group(resp, req, tags, region):
    # IAM groups don't support tagging
    print("IAM group: tagging not supported, skipping")


def handle_iam_policy(resp, req, tags, region):
    arn = (resp.get("policy") or {}).get("arn")
    if not arn:
        return
    iam = boto3.client("iam")
    iam_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    iam.tag_policy(PolicyArn=arn, Tags=iam_tags)
    print(f"IAM policy tagged: {arn}")


# ---------------------------------------------------------------------------
# Batch Handlers
# ---------------------------------------------------------------------------

def handle_batch_compute_environment(resp, req, tags, region):
    arn = resp.get("computeEnvironmentArn")
    if arn:
        batch = boto3.client("batch", region_name=region)
        batch.tag_resource(resourceArn=arn, tags=tags)
        print(f"Batch compute environment tagged: {arn}")


def handle_batch_job_queue(resp, req, tags, region):
    arn = resp.get("jobQueueArn")
    if arn:
        batch = boto3.client("batch", region_name=region)
        batch.tag_resource(resourceArn=arn, tags=tags)
        print(f"Batch job queue tagged: {arn}")


def handle_batch_job_definition(resp, req, tags, region):
    arn = resp.get("jobDefinitionArn")
    if arn:
        batch = boto3.client("batch", region_name=region)
        batch.tag_resource(resourceArn=arn, tags=tags)
        print(f"Batch job definition tagged: {arn}")


# ---------------------------------------------------------------------------
# Step Functions Handlers
# ---------------------------------------------------------------------------

def handle_stepfunctions_state_machine(resp, req, tags, region):
    arn = resp.get("stateMachineArn")
    if arn:
        sf = boto3.client("stepfunctions", region_name=region)
        sf_tags = [{"key": k, "value": v} for k, v in tags.items()]
        sf.tag_resource(resourceArn=arn, tags=sf_tags)
        print(f"Step Functions state machine tagged: {arn}")


def handle_stepfunctions_activity(resp, req, tags, region):
    arn = resp.get("activityArn")
    if arn:
        sf = boto3.client("stepfunctions", region_name=region)
        sf_tags = [{"key": k, "value": v} for k, v in tags.items()]
        sf.tag_resource(resourceArn=arn, tags=sf_tags)
        print(f"Step Functions activity tagged: {arn}")


# ---------------------------------------------------------------------------
# AppSync Handler
# ---------------------------------------------------------------------------

def handle_appsync_graphql_api(resp, req, tags, region):
    arn = (resp.get("graphqlApi") or {}).get("arn")
    if arn:
        appsync = boto3.client("appsync", region_name=region)
        appsync.tag_resource(resourceArn=arn, tags=tags)
        print(f"AppSync GraphQL API tagged: {arn}")


# ---------------------------------------------------------------------------
# ECR Handler
# ---------------------------------------------------------------------------

def handle_ecr_repository(resp, req, tags, region):
    arn = (resp.get("repository") or {}).get("repositoryArn")
    if arn:
        ecr = boto3.client("ecr", region_name=region)
        ecr_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ecr.tag_resource(resourceArn=arn, tags=ecr_tags)
        print(f"ECR repository tagged: {arn}")


# ---------------------------------------------------------------------------
# Backup Handlers
# ---------------------------------------------------------------------------

def handle_backup_plan(resp, req, tags, region):
    arn = resp.get("backupPlanArn")
    if arn:
        backup = boto3.client("backup", region_name=region)
        backup.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"Backup plan tagged: {arn}")


def handle_backup_vault(resp, req, tags, region):
    arn = resp.get("backupVaultArn")
    if arn:
        backup = boto3.client("backup", region_name=region)
        backup.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"Backup vault tagged: {arn}")


# ---------------------------------------------------------------------------
# Handler dispatch table — maps handler key → function
# ---------------------------------------------------------------------------

HANDLERS = {
    # EC2
    "ec2_instance":            handle_ec2_instance,
    "ec2_volume":              handle_ec2_volume,
    "ec2_security_group":      handle_ec2_security_group,
    "ec2_vpc":                 handle_ec2_vpc,
    "ec2_subnet":              handle_ec2_subnet,
    "ec2_internet_gateway":    handle_ec2_internet_gateway,
    "ec2_route_table":         handle_ec2_route_table,
    "ec2_network_interface":   handle_ec2_network_interface,
    "ec2_nat_gateway":         handle_ec2_nat_gateway,
    "ec2_vpc_endpoint":        handle_ec2_vpc_endpoint,
    "ec2_transit_gateway":     handle_ec2_transit_gateway,
    "ec2_elastic_ip":          handle_ec2_elastic_ip,
    "ec2_ami":                 handle_ec2_ami,
    "ec2_snapshot":            handle_ec2_snapshot,
    "ec2_key_pair":            handle_ec2_key_pair,
    "ec2_placement_group":     handle_ec2_placement_group,
    "ec2_launch_template":     handle_ec2_launch_template,
    "ec2_fleet":               handle_ec2_fleet,
    "ec2_capacity_reservation":handle_ec2_capacity_reservation,
    # S3
    "s3_bucket":               handle_s3_bucket,
    # RDS
    "rds_db_instance":         handle_rds_db_instance,
    "rds_db_cluster":          handle_rds_db_cluster,
    "rds_subnet_group":        handle_rds_subnet_group,
    "rds_parameter_group":     handle_rds_parameter_group,
    "rds_db_snapshot":         handle_rds_db_snapshot,
    "rds_cluster_snapshot":    handle_rds_cluster_snapshot,
    # DynamoDB
    "dynamodb_table":          handle_dynamodb_table,
    "dynamodb_backup":         handle_dynamodb_backup,
    # Lambda
    "lambda_function":         handle_lambda_function,
    "lambda_event_source":     handle_lambda_event_source,
    # ECS
    "ecs_cluster":             handle_ecs_cluster,
    "ecs_service":             handle_ecs_service,
    "ecs_task_definition":     handle_ecs_task_definition,
    # EKS
    "eks_cluster":             handle_eks_cluster,
    "eks_nodegroup":           handle_eks_nodegroup,
    "eks_fargate_profile":     handle_eks_fargate_profile,
    # ElastiCache
    "elasticache_cluster":           handle_elasticache_cluster,
    "elasticache_replication_group": handle_elasticache_replication_group,
    "elasticache_subnet_group":      handle_elasticache_subnet_group,
    # Redshift
    "redshift_cluster":        handle_redshift_cluster,
    "redshift_subnet_group":   handle_redshift_subnet_group,
    "redshift_snapshot":       handle_redshift_snapshot,
    # ELB
    "elbv2_load_balancer":     handle_elbv2_load_balancer,
    "elbv2_target_group":      handle_elbv2_target_group,
    # CloudFront
    "cloudfront_distribution": handle_cloudfront_distribution,
    # Route53
    "route53_hosted_zone":     handle_route53_hosted_zone,
    # API Gateway
    "apigateway_rest_api":     handle_apigateway_rest_api,
    "apigatewayv2_api":        handle_apigatewayv2_api,
    "apigateway_stage":        handle_apigateway_stage,
    # SQS
    "sqs_queue":               handle_sqs_queue,
    # SNS
    "sns_topic":               handle_sns_topic,
    # Kinesis / Firehose
    "kinesis_stream":          handle_kinesis_stream,
    "firehose_delivery_stream":handle_firehose_delivery_stream,
    # MSK
    "msk_cluster":             handle_msk_cluster,
    # EventBridge
    "events_bus":              handle_events_bus,
    "events_rule":             handle_events_rule,
    # KMS
    "kms_key":                 handle_kms_key,
    # Secrets Manager
    "secretsmanager_secret":   handle_secretsmanager_secret,
    # WAF
    "waf_web_acl":             handle_waf_web_acl,
    "waf_ip_set":              handle_waf_ip_set,
    "waf_rule_group":          handle_waf_rule_group,
    # EFS
    "efs_filesystem":          handle_efs_filesystem,
    # FSx
    "fsx_filesystem":          handle_fsx_filesystem,
    # CodeBuild
    "codebuild_project":       handle_codebuild_project,
    # CodePipeline
    "codepipeline_pipeline":   handle_codepipeline_pipeline,
    # Glue
    "glue_database":           handle_glue_database,
    "glue_table":              handle_glue_table,
    "glue_job":                handle_glue_job,
    "glue_crawler":            handle_glue_crawler,
    # Athena
    "athena_workgroup":        handle_athena_workgroup,
    "athena_named_query":      handle_athena_named_query,
    # OpenSearch
    "opensearch_domain":       handle_opensearch_domain,
    # EMR
    "emr_cluster":             handle_emr_cluster,
    # SageMaker
    "sagemaker_notebook":      handle_sagemaker_notebook,
    "sagemaker_endpoint":      handle_sagemaker_endpoint,
    "sagemaker_model":         handle_sagemaker_model,
    "sagemaker_training_job":  handle_sagemaker_training_job,
    "sagemaker_domain":        handle_sagemaker_domain,
    # DocumentDB
    "docdb_cluster":           handle_docdb_cluster,
    "docdb_instance":          handle_docdb_instance,
    # Neptune
    "neptune_cluster":         handle_neptune_cluster,
    "neptune_instance":        handle_neptune_instance,
    # CloudFormation
    "cloudformation_stack":    handle_cloudformation_stack,
    # SSM
    "ssm_parameter":           handle_ssm_parameter,
    # IAM
    "iam_role":                handle_iam_role,
    "iam_user":                handle_iam_user,
    "iam_group":               handle_iam_group,
    "iam_policy":              handle_iam_policy,
    # Batch
    "batch_compute_environment":handle_batch_compute_environment,
    "batch_job_queue":         handle_batch_job_queue,
    "batch_job_definition":    handle_batch_job_definition,
    # Step Functions
    "stepfunctions_state_machine": handle_stepfunctions_state_machine,
    "stepfunctions_activity":      handle_stepfunctions_activity,
    # AppSync
    "appsync_graphql_api":     handle_appsync_graphql_api,
    # ECR
    "ecr_repository":          handle_ecr_repository,
    # Backup
    "backup_plan":             handle_backup_plan,
    "backup_vault":            handle_backup_vault,
}
