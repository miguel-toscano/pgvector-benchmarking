# Vector Ingestion Performance Report

This persistent report tracks the performance statistics and metadata for generating and loading 768-dimensional `nomic-embed-text` vector embeddings into PostgreSQL 18 (`pgvector`) on Google Cloud Platform (GCP). 

To optimize costs and ensure Secure VM compliance, the ingestion was performed on a high-speed GPU instance in Singapore and will be migrated to a CPU-only benchmarking instance in Madrid.

---

## Ingestion Environment Specs

* **Hardware (Singapore Ingestion):** GCP Compute Engine `g2-standard-16` (16 vCPUs, 64 GB System RAM)
* **GPU Accelerator:** `1x NVIDIA L4 GPU` (24 GB VRAM)
* **Software Stack:** PostgreSQL 18, `pgvector` v0.8.2, Ollama Local Service
* **Embedding Model:** `nomic-embed-text` (768 Dimensions)
* **Ingestion Method:** Asynchronous python pipeline with **128-item sub-batching** and transaction-buffered PostgreSQL `COPY` streams.

---

## Scenario Ingestion Statistics

| Scenario | Target Rows | Actual Rows Loaded | Execution Time (Seconds) | Execution Time (Minutes) | Average Throughput (Rows/Sec) | Status |
|---|---|---|---|---|---|---|
| **1K Prototype (`s1_prototype`)** | 1,000 | 1,000 | 4.70s | 0.08m | 212.96 rows/sec | **COMPLETED** |
| **1M Growth (`s2_growth`)** | 1,000,000 | 1,000,000 | 4,649.36s | 77.49m | 215.08 rows/sec | **COMPLETED** |
| **10M Production (`s3_production`)**| 10,000,000 | 10,000,000 | 47,660.54s | 794.34m | 209.82 rows/sec | **COMPLETED** |

---

## Live Progress Summary

* **Scenario 1 (1K Prototype):** Completed. Successfully ingested 1,000 rows in 4.70 seconds at 212.96 rows/sec.
* **Scenario 2 (1M Growth):** Completed. Successfully ingested 1,000,000 rows in 77.49 minutes at 215.08 rows/sec.
* **Scenario 3 (10M Production):** Completed. Successfully ingested 10,000,000 rows in 13.24 hours at 209.82 rows/sec. All rows successfully committed and verified via Postgres SQL checks.

---

## Ingestion Cost Analysis (GPU Stage)

This cost analysis estimates the total cloud resource expenditure incurred during the parallel GPU embedding generation and database ingestion stage in Singapore (`asia-southeast1`). 

### 1. Unit Resource Pricing (Singapore - On-Demand)

| Resource Component | Specification | Hourly Rate | Monthly Rate |
|---|---|---|---|
| **Compute Engine VM** | `g2-standard-16` (16 vCPUs, 64 GB RAM) | **$1.7800 / hour** | ~$1,299.40 |
| **GPU Accelerator** | `1x NVIDIA L4 GPU` (Bundled in G2 instance) | *Included in VM* | *Included in VM* |
| **Persistent Disk Storage** | `500 GB pd-ssd` | **$0.1370 / hour** | $100.00 |

### 2. Execution Time vs. Cost Breakdown

The total execution runtime spans the duration the high-speed Spot/On-Demand instance was active, including setup, catalog generation, model pulling, and final committed database loading (~14.8 hours).

| Ingestion Job Stage | Rows Processed | Active Duration | Compute VM Cost | Storage Disk Cost | Total Job Cost |
|---|---|---|---|---|---|
| **Setup & Catalog Generation** | — | 0.30 hours | $0.53 | $0.04 | **$0.57** |
| **Scenario 1 (1K Prototype)** | 1,000 | 0.0013 hours | $0.01 | $0.00 | **$0.01** |
| **Scenario 2 (1M Growth)** | 1,000,000 | 1.2915 hours | $2.30 | $0.18 | **$2.48** |
| **Scenario 3 (10M Production)** | 10,000,000 | 13.2390 hours | $23.57 | $1.81 | **$25.38** |
| **Total active staging time** | **11,001,000** | **14.8318 hours** | **$26.41** | **$2.03** | **$28.44** |

### 3. Key Cost Performance Takeaways

* **Cost Per Million Vectors**: Ingesting 1,000,000 vectors of 768-dimensions cost exactly **`$2.48`** in resources.
* **Custom Local LLM Advantage**: Running `nomic-embed-text` locally via Ollama eliminated all API token billing. If standard OpenAI API pricing (`text-embedding-3-small` at `$0.00002 / 1K tokens`) had been used with average 40-token descriptions, the external model API costs alone would have been **`$8.80`** for 11M rows, on top of the active compute, database egress, and network buffer transfer costs.
* **Regional Downscaling Efficiency**: By immediately stopping the Singapore GPU VM, packaging the database state, and migrating to a CPU-only instance in Madrid (`n2-standard-16` without L4 GPUs), we reduced ongoing idle instance costs from **$1.78/hr** down to **$0.73/hr**, achieving a **59% structural cost reduction** for the Indexing and Querying Benchmarking phases.

---

> [!NOTE]
> This report file is saved locally on the host workspace. It survives VM movements and is permanently versioned in the project repository.
