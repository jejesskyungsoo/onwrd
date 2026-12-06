from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from onwrd.config import connect_options, settings
from onwrd.schema import metadata

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
app_settings = settings()
url = app_settings.migration_url

if context.is_offline_mode():
    context.configure(url=url.render_as_string(hide_password=False), target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    if url.get_backend_name() == "sqlite":
        app_settings.local_dir.mkdir(exist_ok=True)
    url, connect_args = connect_options(url)
    if url.drivername == "postgresql+pg8000":
        connect_args["timeout"] = 180
    engine = create_engine(url, poolclass=NullPool, connect_args=connect_args, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata, render_as_batch=url.get_backend_name() == "sqlite")
        with context.begin_transaction():
            context.run_migrations()
