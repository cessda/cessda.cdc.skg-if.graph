# QLever server with the CDC SKG-IF graph baked in.
#
# Build context: the repository root.
#   data/triples.tar.gz   archive of the N-Triples files (see bin/package_triples.sh in CDC_es_analysis);
#                         written by CI from the release named in data/TRIPLES_RELEASE
#   docker build -f docker/qlever/Dockerfile -t cdc-skg-if-graph-qlever .
#
# Base image pinned by digest: an index only loads with the QLever version that built it.
ARG QLEVER_IMAGE=docker.io/adfreiburg/qlever@sha256:617f2d80f1933a8e403eca698124fe8d49bb27ace2815cd2b88f6d11a2dfffb6

FROM ${QLEVER_IMAGE} AS indexer
USER root
ARG TRIPLES_ARCHIVE=data/triples.tar.gz
COPY ${TRIPLES_ARCHIVE} /tmp/triples.tar.gz
COPY --chmod=0755 docker/qlever/build-index.sh /usr/local/bin/build-index.sh
RUN mkdir -p /triples /index \
 && tar -xzf /tmp/triples.tar.gz -C /triples \
 && build-index.sh /triples /index \
 && chown -R qlever:qlever /index

FROM ${QLEVER_IMAGE}
USER root
COPY --from=indexer /index /index
COPY --chmod=0755 docker/qlever/build-index.sh /usr/local/bin/build-index.sh
COPY --chmod=0755 docker/qlever/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chown -R qlever:qlever /index
USER qlever
WORKDIR /index
ENV INDEX_DIR=/index \
    TRIPLES_DIR=/data/triples \
    QLEVER_THREADS=4 \
    QLEVER_MEMORY_MAX=2G \
    QLEVER_CACHE=1G \
    QLEVER_CACHE_ENTRY=512M \
    QLEVER_TIMEOUT=30s
EXPOSE 7019
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD curl -fsS "http://localhost:7019/?cmd=stats" >/dev/null || exit 1
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
