terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # ---------------------------------------------------------------------------
  # REMOTE STATE (recommended for teams / CI). Keep the block empty and pass
  # the real values at init time so nothing account-specific is committed:
  #   terraform init -backend-config=environments/dev/backend.hcl
  # See ../../../docs/REMOTE_STATE.md and environments/*/backend.hcl.example.
  # ---------------------------------------------------------------------------
  # backend "s3" {}
}
