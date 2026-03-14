#!/usr/bin/env bash
set -euo pipefail

pattern="SUPABASE_ANON_KEY|SUPABASE_SERVICE_ROLE_KEY|NEXT_PUBLIC_SUPABASE_ANON_KEY"

if rg --glob '!frontend/.next/**' --glob '!check-no-legacy-supabase-keys.sh' -n "$pattern" . >/dev/null; then
  echo "Found legacy Supabase key names. Use publishable/secret-era names instead."
  rg --glob '!frontend/.next/**' --glob '!check-no-legacy-supabase-keys.sh' -n "$pattern" .
  exit 1
fi

echo "No legacy Supabase key names found."
