import logging
import os
from urllib.parse import parse_qsl, urlencode

from fastapi import FastAPI, HTTPException, Query, Request, Response

from . import qlever_queries

# Create a FastAPI app
# ROOT_PATH is the prefix a reverse proxy strips (for example /api), so generated URLs stay correct
app = FastAPI(root_path=os.environ.get("ROOT_PATH", ""))

logging = logging.getLogger("uvicorn.error")


def _public_url(request: Request) -> str:
    """The request URL as the client sees it: behind a proxy that strips a prefix (ROOT_PATH) it is put back."""
    root_path = request.scope.get("root_path", "")
    return str(request.url.replace(path=root_path + request.url.path))


def _search_url(request: Request) -> str:
    """Return the request URL without page/page_size query params."""
    params = [(k, v) for k, v in parse_qsl(str(request.url.query)) if k not in {"page", "page_size"}]
    base = _public_url(request).split("?")[0]
    return f"{base}?{urlencode(params)}" if params else base


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/")
def root():
    """
    Default root endpoint that returns a simple message indicating that the API is running.
    """
    return {"message": "QLever CDC SKG-IF API is running"}

@app.get("/products")
def products(
    request: Request,
    filter: str | None = Query(default=None, description="Filter expression, e.g. identifiers.id:10.60686/t-fsd3217 or search.title_abstract:health"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
):
    """
    Returns paginated fabio:Works (skg-if Research Products), optionally filtered.
    Mirrors the skg-if API: /products?filter=identifiers.id:VALUE&page=1&page_size=10
    """
    try:
        total_items = qlever_queries.products_count(filter)
        result = qlever_queries.products(filter_str=filter, page=page, page_size=page_size)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(e))

    context = result[0].get("@context") if result else None
    graph = result[0].get("@graph", []) if result else []

    response: dict = {
        "meta": {
            "local_identifier": _public_url(request),
            "entity_type": "search_result_page",
            "part_of": {
                "local_identifier": _search_url(request),
                "entity_type": "search_result",
                "total_items": total_items,
            },
        },
        "@graph": graph,
    }
    if context is not None:
        response["@context"] = context
    return response


@app.get("/product")
def product(file_id: str):
    """
    Returns the fabio:Work (skg-if Research Product) which has as one of its identifiers the given file_id
    """
    try:
        result = qlever_queries.product(file_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not result:
        raise HTTPException(status_code=404, detail=f"No product found for file_id: {file_id}")
    return result