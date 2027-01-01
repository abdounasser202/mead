import os
import sqlite3
import tempfile
import zipfile
from datetime import timedelta

import click
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask import current_app
from flask.cli import with_appcontext
from flask_migrate import stamp, upgrade

from mead.models import ContactMessage, Settings, db, local_now
from mead.uploads import upload_folder

MIGRATIONS_FOLDER = os.path.join(os.path.dirname(__file__), "migrations")
# The structure that `db.create_all()` made before the migrations existed.
FIRST_REVISION = "0001"


@click.command("init-db")
@with_appcontext
def init_db_command():
    """Create the database, or update it after a backup. It is safe to repeat."""
    tables = db.inspect(db.engine).get_table_names()
    if "settings" in tables and "publication" not in tables:
        raise click.ClickException(
            "This database comes from Mead 0.1. Set DB_NAME to a new file."
        )
    if "publication" in tables and "alembic_version" not in tables:
        stamp(revision=FIRST_REVISION)
    with db.engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    latest = ScriptDirectory(MIGRATIONS_FOLDER).get_current_head()
    if current == latest:
        click.echo("The database is up to date.")
        return
    if tables:
        click.echo(write_backup(os.path.join(current_app.instance_path, "backups")))
    upgrade()
    click.echo(f"The database is at version {latest}.")


@click.command("backup")
@click.argument("folder", type=click.Path(file_okay=False))
@with_appcontext
def backup_command(folder):
    """Write the database and the uploaded files to one zip file in FOLDER."""
    click.echo(write_backup(folder))


def write_backup(folder):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"mead-{local_now():%Y%m%d-%H%M%S}.zip")
    with (
        tempfile.TemporaryDirectory() as temporary,
        zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive,
    ):
        # The SQLite backup is consistent even while the site writes.
        copy_path = os.path.join(temporary, "database.db")
        source = sqlite3.connect(db.engine.url.database)
        target = sqlite3.connect(copy_path)
        source.backup(target)
        source.close()
        target.close()
        archive.write(copy_path, os.path.basename(db.engine.url.database))
        if os.path.isdir(upload_folder()):
            for filename in sorted(os.listdir(upload_folder())):
                archive.write(
                    os.path.join(upload_folder(), filename), f"uploads/{filename}"
                )
    return path


@click.command("purge-messages")
@with_appcontext
def purge_messages_command():
    """Delete the contact messages that are older than the storage period."""
    settings = Settings.query.first()
    if not settings:
        return
    limit = local_now() - timedelta(days=settings.message_retention_days)
    count = ContactMessage.query.filter(ContactMessage.created_at < limit).delete()
    db.session.commit()
    click.echo(f"Deleted {count} old messages.")
