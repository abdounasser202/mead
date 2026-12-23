# Mead CMF — Notes pour Claude

## Structure actuelle (implémentée)

```
mead/                        ← package Python
├── __init__.py              ← from mead.core.app import create_app; app = create_app()
├── config.py                ← Config (SECRET_KEY, DB, ACTIVE_THEME…)
│
├── core/                    ← Noyau CMF
│   ├── __init__.py
│   ├── app.py               ← create_app() : discovery + tri topo + chargement plugins
│   ├── extensions.py        ← db = SQLAlchemy(), login_manager = LoginManager()
│   ├── plugin.py            ← class Plugin (base)
│   ├── registry.py          ← class Registry (plugins, hooks, models, menu) + singleton `registry`
│   └── live/                ← Composants réactifs HTMX-style (Livewire-like)
│       ├── component.py     ← class LiveComponent
│       └── static/
│           └── flask-live.js
│
├── base_plugins/            ← Plugins intégrés
│   ├── auth/                ← login/logout, modèle User
│   │   ├── plugin.json      ← {"name":"auth","depends":[],"enabled":true}
│   │   ├── __init__.py      ← class AuthPlugin + plugin = AuthPlugin()
│   │   ├── models.py        ← User(UserMixin)
│   │   ├── views.py         ← Blueprint "auth" : /login /logout
│   │   └── templates/auth/login.html
│   │
│   ├── admin/               ← Dashboard + Settings
│   │   ├── plugin.json      ← depends: ["auth"]
│   │   ├── __init__.py
│   │   ├── models.py        ← Settings
│   │   ├── views.py         ← Blueprint "admin" : /admin /admin/settings
│   │   └── templates/admin/{dashboard,settings}.html
│   │
│   ├── blog/                ← Articles, catégories, tags, pages
│   │   ├── plugin.json      ← depends: ["auth","admin"]
│   │   ├── __init__.py      ← enregistre le filtre `markdown`
│   │   ├── models.py        ← Category, Tag, Post (héritage polymorphique), PageView
│   │   ├── views.py         ← Blueprint "blog" : routes publiques + /admin/posts|pages|categories|tags
│   │   └── templates/
│   │       ├── main/home.html
│   │       └── blog/{index,post,pages,posts/,categories/,tags/}
│   │
│   └── setup/               ← Wizard d'installation (/setup)
│       ├── plugin.json      ← depends: ["auth","admin","blog"]
│       ├── __init__.py
│       ├── views.py
│       └── templates/setup/setup.html
│
├── external_plugins/        ← Plugins tiers (déposer ici un dossier + plugin.json)
│
└── themes/
    └── default/
        ├── templates/base.html   ← Bootstrap 5 + Alpine.js + HTMX + Marked.js
        └── static/{style.css, flask-live.js}
```

## Comment ça marche

### Auto-discovery
`create_app()` scanne `base_plugins/` et `external_plugins/` pour tout dossier avec un `plugin.json`.
Les plugins sont chargés dans l'ordre topologique de leurs dépendances.
Chaque `__init__.py` doit exporter `plugin = MonPlugin()`.

### Créer un nouveau plugin
```
external_plugins/
└── mon_plugin/
    ├── plugin.json          ← {"name":"mon_plugin","depends":["blog"],"enabled":true}
    ├── __init__.py          ← class MonPlugin(Plugin): ... ; plugin = MonPlugin()
    ├── models.py            ← modèles SQLAlchemy (import db de mead.core.extensions)
    ├── views.py             ← Blueprint Flask
    └── templates/           ← templates Jinja2 (priorité haute sur base_plugins)
```

### Héritage de modèle (joined-table)
```python
from mead.base_plugins.blog.models import Post
from mead.core.extensions import db

class Article(Post):
    __tablename__ = "article"
    __mapper_args__ = {"polymorphic_identity": "article"}
    id = db.Column(db.Integer, db.ForeignKey("post.id"), primary_key=True)
    subtitle = db.Column(db.String(300))
```

### Hooks
```python
from mead.core.registry import registry
registry.register_hook("post.after_save", my_callback)
registry.fire_hook("post.after_save", post)
```

### Menu admin
```python
registry.register_menu_item("mon_plugin.index", "Mon Plugin", "/mon-plugin",
                             icon="bi-star", parent="admin", order=50)
```

### Priorité des templates
1. external_plugins/*/templates  (override total)
2. themes/default/templates      (thème actif)
3. base_plugins/*/templates      (défaut)

## Stack technique
- **Backend** : Flask + Flask-SQLAlchemy + Flask-Login
- **Frontend** : Bootstrap 5 + Alpine.js + HTMX + Marked.js (tous CDN)
- **Markdown** : markdown2 (serveur) + Marked.js (prévisualisation client)
- **Réactif** : LiveComponent (HTMX) + flask-live.js

## Commandes utiles
```bash
flask --app mead:app init-db       # Créer les tables
flask --app mead:app list-plugins  # Lister les plugins chargés
flask --app mead:app routes        # Lister les routes
flask --app mead:app run --debug   # Lancer en dev
```

## Workflow pour ajouter une fonctionnalité
1. Créer le dossier dans `external_plugins/` (ou `base_plugins/` si c'est une feature core)
2. Écrire `plugin.json`, `__init__.py` (avec `plugin = MonPlugin()`), `models.py`, `views.py`
3. Relancer l'app → auto-discovery charge le plugin automatiquement


admin@mead.com