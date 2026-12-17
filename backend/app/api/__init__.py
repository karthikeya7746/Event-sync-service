"""Read-only REST API over the in-memory pipeline results.

schemas.py  response models (the JSON contract)
index.py    lookup tables built ONCE at startup from the pipeline result
queries.py  pure filter / sort / paginate functions
routes.py   thin FastAPI handlers
"""
