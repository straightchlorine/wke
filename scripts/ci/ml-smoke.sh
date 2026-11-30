#!/bin/sh
# Release gate for the built wke-ml image. It fails when the rating model does not load and rate
# one passage, or when the greedy (num_beams=1) p50 wall time of the bench is missing or above
# 10 s.
#
# Env: ML_IMAGE is the image to test; without it the script falls back to a ghcr.io
# tag built from GITHUB_SHA.
set -eu

ref="${ML_IMAGE:-ghcr.io/straightchlorine/wke-ml:${GITHUB_SHA}}"
if [ -n "${GHCR_USER:-}" ] && [ -n "${GHCR_TOKEN:-}" ]; then
    docker login ghcr.io -u "$GHCR_USER" -p "$GHCR_TOKEN"
fi

docker run --rm --entrypoint python "$ref" -c '
import time
from wke_ml.rating import build_rater
from wke_ml.settings import get_settings

settings = get_settings()
rater = build_rater(settings)
start = time.monotonic()
rating = rater.rate("Mars", "Mars is the fourth planet from the Sun.", "Mars has two small moons, Phobos and Deimos.")
rated = time.monotonic() - start
print(f"rating: score={rating.score} threads={settings.rating_threads} first rate (loads the model)={rated:.1f}s")
if rating.score is None or not 0 <= rating.score <= 3:
    raise SystemExit(f"score {rating.score} is not a number from 0 to 3")
'

cid=$(docker create "$ref" python bench/bench.py)
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
docker cp backend/ml/bench "$cid:/app/bench"
out=$(docker start -a "$cid")
echo "$out"
p50=$(echo "$out" | docker run --rm -i --entrypoint python "$ref" -c \
    'import json, sys; print(json.loads(sys.stdin.read())["p50_wall_s"].get("before", ""))')
if [ -z "$p50" ]; then
    echo "no greedy p50 in bench output" >&2
    exit 1
fi
awk -v p50="$p50" 'BEGIN { if (p50 + 0 > 10) { print "p50 " p50 "s exceeds 10s gate"; exit 1 } }'
