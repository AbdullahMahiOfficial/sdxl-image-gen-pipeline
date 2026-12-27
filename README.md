# SDXL Image Generation Pipeline

A cloud-native **SDXL Image Generation API & Web UI** provisioned with **Terraform**, containerized with **Docker**, deployed on **Azure Kubernetes Service (AKS)**, and routed through **Cloudflare**.

![Live](https://img.shields.io/badge/Live-sdxl.iit--ju.tech-0284c7?style=for-the-badge)
![Azure AKS](https://img.shields.io/badge/Azure-AKS-0078D4?style=for-the-badge&logo=microsoftazure)
![Terraform](https://img.shields.io/badge/IaC-Terraform-7B42BC?style=for-the-badge&logo=terraform)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=for-the-badge&logo=fastapi)

## Live Endpoints
* **Web UI (HTTP):** [http://sdxl.iit-ju.tech](http://sdxl.iit-ju.tech)
* **Web UI (HTTPS via Cloudflare Flexible SSL):** [https://sdxl.iit-ju.tech](https://sdxl.iit-ju.tech)
* **API Docs (Swagger):** [http://sdxl.iit-ju.tech/docs](http://sdxl.iit-ju.tech/docs)
* **Health Check:** [http://sdxl.iit-ju.tech/health](http://sdxl.iit-ju.tech/health)
* **Prometheus Metrics:** [http://sdxl.iit-ju.tech/metrics](http://sdxl.iit-ju.tech/metrics)

---

## Architecture & Tech Stack
* **Cloud & Orchestration:** Microsoft Azure (`southeastasia`), AKS (`aks-sdxl-dev`), ACR (`sdxlacr2957.azurecr.io`), Node VM (`Standard_FX2ms_v2`)
* **Infrastructure as Code (IaC):** Terraform (`azurerm` + `random` providers)
* **Backend & UI:** FastAPI, Uvicorn, Pydantic, Pillow, built-in Dark-Mode Web UI
* **Observability:** Prometheus metrics (`sdxl_jobs_total`, `sdxl_generation_seconds`, `sdxl_active_mode_gpu`)
* **DNS & Edge:** Cloudflare (`A` record → `20.247.153.219`, Proxied with Flexible SSL mode)
* **CI/CD:** GitHub Actions (`.github/workflows/ci-cd.yml`)

---

## Project Structure
```text
sdxl-image-gen-pipeline/
├── .github/workflows/
│   └── ci-cd.yml          # Automated ACR build & AKS rollout pipeline
├── app/
│   ├── main.py            # FastAPI service, Web UI, & Prometheus metrics
│   └── requirements.txt   # Python dependencies
├── k8s/
│   ├── deployment.yaml    # AKS Deployment with probes & resource limits
│   └── service.yaml       # LoadBalancer Service exposing port 80 -> 8000
├── terraform/
│   ├── main.tf            # RG, ACR, AKS, and AcrPull role assignment
│   ├── providers.tf       # Terraform & AzureRM provider config
│   ├── variables.tf       # Configurable region, cluster & VM size
│   └── outputs.tf         # Exported RG, AKS, and ACR login server
├── Dockerfile             # Lightweight python:3.11-slim container image
└── .gitignore             # Hardened ignore rules for secrets & tfstate