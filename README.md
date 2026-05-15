# pgvector Benchmarking Lab

This project sets up a Google Cloud Platform (GCP) environment to run benchmarks for the `pgvector` extension on PostgreSQL 18.

## Infrastructure Components
The Terraform configuration deploys the following resources in GCP:
* **VPC Network & Subnetwork:** A custom VPC (`my-vpc`) and subnet (`my-subnet`, `10.0.0.0/24`).
* **Firewall Rule:** Configured to allow inbound SSH traffic (`tcp/22`) to instances with the `ssh-access` tag.
* **GCP Compute Instance:** An `n2-standard-16` (16 vCPUs, 64 GB RAM) Spot instance (`my-lab-2026`) running Ubuntu 22.04 LTS with a 500 GB SSD boot disk.
* **Startup Script:** Automatically runs `scripts/setup.sh` on startup, which installs:
  * PostgreSQL 18
  * `pgvector` (v0.8.2) compiled from source
  * Python environment for data ingestion (`datasets`, `psycopg`, `numpy`)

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
