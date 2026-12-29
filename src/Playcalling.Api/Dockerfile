# Only copies the published backend. scripts/build-images.sh builds it, with out/backend as the build context.

# mcr.microsoft.com/dotnet/aspnet:10.0-noble-chiseled
FROM mcr.microsoft.com/dotnet/aspnet@sha256:b0d2fb5222beaf8dd6501192a8cafbef42a04fcfcc72602ecd4c4e756aacc2fb

# Not "/": started there, the backend hangs without writing anything.
WORKDIR /app
COPY . .

ARG VERSION
ARG REVISION
# ":?" stops a build without a value. The base image has no shell to check it with.
ENV ASPNETCORE_HTTP_PORTS=8080 \
    Playcalling__Version="${VERSION:?set this build argument}"
LABEL org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION:?set this build argument}" \
      org.opencontainers.image.source="https://github.com/pedr-munhoz/football-playcalling-rpg"

EXPOSE 8080
ENTRYPOINT ["dotnet", "Playcalling.Api.dll"]
