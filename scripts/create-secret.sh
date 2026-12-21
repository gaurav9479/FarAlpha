#!/usr/bin/env bash
set -euo pipefail

# Generate passwords locally; only the resulting Kubernetes Secret is stored.
umask 077
secret_dir=$(mktemp -d)
trap 'rm -f "$secret_dir"/*; rmdir "$secret_dir"' EXIT

printf '%s' 'mongoAdmin' > "$secret_dir/root-username"
printf '%s' 'flaskUser' > "$secret_dir/app-username"
openssl rand -hex 24 | tr -d '\n' > "$secret_dir/root-password"
openssl rand -hex 24 | tr -d '\n' > "$secret_dir/app-password"

kubectl -n flask-mongo create secret generic mongo-credentials \
  --from-file="root-username=$secret_dir/root-username" \
  --from-file="root-password=$secret_dir/root-password" \
  --from-file="app-username=$secret_dir/app-username" \
  --from-file="app-password=$secret_dir/app-password" \
  --dry-run=client -o yaml | kubectl apply -f -

printf '%s\n' 'Created mongo-credentials in namespace flask-mongo.'
