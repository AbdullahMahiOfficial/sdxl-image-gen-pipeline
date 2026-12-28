variable "resource_group_name" {
  description = "Azure Resource Group name for the SDXL pipeline"
  type        = string
  default     = "rg-sdxl-dev"
}

variable "location" {
  description = "Azure region for deployment"
  type        = string
  default     = "southeastasia"
}

variable "aks_cluster_name" {
  description = "Azure Kubernetes Service cluster name"
  type        = string
  default     = "aks-sdxl-dev"
}