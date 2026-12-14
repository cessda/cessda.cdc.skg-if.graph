#!/bin/sh
# Import the baked UI configuration (backend, prefixes, example queries) into the UI database, then start the UI.
# The backend's baseUrl is the public SPARQL endpoint address, taken from $SPARQL_PUBLIC_URL.
set -eu

cd /app
sed "s#__SPARQL_PUBLIC_URL__#${SPARQL_PUBLIC_URL}#" /app/Qleverfile-ui.yml > /tmp/Qleverfile-ui.yml
python manage.py config default /tmp/Qleverfile-ui.yml --hide-all-other-backends
# Make our backend the default, so that "/" redirects to it instead of to Wikidata.
python manage.py shell -c "
from backend.models import Backend
Backend.objects.exclude(slug='default').update(isDefault=False)
Backend.objects.filter(slug='default').update(isDefault=True)
"
exec "$@"
