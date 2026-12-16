terraform {
  required_version = ">= 1.10"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 5.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # Mismo bucket de estado que infra/ (OTP) e infra/cognito, con otra clave: estado independiente.
  backend "s3" {
    bucket       = "mobi-otp-tfstate-190565384867"
    key          = "ingestion/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "mobi", Stack = "ingestion" }
  }
}
