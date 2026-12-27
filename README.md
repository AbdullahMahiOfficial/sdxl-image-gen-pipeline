# SDXL Image Generation Pipeline

![Live Demo](https://img.shields.io/badge/Live-sdxl.iit--ju.tech-0284c7?style=flat-square&logo=cloudflare&logoColor=white)
![Azure AKS](https://img.shields.io/badge/Azure-AKS-0078D4?style=flat-square&logo=microsoftazure&logoColor=white)
![Terraform](https://img.shields.io/badge/IaC-Terraform-7B42BC?style=flat-square&logo=terraform&logoColor=white)
![Docker](https://img.shields.io/badge/Container-Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/CI%2FCD-GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

A cloud-native **SDXL Image Generation API & Web UI** built with **FastAPI**, containerized with **Docker**, provisioned via **Terraform (IaC)**, deployed on **Azure Kubernetes Service (AKS)**, and served globally through **Cloudflare**.

## Overview
This project provides a scalable microservice architecture for serving **Stable Diffusion XL (SDXL)** image generation requests over HTTP/HTTPS. It includes a dark-mode Web UI, a REST API (`/v1/generate`) returning Base64 PNG outputs with latency metadata, health probes (`/health`), and Prometheus observability (`/metrics`). A CPU-safe mock mode (`SDXL_MODE=mock`) enables end-to-end cloud, CI/CD, and monitoring validation before attaching GPU nodes.

## Why It Matters
* **Infrastructure as Code (IaC):** Repeatable Azure provisioning (`RG`, `ACR`, `AKS`, and RBAC) via Terraform.
* **Cost-Aware Architecture:** Validates the full production pipeline on `Standard_FX2ms_v2` nodes with an architecture ready to scale to GPU nodes (`Standard_NC4as_T4_v3`).
* **Security & Compliance:** Hardened `.gitignore`, disabled ACR admin credentials in favor of managed identity (`AcrPull`), and manual CD gating to align with enterprise Entra ID policies.
* **Observability:** Real-time Prometheus metrics for job totals, generation latency histograms, and active compute mode.

## Real-World Use Cases
* **E-Commerce & Marketing:** Automated generation of banners, thumbnails, and campaign visuals via REST API.
* **SaaS AI Platforms:** Multi-user image generation behind Kubernetes readiness/liveness probes, resource limits, and zero-downtime rolling updates.
* **MLOps Prototyping:** End-to-end validation of API contracts, CI/CD, DNS/HTTPS routing, and monitoring prior to running 24/7 GPU clusters.

## Live Endpoints
| Endpoint | URL | Purpose |
| :--- | :--- | :--- |
| **Web UI (HTTP)** | [http://sdxl.iit-ju.tech](http://sdxl.iit-ju.tech) | Interactive dark-mode UI |
| **Web UI (HTTPS)** | [https://sdxl.iit-ju.tech](https://sdxl.iit-ju.tech) | HTTPS via Cloudflare Flexible SSL |
| **Swagger API Docs** | [http://sdxl.iit-ju.tech/docs](http://sdxl.iit-ju.tech/docs) | Interactive OpenAPI documentation |
| **Health Check** | [http://sdxl.iit-ju.tech/health](http://sdxl.iit-ju.tech/health) | Kubernetes liveness/readiness probe |
| **Prometheus Metrics** | [http://sdxl.iit-ju.tech/metrics](http://sdxl.iit-ju.tech/metrics) | Live telemetry (`sdxl_jobs_total`, latency, mode) |

## Architecture & Configuration
* **Cloud & Compute:** Microsoft Azure (`southeastasia`), AKS (`aks-sdxl-dev`, `Standard_FX2ms_v2`), ACR (`sdxlacr2957.azurecr.io`).
* **Container Security:** `admin_enabled = false` in ACR; AKS pulls images via managed identity (`AcrPull`).
* **Edge & DNS:** Cloudflare Proxied `A` record (`sdxl.iit-ju.tech` → `20.247.153.219`) with **Flexible SSL** mode.
* **CI/CD (`.github/workflows/ci-cd.yml`):** Automated `ci-validate` on every push to `main` (dependency check, Python syntax validation, Docker build test) and manual `cd-deploy` via `workflow_dispatch`.

## Author
**K M Abdulla Al Mamun**  
GitHub: [@AbdullahMahiOfficial](https://github.com/AbdullahMahiOfficial)