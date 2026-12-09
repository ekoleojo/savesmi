variable "project_id" {
  type        = string
  default     = "savesmi-prod"
  description = "Google Cloud project ID for Savesmi"
}

variable "region" {
  type        = string
  default     = "europe-west1"
  description = "EU region close to Neon EU and Lagos"
}

variable "owner_email" {
  type    = string
  default = "e.koleojo@gmail.com"
}

variable "container_image" {
  type        = string
  description = "Artifact Registry image URI for savesmi-api"
}
