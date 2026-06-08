#!/bin/bash
# GCP Compute Disk Snapshot Management Utility for pgvector Benchmarking Lab
# Makes VM state restoration and indexing repeatable across benchmarks

set -euo pipefail

# Constants matching Terraform configuration
PROJECT_ID="vector-eval-001"
ZONE="asia-southeast1-a"
DISK_NAME="my-lab-2026"
INSTANCE_NAME="my-lab-2026"

# Map friendly snapshot states to exact GCP snapshot resource names
get_snapshot_name() {
    case "$1" in
        "clean-state") echo "my-lab-clean-state" ;;
        "data-loaded") echo "my-lab-data-loaded" ;;
        "fully-indexed") echo "my-lab-fully-indexed" ;;
        *) echo "" ;;
    esac
}


print_usage() {
    echo "Usage: $0 {create|restore|list} [state-name]"
    echo "States:"
    echo "  clean-state    - Clean install state (PostgreSQL 18, pgvector v0.8.2, no tables loaded)"
    echo "  data-loaded    - Data ingested state (Benchmark tables fully populated)"
    echo "  fully-indexed  - Index built state (Benchmark tables loaded and HNSW/IVF indexes created)"
    echo ""
    echo "Examples:"
    echo "  $0 create clean-state"
    echo "  $0 restore clean-state"
    echo "  $0 list"
}

log_info() {
    echo -e "\033[1;34m[INFO]\033[0m $1"
}

log_success() {
    echo -e "\033[1;32m[SUCCESS]\033[0m $1"
}

log_error() {
    echo -e "\033[1;31m[ERROR]\033[0m $1"
}

# Check if command is provided
if [ $# -lt 1 ]; then
    print_usage
    exit 1
fi

COMMAND="$1"

case "$COMMAND" in
    "create")
        if [ $# -lt 2 ]; then
            log_error "Missing snapshot state name."
            print_usage
            exit 1
        fi
        STATE="$2"
        SNAPSHOT_NAME=$(get_snapshot_name "$STATE")
        
        if [ -z "$SNAPSHOT_NAME" ]; then
            log_error "Invalid state name '$STATE'. Choose from: clean-state, data-loaded, fully-indexed"
            exit 1
        fi
        
        log_info "Creating snapshot '$SNAPSHOT_NAME' from disk '$DISK_NAME'..."
        
        # Create the snapshot
        gcloud compute disks snapshot "$DISK_NAME" \
            --zone="$ZONE" \
            --snapshot-names="$SNAPSHOT_NAME" \
            --project="$PROJECT_ID" \
            --description="pgvector Benchmark Backup: $STATE state"
            
        log_success "Snapshot '$SNAPSHOT_NAME' created successfully!"
        ;;
        
    "restore")
        if [ $# -lt 2 ]; then
            log_error "Missing snapshot state name."
            print_usage
            exit 1
        fi
        STATE="$2"
        SNAPSHOT_NAME=$(get_snapshot_name "$STATE")
        
        if [ -z "$SNAPSHOT_NAME" ]; then
            log_error "Invalid state name '$STATE'. Choose from: clean-state, data-loaded, fully-indexed"
            exit 1
        fi
        
        # Verify that snapshot exists
        log_info "Verifying snapshot '$SNAPSHOT_NAME' exists in project..."
        if ! gcloud compute snapshots describe "$SNAPSHOT_NAME" --project="$PROJECT_ID" >/dev/null 2>&1; then
            log_error "Snapshot '$SNAPSHOT_NAME' does not exist. Please create it first."
            exit 1
        fi
        
        log_info "=== RESTORING VM TO '$STATE' STATE ==="
        
        # 1. Stop VM
        log_info "Stopping instance '$INSTANCE_NAME' to safely swap boot disk..."
        gcloud compute instances stop "$INSTANCE_NAME" --zone="$ZONE" --project="$PROJECT_ID"
        
        # 2. Delete existing boot disk
        log_info "Deleting active boot disk '$DISK_NAME'..."
        gcloud compute disks delete "$DISK_NAME" --zone="$ZONE" --project="$PROJECT_ID" --quiet
        
        # 3. Recreate boot disk from source snapshot
        log_info "Re-creating boot disk '$DISK_NAME' from snapshot '$SNAPSHOT_NAME' (pd-ssd)..."
        gcloud compute disks create "$DISK_NAME" \
            --zone="$ZONE" \
            --project="$PROJECT_ID" \
            --source-snapshot="$SNAPSHOT_NAME" \
            --type="pd-ssd"
            
        # 4. Restart VM
        log_info "Starting instance '$INSTANCE_NAME' with restored boot disk..."
        gcloud compute instances start "$INSTANCE_NAME" --zone="$ZONE" --project="$PROJECT_ID"
        
        log_success "VM successfully restored and booted into '$STATE' state!"
        ;;
        
    "list")
        log_info "Listing snapshots for project '$PROJECT_ID'..."
        gcloud compute snapshots list \
            --project="$PROJECT_ID" \
            --filter="sourceDisk~.*$DISK_NAME" \
            --format="table(name,status,sourceDisk,creationTimestamp,diskSizeGb)"
        ;;
        
    *)
        print_usage
        exit 1
        ;;
esac
