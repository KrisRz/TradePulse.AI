# TradePulse serverless bot — shared pieces of the stack.
#
# Deliberately a SEPARATE Terraform root from infra/ (the App Runner stack):
# different lifecycle, near-zero cost, and applying infra/ as committed would
# destructively rename tables. This file holds what every channel shares: the
# DynamoDB table, the alert topic and common variables. The one live channel is
# in kraken_paper.tf. The Binance channels (1d paper bot, 4h demo, shadow) were
# removed on 2026-12-02; their history stays in the table.
#
# State: S3, versioned and encrypted (migrated 2026-07-28). It used to be a
# single file on one laptop — losing it meant rebuilding this whole stack by
# hand against live resources. Bootstrap the bucket with
# `scripts/bootstrap_tf_backend.sh` (it cannot live in this state, since it is
# what stores it).

terraform {
  required_version = ">= 1.10" # use_lockfile (S3 conditional-write locking)
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  backend "s3" {
    bucket = "tradepulse-tfstate-590183672693"
    key    = "infra-serverless/terraform.tfstate"
    region = "eu-west-2"

    encrypt = true
    # Locking via S3 conditional writes — no DynamoDB lock table to run or pay
    # for. Requires Terraform >= 1.10 (pinned above).
    use_lockfile = true
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = "tradepulse"
      Stack     = "serverless-paper-bot"
      ManagedBy = "terraform"
    }
  }
}

variable "aws_region" {
  type    = string
  default = "eu-west-2"
}

variable "alert_email" {
  description = "Email for Lambda failure alerts (SNS subscription must be confirmed)"
  type        = string
  default     = "krisgrzepka@gmail.com"
}

# AWS managed pandas/numpy layer for python3.11 in eu-west-2
variable "pandas_layer_arn" {
  type    = string
  default = "arn:aws:lambda:eu-west-2:336392948345:layer:AWSSDKPandas-Python311:21"
}

# Shared by every channel (moved here from shadow.tf when the Binance channels
# were removed, 2026-12-02).
data "aws_caller_identity" "current" {}

variable "healthcheck_param_prefix" {
  description = <<-EOT
    SSM prefix holding dead-man switch ping URLs, one per channel
    (`<prefix>/paper-kraken`).

    OPTIONAL by design — a missing parameter means the feature is simply off and
    the bot runs exactly as before. Every alarm this system owns lives in the
    same AWS account it watches, so none of them can see that account go away;
    this is the one signal that fires on ABSENCE, from outside.

    A ping URL is effectively a write-only secret — anyone holding it can silence
    the alert — which is why it lives in SSM and never in tfstate.
  EOT
  type        = string
  default     = "/tradepulse/healthcheck"
}

locals {
  # Historic name of the removed 1d bot. Kept because the alert topic is named
  # after it and renaming the topic means a new e-mail confirmation.
  function_name = "tradepulse-paper-bot"
  table_name    = "tradepulse_paper_bot"
}

# ---------------------------------------------------------------- DynamoDB --
# State + decision log, single on-demand table:
#   pk = "<symbol>_<timeframe>", sk = "state" | "decision#<bar>"
resource "aws_dynamodb_table" "paper_bot" {
  name         = local.table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"
  range_key    = "sk"

  attribute {
    name = "pk"
    type = "S"
  }

  attribute {
    name = "sk"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  # The M5 evidence base lives here: live, timestamped decisions that cannot be
  # recreated after the fact. PITR only covers 35 days; the paper window is 56+.
  deletion_protection_enabled = true
}

# ------------------------------------------------------------------ Alarm --
resource "aws_sns_topic" "alerts" {
  name = "${local.function_name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ---------------------------------------------------------------- Outputs --
output "dynamodb_table" {
  value = aws_dynamodb_table.paper_bot.name
}
