Set-Content -Path terraform\variables.tf -Encoding utf8 -Value @"
variable "resource_group_name" {
  type        = string
  default     = "rg-sdxl-dev"
  description = "Azure Resource Group name"
}

variable "location" {
  type        = string
  default     = "southeastasia"
  description = "Azure region"
}

variable "cluster_name" {
  type        = string
  default     = "aks-sdxl-dev"
  description = "AKS cluster name"
}

variable "node_vm_size" {
  type        = string
  default     = "Standard_B2s"
  description = "Default CPU node pool VM size"
}
"@