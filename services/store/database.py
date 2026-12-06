from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker


class Database:
    def __init__(self, url: str):
        if url.startswith("sqlite:///"):
            file = url.removeprefix("sqlite:///")
            if file != ":memory:":
                Path(file).parent.mkdir(parents=True, exist_ok=True)
        options = (
            {"connect_args": {"check_same_thread": False, "timeout": 20}} if url.startswith("sqlite") else {}
        )
        self.url = url
        self.engine: Engine = create_engine(url, pool_pre_ping=True, **options)
        if url.startswith("sqlite"):

            @event.listens_for(self.engine, "connect")
            def enable_foreign_keys(connection: object, _: object) -> None:
                connection.execute("PRAGMA foreign_keys=ON")  # type: ignore[attr-defined]

        self.sessions: sessionmaker[Session] = sessionmaker(self.engine, expire_on_commit=False)
        schema = Config()
        schema.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
        self.schema_head = ScriptDirectory.from_config(schema).get_current_head()

    def migrate(self) -> None:
        config = Config()
        config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
        config.attributes["connection"] = self.engine.connect()
        try:
            command.upgrade(config, "head")
        finally:
            config.attributes["connection"].close()

    def ready(self) -> bool:
        try:
            with self.engine.connect() as connection:
                return (
                    connection.execute(text("select version_num from alembic_version")).scalar()
                    == self.schema_head
                )
        except Exception:
            return False
