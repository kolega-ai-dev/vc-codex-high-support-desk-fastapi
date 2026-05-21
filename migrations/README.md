# Database Schema Setup

This benchmark app uses SQLAlchemy metadata as the source of truth for the schema.

For local development:

```bash
python -m scripts.init_db
python -m app.seed --reset
```

`python -m app.seed --reset` drops and recreates the schema before loading deterministic demo data. The model definitions live in `app/models.py`, and all application queries go through SQLAlchemy parameter binding.
