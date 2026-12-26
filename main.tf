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
variable "bucket_name" { type = string }
variable "cert_id" { type = string }

locals {
  site    = trimsuffix(var.bucket_name, ".")
  zone    = trimsuffix(var.domain, ".")
  by_name = trimsuffix(var.dns_zone_id, ".") == local.site
  zone_id = local.by_name ? data.yandex_dns_zone.student[0].id : var.dns_zone_id
  label   = split(".", local.zone)[0]
}

# В задании dns_zone_id описан как FQDN сайта. Поддерживаем и настоящий ID.
data "yandex_dns_zone" "student" {
  count = local.by_name ? 1 : 0
  name  = local.label
}

resource "yandex_storage_bucket" "photos" {
  bucket        = var.bucket_name
  folder_id     = var.folder_id
  force_destroy = false

  anonymous_access_flags {
    read        = true
    list        = false
    config_read = false
  }

  website {
    index_document = "index.html"
    error_document = "error.html"
  }

  dynamic "https" {
    for_each = var.cert_id == "" ? [] : [var.cert_id]
    content {
      certificate_id = https.value
    }
  }

  lifecycle {
    precondition {
      condition     = local.site == "photos.${local.zone}" && local.site == var.bucket_name
      error_message = "Имя бакета должно совпадать с именем photos.<domain> без точки в конце."
    }
  }
}

resource "yandex_dns_recordset" "photos" {
  zone_id = local.zone_id
  name    = "${local.site}."
  type    = "CNAME"
  ttl     = 60
  data    = ["${yandex_storage_bucket.photos.bucket}.website.yandexcloud.net."]
}

resource "yandex_iam_service_account" "client" {
  name = "${local.label}-cloudphoto"
}

resource "yandex_storage_bucket_iam_binding" "client" {
  bucket  = yandex_storage_bucket.photos.bucket
  role    = "storage.admin"
  members = ["serviceAccount:${yandex_iam_service_account.client.id}"]
}

resource "yandex_iam_service_account_static_access_key" "client" {
  service_account_id = yandex_iam_service_account.client.id
  description        = "cloudphoto CLI"
  depends_on         = [yandex_storage_bucket_iam_binding.client]
}

output "url" { value = "https://${local.site}/" }
output "bucket" { value = yandex_storage_bucket.photos.bucket }
output "key_id" {
  value     = yandex_iam_service_account_static_access_key.client.access_key
  sensitive = true
}
output "key_secret" {
  value     = yandex_iam_service_account_static_access_key.client.secret_key
  sensitive = true
}
