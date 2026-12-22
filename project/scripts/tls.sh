#!/usr/bin/env bash
# Локальный учебный CA и серверный сертификат для localhost.
set -euo pipefail
umask 077

root=$(cd "$(dirname "$0")/.." && pwd)
target=${1:-"$root/.tls"}
tool=${OPENSSL:-openssl}

if [[ -d "$target" ]]; then
  "$tool" verify -CAfile "$target/ca.crt" "$target/server.crt"
  "$tool" x509 -checkend 0 -noout -in "$target/server.crt"
  test -s "$target/server.key"
  printf 'Сертификаты уже есть в %s\n' "$target"
  exit
fi

work=$(mktemp -d "${target}.XXXXXX")
trap 'if [[ -d "$work" ]]; then rm -rf -- "$work"; fi' EXIT

cat > "$work/ca.cnf" <<'CONF'
[req]
distinguished_name = dn
prompt = no
x509_extensions = extensions
[dn]
CN = QuantFlow Local CA
[extensions]
basicConstraints = critical,CA:true,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
CONF

cat > "$work/server.cnf" <<'CONF'
[req]
distinguished_name = dn
prompt = no
[dn]
CN = localhost
[server]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:localhost,IP:127.0.0.1
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid,issuer
CONF

"$tool" genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$work/ca.key"
"$tool" req -new -x509 -sha256 -days 365 -key "$work/ca.key" -out "$work/ca.crt" -config "$work/ca.cnf"
"$tool" genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$work/server.key"
"$tool" req -new -sha256 -key "$work/server.key" -out "$work/server.csr" -config "$work/server.cnf"
"$tool" x509 -req -sha256 -days 90 -in "$work/server.csr" \
  -CA "$work/ca.crt" -CAkey "$work/ca.key" -CAcreateserial \
  -extfile "$work/server.cnf" -extensions server -out "$work/server.crt"
"$tool" verify -purpose sslserver -CAfile "$work/ca.crt" "$work/server.crt"

mv "$work" "$target"
printf 'Сертификаты созданы в %s\n' "$target"
