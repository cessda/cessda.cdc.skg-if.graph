# QLever UI with the CDC SKG-IF backend, prefixes and example queries.
# Build context: the repository root.   docker build -f docker/ui/Dockerfile -t cdc-skg-if-graph-ui .
# Base image pinned by digest.
FROM docker.io/adfreiburg/qlever-ui@sha256:2bdbfac438c8d43ae5337bb547993b1880e5c43b63871c74ca180aa123644851

COPY docker/ui/Qleverfile-ui.yml /app/Qleverfile-ui.yml
COPY docker/ui/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh

# The browser calls the SPARQL endpoint directly, so this must be the PUBLIC address of the endpoint.
ENV SPARQL_PUBLIC_URL=http://localhost:7019
EXPOSE 7000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD wget -q -O /dev/null "http://127.0.0.1:7000/default" || exit 1
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["gunicorn", "--bind", ":7000", "--workers", "3", "--limit-request-line", "10000", "qlever.wsgi:application"]
