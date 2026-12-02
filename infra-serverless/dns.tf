# DNS for tradepulseai.co.uk: the hosted zone and the registrar's nameservers.
# The site itself (apex + www) lives in its own root, infra-site/.
#
# Until 2026-12-02 this file also held bot.tradepulseai.co.uk (CloudFront in
# front of the 1d paper bot's status Lambda); it went away with the Binance
# channels (docs/BINANCE_CLOSING_REPORT_2026-12-02.md).

provider "aws" {
  # Kept only so Terraform can destroy the bot certificate that used it;
  # remove once that resource is gone from state.
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project   = "tradepulse"
      Stack     = "serverless-paper-bot"
      ManagedBy = "terraform"
    }
  }
}

variable "domain_name" {
  type    = string
  default = "tradepulseai.co.uk"
}

# ------------------------------------------------------------------- Zone --
resource "aws_route53_zone" "main" {
  name    = var.domain_name
  comment = "TradePulse — recreated 2026-07-16 (original zone deleted in teardown)"
}

# Point the Route53 Domains registrar at the new zone's nameservers.
resource "aws_route53domains_registered_domain" "main" {
  domain_name = var.domain_name

  dynamic "name_server" {
    for_each = aws_route53_zone.main.name_servers
    content {
      name = name_server.value
    }
  }
}

output "zone_nameservers" {
  value = aws_route53_zone.main.name_servers
}
