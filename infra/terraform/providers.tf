terraform {
  required_version = ">= 1.6"

  required_providers {
    multipass = {
      source  = "larstobi/multipass"
      version = "~> 1.4"
    }
    local = {
      source  = "hashicorp/local"
      version = "~> 2.5"
    }
  }

  # Стан зберігається локально й НЕ комітиться (.gitignore). Для командної роботи —
  # віддалений backend із блокуванням, напр. backend "s3" (MinIO) або Terraform Cloud (див. ADR-0010).
  backend "local" {
    path = "terraform.tfstate"
  }
}

provider "multipass" {}
