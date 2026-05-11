provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

resource "google_compute_instance" "pgvector_lab" {
  name         = "pgvector-lab-2026"
  machine_type = "n2-standard-16"
  
  # Set as a SPOT instance for cost efficiency (70-90% discount)
  scheduling {
    preemptible       = true
    automatic_restart = false
    provisioning_model = "SPOT"
  }

  boot_disk {
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2204-lts"
      size  = 500
      type  = "pd-ssd"
    }
  }

  network_interface {
    network = "default"
    access_config {
      # This block assigns a public IP
    }
  }

  # This is the "Magic": Automatically runs your install script on boot
  metadata_startup_script = file("../scripts/setup.sh")

  tags = ["ssh-access", "pgvector-lab"]
}

# Firewall to allow SSH access
resource "google_compute_firewall" "allow_ssh" {
  name    = "allow-ssh-pgvector"
  network = "default"

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = ["0.0.0.0/0"] # In prod, restrict this to your IP
  target_tags   = ["ssh-access"]
}