# pgvector Benchmarking Lab

This repository accompanies the talk *"Surviving pgvector in Production: A Reality Check"* and provides everything needed to benchmark `pgvector` on PostgreSQL 18.

## Choose Your Path

You can run these benchmarks in **two ways**:

| Path | Best For | Requirements |
| :--- | :--- | :--- |
| **[Option 1 — Use the pre-built dataset (Hugging Face)](#option-1-load-the-pre-built-dataset-from-hugging-face)** *(recommended)* | Testing your **own PostgreSQL + `pgvector` instance** (local, cloud, managed, etc.) without generating embeddings | Python 3, Postgres with `pgvector`, ~1.4 GB (`1K`) / ~2.8 GB (`1M`) / ~27.7 GB (`10M`) download |
| **[Option 2 — Deploy the GCP lab & generate embeddings yourself](#option-2-deploy-the-lab--generate-embeddings-yourself)** | Reproducing the full end-to-end ingestion + GPU embedding pipeline from scratch | GCP project, Terraform, NVIDIA L4 GPU VM (~13–15 hours for 10M rows) |

---

### Option 1: Load the Pre-built Dataset from Hugging Face

Skip GCP, Terraform, and GPU embedding generation—load the exact 10M-row dataset from [mtoscano/pgvector-benchmark-products-10m](https://huggingface.co/datasets/mtoscano/pgvector-benchmark-products-10m) (`27.7 GB` / `25.8 GiB` across 20 ZSTD-compressed Parquet shards) directly into any PostgreSQL instance with `pgvector`:

```bash
pip install "psycopg[binary]" pgvector numpy pyarrow huggingface_hub

# Load 1K (prototype), 1M (growth), or 10M (production) via binary COPY
python3 scripts/load_from_hf.py prototype --verify-checksums
python3 scripts/load_from_hf.py growth --verify-checksums
python3 scripts/load_from_hf.py production --verify-checksums
```

Useful flags:
* `--db-uri "postgresql://user:pass@host:5432/dbname"` for a remote PostgreSQL instance (credentials are redacted from stdout).
* `--table <name>` to load into a custom table name instead of `s1_prototype` / `s2_growth` / `s3_production`.
* `--delete-cache` to remove each downloaded Parquet shard after loading and save disk space.

> **Note:** This dataset is intended for **storage sizing, memory pressure, bulk loading, and index build benchmarking** (`63 GB` table size on disk before vector indexes). The synthetic descriptions come from `1,000` unique templates (`10 categories × 10 adjectives × 10 nouns`), so it is **not** intended for recall@k benchmarking—the recall data from the talk did not come from this dataset. See the [Hugging Face dataset card](https://huggingface.co/datasets/mtoscano/pgvector-benchmark-products-10m) for full schema details.

---

## Option 2: Deploy the Lab & Generate Embeddings Yourself

### Infrastructure Components
The lab uses a two-phase hardware staging strategy:
1. **Ingestion & Embedding Phase (GPU):** A `g2-standard-16` (16 vCPUs, 64 GB RAM) Spot instance (`my-lab-2026`) equipped with `1x NVIDIA L4 GPU` (24 GB VRAM) in the `asia-southeast1-a` (Singapore) region to optimize high-speed parallel vector generation.
2. **Benchmarking & Querying Phase (CPU):** The same VM downscaled to `n2-standard-16` with the GPU accelerator detached to perform standard, CPU-only pgvector index construction and search query benchmarking.

The custom VPC network (`my-vpc`) and subnetwork (`my-subnet`, `10.0.0.0/24`) connect the VM. A startup script (`scripts/setup.sh`) automatically compiles and boots the environment:
* **PostgreSQL 18** with tuned benchmarking buffers (`shared_buffers = 4GB`, `maintenance_work_mem = 8GB`)
* **pgvector (v0.8.2)** compiled from source
* **NVIDIA Proprietary Drivers** (v535) and CUDA modules
* **Ollama Local Service** with the `nomic-embed-text` (768-dimensional) embedding model fully pre-pulled.

---

## Deployment Gotchas & Organization Policies

Depending on your GCP Organization policies, you might run into constraints when deploying this infrastructure:

### 1. VM External IP Access Constraint
If your GCP organization restricts external IP addresses, you will see the following error during `terraform apply`:
```
Constraint constraints/compute.vmExternalIpAccess violated for project <PROJECT_ID>.
```
**Solution:**
You need to disable the `compute.vmExternalIpAccess` organization policy at the project or folder level to allow VM instances to get a public IP address for direct SSH access. Alternatively, update the organization policy to explicitly allow `my-lab-2026`.

### 2. Shielded VM Constraint
If your GCP organization requires all VM instances to be Shielded VMs, you will see:
```
Constraint constraints/compute.requireShieldedVm violated for project <PROJECT_ID>. Secure Boot is not enabled...
```
**Solution:**
This constraint has been pre-emptively handled by adding the `shielded_instance_config` block inside `google_compute_instance.pgvector_lab` in `infra/main.tf`:
```hcl
  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }
```

---

## How to Deploy

1. Authenticate with your GCP credentials:
   ```bash
   gcloud auth login
   gcloud auth application-default login
   ```

2. Set the active project:
   ```bash
   gcloud config set project <PROJECT_ID>
   ```

3. Initialize and apply the Terraform configuration:
   ```bash
   cd infra/
   terraform init
   terraform apply
   ```

---

## Database & Ingestion Setup

The benchmarking lab database schema and data ingestion scripts are organized to make experiments repeatable and modular.

### 1. Initialize the Data Model
The database schema enables the `pg_stat_statements`, `pg_buffercache`, and `vector` (pgvector) extensions, and creates three scenario-specific tables:
* `s1_prototype` (1K rows)
* `s2_growth` (1M rows)
* `s3_production` (10M rows)

To initialize or completely reset the data model, run this command on the GCP Compute Instance:
```bash
psql -d $(whoami) -f sql/schema.sql
```

### 2. Ingesting Vector Data (Generate Locally)
We leverage a fully self-contained, high-speed local embedding and loading pipeline:
1. **Synthetic Catalog Generation:** First, generate 10,000,000 synthetic products structured as `[id, name, category, description]` to a local 1.1 GB CSV file.
2. **Parallel GPU Embedding & Ingestion:** The loader streams the local CSV, queries the local Ollama service concurrently (`nomic-embed-text`, 768-dimensions) on the L4 GPU, and streams the completed vectors into PostgreSQL 18 using a highly optimized `COPY` stream.

Ingestion uses standard Unix socket peer authentication (no password required). To execute:

```bash
# 1. Generate the local 10M product catalog (on the VM)
python3 scripts/generate_products.py

# 2. Load targeted scenario (automatically truncates target table)
# Ingest Scenario 1 (Prototype - 1K vectors)
python3 scripts/load_gpu.py prototype

# Ingest Scenario 2 (Growth - 1M vectors)
python3 scripts/load_gpu.py growth

# Ingest Scenario 3 (Production - 10M vectors)
python3 scripts/load_gpu.py production
```

### 3. Query Embedding Generation
To run semantic search benchmarks, you need to query the database using the same vector representation format. A utility script is provided to generate a 768-dimensional embedding vector for any given query phrase using the local Ollama service:

```bash
# Generate embedding vector for the default query (sleek compact wireless device)
python3 scripts/generate_input.py

# Generate embedding vector for a custom query
python3 scripts/generate_input.py "Your custom search query here"
```
The resulting vector will be printed to stdout and saved in the workspace as `input_vector.json`.

---

## Recall & Precision Benchmarking (10M Vectors)

We support benchmarking index construction and recall accuracy using a dataset of 10 million random, synthetic float32 vectors. This allows evaluating the performance trade-offs between standard `vector` (float32), `halfvec` (float16), and `binary_quantize` (1-bit) representation models.

### 1. Generate the Benchmark Dataset
Run the python script to generate 10,000,000 unique, 768-dimensional random vectors to a local CSV file:
```bash
python3 scripts/generate_10m_benchmark.py
```
This generates `~/vectors_10m.csv` (~19 GB).

> **Note on `binary_quantize()`:** `scripts/generate_10m_benchmark.py` currently uses `random.random()`, which only generates values in `[0, 1)`. Because `pgvector`'s `binary_quantize()` thresholds values at `> 0`, switch to a zero-centered distribution (e.g., `random.uniform(-1, 1)`) before benchmarking `bit(768)` Hamming indexes.

### 2. Run the Benchmarking SQL
Run the SQL script in `psql` to create the tables, import the raw vectors, build the respective HNSW indexes, and measure execution times:
```bash
psql -d $(whoami) -f sql/run_benchmark.sql
```
This script will:
* Import raw float32 vectors into `bench_10m_float`.
* Project the vectors into `bench_10m_halfvec` (`halfvec` format).
* Quantize the vectors into `bench_10m_binary` (`bit` format via `binary_quantize`).
* Build HNSW indexes on all three tables and output build times.

---

## Benchmark Backup & Snapshot Plan

To make vector benchmarking tests repeatable (e.g., testing multiple indexing algorithms starting from the same base data state), we have implemented a VM Boot Disk Snapshot strategy.

### The Snapshot Strategy
We capture the VM state at three major checkpoints:
1. **`clean-state`:** Just after `setup.sh` finishes (Postgres 18 + pgvector is installed, but tables are empty).
2. **`data-loaded`:** Just after the vector data has been ingested (tables are populated, but no vector index is created).
3. **`fully-indexed`:** After the HNSW or IVFFlat vector index has been built.

### Managing Snapshots
We have provided a utility script `scripts/manage_snapshots.sh` on the host machine to orchestrate this snapshot lifecycle directly:

* **List Active Snapshots:**
  ```bash
  ./scripts/manage_snapshots.sh list
  ```

* **Create a Snapshot Checkpoint:**
  ```bash
  ./scripts/manage_snapshots.sh create clean-state
  ./scripts/manage_snapshots.sh create data-loaded
  ./scripts/manage_snapshots.sh create fully-indexed
  ```

* **Restore VM to a Checkpoint State:**
  *This command automatically stops the VM, deletes the active boot disk, reconstructs a fresh SSD boot disk from your chosen snapshot, and restarts the VM safely.*
  ```bash
  ./scripts/manage_snapshots.sh restore clean-state
  ./scripts/manage_snapshots.sh restore data-loaded
  ./scripts/manage_snapshots.sh restore fully-indexed
  ```

---

## Regional Migration & CPU-only Downscaling

To optimize cloud resources and reduce costs, our benchmarking lifecycle operates in two phases:
1. **High-Speed GPU Ingestion (Singapore):** Generate 768-dimensional embeddings rapidly via proprietary NVIDIA L4 GPU compute.
2. **Downscaled CPU-only Benchmarking (Madrid):** Migrate the environment to Spain (`europe-southwest1`) and downscale to a cheaper `n2-standard-16` instance with the GPU detached to perform index building and search latency testing on pure CPU.

### The Shielded VM Org Policy Gotcha
In many enterprise GCP environments, the organization policy `constraints/compute.requireShieldedVm` is strictly enforced. When migrating across zones or regions, **GCP does not allow restoring a boot disk directly from a raw disk snapshot** unless it is explicitly registered with Shielded VM guest features.

If you attempt to boot from a raw snapshot, you will get the following error:
```
Error 412: Constraint constraints/compute.requireShieldedVm violated...
The boot disk's 'initialize_params.source_snapshot' field specifies a non-Shielded snapshot.
```

### The Workaround: Custom Shielded Image Lifecycle

To satisfy this policy and restore your exact pre-loaded database state from zero in any region, use the following workflow:

#### 1. Package the Snapshot into a Custom Shielded VM Image
Directly convert your global snapshot into a registered custom machine image, explicitly tagging it with the required guest features (`UEFI_COMPATIBLE` represents Shielded VM support):

```bash
gcloud compute images create my-lab-image-data-loaded \
    --project=vector-eval-001 \
    --source-snapshot=my-lab-data-loaded \
    --guest-os-features=UEFI_COMPATIBLE,GVNIC,VIRTIO_SCSI_MULTIQUEUE
```

#### 2. Update the Terraform Resource Configuration
Configure your compute resource boot disk in `infra/main.tf` to boot directly from this custom image:

```hcl
resource "google_compute_instance" "pgvector_lab" {
  name         = "my-lab-2026"
  machine_type = "n2-standard-16"
  zone         = "europe-southwest1-a"

  boot_disk {
    initialize_params {
      image = "my-lab-image-data-loaded"
      size  = 500
      type  = "pd-ssd"
    }
  }
  ...
}
```

#### 3. Apply the Downscaled Configuration
Run Terraform to tear down the Singapore infrastructure and deploy the Madrid lab environment:
```bash
cd infra/
terraform apply -auto-approve
```

This process restores your exact Postgres 18 database instance, database schema, and pre-loaded datasets directly in Madrid under Shielded VM compliance.

