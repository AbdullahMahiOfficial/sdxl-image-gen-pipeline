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
  default     = "Standard_FX2ms_v2"
  description = "Default CPU node pool VM size"
}