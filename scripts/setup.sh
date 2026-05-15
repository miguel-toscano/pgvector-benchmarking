#!/bin/bash
# Install PostgreSQL 18 from official PGDG repository
sudo apt-get update
sudo apt-get install -y gnupg2 wget ca-certificates
wget --quiet -O - https://www.postgresql.org/media/keys/ACCC4CF8.asc | sudo apt-key add -
echo "deb http://apt.postgresql.org/pub/repos/apt/ jammy-pgdg main" | sudo tee /etc/apt/sources.list.d/pgdg.list
sudo apt-get update
sudo apt-get install -y postgresql-18 postgresql-server-dev-18 build-essential git python3-pip

# Install pgvector 0.8.2 from source
cd /tmp
git clone --branch v0.8.2 https://github.com/pgvector/pgvector.git
cd pgvector
make
sudo make install

# Setup Python environment for data ingestion
pip3 install datasets psycopg numpy

# Basic PG Configuration for the Lab (Small shared_buffers to force disk I/O)
echo "shared_preload_libraries = 'pg_stat_statements, pg_buffercache'" >> /etc/postgresql/18/main/postgresql.conf
echo "shared_buffers = 4GB" >> /etc/postgresql/18/main/postgresql.conf
echo "maintenance_work_mem = 8GB" >> /etc/postgresql/18/main/postgresql.conf
echo "max_parallel_maintenance_workers = 8" >> /etc/postgresql/18/main/postgresql.conf

# Restart to apply changes
sudo systemctl restart postgresql

# Create superuser and database for benchmarking
sudo -u postgres createuser --superuser admin_mtoscano_altostrat_com
sudo -u postgres createdb admin_mtoscano_altostrat_com