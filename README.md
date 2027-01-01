# Mead: a small Flask CMS for associations

Press releases, articles, events, documents and pages, in French, English and
German. No tracking, no external request, one SQLite file.

![The editor](docs/editor.png)

- **Approval**: nothing is public before a second person approves it. Nobody
  approves their own text. To write, to approve and to administer are three
  separate rights.
- **Numbers**: each publication gets a number on the day of its approval, such
  as `20270115-03`: the date, then the rank in the month, for all types
  together. The number never changes and is never used again.
- **Languages**: the visitor sees the language of the browser. A publication
  needs its 3 languages before it can be approved.
- **Configuration**: the theme, the logo, the fonts, the menu, the contact
  details, the board and the page texts change in the staff area (`/admin`).
- **PDF**: each publication downloads as a PDF in the 3 languages, with the logo
  and the layout of DIN 5008, form B. A document can also be an uploaded PDF file.
- **Robots**: both public forms have trap fields and a limit for each visitor
  (3 messages per hour and 20 per day, 10 wrong passwords in 15 minutes). The
  contact form also checks the time, the web addresses and the email address.
  `/admin/robots` shows the counts and holds the blocked words and domains.
- **Editor**: [Quill](https://quilljs.com) (BSD-3-Clause), served by the site.

## Install

```
uv venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
uv pip install -r requirements.txt
cp .env.example .env             # then set SECRET_KEY
```

## Run

```
export FLASK_APP=app
export FLASK_DEBUG=1
uv run flask init-db
uv run flask run
```

Open the site and fill in the setup form. Then create a second account with the
right to approve, and complete the draft pages.

Without `FLASK_DEBUG=1`, the session cookie needs HTTPS, so you cannot sign in
over plain HTTP.

Behind a proxy such as nginx or Traefik, set `PROXY_COUNT=1` in `.env`. Without
it, all visitors share one address, and the limits against robots block everyone.

**Update**: after each update, run `uv run flask init-db` again. It writes a
backup to `instance/backups`, then updates the structure and keeps your data.

**Upgrade from Mead 0.1**: the database structure is new, and there is no
automatic migration. Keep your old `blog.db`, and start with a new `DB_NAME`.

## Use Mead in your own project

Keep the identity and the data of an association outside this repository.
Install a fixed version, and give the site its own data folder:

```
pip install "mead @ https://github.com/abdounasser202/mead/archive/refs/tags/v1.1.3.tar.gz"
```

```python
from mead import create_app

app = create_app(instance_path="/data")
```

`/health` answers when the site and its database work.

## Data protection

- No request goes to another company. A content security policy enforces it.
- The database holds no IP address. Uploaded photos lose their metadata.
- `uv run flask purge-messages` deletes the old contact messages. Run it every
  day. The Settings page holds the storage period (180 days by default).

## Back up

```
uv run flask backup /path/to/backups
```

This writes one zip file with the database and the uploaded files. Run it every
day with cron, and copy the file to another machine. To restore it, unzip it
into the `instance` folder.

## Develop

```
uv pip install pytest ruff
uv run pytest
```

After you change `mead/models.py`, run `uv run flask db migrate -m "what changed"`
and read the new file in `mead/migrations/versions`. Never edit a published one.

To change a translation, edit `mead/translations/<language>/LC_MESSAGES/messages.po`,
then run `pybabel compile -d mead/translations`. After you add a text, run:

```
pybabel extract -F babel.cfg -k _l -o messages.pot .
pybabel update -i messages.pot -d mead/translations
```
