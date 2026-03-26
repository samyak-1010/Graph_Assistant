"""
FastAPI Backend Server
Serves graph data and handles LLM queries for the SAP O2C system.
"""
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional

from .ingest import ingest_all, DB_PATH
from .graph_builder import (
    build_graph, get_overview_graph, get_node_neighbors,
    get_node_detail, get_graph_stats, search_nodes, graph_to_cytoscape
)
from .llm_query import process_query, DB_SCHEMA

app = FastAPI(title="SAP O2C Graph API", version="1.0.0")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(ROOT_DIR, "frontend")

# CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global graph instance
_graph = None


EXAMPLE_QUERIES = [
    "Which products are associated with the highest number of billing documents?",
    "Trace the full flow of billing document 90000000",
    "Identify sales orders that have broken or incomplete flows",
]


def get_graph():
    """Get or build the graph."""
    global _graph
    if _graph is None:
        # Ensure DB exists
        if not os.path.exists(DB_PATH):
            print("Database not found. Running ingestion...")
            ingest_all()
        print("Building graph...")
        _graph = build_graph()
        stats = get_graph_stats(_graph)
        print(f"Graph built: {stats['totalNodes']} nodes, {stats['totalEdges']} edges")
    return _graph


@app.on_event("startup")
async def startup():
    """Initialize graph on startup."""
    get_graph()


if os.path.exists(STATIC_DIR):
    app.mount("/app-static", StaticFiles(directory=STATIC_DIR), name="frontend")


# --- Request/Response Models ---

class QueryRequest(BaseModel):
    query: str


class QueryResponse(BaseModel):
    answer: str
    sql: Optional[str] = None
    data: Optional[list] = None
    rowCount: Optional[int] = None
    is_relevant: bool = True
    error: Optional[str] = None


class SearchRequest(BaseModel):
    query: str
    limit: int = 20


# --- API Endpoints ---

@app.get("/api/health")
async def health():
    """Health check."""
    return {"status": "ok"}


@app.get("/")
async def root():
    """Serve frontend entrypoint at root."""
    index_path = os.path.join(STATIC_DIR, "index.html")
    if not os.path.exists(index_path):
        return {"message": "SAP O2C Graph API running", "docs": "/docs", "app": "/app"}
    return FileResponse(index_path)


@app.get("/api/query/examples")
async def query_examples():
    """Return assignment-aligned example queries."""
    return {"queries": EXAMPLE_QUERIES}


@app.get("/api/graph/stats")
async def graph_stats():
    """Get graph statistics."""
    G = get_graph()
    return get_graph_stats(G)


@app.get("/api/graph/overview")
async def graph_overview(max_customers: int = 8):
    """Get overview subgraph for initial render."""
    G = get_graph()
    elements = get_overview_graph(G, max_customers=max_customers)
    return {"elements": elements}


@app.get("/api/graph/node/{node_id:path}")
async def node_detail(node_id: str):
    """Get full details of a node."""
    G = get_graph()
    detail = get_node_detail(G, node_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")
    return detail


@app.get("/api/graph/expand/{node_id:path}")
async def expand_node(node_id: str):
    """Expand a node to show its neighbors."""
    G = get_graph()
    elements = get_node_neighbors(G, node_id)
    if elements is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found")
    return {"elements": elements}


@app.post("/api/graph/search")
async def search(request: SearchRequest):
    """Search nodes by label or ID."""
    G = get_graph()
    results = search_nodes(G, request.query, request.limit)
    return {"results": results}


@app.get("/api/schema")
async def get_schema():
    """Return database schema for debugging/transparency."""
    return {"schema": DB_SCHEMA}


@app.post("/api/query", response_model=QueryResponse)
async def query(request: QueryRequest):
    """Process a natural language query."""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    result = await process_query(request.query)
    return QueryResponse(**result)


@app.get("/api/graph/entity/{entity_type}")
async def get_entities_by_type(entity_type: str, limit: int = 50):
    """Get all nodes of a specific entity type."""
    G = get_graph()
    nodes = []
    count = 0
    for node_id, data in G.nodes(data=True):
        if data.get("type", "").lower() == entity_type.lower():
            nodes.append({
                "id": node_id,
                "label": data.get("label", node_id),
                "type": data.get("type", "Unknown"),
                **{k: v for k, v in data.items() if k not in ("type", "label", "id")}
            })
            count += 1
            if count >= limit:
                break
    return {"nodes": nodes, "total": count}


@app.get("/app")
async def app_index():
    """Serve frontend entrypoint explicitly."""
    index_path = os.path.join(STATIC_DIR, "index.html")
    if not os.path.exists(index_path):
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(index_path)
