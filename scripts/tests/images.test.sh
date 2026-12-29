#!/usr/bin/env bash
# Starts the images that scripts/build-images.sh built, and tests that they work together.
# Usage: scripts/tests/images.test.sh <version>. Needs Docker and curl.
# The images have no shell or curl, so the requests come from outside, through published ports.
# Exits non-zero at the first failure, with the containers' logs. Always removes its containers and network.

set -euo pipefail

[[ $# -eq 1 && -n "$1" ]] || { echo "usage: scripts/tests/images.test.sh <version>" >&2; exit 1; }
version="$1"

network="playcalling-test-$$"
api="$network-api"
web="$network-web"

fail() {
  echo "FAILED: $1"
  exit 1
}

clean_up() {
  local status=$? container
  trap - EXIT
  if [[ "$status" -ne 0 ]]; then
    for container in "$api" "$web"; do
      echo "--- logs of $container"
      docker logs "$container" 2>&1 || true
    done
  fi
  # Either may be missing, when the test failed before creating it.
  docker rm --force "$api" "$web" > /dev/null 2>&1 || true
  docker network rm "$network" > /dev/null 2>&1 || true
  exit "$status"
}
trap clean_up EXIT

# start <container> <image> [docker run arguments]: with a read-only file system, on a free local port.
start() {
  local container="$1" image="$2"
  shift 2
  docker run --detach --read-only --network "$network" --name "$container" \
    --publish 127.0.0.1::8080 "$@" "$image:$version" > /dev/null
}

# get <address>: prints the body. Longer than the 10 seconds that the frontend waits for the backend.
get() {
  curl --silent --show-error --fail --noproxy '*' --max-time 15 "$1"
}

wait_until_live() {
  local container="$1" url="$2"
  for _ in {1..60}; do
    if get "$url/health/live" > /dev/null 2>&1; then return; fi
    [[ "$(docker inspect --format '{{.State.Running}}' "$container")" == true ]] || fail "$container stopped while starting"
    sleep 0.5
  done
  fail "$container did not answer in time"
}

expect_healthy() {
  local path status
  for path in /health/live /health/ready; do
    status="$(curl --silent --show-error --noproxy '*' --max-time 15 --output /dev/null --write-out '%{http_code}' "$2$path")" \
      || fail "$1 did not answer on $path"
    [[ "$status" == 200 ]] || fail "$1 answered $status on $path"
  done
  echo "ok    $1 answers 200 on both health addresses"
}

# expect_page <text>
expect_page() {
  local page
  page="$(get "$web_url/")" || fail "the page did not load"
  [[ "$page" == *"<main>$1</main>"* ]] || fail "the page does not show \"$1\": $page"
  echo "ok    the page shows \"$1\""
}

expect_not_root() {
  local uids
  # The user of each running process, as the host sees it. The first line is a heading.
  uids="$(docker top "$1" -o pid,uid | awk 'NR > 1 { print $2 }')"
  [[ -n "$uids" ]] || fail "no process found in $1"
  if grep -qx 0 <<< "$uids"; then fail "$1 runs as root"; fi
  echo "ok    $1 does not run as root"
}

expect_clean_stop() {
  local code
  docker stop "$1" > /dev/null
  code="$(docker inspect --format '{{.State.ExitCode}}' "$1")"
  [[ "$code" == 0 ]] || fail "$1 stopped with exit code $code"
  echo "ok    $1 stops with exit code 0"
}

expect_version_in_backend_log() {
  local log line
  log="$(docker logs "$api" 2>&1)"
  [[ -n "$log" ]] || fail "the backend logged nothing"
  while IFS= read -r line; do
    [[ "$line" == "{"*"\"version\":\"$version\""* ]] || fail "a line of the backend's log has no version $version: $line"
  done <<< "$log"
  echo "ok    every line of the backend's log has the version"
}

expect_version_in_frontend_start_line() {
  local line
  line="$(docker logs "$web" 2>&1 | grep -F '"message":"Frontend starting"')" || fail "the frontend logged no start line"
  [[ "$line" == *"\"version\":\"$version\""* ]] || fail "the frontend's start line has no version $version: $line"
  echo "ok    the frontend's start line has the version"
}

docker network create "$network" > /dev/null
start "$api" playcalling-api
start "$web" playcalling-web --env "NUXT_BACKEND_URL=http://$api:8080"
api_url="http://$(docker port "$api" 8080/tcp)"
web_url="http://$(docker port "$web" 8080/tcp)"
wait_until_live "$api" "$api_url"
wait_until_live "$web" "$web_url"

expect_healthy "$api" "$api_url"
expect_healthy "$web" "$web_url"
expect_page "Version $version"
expect_not_root "$api"
expect_not_root "$web"
expect_version_in_frontend_start_line

expect_clean_stop "$api"
expect_version_in_backend_log   # after the stop, so that the stop messages count too
expect_page "System unavailable"
expect_clean_stop "$web"

echo "The images passed, with a read-only file system"
