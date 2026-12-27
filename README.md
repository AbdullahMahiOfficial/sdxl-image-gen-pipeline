# SDXL Image Generation Pipeline — Cloud-Native Inference API on Azure AKS

**Live UI:** [sdxl.iit-ju.tech](https://sdxl.iit-ju.tech) · **API Docs:** [/docs](http://sdxl.iit-ju.tech/docs) · **Cloud:** Azure AKS (`aks-sdxl-dev`) · **IaC:** Terraform · **API:** FastAPI · **Observability:** Prometheus · **CI/CD:** GitHub Actions

A production-oriented, **cloud-native Stable Diffusion XL (SDXL) image generation service** deployed on **Azure Kubernetes Service (AKS)**. It combines a RESTful inference API, a built-in dark-mode Web UI, Prometheus observability, and a CPU-safe fallback mode (`SDXL_MODE=mock`)—enabling end-to-end validation of cloud infrastructure, CI/CD, DNS/TLS routing, and monitoring before attaching dedicated GPU node pools.

---

## Executive Summary

| Challenge | Engineering Solution | Business & Operational Impact |
| :--- | :--- | :--- |
| Running 24/7 GPU clusters during development & CI testing drives unnecessary cloud spend | Built-in **CPU-safe mock mode** (`SDXL_MODE=mock`) on `Standard_FX2ms_v2` | Validates the full stack at minimal cost before scaling to GPU nodes |
| Manual cloud provisioning and image management create drift and security risks | Declarative **Terraform IaC** + AKS managed identity (`AcrPull`) | Repeatable deployments with zero ACR admin credentials |
| Enterprise Entra ID policies block legacy Service Principal secrets (`--sdk-auth`) | Split GitHub Actions into automated **`ci-validate`** + manual **`cd-deploy`** | Green CI on every push with policy-compliant deployment gating |

---

## Architecture & Request Flow

```text
                       User Browser / API Client
                                    │
                                    ▼
         Cloudflare DNS (sdxl.iit-ju.tech | Proxied, Flexible SSL)
                                    │
                                    ▼
         Azure LoadBalancer Service (sdxl-pipeline-svc : 80 → 8000)
                                    │
                                    ▼
      ┌───────────────────────────────────────────────────────────┐
      │           Azure Kubernetes Service (aks-sdxl-dev)         │
      │                                                           │
      │   ┌───────────────────────────────────────────────────┐   │
      │   │        sdxl-pipeline (FastAPI / Uvicorn)          │   │
      │   │  • Dark-mode Web UI (GET /)                       │   │
      │   │  • REST Inference API (POST /v1/generate)         │   │
      │   │  • Health & Readiness Probes (GET /health)        │   │
      │   │  • Prometheus Metrics Exporter (GET /metrics)     │   │
      │   └───────────────────────────────────────────────────┘   │
      └───────────────────────────────────────────────────────────┘
                                    ▲
                Azure Container Registry (sdxlacr2957.azurecr.io)
                                    ▲
                  Terraform (rg-sdxl-dev) + GitHub Actions CI/CD