"""
Phase 2 - Resource Update Tracking Lambda
==========================================
Triggered by EventBridge when an existing AWS resource is modified.
Updates UpdatedBy and UpdatedOn tags to reflect the latest change.

Tags Updated:
    UpdatedBy  - IAM user or role that made the modification
    UpdatedOn  - Date of modification (YYYY-MM-DD)
"""

import json
import os
import boto3
from datetime import datetime, timezone
from botocore.exceptions import ClientError

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")


# ---------------------------------------------------------------------------
# CloudTrail eventName → internal handler key
# ---------------------------------------------------------------------------

EVENT_HANDLER_MAP = {

    # ── EC2 ──────────────────────────────────────────────────────────────────
    "StartInstances":                   "ec2_instance",
    "StopInstances":                    "ec2_instance",
    "RebootInstances":                  "ec2_instance",
    "TerminateInstances":               "ec2_instance",
    "ModifyInstanceAttribute":          "ec2_instance",
    "ModifyInstanceMetadataOptions":    "ec2_instance",
    "ModifyVolume":                     "ec2_volume",
    "ModifyVolumeAttribute":            "ec2_volume",
    "AuthorizeSecurityGroupIngress":    "ec2_security_group",
    "AuthorizeSecurityGroupEgress":     "ec2_security_group",
    "RevokeSecurityGroupIngress":       "ec2_security_group",
    "RevokeSecurityGroupEgress":        "ec2_security_group",
    "UpdateSecurityGroupRuleDescriptionsIngress": "ec2_security_group",
    "UpdateSecurityGroupRuleDescriptionsEgress":  "ec2_security_group",
    "ModifyVpcAttribute":               "ec2_vpc",
    "ModifySubnetAttribute":            "ec2_subnet",
    "ModifyTransitGateway":             "ec2_transit_gateway",
    "ModifyLaunchTemplate":             "ec2_launch_template",
    "ModifyNatGatewayAttribute":        "ec2_nat_gateway",

    # ── S3 ───────────────────────────────────────────────────────────────────
    "PutBucketPolicy":                  "s3_bucket",
    "PutBucketVersioning":              "s3_bucket",
    "PutBucketEncryption":              "s3_bucket",
    "PutBucketAcl":                     "s3_bucket",
    "PutBucketCors":                    "s3_bucket",
    "PutBucketLogging":                 "s3_bucket",
    "PutBucketNotification":            "s3_bucket",
    "PutBucketReplication":             "s3_bucket",
    "PutBucketLifecycleConfiguration":  "s3_bucket",
    "PutPublicAccessBlock":             "s3_bucket",

    # ── RDS ──────────────────────────────────────────────────────────────────
    "ModifyDBInstance":                 "rds_db_instance",
    "RebootDBInstance":                 "rds_db_instance",
    "StartDBInstance":                  "rds_db_instance",
    "StopDBInstance":                   "rds_db_instance",
    "ModifyDBCluster":                  "rds_db_cluster",
    "RebootDBCluster":                  "rds_db_cluster",
    "StartDBCluster":                   "rds_db_cluster",
    "StopDBCluster":                    "rds_db_cluster",
    "ModifyDBParameterGroup":           "rds_parameter_group",

    # ── DynamoDB ─────────────────────────────────────────────────────────────
    "UpdateTable":                      "dynamodb_table",
    "UpdateTimeToLive":                 "dynamodb_table",
    "UpdateGlobalTable":                "dynamodb_table",
    "UpdateContinuousBackups":          "dynamodb_table",

    # ── Lambda ───────────────────────────────────────────────────────────────
    "UpdateFunctionCode20150331v2":          "lambda_function",
    "UpdateFunctionConfiguration20150331v2": "lambda_function",
    "UpdateFunctionUrlConfig":               "lambda_function",
    "PutFunctionConcurrency":                "lambda_function",
    "AddPermission20150331v2":               "lambda_function",

    # ── ECS ──────────────────────────────────────────────────────────────────
    "UpdateCluster":                    "ecs_cluster",
    "UpdateService":                    "ecs_service",
    "UpdateTaskSet":                    "ecs_service",

    # ── EKS ──────────────────────────────────────────────────────────────────
    "UpdateClusterConfig":              "eks_cluster",
    "UpdateClusterVersion":             "eks_cluster",
    "UpdateNodegroupConfig":            "eks_nodegroup",
    "UpdateNodegroupVersion":           "eks_nodegroup",

    # ── ElastiCache ──────────────────────────────────────────────────────────
    "ModifyCacheCluster":               "elasticache_cluster",
    "RebootCacheCluster":               "elasticache_cluster",
    "ModifyReplicationGroup":           "elasticache_replication_group",
    "ModifyReplicationGroupShardConfiguration": "elasticache_replication_group",

    # ── Redshift ─────────────────────────────────────────────────────────────
    "ModifyCluster":                    "redshift_cluster",
    "RebootCluster":                    "redshift_cluster",
    "ResizeCluster":                    "redshift_cluster",
    "PauseCluster":                     "redshift_cluster",
    "ResumeCluster":                    "redshift_cluster",

    # ── ELB / ALB / NLB ──────────────────────────────────────────────────────
    "ModifyLoadBalancerAttributes":     "elbv2_load_balancer",
    "SetSecurityGroups":                "elbv2_load_balancer",
    "SetSubnets":                       "elbv2_load_balancer",
    "ModifyTargetGroup":                "elbv2_target_group",
    "ModifyTargetGroupAttributes":      "elbv2_target_group",

    # ── CloudFront ───────────────────────────────────────────────────────────
    "UpdateDistribution":               "cloudfront_distribution",

    # ── Route 53 ─────────────────────────────────────────────────────────────
    "UpdateHostedZoneComment":          "route53_hosted_zone",
    "ChangeResourceRecordSets":         "route53_hosted_zone",

    # ── API Gateway ──────────────────────────────────────────────────────────
    "UpdateRestApi":                    "apigateway_rest_api",
    "UpdateApi":                        "apigatewayv2_api",
    "UpdateStage":                      "apigateway_stage",

    # ── SQS ──────────────────────────────────────────────────────────────────
    "SetQueueAttributes":               "sqs_queue",

    # ── SNS ──────────────────────────────────────────────────────────────────
    "SetTopicAttributes":               "sns_topic",
    "SetSubscriptionAttributes":        "sns_topic",

    # ── Kinesis ──────────────────────────────────────────────────────────────
    "UpdateStream":                     "kinesis_stream",
    "IncreaseStreamRetentionPeriod":    "kinesis_stream",
    "DecreaseStreamRetentionPeriod":    "kinesis_stream",
    "UpdateShardCount":                 "kinesis_stream",
    "UpdateDeliveryStream":             "firehose_delivery_stream",

    # ── MSK ──────────────────────────────────────────────────────────────────
    "UpdateBrokerCount":                "msk_cluster",
    "UpdateBrokerStorage":              "msk_cluster",
    "UpdateBrokerType":                 "msk_cluster",
    "UpdateClusterConfiguration":       "msk_cluster",
    "UpdateMonitoring":                 "msk_cluster",

    # ── KMS ──────────────────────────────────────────────────────────────────
    "EnableKey":                        "kms_key",
    "DisableKey":                       "kms_key",
    "UpdateKeyDescription":             "kms_key",
    "EnableKeyRotation":                "kms_key",
    "DisableKeyRotation":               "kms_key",
    "PutKeyPolicy":                     "kms_key",

    # ── Secrets Manager ──────────────────────────────────────────────────────
    "UpdateSecret":                     "secretsmanager_secret",
    "RotateSecret":                     "secretsmanager_secret",
    "PutSecretValue":                   "secretsmanager_secret",
    "UpdateSecretVersionStage":         "secretsmanager_secret",

    # ── WAF ──────────────────────────────────────────────────────────────────
    "UpdateWebACL":                     "waf_web_acl",
    "UpdateIPSet":                      "waf_ip_set",
    "UpdateRuleGroup":                  "waf_rule_group",

    # ── EFS ──────────────────────────────────────────────────────────────────
    "UpdateFileSystem":                 "efs_filesystem",
    "PutLifecycleConfiguration":        "efs_filesystem",
    "PutBackupPolicy":                  "efs_filesystem",

    # ── FSx ──────────────────────────────────────────────────────────────────
    "UpdateFileSystem":                 "fsx_filesystem",

    # ── CodeBuild ────────────────────────────────────────────────────────────
    "UpdateProject":                    "codebuild_project",

    # ── CodePipeline ─────────────────────────────────────────────────────────
    "UpdatePipeline":                   "codepipeline_pipeline",

    # ── Glue ─────────────────────────────────────────────────────────────────
    "UpdateJob":                        "glue_job",
    "UpdateCrawler":                    "glue_crawler",
    "UpdateTable":                      "glue_table",
    "UpdateDatabase":                   "glue_database",

    # ── OpenSearch ───────────────────────────────────────────────────────────
    "UpdateDomainConfig":               "opensearch_domain",

    # ── EMR ──────────────────────────────────────────────────────────────────
    "ModifyCluster":                    "emr_cluster",
    "AddInstanceFleet":                 "emr_cluster",
    "AddInstanceGroups":                "emr_cluster",

    # ── SageMaker ────────────────────────────────────────────────────────────
    "UpdateNotebookInstance":           "sagemaker_notebook",
    "UpdateEndpoint":                   "sagemaker_endpoint",
    "UpdateEndpointWeightsAndCapacities": "sagemaker_endpoint",
    "UpdateTrainingJob":                "sagemaker_training_job",

    # ── CloudFormation ───────────────────────────────────────────────────────
    "UpdateStack":                      "cloudformation_stack",
    "UpdateStackSet":                   "cloudformation_stack",

    # ── SSM ──────────────────────────────────────────────────────────────────
    "PutParameter":                     "ssm_parameter",
    "LabelParameterVersion":            "ssm_parameter",

    # ── IAM ──────────────────────────────────────────────────────────────────
    "UpdateRole":                       "iam_role",
    "AttachRolePolicy":                 "iam_role",
    "DetachRolePolicy":                 "iam_role",
    "PutRolePolicy":                    "iam_role",
    "UpdateUser":                       "iam_user",
    "AttachUserPolicy":                 "iam_user",
    "DetachUserPolicy":                 "iam_user",

    # ── Batch ────────────────────────────────────────────────────────────────
    "UpdateComputeEnvironment":         "batch_compute_environment",
    "UpdateJobQueue":                   "batch_job_queue",

    # ── Step Functions ───────────────────────────────────────────────────────
    "UpdateStateMachine":               "stepfunctions_state_machine",

    # ── AppSync ──────────────────────────────────────────────────────────────
    "UpdateGraphqlApi":                 "appsync_graphql_api",

    # ── ECR ──────────────────────────────────────────────────────────────────
    "PutImageScanningConfiguration":    "ecr_repository",
    "PutImageTagMutability":            "ecr_repository",
    "SetRepositoryPolicy":              "ecr_repository",

    # ── Backup ───────────────────────────────────────────────────────────────
    "UpdateBackupPlan":                 "backup_plan",
    "UpdateRecoveryPointLifecycle":     "backup_vault",
}


# ---------------------------------------------------------------------------
# Lambda Handler
# ---------------------------------------------------------------------------

def lambda_handler(event, context):
    print(f"Event received: {json.dumps(event)}")

    detail            = event.get("detail", {})
    event_name        = detail.get("eventName", "")
    user_identity     = detail.get("userIdentity", {})
    request_params    = detail.get("requestParameters") or {}
    response_elements = detail.get("responseElements") or {}
    region            = detail.get("awsRegion", AWS_REGION)

    handler_key = EVENT_HANDLER_MAP.get(event_name)
    if not handler_key:
        print(f"No handler mapped for event: {event_name} — skipping")
        return {"statusCode": 200, "body": "Event not mapped"}

    updated_by = resolve_identity(user_identity)
    updated_on = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    tags = {
        "UpdatedBy": updated_by,
        "UpdatedOn": updated_on,
    }

    print(f"Update tags for event={event_name} handler={handler_key} updated_by={updated_by}")

    try:
        UPDATE_HANDLERS[handler_key](response_elements, request_params, tags, region)
        print(f"Update tags applied via handler: {handler_key}")
        return {"statusCode": 200, "body": f"Update tags applied via {handler_key}"}
    except Exception as e:
        print(f"ERROR in handler {handler_key}: {str(e)}")
        raise


# ---------------------------------------------------------------------------
# Identity Resolution (same logic as Phase 1)
# ---------------------------------------------------------------------------

def resolve_identity(user_identity: dict) -> str:
    id_type = user_identity.get("type", "")

    if id_type == "IAMUser":
        return user_identity.get("userName", "unknown-iam-user")
    elif id_type == "AssumedRole":
        arn = user_identity.get("arn", "")
        parts = arn.split("/")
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
# EC2 Update Handlers
# ---------------------------------------------------------------------------

def _ec2_tag(resource_ids: list, tags: dict, region: str):
    if not resource_ids:
        return
    ec2 = boto3.client("ec2", region_name=region)
    ec2_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    ec2.create_tags(Resources=resource_ids, Tags=ec2_tags)
    print(f"EC2 updated: {resource_ids}")


def update_ec2_instance(resp, req, tags, region):
    ids = []
    # Various event structures
    items = req.get("instancesSet", {}).get("items", [])
    ids   = [i["instanceId"] for i in items if "instanceId" in i]
    if not ids:
        instance_id = req.get("instanceId")
        if instance_id:
            ids = [instance_id]
    _ec2_tag(ids, tags, region)


def update_ec2_volume(resp, req, tags, region):
    vol_id = req.get("volumeId")
    if vol_id:
        _ec2_tag([vol_id], tags, region)


def update_ec2_security_group(resp, req, tags, region):
    sg_id = req.get("groupId")
    if sg_id:
        _ec2_tag([sg_id], tags, region)


def update_ec2_vpc(resp, req, tags, region):
    vpc_id = req.get("vpcId")
    if vpc_id:
        _ec2_tag([vpc_id], tags, region)


def update_ec2_subnet(resp, req, tags, region):
    subnet_id = req.get("subnetId")
    if subnet_id:
        _ec2_tag([subnet_id], tags, region)


def update_ec2_transit_gateway(resp, req, tags, region):
    tgw_id = req.get("transitGatewayId") or \
             (resp.get("transitGateway") or {}).get("transitGatewayId")
    if tgw_id:
        _ec2_tag([tgw_id], tags, region)


def update_ec2_launch_template(resp, req, tags, region):
    lt_id = req.get("launchTemplateId") or \
            (resp.get("launchTemplate") or {}).get("launchTemplateId")
    if lt_id:
        _ec2_tag([lt_id], tags, region)


def update_ec2_nat_gateway(resp, req, tags, region):
    ngw_id = req.get("natGatewayId")
    if ngw_id:
        _ec2_tag([ngw_id], tags, region)


# ---------------------------------------------------------------------------
# S3 Update Handler
# ---------------------------------------------------------------------------

def update_s3_bucket(resp, req, tags, region):
    bucket_name = req.get("bucketName")
    if not bucket_name:
        print("S3 update: could not determine bucket name")
        return
    s3 = boto3.client("s3", region_name=region)
    # Preserve existing tags
    try:
        existing = s3.get_bucket_tagging(Bucket=bucket_name).get("TagSet", [])
    except ClientError:
        existing = []
    existing_dict = {t["Key"]: t["Value"] for t in existing}
    existing_dict.update(tags)
    tag_set = [{"Key": k, "Value": v} for k, v in existing_dict.items()]
    s3.put_bucket_tagging(Bucket=bucket_name, Tagging={"TagSet": tag_set})
    print(f"S3 updated: {bucket_name}")


# ---------------------------------------------------------------------------
# RDS Update Handlers
# ---------------------------------------------------------------------------

def _rds_tag(arn: str, tags: dict, region: str):
    rds = boto3.client("rds", region_name=region)
    rds_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    rds.add_tags_to_resource(ResourceName=arn, Tags=rds_tags)
    print(f"RDS updated: {arn}")


def update_rds_db_instance(resp, req, tags, region):
    arn = (resp.get("dBInstance") or {}).get("dBInstanceArn")
    if not arn:
        db_id = req.get("dBInstanceIdentifier")
        if db_id:
            try:
                r = boto3.client("rds", region_name=region) \
                          .describe_db_instances(DBInstanceIdentifier=db_id)
                arn = r["DBInstances"][0]["DBInstanceArn"]
            except Exception as e:
                print(f"RDS describe failed: {e}")
                return
    if arn:
        _rds_tag(arn, tags, region)


def update_rds_db_cluster(resp, req, tags, region):
    arn = (resp.get("dBCluster") or {}).get("dBClusterArn")
    if not arn:
        cluster_id = req.get("dBClusterIdentifier")
        if cluster_id:
            try:
                r = boto3.client("rds", region_name=region) \
                          .describe_db_clusters(DBClusterIdentifier=cluster_id)
                arn = r["DBClusters"][0]["DBClusterArn"]
            except Exception as e:
                print(f"RDS cluster describe failed: {e}")
                return
    if arn:
        _rds_tag(arn, tags, region)


def update_rds_parameter_group(resp, req, tags, region):
    arn = (resp.get("dBParameterGroup") or {}).get("dBParameterGroupArn")
    if arn:
        _rds_tag(arn, tags, region)


# ---------------------------------------------------------------------------
# DynamoDB Update Handler
# ---------------------------------------------------------------------------

def update_dynamodb_table(resp, req, tags, region):
    arn = (resp.get("tableDescription") or {}).get("tableArn")
    if not arn:
        table_name = req.get("tableName")
        if table_name:
            try:
                r = boto3.client("dynamodb", region_name=region) \
                          .describe_table(TableName=table_name)
                arn = r["Table"]["TableArn"]
            except Exception as e:
                print(f"DynamoDB describe failed: {e}")
                return
    if arn:
        ddb = boto3.client("dynamodb", region_name=region)
        ddb_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ddb.tag_resource(ResourceArn=arn, Tags=ddb_tags)
        print(f"DynamoDB updated: {arn}")


# ---------------------------------------------------------------------------
# Lambda Update Handler
# ---------------------------------------------------------------------------

def update_lambda_function(resp, req, tags, region):
    arn = resp.get("functionArn")
    if not arn:
        func_name = req.get("functionName")
        if func_name:
            arn = func_name
    if arn:
        lmb = boto3.client("lambda", region_name=region)
        lmb.tag_resource(Resource=arn, Tags=tags)
        print(f"Lambda updated: {arn}")


# ---------------------------------------------------------------------------
# ECS Update Handlers
# ---------------------------------------------------------------------------

def update_ecs_cluster(resp, req, tags, region):
    arn = (resp.get("cluster") or {}).get("clusterArn")
    if arn:
        ecs = boto3.client("ecs", region_name=region)
        ecs_tags = [{"key": k, "value": v} for k, v in tags.items()]
        ecs.tag_resource(resourceArn=arn, tags=ecs_tags)
        print(f"ECS cluster updated: {arn}")


def update_ecs_service(resp, req, tags, region):
    arn = (resp.get("service") or {}).get("serviceArn")
    if arn:
        ecs = boto3.client("ecs", region_name=region)
        ecs_tags = [{"key": k, "value": v} for k, v in tags.items()]
        ecs.tag_resource(resourceArn=arn, tags=ecs_tags)
        print(f"ECS service updated: {arn}")


# ---------------------------------------------------------------------------
# EKS Update Handlers
# ---------------------------------------------------------------------------

def update_eks_cluster(resp, req, tags, region):
    arn = (resp.get("cluster") or {}).get("arn")
    if arn:
        eks = boto3.client("eks", region_name=region)
        eks.tag_resource(resourceArn=arn, tags=tags)
        print(f"EKS cluster updated: {arn}")


def update_eks_nodegroup(resp, req, tags, region):
    arn = (resp.get("nodegroup") or {}).get("nodegroupArn")
    if arn:
        eks = boto3.client("eks", region_name=region)
        eks.tag_resource(resourceArn=arn, tags=tags)
        print(f"EKS nodegroup updated: {arn}")


# ---------------------------------------------------------------------------
# ElastiCache Update Handlers
# ---------------------------------------------------------------------------

def update_elasticache_cluster(resp, req, tags, region):
    arn = (resp.get("cacheCluster") or {}).get("arn")
    if arn:
        ec = boto3.client("elasticache", region_name=region)
        ec_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ec.add_tags_to_resource(ResourceName=arn, Tags=ec_tags)
        print(f"ElastiCache cluster updated: {arn}")


def update_elasticache_replication_group(resp, req, tags, region):
    arn = (resp.get("replicationGroup") or {}).get("arn")
    if arn:
        ec = boto3.client("elasticache", region_name=region)
        ec_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ec.add_tags_to_resource(ResourceName=arn, Tags=ec_tags)
        print(f"ElastiCache replication group updated: {arn}")


# ---------------------------------------------------------------------------
# Redshift Update Handler
# ---------------------------------------------------------------------------

def update_redshift_cluster(resp, req, tags, region):
    cluster_id = (resp.get("cluster") or {}).get("clusterIdentifier") or \
                 req.get("clusterIdentifier")
    if not cluster_id:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:redshift:{region}:{account_id}:cluster:{cluster_id}"
    rs = boto3.client("redshift", region_name=region)
    rs_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    rs.create_tags(ResourceName=arn, Tags=rs_tags)
    print(f"Redshift cluster updated: {arn}")


# ---------------------------------------------------------------------------
# ELB Update Handlers
# ---------------------------------------------------------------------------

def update_elbv2_load_balancer(resp, req, tags, region):
    arn = req.get("loadBalancerArn")
    if arn:
        elbv2 = boto3.client("elbv2", region_name=region)
        elbv2_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        elbv2.add_tags(ResourceArns=[arn], Tags=elbv2_tags)
        print(f"ELBv2 updated: {arn}")


def update_elbv2_target_group(resp, req, tags, region):
    arn = req.get("targetGroupArn")
    if arn:
        elbv2 = boto3.client("elbv2", region_name=region)
        elbv2_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        elbv2.add_tags(ResourceArns=[arn], Tags=elbv2_tags)
        print(f"ELBv2 target group updated: {arn}")


# ---------------------------------------------------------------------------
# CloudFront Update Handler
# ---------------------------------------------------------------------------

def update_cloudfront_distribution(resp, req, tags, region):
    dist = resp.get("distribution") or resp.get("Distribution") or {}
    arn  = dist.get("aRN") or dist.get("ARN")
    if arn:
        cf = boto3.client("cloudfront", region_name="us-east-1")
        cf_tags = {"Items": [{"Key": k, "Value": v} for k, v in tags.items()]}
        cf.tag_resource(Resource=arn, Tags=cf_tags)
        print(f"CloudFront updated: {arn}")


# ---------------------------------------------------------------------------
# Route 53 Update Handler
# ---------------------------------------------------------------------------

def update_route53_hosted_zone(resp, req, tags, region):
    zone_id = (req.get("hostedZoneId") or "").split("/")[-1]
    if not zone_id:
        return
    r53 = boto3.client("route53")
    r53_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    r53.change_tags_for_resource(
        ResourceType="hostedzone",
        ResourceId=zone_id,
        AddTags=r53_tags
    )
    print(f"Route53 updated: {zone_id}")


# ---------------------------------------------------------------------------
# API Gateway Update Handlers
# ---------------------------------------------------------------------------

def update_apigateway_rest_api(resp, req, tags, region):
    api_id = req.get("restApiId") or resp.get("id")
    if api_id:
        arn = f"arn:aws:apigateway:{region}::/restapis/{api_id}"
        apigw = boto3.client("apigateway", region_name=region)
        apigw.tag_resource(resourceArn=arn, tags=tags)
        print(f"API Gateway v1 updated: {api_id}")


def update_apigatewayv2_api(resp, req, tags, region):
    api_id = req.get("apiId") or resp.get("apiId")
    if api_id:
        arn = f"arn:aws:apigateway:{region}::/apis/{api_id}"
        apigwv2 = boto3.client("apigatewayv2", region_name=region)
        apigwv2.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"API Gateway v2 updated: {api_id}")


def update_apigateway_stage(resp, req, tags, region):
    print("API Gateway stage update: skipping")


# ---------------------------------------------------------------------------
# SQS Update Handler
# ---------------------------------------------------------------------------

def update_sqs_queue(resp, req, tags, region):
    queue_url = req.get("queueUrl")
    if queue_url:
        sqs = boto3.client("sqs", region_name=region)
        sqs.tag_queue(QueueUrl=queue_url, Tags=tags)
        print(f"SQS updated: {queue_url}")


# ---------------------------------------------------------------------------
# SNS Update Handler
# ---------------------------------------------------------------------------

def update_sns_topic(resp, req, tags, region):
    arn = req.get("topicArn")
    if arn:
        sns = boto3.client("sns", region_name=region)
        for k, v in tags.items():
            sns.tag_resource(ResourceArn=arn, Tags=[{"Key": k, "Value": v}])
        print(f"SNS updated: {arn}")


# ---------------------------------------------------------------------------
# Kinesis / Firehose Update Handlers
# ---------------------------------------------------------------------------

def update_kinesis_stream(resp, req, tags, region):
    stream_arn = req.get("streamARN")
    if not stream_arn:
        stream_name = req.get("streamName")
        if stream_name:
            account_id = boto3.client("sts").get_caller_identity()["Account"]
            stream_arn = f"arn:aws:kinesis:{region}:{account_id}:stream/{stream_name}"
    if stream_arn:
        kinesis = boto3.client("kinesis", region_name=region)
        kinesis.add_tags_to_stream(StreamARN=stream_arn, Tags=tags)
        print(f"Kinesis updated: {stream_arn}")


def update_firehose_delivery_stream(resp, req, tags, region):
    stream_name = req.get("deliveryStreamName")
    if stream_name:
        fh = boto3.client("firehose", region_name=region)
        fh_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        fh.tag_delivery_stream(DeliveryStreamName=stream_name, Tags=fh_tags)
        print(f"Firehose updated: {stream_name}")


# ---------------------------------------------------------------------------
# MSK Update Handler
# ---------------------------------------------------------------------------

def update_msk_cluster(resp, req, tags, region):
    arn = req.get("clusterArn") or resp.get("clusterArn")
    if arn:
        msk = boto3.client("kafka", region_name=region)
        msk.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"MSK updated: {arn}")


# ---------------------------------------------------------------------------
# KMS Update Handler
# ---------------------------------------------------------------------------

def update_kms_key(resp, req, tags, region):
    key_id = req.get("keyId")
    if key_id:
        kms = boto3.client("kms", region_name=region)
        kms_tags = [{"TagKey": k, "TagValue": v} for k, v in tags.items()]
        kms.tag_resource(KeyId=key_id, Tags=kms_tags)
        print(f"KMS updated: {key_id}")


# ---------------------------------------------------------------------------
# Secrets Manager Update Handler
# ---------------------------------------------------------------------------

def update_secretsmanager_secret(resp, req, tags, region):
    arn = resp.get("aRN") or resp.get("ARN") or req.get("secretId")
    if arn:
        sm = boto3.client("secretsmanager", region_name=region)
        sm_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        sm.tag_resource(SecretId=arn, Tags=sm_tags)
        print(f"Secrets Manager updated: {arn}")


# ---------------------------------------------------------------------------
# WAF Update Handlers
# ---------------------------------------------------------------------------

def _waf_update(arn: str, tags: dict, region: str):
    wafv2 = boto3.client("wafv2", region_name=region)
    waf_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    wafv2.tag_resource(ResourceARN=arn, Tags=waf_tags)
    print(f"WAF updated: {arn}")


def update_waf_web_acl(resp, req, tags, region):
    arn = (resp.get("nextWebACL") or {}).get("aRN") or req.get("id")
    if arn and arn.startswith("arn:"):
        _waf_update(arn, tags, region)


def update_waf_ip_set(resp, req, tags, region):
    arn = (resp.get("nextIPSet") or {}).get("aRN")
    if arn:
        _waf_update(arn, tags, region)


def update_waf_rule_group(resp, req, tags, region):
    arn = (resp.get("nextRuleGroup") or {}).get("aRN")
    if arn:
        _waf_update(arn, tags, region)


# ---------------------------------------------------------------------------
# EFS Update Handler
# ---------------------------------------------------------------------------

def update_efs_filesystem(resp, req, tags, region):
    fs_id = req.get("fileSystemId") or resp.get("fileSystemId")
    if fs_id:
        efs = boto3.client("efs", region_name=region)
        efs_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        efs.tag_resource(ResourceId=fs_id, Tags=efs_tags)
        print(f"EFS updated: {fs_id}")


# ---------------------------------------------------------------------------
# FSx Update Handler
# ---------------------------------------------------------------------------

def update_fsx_filesystem(resp, req, tags, region):
    arn = (resp.get("fileSystem") or {}).get("resourceARN")
    if not arn:
        fs_id = req.get("fileSystemId")
        if fs_id:
            account_id = boto3.client("sts").get_caller_identity()["Account"]
            arn = f"arn:aws:fsx:{region}:{account_id}:file-system/{fs_id}"
    if arn:
        fsx = boto3.client("fsx", region_name=region)
        fsx_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        fsx.tag_resource(ResourceARN=arn, Tags=fsx_tags)
        print(f"FSx updated: {arn}")


# ---------------------------------------------------------------------------
# CodeBuild Update Handler
# ---------------------------------------------------------------------------

def update_codebuild_project(resp, req, tags, region):
    arn = (resp.get("project") or {}).get("arn")
    if not arn:
        name = req.get("name")
        if name:
            account_id = boto3.client("sts").get_caller_identity()["Account"]
            arn = f"arn:aws:codebuild:{region}:{account_id}:project/{name}"
    if arn:
        cb = boto3.client("codebuild", region_name=region)
        cb_tags = [{"key": k, "value": v} for k, v in tags.items()]
        project_name = arn.split(":")[-1]
        cb.update_project(name=project_name, tags=cb_tags)
        print(f"CodeBuild updated: {arn}")


# ---------------------------------------------------------------------------
# CodePipeline Update Handler
# ---------------------------------------------------------------------------

def update_codepipeline_pipeline(resp, req, tags, region):
    name = (req.get("pipeline") or {}).get("name")
    if not name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:codepipeline:{region}:{account_id}:{name}"
    cp = boto3.client("codepipeline", region_name=region)
    cp_tags = [{"key": k, "value": v} for k, v in tags.items()]
    cp.tag_resource(resourceArn=arn, tags=cp_tags)
    print(f"CodePipeline updated: {arn}")


# ---------------------------------------------------------------------------
# Glue Update Handlers
# ---------------------------------------------------------------------------

def update_glue_job(resp, req, tags, region):
    job_name = req.get("jobName") or req.get("name")
    if not job_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:glue:{region}:{account_id}:job/{job_name}"
    glue = boto3.client("glue", region_name=region)
    glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
    print(f"Glue job updated: {arn}")


def update_glue_crawler(resp, req, tags, region):
    crawler_name = req.get("name")
    if not crawler_name:
        return
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    arn = f"arn:aws:glue:{region}:{account_id}:crawler/{crawler_name}"
    glue = boto3.client("glue", region_name=region)
    glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
    print(f"Glue crawler updated: {arn}")


def update_glue_table(resp, req, tags, region):
    db_name    = req.get("databaseName")
    table_name = (req.get("tableInput") or {}).get("name")
    if db_name and table_name:
        account_id = boto3.client("sts").get_caller_identity()["Account"]
        arn = f"arn:aws:glue:{region}:{account_id}:table/{db_name}/{table_name}"
        glue = boto3.client("glue", region_name=region)
        glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
        print(f"Glue table updated: {arn}")


def update_glue_database(resp, req, tags, region):
    db_name = req.get("name")
    if db_name:
        account_id = boto3.client("sts").get_caller_identity()["Account"]
        arn = f"arn:aws:glue:{region}:{account_id}:database/{db_name}"
        glue = boto3.client("glue", region_name=region)
        glue.tag_resource(ResourceArn=arn, TagsToAdd=tags)
        print(f"Glue database updated: {arn}")


# ---------------------------------------------------------------------------
# OpenSearch Update Handler
# ---------------------------------------------------------------------------

def update_opensearch_domain(resp, req, tags, region):
    arn = (resp.get("domainConfig") or {}).get("aRN") or \
          (resp.get("domainStatus") or {}).get("aRN")
    if not arn:
        domain_name = req.get("domainName")
        if domain_name:
            account_id = boto3.client("sts").get_caller_identity()["Account"]
            arn = f"arn:aws:es:{region}:{account_id}:domain/{domain_name}"
    if arn:
        os_client = boto3.client("opensearch", region_name=region)
        os_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        os_client.add_tags(ARN=arn, TagList=os_tags)
        print(f"OpenSearch updated: {arn}")


# ---------------------------------------------------------------------------
# EMR Update Handler
# ---------------------------------------------------------------------------

def update_emr_cluster(resp, req, tags, region):
    cluster_id = req.get("clusterId") or resp.get("clusterId")
    if cluster_id:
        emr = boto3.client("emr", region_name=region)
        emr_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        emr.add_tags(ResourceId=cluster_id, Tags=emr_tags)
        print(f"EMR updated: {cluster_id}")


# ---------------------------------------------------------------------------
# SageMaker Update Handlers
# ---------------------------------------------------------------------------

def _sagemaker_update(arn: str, tags: dict, region: str):
    sm = boto3.client("sagemaker", region_name=region)
    sm_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
    sm.add_tags(ResourceArn=arn, Tags=sm_tags)
    print(f"SageMaker updated: {arn}")


def update_sagemaker_notebook(resp, req, tags, region):
    arn = resp.get("notebookInstanceArn")
    if arn:
        _sagemaker_update(arn, tags, region)


def update_sagemaker_endpoint(resp, req, tags, region):
    arn = resp.get("endpointArn")
    if arn:
        _sagemaker_update(arn, tags, region)


def update_sagemaker_training_job(resp, req, tags, region):
    arn = resp.get("trainingJobArn")
    if arn:
        _sagemaker_update(arn, tags, region)


# ---------------------------------------------------------------------------
# CloudFormation Update Handler
# ---------------------------------------------------------------------------

def update_cloudformation_stack(resp, req, tags, region):
    stack_id = resp.get("stackId") or req.get("stackName")
    if not stack_id:
        return
    cfn = boto3.client("cloudformation", region_name=region)
    try:
        stacks   = cfn.describe_stacks(StackName=stack_id)["Stacks"]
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
    print(f"CloudFormation updated: {stack_id}")


# ---------------------------------------------------------------------------
# SSM Update Handler
# ---------------------------------------------------------------------------

def update_ssm_parameter(resp, req, tags, region):
    param_name = req.get("name")
    if param_name:
        ssm = boto3.client("ssm", region_name=region)
        ssm_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ssm.add_tags_to_resource(ResourceType="Parameter",
                                 ResourceId=param_name,
                                 Tags=ssm_tags)
        print(f"SSM parameter updated: {param_name}")


# ---------------------------------------------------------------------------
# IAM Update Handlers
# ---------------------------------------------------------------------------

def update_iam_role(resp, req, tags, region):
    role_name = req.get("roleName")
    if role_name:
        iam = boto3.client("iam")
        iam_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        iam.tag_role(RoleName=role_name, Tags=iam_tags)
        print(f"IAM role updated: {role_name}")


def update_iam_user(resp, req, tags, region):
    user_name = req.get("userName")
    if user_name:
        iam = boto3.client("iam")
        iam_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        iam.tag_user(UserName=user_name, Tags=iam_tags)
        print(f"IAM user updated: {user_name}")


# ---------------------------------------------------------------------------
# Batch Update Handlers
# ---------------------------------------------------------------------------

def update_batch_compute_environment(resp, req, tags, region):
    arn = resp.get("computeEnvironmentArn") or req.get("computeEnvironment")
    if arn and arn.startswith("arn:"):
        batch = boto3.client("batch", region_name=region)
        batch.tag_resource(resourceArn=arn, tags=tags)
        print(f"Batch compute environment updated: {arn}")


def update_batch_job_queue(resp, req, tags, region):
    arn = resp.get("jobQueueArn") or req.get("jobQueue")
    if arn and arn.startswith("arn:"):
        batch = boto3.client("batch", region_name=region)
        batch.tag_resource(resourceArn=arn, tags=tags)
        print(f"Batch job queue updated: {arn}")


# ---------------------------------------------------------------------------
# Step Functions Update Handler
# ---------------------------------------------------------------------------

def update_stepfunctions_state_machine(resp, req, tags, region):
    arn = req.get("stateMachineArn")
    if arn:
        sf = boto3.client("stepfunctions", region_name=region)
        sf_tags = [{"key": k, "value": v} for k, v in tags.items()]
        sf.tag_resource(resourceArn=arn, tags=sf_tags)
        print(f"Step Functions updated: {arn}")


# ---------------------------------------------------------------------------
# AppSync Update Handler
# ---------------------------------------------------------------------------

def update_appsync_graphql_api(resp, req, tags, region):
    arn = (resp.get("graphqlApi") or {}).get("arn")
    if arn:
        appsync = boto3.client("appsync", region_name=region)
        appsync.tag_resource(resourceArn=arn, tags=tags)
        print(f"AppSync updated: {arn}")


# ---------------------------------------------------------------------------
# ECR Update Handler
# ---------------------------------------------------------------------------

def update_ecr_repository(resp, req, tags, region):
    arn = (resp.get("repository") or {}).get("repositoryArn")
    if arn:
        ecr = boto3.client("ecr", region_name=region)
        ecr_tags = [{"Key": k, "Value": v} for k, v in tags.items()]
        ecr.tag_resource(resourceArn=arn, tags=ecr_tags)
        print(f"ECR updated: {arn}")


# ---------------------------------------------------------------------------
# Backup Update Handlers
# ---------------------------------------------------------------------------

def update_backup_plan(resp, req, tags, region):
    arn = resp.get("backupPlanArn")
    if arn:
        backup = boto3.client("backup", region_name=region)
        backup.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"Backup plan updated: {arn}")


def update_backup_vault(resp, req, tags, region):
    vault_name = req.get("backupVaultName")
    if vault_name:
        account_id = boto3.client("sts").get_caller_identity()["Account"]
        arn = f"arn:aws:backup:{region}:{account_id}:backup-vault:{vault_name}"
        backup = boto3.client("backup", region_name=region)
        backup.tag_resource(ResourceArn=arn, Tags=tags)
        print(f"Backup vault updated: {arn}")


# ---------------------------------------------------------------------------
# Handler dispatch table
# ---------------------------------------------------------------------------

UPDATE_HANDLERS = {
    # EC2
    "ec2_instance":             update_ec2_instance,
    "ec2_volume":               update_ec2_volume,
    "ec2_security_group":       update_ec2_security_group,
    "ec2_vpc":                  update_ec2_vpc,
    "ec2_subnet":               update_ec2_subnet,
    "ec2_transit_gateway":      update_ec2_transit_gateway,
    "ec2_launch_template":      update_ec2_launch_template,
    "ec2_nat_gateway":          update_ec2_nat_gateway,
    # S3
    "s3_bucket":                update_s3_bucket,
    # RDS
    "rds_db_instance":          update_rds_db_instance,
    "rds_db_cluster":           update_rds_db_cluster,
    "rds_parameter_group":      update_rds_parameter_group,
    # DynamoDB
    "dynamodb_table":           update_dynamodb_table,
    # Lambda
    "lambda_function":          update_lambda_function,
    # ECS
    "ecs_cluster":              update_ecs_cluster,
    "ecs_service":              update_ecs_service,
    # EKS
    "eks_cluster":              update_eks_cluster,
    "eks_nodegroup":            update_eks_nodegroup,
    # ElastiCache
    "elasticache_cluster":              update_elasticache_cluster,
    "elasticache_replication_group":    update_elasticache_replication_group,
    # Redshift
    "redshift_cluster":         update_redshift_cluster,
    # ELB
    "elbv2_load_balancer":      update_elbv2_load_balancer,
    "elbv2_target_group":       update_elbv2_target_group,
    # CloudFront
    "cloudfront_distribution":  update_cloudfront_distribution,
    # Route53
    "route53_hosted_zone":      update_route53_hosted_zone,
    # API Gateway
    "apigateway_rest_api":      update_apigateway_rest_api,
    "apigatewayv2_api":         update_apigatewayv2_api,
    "apigateway_stage":         update_apigateway_stage,
    # SQS
    "sqs_queue":                update_sqs_queue,
    # SNS
    "sns_topic":                update_sns_topic,
    # Kinesis / Firehose
    "kinesis_stream":           update_kinesis_stream,
    "firehose_delivery_stream": update_firehose_delivery_stream,
    # MSK
    "msk_cluster":              update_msk_cluster,
    # KMS
    "kms_key":                  update_kms_key,
    # Secrets Manager
    "secretsmanager_secret":    update_secretsmanager_secret,
    # WAF
    "waf_web_acl":              update_waf_web_acl,
    "waf_ip_set":               update_waf_ip_set,
    "waf_rule_group":           update_waf_rule_group,
    # EFS
    "efs_filesystem":           update_efs_filesystem,
    # FSx
    "fsx_filesystem":           update_fsx_filesystem,
    # CodeBuild
    "codebuild_project":        update_codebuild_project,
    # CodePipeline
    "codepipeline_pipeline":    update_codepipeline_pipeline,
    # Glue
    "glue_job":                 update_glue_job,
    "glue_crawler":             update_glue_crawler,
    "glue_table":               update_glue_table,
    "glue_database":            update_glue_database,
    # OpenSearch
    "opensearch_domain":        update_opensearch_domain,
    # EMR
    "emr_cluster":              update_emr_cluster,
    # SageMaker
    "sagemaker_notebook":       update_sagemaker_notebook,
    "sagemaker_endpoint":       update_sagemaker_endpoint,
    "sagemaker_training_job":   update_sagemaker_training_job,
    # CloudFormation
    "cloudformation_stack":     update_cloudformation_stack,
    # SSM
    "ssm_parameter":            update_ssm_parameter,
    # IAM
    "iam_role":                 update_iam_role,
    "iam_user":                 update_iam_user,
    # Batch
    "batch_compute_environment":update_batch_compute_environment,
    "batch_job_queue":          update_batch_job_queue,
    # Step Functions
    "stepfunctions_state_machine": update_stepfunctions_state_machine,
    # AppSync
    "appsync_graphql_api":      update_appsync_graphql_api,
    # ECR
    "ecr_repository":           update_ecr_repository,
    # Backup
    "backup_plan":              update_backup_plan,
    "backup_vault":             update_backup_vault,
}
