# AWS Deployment Guide — AI Travel Planning App (LangGraph + MCP)

This guide covers building the production container (`aws/Dockerfile.prod`), pushing it to **Amazon ECR**, provisioning **Amazon RDS (PostgreSQL)** and **AWS Secrets Manager**, and deploying on **AWS ECS (Fargate)** (or **EC2**).

---

## Prerequisites

- AWS CLI v2 configured (`aws configure`) with permissions for ECR, ECS, RDS, IAM, Secrets Manager, and CloudWatch Logs.
- Docker installed locally.
- Replace the placeholder variables below before running commands.

```bash
export AWS_REGION="us-east-1"
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export ECR_REPO="ai-travel-planner"
export IMAGE_TAG="v1.0.0"
export CLUSTER_NAME="travel-planner-cluster"
export SERVICE_NAME="travel-planner-svc"
export SECRET_NAME="prod/travel-planner/env"
```

---

## 1. Build & Push Image to Amazon ECR

### Create ECR repository
```bash
aws ecr create-repository \
  --repository-name "$ECR_REPO" \
  --image-scanning-configuration scanOnPush=true \
  --region "$AWS_REGION"
```

### Authenticate Docker to ECR
```bash
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
```

### Build production multi-stage image & push
Run from the repository root:
```bash
docker build -f aws/Dockerfile.prod -t "${ECR_REPO}:${IMAGE_TAG}" .

docker tag "${ECR_REPO}:${IMAGE_TAG}" \
  "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:${IMAGE_TAG}"

docker push \
  "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:${IMAGE_TAG}"
```

---

## 2. Provision Amazon RDS (PostgreSQL 15)

Create a PostgreSQL instance in your private subnets (replace `<DB_PASSWORD>`, `<DB_SUBNET_GROUP>`, and `<RDS_SECURITY_GROUP_ID>`):

```bash
aws rds create-db-instance \
  --db-instance-identifier travel-planner-pg \
  --db-instance-class db.t4g.micro \
  --engine postgres \
  --engine-version 15 \
  --allocated-storage 20 \
  --master-username postgres \
  --master-user-password "<DB_PASSWORD>" \
  --db-name langgraph_memory_demo \
  --db-subnet-group-name "<DB_SUBNET_GROUP>" \
  --vpc-security-group-ids "<RDS_SECURITY_GROUP_ID>" \
  --no-publicly-accessible \
  --backup-retention-period 7 \
  --storage-encrypted \
  --region "$AWS_REGION"
```

Wait until available and fetch the endpoint:
```bash
aws rds wait db-instance-available \
  --db-instance-identifier travel-planner-pg \
  --region "$AWS_REGION"

export RDS_ENDPOINT=$(aws rds describe-db-instances \
  --db-instance-identifier travel-planner-pg \
  --query "DBInstances[0].Endpoint.Address" \
  --output text \
  --region "$AWS_REGION")
```

> Ensure `<RDS_SECURITY_GROUP_ID>` allows inbound TCP `5432` **only** from the ECS/EC2 task security group.

---

## 3. Store API Keys & Database URL in AWS Secrets Manager

Store all secrets as a single JSON secret (never bake `.env` into Docker images):

```bash
aws secretsmanager create-secret \
  --name "$SECRET_NAME" \
  --description "API keys and RDS connection string for AI Travel Planner" \
  --secret-string "{
    \"GROQ_API_KEY\": \"<YOUR_GROQ_API_KEY>\",
    \"TAVILY_API_KEY\": \"<YOUR_TAVILY_API_KEY>\",
    \"AVIATIONSTACK_API_KEY\": \"<YOUR_AVIATIONSTACK_API_KEY>\",
    \"AVIATION_STACK_API_KEY\": \"<YOUR_AVIATIONSTACK_API_KEY>\",
    \"OPENWEATHERMAP_API_KEY\": \"<YOUR_OPENWEATHERMAP_API_KEY>\",
    \"OPENWEATHER_API_KEY\": \"<YOUR_OPENWEATHERMAP_API_KEY>\",
    \"DATABASE_URL\": \"postgresql://postgres:<DB_PASSWORD>@${RDS_ENDPOINT}:5432/langgraph_memory_demo?sslmode=require\"
  }" \
  --region "$AWS_REGION"
```

Capture the secret ARN:
```bash
export SECRET_ARN=$(aws secretsmanager describe-secret \
  --secret-id "$SECRET_NAME" \
  --query ARN \
  --output text \
  --region "$AWS_REGION")
```

---

## 4. Deploy to AWS ECS (Fargate)

### 4.1 Create CloudWatch Log Group & ECS Cluster
```bash
aws logs create-log-group \
  --log-group-name "/ecs/${ECR_REPO}" \
  --region "$AWS_REGION"

aws ecs create-cluster \
  --cluster-name "$CLUSTER_NAME" \
  --region "$AWS_REGION"
```

### 4.2 Ensure Task Execution Role can read Secrets Manager
Attach `AmazonECSTaskExecutionRolePolicy` plus an inline policy granting `secretsmanager:GetSecretValue` on `$SECRET_ARN` to your `ecsTaskExecutionRole`.

### 4.3 Register Task Definition (`task-def.json`)
```bash
cat <<EOF > task-def.json
{
  "family": "${ECR_REPO}",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "1024",
  "memory": "2048",
  "executionRoleArn": "arn:aws:iam::${AWS_ACCOUNT_ID}:role/ecsTaskExecutionRole",
  "containerDefinitions": [
    {
      "name": "travel-app",
      "image": "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:${IMAGE_TAG}",
      "essential": true,
      "portMappings": [
        { "containerPort": 6042, "protocol": "tcp" }
      ],
      "secrets": [
        { "name": "GROQ_API_KEY",           "valueFrom": "${SECRET_ARN}:GROQ_API_KEY::" },
        { "name": "TAVILY_API_KEY",         "valueFrom": "${SECRET_ARN}:TAVILY_API_KEY::" },
        { "name": "AVIATIONSTACK_API_KEY",  "valueFrom": "${SECRET_ARN}:AVIATIONSTACK_API_KEY::" },
        { "name": "AVIATION_STACK_API_KEY", "valueFrom": "${SECRET_ARN}:AVIATION_STACK_API_KEY::" },
        { "name": "OPENWEATHERMAP_API_KEY", "valueFrom": "${SECRET_ARN}:OPENWEATHERMAP_API_KEY::" },
        { "name": "OPENWEATHER_API_KEY",    "valueFrom": "${SECRET_ARN}:OPENWEATHER_API_KEY::" },
        { "name": "DATABASE_URL",           "valueFrom": "${SECRET_ARN}:DATABASE_URL::" }
      ],
      "healthCheck": {
        "command": ["CMD-SHELL", "curl -f http://localhost:6042/_stcore/health || exit 1"],
        "interval": 30,
        "timeout": 10,
        "retries": 3,
        "startPeriod": 20
      },
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/${ECR_REPO}",
          "awslogs-region": "${AWS_REGION}",
          "awslogs-stream-prefix": "ecs"
        }
      }
    }
  ]
}
EOF

aws ecs register-task-definition \
  --cli-input-json file://task-def.json \
  --region "$AWS_REGION"
```

### 4.4 Create ECS Service behind an Application Load Balancer (ALB)
Configure an ALB target group (target type `ip`, port `6042`, health check path `/_stcore/health`, **sticky sessions enabled** for Streamlit WebSockets):

```bash
aws ecs create-service \
  --cluster "$CLUSTER_NAME" \
  --service-name "$SERVICE_NAME" \
  --task-definition "$ECR_REPO" \
  --desired-count 1 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[<SUBNET_1>,<SUBNET_2>],securityGroups=[<APP_SG_ID>],assignPublicIp=DISABLED}" \
  --load-balancers "targetGroupArn=<ALB_TARGET_GROUP_ARN>,containerName=travel-app,containerPort=6042" \
  --region "$AWS_REGION"
```

---

## 5. Alternative: Deploy on EC2 with Docker

On an Amazon Linux 2023 / Ubuntu EC2 instance with an IAM Instance Profile allowing `ecr:GetAuthorizationToken`, `ecr:BatchGetImage`, and `secretsmanager:GetSecretValue`:

```bash
# Pull image from ECR
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

docker pull "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:${IMAGE_TAG}"

# Fetch secrets into a root-only runtime env file
aws secretsmanager get-secret-value \
  --secret-id "$SECRET_NAME" \
  --query SecretString \
  --output text \
  --region "$AWS_REGION" \
  | jq -r 'to_entries|map("\(.key)=\(.value)")|.[]' > /etc/travel-planner.env
chmod 600 /etc/travel-planner.env

# Run container (reverse-proxy with Nginx/Caddy + TLS on port 443 -> 6041)
docker run -d \
  --name travel-app \
  --restart unless-stopped \
  -p 6041:6042 \
  --env-file /etc/travel-planner.env \
  "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO}:${IMAGE_TAG}"
```

---

## 6. Post-Deployment Verification

```bash
# Check ECS service status
aws ecs describe-services \
  --cluster "$CLUSTER_NAME" \
  --services "$SERVICE_NAME" \
  --region "$AWS_REGION" \
  --query "services[0].{status:status,running:runningCount,desired:desiredCount}"

# Tail application logs
aws logs tail "/ecs/${ECR_REPO}" --follow --region "$AWS_REGION"
```
