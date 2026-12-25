#!/usr/bin/env bash
# Deploys one Compose service. The deploy action sends this file over SSH standard input on every
# run, so nothing is installed on the server. The server needs Bash 4 or later and Docker Compose.
# Usage: bash -s -- <directory> <service> <repository@sha256:digest>
set -euo pipefail

fail() {
  echo "$1" >&2
  exit 1
}

main() {
  local directory=$1 service=$2 image=$3
  local digest=${image##*@} key=${service^^}
  key=${key//-/_}_IMAGE_DIGEST

  cd -- "$directory"
  [[ -r compose.yaml && -r .env && -w .env ]] ||
    fail "$directory must hold a readable compose.yaml and a writable .env"

  # Passing the project explicitly stops COMPOSE_PROJECT_NAME from selecting another app's project.
  local project
  project=$(sed -nE "s/^name:[[:space:]]+[\"']?([a-z0-9][a-z0-9_-]*)[\"']?([[:space:]]+#.*)?[[:space:]]*\$/\1/p" compose.yaml)
  [[ -n $project ]] || fail "compose.yaml needs a top-level name: with a literal project name"
  compose() { docker compose -p "$project" -f "$PWD/compose.yaml" "$@"; }

  local count
  count=$(grep -c "^$key=" .env) || true
  [[ $count == 1 ]] || fail "$key must appear exactly once in .env (found $count)"

  # Edit in place, so the file keeps its owner and mode and the directory need not be writable.
  # The trailing x stops $(...) from removing blank lines at the end of the file.
  local text
  text=$(sed "s|^$key=[^[:space:]]*|$key=$digest|" .env && echo x)
  printf '%s' "${text%x}" > .env

  local images
  images=$(compose config --images "$service")
  grep -qFx -- "$image" <<< "$images" || fail "compose.yaml does not use $image for $service"

  compose pull -q "$service"
  compose up -d --no-deps --no-build --wait --wait-timeout 120 "$service" ||
    fail "$service did not become healthy"
  echo "Deployed $image"
}

# Bash has parsed all of main before this line runs, so a dropped connection cannot run part of it.
# Without the redirect, commands in main would read the script from standard input.
main "$@" < /dev/null
