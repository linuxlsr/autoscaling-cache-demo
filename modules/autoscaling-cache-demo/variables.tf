variable "name" {
  description = "Base name for all resources, e.g. study-buddy-demo"
  type        = string
}

variable "vpc_id" {
  description = "Existing VPC to deploy into — this module composes with your network, it doesn't build one"
  type        = string
}

variable "public_subnet_ids" {
  description = "Public subnets for the ALB (needs an internet gateway route)"
  type        = list(string)
}

variable "app_subnet_ids" {
  description = "Private subnets for the Fargate tasks (needs a NAT gateway route for image pulls/logs)"
  type        = list(string)
}

variable "data_subnet_ids" {
  description = "Private subnets for RDS + ElastiCache (no route to the internet required)"
  type        = list(string)
}

variable "container_image" {
  description = "Image URI for the shortener app, e.g. <account>.dkr.ecr.<region>.amazonaws.com/autoscaling-cache-demo:latest"
  type        = string
}

variable "container_port" {
  type    = number
  default = 8000
}

variable "db_engine" {
  description = "postgres or mysql — the app's psycopg2 client assumes postgres; swap the driver in app/shortener/app.py if you change this"
  type        = string
  default     = "postgres"
}

variable "db_engine_version" {
  type    = string
  default = "16.4"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_name" {
  type    = string
  default = "shortener"
}

variable "db_username" {
  type    = string
  default = "shortener_app"
}

variable "db_password" {
  description = "Demo shortcut: a plain sensitive variable. Production should pull this from aws_secretsmanager_secret_version and reference it via the ECS task definition's `secrets` block instead of `environment` — see docs/AUTOSCALING_CACHE_PRIMER.md's hardening section."
  type        = string
  sensitive   = true
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "min_capacity" {
  description = "Floor for ECS service desired count — never scale below this even at zero traffic"
  type        = number
  default     = 1
}

variable "max_capacity" {
  type    = number
  default = 4
}

variable "desired_count" {
  description = "Starting desired count before autoscaling takes over"
  type        = number
  default     = 1
}

variable "requests_per_task_target" {
  description = "Target value for the ALBRequestCountPerTarget scaling metric — the app scales out when average requests-per-task-per-minute crosses this"
  type        = number
  default     = 100
}

variable "log_retention_days" {
  description = "Short retention on purpose — this is a teardown-after-use demo, not a standing service"
  type        = number
  default     = 7
}

variable "tags" {
  type    = map(string)
  default = {}
}
