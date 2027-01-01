import os
import sqlite3
import tempfile
import zipfile

import click
from flask.cli import with_appcontext

from mead.models import db, local_now
from mead.uploads import upload_folder


@click.command("init-db")
@with_appcontext
def init_db_command():
    db.create_all()
    click.echo("Initialized the database.")


@click.command("backup")
@click.argument("folder", type=click.Path(file_okay=False))
@with_appcontext
def backup_command(folder):
    """Write the database and the uploaded files to one zip file in FOLDER."""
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
    click.echo(path)
