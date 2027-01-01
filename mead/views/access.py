import functools

from flask import abort
from flask_login import current_user, login_required


def requires(*rights):
    """Allow the view to a person who has at least one of the rights."""

    def decorator(view):
        @functools.wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not any(getattr(current_user, right) for right in rights):
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator
