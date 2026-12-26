terraform {
  required_version = ">= 1.6"
  required_providers {
    yandex = {
      source  = "yandex-cloud/yandex"
      version = "0.250.0"
    }
  }
}

provider "yandex" {
  folder_id = var.folder_id
}

variable "folder_id" { type = string }
variable "domain" { type = string }
variable "dns_zone_id" { type = string }

resource "yandex_cm_certificate" "student" {
  name    = "wildcard-${replace(var.domain, ".", "-")}"
  domains = [var.domain, "*.${var.domain}"]
  managed {
    challenge_type = "DNS_CNAME"
  }
}

resource "yandex_dns_recordset" "challenge" {
  zone_id = var.dns_zone_id
  name    = yandex_cm_certificate.student.challenges[0].dns_name
  type    = "CNAME"
  ttl     = 60
  data    = [yandex_cm_certificate.student.challenges[0].dns_value]
}

output "cert_id" { value = yandex_cm_certificate.student.id }
