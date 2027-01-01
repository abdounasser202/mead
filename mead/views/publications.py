from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user

from mead import publications as workflow
from mead.models import Category, Kind, Publication, Revision, Tag, db
from mead.views.access import requires
from mead.views.main import render_publication, send_letter

publications = Blueprint("publications", __name__, url_prefix="/admin/publications")

PER_PAGE = 30


@publications.errorhandler(workflow.WorkflowError)
def show_workflow_error(error):
    db.session.rollback()
    flash(str(error), "error")
    return redirect(url_for("publications.detail", id=request.view_args["id"]))


@publications.route("")
@requires("can_write", "can_approve")
def index():
    query = Publication.query
    kind = request.args.get("kind")
    if kind in [item.value for item in Kind]:
        query = query.filter_by(kind=kind)
    if request.args.get("waiting"):
        query = query.join(Revision).filter(Revision.is_submitted)
    pagination = query.order_by(Publication.id.desc()).paginate(per_page=PER_PAGE)
    return render_template(
        "admin/publications/index.html", pagination=pagination, selected_kind=kind
    )


@publications.route("/new/<kind>", methods=["GET", "POST"])
@requires("can_write")
def new(kind):
    try:
        kind = Kind(kind)
    except ValueError:
        abort(404)
    publication = workflow.create_publication(kind, current_user)
    if request.method == "POST":
        return _save(publication)
    return _render_form(publication)


@publications.route("/<int:id>")
@requires("can_write", "can_approve")
def detail(id):
    publication = db.get_or_404(Publication, id)
    return render_template(
        "admin/publications/detail.html",
        publication=publication,
        revision=publication.working or publication.live,
        reviewers=workflow.possible_reviewers(publication.working),
        missing=workflow.missing_items(publication.working)
        if publication.working
        else [],
    )


@publications.route("/<int:id>/preview")
@requires("can_write", "can_approve")
def preview(id):
    publication = db.get_or_404(Publication, id)
    revision = publication.working or publication.live
    return render_publication(publication, revision, is_preview=True)


@publications.route("/<int:id>/pdf")
@requires("can_write", "can_approve")
def pdf(id):
    publication = db.get_or_404(Publication, id)
    return send_letter(publication, publication.working or publication.live)


@publications.route("/<int:id>/edit", methods=["GET", "POST"])
@requires("can_write")
def edit(id):
    publication = db.get_or_404(Publication, id)
    if not publication.working:
        return redirect(url_for("publications.detail", id=id))
    if request.method == "POST":
        return _save(publication)
    return _render_form(publication)


@publications.route("/<int:id>/new-version", methods=["POST"])
@requires("can_write")
def new_version(id):
    workflow.start_new_version(db.get_or_404(Publication, id), current_user)
    return redirect(url_for("publications.edit", id=id))


@publications.route("/<int:id>/submit", methods=["POST"])
@requires("can_write")
def submit(id):
    publication = db.get_or_404(Publication, id)
    if not publication.working:
        abort(404)
    workflow.submit(publication, current_user)
    flash(_("Sent for approval."), "success")
    return redirect(url_for("publications.detail", id=id))


@publications.route("/<int:id>/approve", methods=["POST"])
@requires("can_approve")
def approve(id):
    publication = db.get_or_404(Publication, id)
    workflow.approve(publication, current_user, request.form.get("version", type=int))
    flash(_("Published with number %(number)s.", number=publication.number), "success")
    return redirect(url_for("publications.detail", id=id))


@publications.route("/<int:id>/send-back", methods=["POST"])
@requires("can_approve")
def send_back(id):
    workflow.send_back(
        db.get_or_404(Publication, id),
        current_user,
        request.form.get("version", type=int),
        request.form.get("note", "").strip(),
    )
    flash(_("Sent back to the author."), "success")
    return redirect(url_for("publications.detail", id=id))


@publications.route("/<int:id>/withdraw", methods=["POST"])
@requires("can_approve")
def withdraw(id):
    workflow.withdraw(db.get_or_404(Publication, id))
    flash(_("The publication is offline."), "success")
    return redirect(url_for("publications.detail", id=id))


@publications.route("/<int:id>/delete", methods=["POST"])
@requires("can_write")
def delete(id):
    workflow.delete_working(db.get_or_404(Publication, id))
    flash(_("Draft deleted."), "success")
    return redirect(url_for("publications.index"))


def _render_form(publication):
    return render_template(
        "admin/publications/form.html",
        publication=publication,
        revision=publication.working,
        categories=Category.query.all(),
        tags=Tag.query.all(),
    )


def _save(publication):
    """Save the draft first, then send it for approval when the person asked."""
    errors = workflow.save_working(
        publication, request.form, request.files, current_user
    )
    for error in errors:
        flash(error, "error")
    edit_url = url_for("publications.edit", id=publication.id)
    if "submit" in request.form:
        missing = workflow.missing_items(publication.working)
        for message in missing:
            flash(message, "error")
        if missing or errors:
            flash(_("Draft saved, but not sent for approval."), "error")
            return redirect(edit_url)
        workflow.submit(publication, current_user)
        flash(_("Sent for approval."), "success")
        return redirect(url_for("publications.detail", id=publication.id))
    flash(_("Draft saved."), "success")
    return redirect(edit_url)
