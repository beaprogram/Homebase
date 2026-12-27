#!/usr/bin/env bash
# Time from container start to a healthy answer, with the CPU and memory of a small free host.
#   bash scripts/measure-startup.sh [runs]        needs Docker; CPUS and MEMORY can be set
# Compares a plain executable jar with the image in backend/Dockerfile, each with and without the full JIT.
# This is JVM startup only. A real cold start also includes the host noticing the request and
# starting the container.
set -euo pipefail
cd "$(dirname "$0")/.."
runs=${1:-3} cpus=${CPUS:-0.1} memory=${MEMORY:-512m}
log=$(mktemp)
base="-XX:MaxRAMPercentage=60 -XX:+UseSerialGC -Xss512k"
docker build --progress plain --tag homebase-archive backend > "$log" 2>&1 || { tail -n 60 "$log"; exit 1; }
docker build --quiet --tag homebase-plain --file - backend > /dev/null <<'DOCKERFILE'
FROM maven:3.9.9-eclipse-temurin-21-alpine AS builder
WORKDIR /app
COPY .mvn ./.mvn
COPY pom.xml .
RUN mvn dependency:go-offline -B
COPY src ./src
RUN mvn package -DskipTests -B
FROM eclipse-temurin:21-jre-alpine
WORKDIR /app
COPY --from=builder /app/target/*.jar app.jar
ENTRYPOINT ["java", "-jar", "app.jar"]
DOCKERFILE

measure() { # name, image, JVM options
  local times=()
  for _ in $(seq "$runs"); do
    local id start port
    start=$(date +%s%N)
    id=$(docker run --detach --cpus "$cpus" --memory "$memory" --publish 127.0.0.1::8080 \
      --env SPRING_PROFILES_ACTIVE=demo --env SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE=3 \
      --env JWT_SECRET=only-for-this-local-measurement-0123456789 --env JAVA_TOOL_OPTIONS="$base" --env JDK_JAVA_OPTIONS="$3" "$2")
    port=$(docker port "$id" 8080 | head -1 | cut -d: -f2)
    until curl --silent --fail --max-time 5 "http://127.0.0.1:$port/actuator/health" > /dev/null; do
      if [ "$(docker inspect --format '{{.State.Running}}' "$id")" != true ] || (( $(date +%s%N) - start > 600000000000 )); then
        docker logs --tail 40 "$id"; docker rm --force "$id" > /dev/null; echo "$1: did not start"; return 1
      fi
      sleep 0.5
    done
    times+=($(( ($(date +%s%N) - start) / 1000000 )))
    docker rm --force "$id" > /dev/null
  done
  echo "$1 | ${times[*]} ms"
}

echo "cpus=$cpus memory=$memory runs=$runs"
c1="-XX:TieredStopAtLevel=1"
measure "plain jar, full JIT             " homebase-plain ""
measure "plain jar, C1 only              " homebase-plain "$c1"
measure "class archive, full JIT         " homebase-archive ""
measure "class archive, C1 only (default)" homebase-archive "$c1"
