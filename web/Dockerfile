# Only copies the built frontend. scripts/build-images.sh builds it, with web/.output as the build context.

# gcr.io/distroless/nodejs24-debian13:nonroot
FROM gcr.io/distroless/nodejs24-debian13@sha256:5fdb66b60fd1637afb585b529db7d4a3c58df77d6deecae93e6fb918844497fe

WORKDIR /app
COPY . .

ARG VERSION
ARG REVISION
# ":?" stops a build without a value. The base image has no shell to check it with.
ENV NITRO_PORT=8080 \
    NUXT_FRONTEND_VERSION="${VERSION:?set this build argument}"
LABEL org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION:?set this build argument}" \
      org.opencontainers.image.source="https://github.com/pedr-munhoz/football-playcalling-rpg"

EXPOSE 8080
ENTRYPOINT ["/nodejs/bin/node", "server/index.mjs"]
