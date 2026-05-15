provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

resource "google_project_service" "compute" {
  project            = var.project_id
  service            = "compute.googleapis.com"
  disable_on_destroy = false
}

resource "google_compute_network" "pgvector_vpc" {
  name                    = "my-vpc"
  auto_create_subnetworks = false
  project                 = var.project_id
  depends_on              = [google_project_service.compute]
}

resource "google_compute_subnetwork" "pgvector_subnet" {
  name          = "my-subnet"
  ip_cidr_range = "10.0.0.0/24"
  region        = var.region
  network       = google_compute_network.pgvector_vpc.id
  project       = var.project_id
}

resource "google_compute_instance" "pgvector_lab" {
  name         = "my-lab-2026"
  machine_type = "n2-standard-16"
  
  # Set as a standard on-demand instance for reliability
  scheduling {
    preemptible       = false
    automatic_restart = true
    provisioning_model = "STANDARD"
  }

  boot_disk {
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2204-lts"
      size  = 500
      type  = "pd-ssd"
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.pgvector_subnet.id
    access_config {
      # This block assigns a public IP
    }
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  # Automatically runs your install script on boot
  metadata_startup_script = file("../scripts/setup.sh")

  tags = ["ssh-access", "pgvector-lab"]

  depends_on = [google_project_service.compute]
}

# Firewall to allow SSH access
resource "google_compute_firewall" "allow_ssh" {
  name    = "allow-ssh-pgvector"
  network = google_compute_network.pgvector_vpc.id

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = ["0.0.0.0/0"] # In prod, restrict this to your IP
  target_tags   = ["ssh-access"]

  depends_on = [google_project_service.compute]
}