#!/bin/bash
# Fast Non-Interactive Installation of PostgreSQL 18 + NVIDIA L4 Drivers + Ollama

# 1. Update and Install System Core Dependencies
sudo apt-get update
sudo apt-get install -y gnupg2 wget ca-certificates build-essential git python3-pip linux-headers-$(uname -r)

# 2. Install PostgreSQL 18 from Official PGDG Repository
wget --quiet -O - https://www.postgresql.org/media/keys/ACCC4CF8.asc | sudo apt-key add -
echo "deb http://apt.postgresql.org/pub/repos/apt/ jammy-pgdg main" | sudo tee /etc/apt/sources.list.d/pgdg.list
sudo apt-get update
sudo apt-get install -y postgresql-18 postgresql-server-dev-18

# 3. Install pgvector 0.8.2 from source
cd /tmp
rm -rf pgvector
git clone --branch v0.8.2 https://github.com/pgvector/pgvector.git
cd pgvector
make
sudo make install

# 4. Install proprietary NVIDIA Server Drivers & Utilities (Non-Interactive)
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y nvidia-driver-535-server nvidia-utils-535-server

# 5. Install Ollama and start service
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl enable ollama
sudo systemctl restart ollama

# Wait for Ollama service to fully start up before pulling
sleep 5

# 6. Pull the lightweight 768-dimensional Nomic Embed model
ollama pull nomic-embed-text

# 7. Setup Python Environment for Data Ingestion
pip3 install datasets psycopg numpy aiohttp

# 8. Basic PG Configuration for the Lab (Small shared_buffers to force disk I/O during bench)
echo "shared_preload_libraries = 'pg_stat_statements, pg_buffercache'" >> /etc/postgresql/18/main/postgresql.conf
echo "shared_buffers = 4GB" >> /etc/postgresql/18/main/postgresql.conf
echo "maintenance_work_mem = 8GB" >> /etc/postgresql/18/main/postgresql.conf
echo "max_parallel_maintenance_workers = 8" >> /etc/postgresql/18/main/postgresql.conf

# Restart Postgres to apply changes
sudo systemctl restart postgresql

# Create superuser and database for benchmarking based on the invoking user
DB_USER=${SUDO_USER:-$(whoami)}
echo "[*] Creating PostgreSQL superuser and database for user: $DB_USER"
sudo -u postgres createuser --superuser "$DB_USER" || true
sudo -u postgres createdb "$DB_USER" || true