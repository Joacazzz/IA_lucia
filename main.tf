terraform {
  required_providers {
    render = { source = "render-oss/render", version = "~> 1.9" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

provider "render" {} # usa RENDER_API_KEY e RENDER_OWNER_ID do ambiente

variable "mongodb_uri" {
  type      = string
  sensitive = true

  validation {
    condition = (
      can(regex("^mongodb(\\+srv)?://[^[:space:]]+$", var.mongodb_uri))
      && !can(regex("(USUARIO|SENHA|CLUSTER|<|>)", var.mongodb_uri))
    )
    error_message = "Informe a URI real do MongoDB; não deixe os marcadores do arquivo de exemplo."
  }
}

variable "admin_email" {
  type = string

  validation {
    condition     = can(regex("^[^ @]+@[^ @]+\\.[^ @]+$", var.admin_email))
    error_message = "Informe um endereço de e-mail administrativo válido."
  }
}

locals {
  frontend_url = "https://lucia-painel-tf.onrender.com"
}

resource "random_password" "secret_key" {
  length  = 64
  special = false
}

resource "random_password" "admin" {
  length  = 20
  special = false
}

resource "render_web_service" "api" {
  name              = "lucia-api-tf"
  plan              = "free"
  region            = "virginia"
  start_command     = "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
  health_check_path = "/health"

  runtime_source = {
    native_runtime = {
      auto_deploy   = true
      branch        = "main"
      build_command = "pip install -r requirements.txt"
      repo_url      = "https://github.com/Joacazzz/IA_lucia"
      runtime       = "python"
    }
  }

  env_vars = {
    MONGODB_URI      = { value = var.mongodb_uri }
    MONGODB_DATABASE = { value = "lucia_teste" }
    SECRET_KEY       = { value = random_password.secret_key.result }
    ADMIN_EMAIL      = { value = var.admin_email }
    ADMIN_PASSWORD   = { value = random_password.admin.result }
    CORS_ORIGINS     = { value = local.frontend_url }
  }
}

resource "render_static_site" "painel" {
  name           = "lucia-painel-tf"
  repo_url       = "https://github.com/Joacazzz/IA_lucia"
  branch         = "main"
  root_directory = "frontend"
  build_command  = "npm ci && npm run build"
  publish_path   = "dist"

  env_vars = {
    VITE_API_URL = { value = render_web_service.api.url }
    NODE_VERSION = { value = "22" }
  }
}

output "api_url" {
  value = render_web_service.api.url
}

output "panel_url" {
  value = render_static_site.painel.url
}

output "admin_password" {
  value     = random_password.admin.result
  sensitive = true
}
