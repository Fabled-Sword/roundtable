"""Guards against a model module being deleted while still referenced.

``alembic/env.py`` imports ``roundtable.models.all`` to register every table on
``Base.metadata``. That import block only runs at container launch (when
migrations apply), so a dangling reference to a removed model module — e.g. a
deleted ``board``/``forum`` after a feature is cut — won't surface in the unit
suite, which never touches the DB. This test imports the same registry the way
``env.py`` does, so such a break fails CI instead of the deploy.
"""


def test_all_models_import():
    import roundtable.models.all  # noqa: F401

    from roundtable.models import Base

    # The registry actually populated the metadata (not a no-op import).
    assert Base.metadata.tables, "no tables registered on Base.metadata"
