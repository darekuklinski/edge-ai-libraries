#!/usr/bin/env bash
set -Eeuo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
chatqna_dir="$(cd -- "$script_dir/.." && pwd)"
host_ip="${HOST_IP:-}"
user_group_id="${USER_GROUP_ID:-$(id -g)}"
certificate_dir="${chatqna_dir}/certs"
certificate_path="${certificate_dir}/chatqna.crt"
private_key_path="${certificate_dir}/chatqna.key"

if [[ -z "$host_ip" ]]; then
    printf 'ERROR: Set HOST_IP to the host address used to access ChatQnA.\n' >&2
    exit 1
fi

if [[ "$host_ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ || "$host_ip" == *:* ]]; then
    host_san_type=IP
    host_san_check=-checkip
elif [[ "$host_ip" =~ ^[A-Za-z0-9.-]+$ ]]; then
    host_san_type=DNS
    host_san_check=-checkhost
else
    printf 'ERROR: HOST_IP must be an IP address or DNS hostname.\n' >&2
    exit 1
fi

subject_alt_names="DNS:localhost,IP:127.0.0.1,${host_san_type}:${host_ip}"
mkdir -p "$certificate_dir"

if [[ -s "$certificate_path" && -s "$private_key_path" ]] &&
   openssl x509 -in "$certificate_path" -noout -checkend 86400 >/dev/null 2>&1 &&
   openssl x509 -in "$certificate_path" -noout -checkhost localhost >/dev/null 2>&1 &&
   openssl x509 -in "$certificate_path" -noout -checkip 127.0.0.1 >/dev/null 2>&1 &&
   openssl x509 -in "$certificate_path" -noout "$host_san_check" "$host_ip" >/dev/null 2>&1 &&
   openssl pkey -in "$private_key_path" -noout >/dev/null 2>&1; then
    certificate_public_key="$(openssl x509 -in "$certificate_path" -pubkey -noout 2>/dev/null)" || certificate_public_key=""
    private_key_public_key="$(openssl pkey -in "$private_key_path" -pubout 2>/dev/null)" || private_key_public_key=""
    if [[ -n "$certificate_public_key" && "$certificate_public_key" == "$private_key_public_key" ]]; then
        chgrp "$user_group_id" "$certificate_dir" "$certificate_path" "$private_key_path"
        chmod 750 "$certificate_dir"
        chmod 644 "$certificate_path"
        chmod 640 "$private_key_path"
        printf 'Using existing HTTPS certificate: %s\n' "$certificate_path"
        exit 0
    fi
fi

printf 'Generating a self-signed HTTPS certificate for localhost and %s\n' "$host_ip"
openssl req -x509 -newkey rsa:2048 -noenc -days 365 \
    -keyout "$private_key_path" \
    -out "$certificate_path" \
    -subj "/CN=localhost" \
    -addext "subjectAltName=${subject_alt_names}"
chgrp "$user_group_id" "$certificate_dir" "$certificate_path" "$private_key_path"
chmod 750 "$certificate_dir"
chmod 644 "$certificate_path"
chmod 640 "$private_key_path"
