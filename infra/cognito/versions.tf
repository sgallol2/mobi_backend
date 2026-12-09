terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
  # Mismo bucket que infra/ (OTP), con otra clave: estado independiente.
  backend "s3" {
    bucket       = "mobi-otp-tfstate-190565384867"
    key          = "cognito/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
}
