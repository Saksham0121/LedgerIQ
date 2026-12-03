from alembic import command


def test_models_match_the_migrations(database, alembic_config):
    command.check(alembic_config)  # raises if a model change has no migration
