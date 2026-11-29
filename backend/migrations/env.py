from logging.config import fileConfig
import os

from alembic import context
from sqlalchemy import engine_from_config, pool

from hr_platform.auth import models as auth_models
from hr_platform.cases import models as case_models
from hr_platform.actions import models as action_models
from hr_platform.ai import models as ai_models
from hr_platform.demo import models as demo_models
from hr_platform.automation import models as automation_models
from hr_platform.employees import models as employee_models
from hr_platform.database import Base
from hr_platform.surveys import models as survey_models
from hr_platform.settings import get_active_database_url, is_demo_mode

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

database_url = get_active_database_url() if os.getenv("DATABASE_URL") or is_demo_mode() else None
if database_url:
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, compare_type=True)

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    existing_connection = config.attributes.get("connection")
    if existing_connection is not None:
        context.configure(connection=existing_connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
