import base64
import hashlib
import io
import logging
import re

import segno
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.db.models import F, Max, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST
from tb.background import run_in_background

from . import images, setup
from .forms import LinkForm, LoginForm, PageForm, SignupForm, step_form
from .models import Link, Page

log = logging.getLogger(__name__)
User = get_user_model()

# Link previews, crawlers and scripts don't count as views or clicks.
BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp|slack|discord|telegram|curl|wget|python|headless",
    re.I,
)


class LoginTokens(PasswordResetTokenGenerator):
    """One-time sign-in tokens: they stop working once used (last_login changes) or after LOGIN_LINK_MINUTES."""

    key_salt = "tradesbio.login"


login_tokens = LoginTokens()


def _is_bot(request) -> bool:
    return bool(BOT_RE.search(request.headers.get("User-Agent", "")))


def _client_ip(request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[-1].strip() if forwarded else request.META.get("REMOTE_ADDR", "")


def _allowed(key: str, limit: int, seconds: int) -> bool:
    """A small fixed-window rate limit in the cache."""
    cache.add(key, 0, seconds)
    try:
        return cache.incr(key) <= limit
    except ValueError:  # expired between add and incr
        cache.set(key, 1, seconds)
        return True


SENT, TOO_SOON, TOO_MANY = "sent", "too_soon", "too_many"


def _request_login_link(request, email: str, user) -> str:
    """Email a sign-in link to `user` (None for an unknown address) and say what happened.

    At most one a minute per address and 20 an hour per IP address. The limits count the address typed, whether
    or not it has an account, so the answer is the same either way and doesn't reveal who has a page."""
    if not _allowed(f"login-ip:{_client_ip(request)}", 20, 3600):
        return TOO_MANY
    if not _allowed(f"login-mail:{hashlib.sha256(email.encode()).hexdigest()}", 1, 60):
        return TOO_SOON
    if user is not None:
        _send_login_email(request, user)
    return SENT


def _send_login_email(request, user) -> None:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    # The address the visitor is using (tradesbio.com, or the Railway address before the domain is set up), so
    # the link always works. Django has already checked the host against ALLOWED_HOSTS.
    link = request.build_absolute_uri(reverse("bio:login_confirm", args=[uid, login_tokens.make_token(user)]))
    context = {
        "SITE_NAME": settings.SITE_NAME,
        "link": link,
        "minutes": settings.LOGIN_LINK_MINUTES,
        "is_new": not getattr(getattr(user, "page", None), "setup_done", True),
    }
    message = EmailMultiAlternatives(
        f"Your {settings.SITE_NAME} sign-in link",
        render_to_string("bio/emails/sign_in.txt", context),
        to=[user.email],
    )
    message.attach_alternative(render_to_string("bio/emails/sign_in.html", context), "text/html")
    _warn_if_email_is_not_set_up()
    # After the response, so "check your email" shows straight away; a failed send is logged (tb/background.py).
    run_in_background(message.send, label="sign-in email")


def _warn_if_email_is_not_set_up() -> None:
    """In production, say loudly in the logs (and Sentry) when sign-in emails can't reach anyone."""
    if settings.DEBUG:
        return
    if settings.EMAIL_BACKEND.endswith("console.EmailBackend"):
        log.error("RESEND_API_KEY isn't set on this service: sign-in emails are only printed to this log")
    elif "@localhost" in settings.DEFAULT_FROM_EMAIL:
        log.error("DEFAULT_FROM_EMAIL isn't set: Resend will refuse emails from %s", settings.DEFAULT_FROM_EMAIL)


def _check_email_page(request, email, status=SENT):
    context = {"email": email, "status": status, "minutes": settings.LOGIN_LINK_MINUTES}
    return render(request, "bio/check_email.html", context, status=429 if status == TOO_MANY else 200)


def home(request):
    if request.user.is_authenticated:
        return redirect("bio:edit")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = User.objects.filter(username=email).first()
        if user is None:
            try:
                with transaction.atomic():
                    user = User.objects.create_user(username=email, email=email)
                    user.set_unusable_password()
                    user.save()
                    Page.objects.create(owner=user, handle=form.cleaned_data["handle"])
            except IntegrityError:
                form.add_error("handle", "That name was just taken. Try another.")
                return render(request, "bio/home.html", {"form": form}, status=400)
        # An existing account just gets a sign-in link, and the reply is the same either way, so the form
        # doesn't reveal which emails have accounts.
        return _check_email_page(request, email, _request_login_link(request, email, user))
    return render(request, "bio/home.html", {"form": form}, status=400 if form.errors else 200)


def login_view(request):
    if request.user.is_authenticated:
        return redirect("bio:edit")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = User.objects.filter(username=email, is_active=True).first()
        return _check_email_page(request, email, _request_login_link(request, email, user))
    return render(request, "bio/login.html", {"form": form})


def login_confirm(request, uidb64, token):
    """Email scanners open links on their own, so the link shows a button and only the POST signs in."""
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None
    valid = user is not None and login_tokens.check_token(user, token)
    if request.method == "POST" and valid:
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        page = getattr(user, "page", None)
        return redirect("bio:setup" if page is not None and not page.setup_done else "bio:edit")
    return render(request, "bio/login_confirm.html", {"valid": valid}, status=200 if valid else 400)


@require_POST
def logout_view(request):
    logout(request)
    return redirect("bio:home")


def _owner_page(request) -> Page:
    page = getattr(request.user, "page", None)
    if page is None:  # e.g. a staff account made in the admin
        raise Http404("No page for this account.")
    return page


@login_required
def edit(request):
    page = _owner_page(request)
    if request.method == "GET" and (gate := _required_step_redirect(request, page)):
        return gate
    form = PageForm(request.POST or None, request.FILES or None, instance=page, prefix="page")
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Saved.")
        return redirect("bio:edit")
    links = list(page.links.all())
    context = {
        "page": page,
        "form": form,
        "links": links,
        "link_form": _link_form(request),
        "can_add": len(links) < Link.MAX_PER_PAGE,
        "total_clicks": page.links.aggregate(n=Sum("clicks"))["n"] or 0,
        "resume": None if page.setup_done else setup.resume_step(page),
    }
    return render(request, "bio/edit.html", context, status=400 if form.errors else 200)


def _required_step_redirect(request, page):
    """Send the owner to a required setup step they haven't filled in (the states they work in), or None."""
    step = setup.missing_required(page)
    if step is None:
        return None
    messages.info(request, "First, tell customers which states you work in. It's needed before you go on.")
    return redirect("bio:setup_step", step.slug)


@login_required
def setup_start(request):
    page = _owner_page(request)
    return redirect("bio:setup_step", setup.resume_step(page).slug)


@login_required
def setup_step(request, slug):
    """One step of the guided setup: why it matters, tips, its fields, and a preview of the page so far."""
    page = _owner_page(request)
    step = setup.get(slug)
    if step is None:
        raise Http404
    missing = setup.missing_required(page)
    if missing and setup.STEPS.index(step) > setup.STEPS.index(missing):
        return _required_step_redirect(request, page)
    previous, following = setup.neighbours(step)
    next_url = reverse("bio:setup_step", args=[following.slug]) if following else reverse("bio:edit")
    form = (
        step_form(step.fields)(request.POST or None, request.FILES or None, instance=page, prefix="page")
        if step.fields
        else None
    )

    if request.method == "POST":
        if step.slug == "share":
            page.setup_done = True
            page.save(update_fields=["setup_done", "updated_at"])
            messages.success(request, "You're all set. You can change anything here at any time.")
            return redirect("bio:edit")
        if "skip" in request.POST and not step.required:
            return redirect(next_url)
        if form is not None and form.is_valid():
            form.save()
            return redirect(next_url)

    links = list(page.links.all())
    context = {
        "page": page,
        "step": step,
        "number": setup.number(step),
        "total": len(setup.STEPS),
        "steps": setup.progress(page),
        "previous": previous,
        "following": following,
        "next_url": next_url,
        "form": form,
        "links": links,
        "preview_links": links,
        "link_form": _link_form(request),
        "link_ideas": [idea for idea in setup.LINK_IDEAS if idea.label not in {link.label for link in links}],
        "can_add": len(links) < Link.MAX_PER_PAGE,
        "themes": Page.THEMES,
    }
    return render(request, "bio/setup.html", context, status=400 if form is not None and form.errors else 200)


@login_required
@require_POST
def link_add(request):
    page = _owner_page(request)
    form = LinkForm(request.POST, prefix="link")
    if page.links.count() >= Link.MAX_PER_PAGE:
        messages.error(request, f"You can have up to {Link.MAX_PER_PAGE} links.")
    elif form.is_valid():
        link = form.save(commit=False)
        link.page = page
        link.position = (page.links.aggregate(m=Max("position"))["m"] or 0) + 1
        link.save()
        messages.success(request, f"Added “{link.label}”.")
    else:
        # Show the form again with what they typed and the problem under the right box.
        request.session[LINK_DRAFT] = {k: request.POST.get(k, "") for k in ("link-label", "link-url")}
    if request.POST.get("return_to") == "setup":
        return redirect(reverse("bio:setup_step", args=["links"]) + "#add")
    return redirect(reverse("bio:edit") + "#links")


LINK_DRAFT = "link_draft"


def _link_form(request) -> LinkForm:
    """A blank add-link form, or the one that just failed to add, with its errors."""
    draft = request.session.pop(LINK_DRAFT, None)
    form = LinkForm(draft, prefix="link") if draft else LinkForm(prefix="link")
    if draft:
        form.is_valid()
    return form


@login_required
def link_edit(request, link_id):
    link = get_object_or_404(Link, pk=link_id, page=_owner_page(request))
    form = LinkForm(request.POST or None, instance=link, prefix="link")
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Link saved.")
        return redirect(reverse("bio:edit") + "#links")
    return render(request, "bio/link_edit.html", {"form": form, "link": link}, status=400 if form.errors else 200)


@login_required
@require_POST
def link_delete(request, link_id):
    link = get_object_or_404(Link, pk=link_id, page=_owner_page(request))
    link.delete()
    messages.success(request, f"Removed “{link.label}”.")
    return redirect(reverse("bio:edit") + "#links")


@login_required
@require_POST
def link_move(request, link_id, direction):
    if direction not in ("up", "down"):
        raise Http404
    page = _owner_page(request)
    links = list(page.links.all())
    index = next((i for i, item in enumerate(links) if item.pk == link_id), None)
    if index is None:
        raise Http404
    other = index - 1 if direction == "up" else index + 1
    if 0 <= other < len(links):
        links[index], links[other] = links[other], links[index]
        for position, item in enumerate(links):
            if item.position != position:
                Link.objects.filter(pk=item.pk).update(position=position)
    return redirect(reverse("bio:edit") + "#links")


@login_required
def delete_account(request):
    page = _owner_page(request)
    if request.method == "POST":
        if request.POST.get("confirm", "").strip() == "DELETE":
            user = request.user
            files = [page.license_photo, page.logo]
            logout(request)
            user.delete()
            for stored in files:
                images.delete(stored)
            messages.success(request, "Your page and account are deleted.")
            return redirect("bio:home")
        return render(request, "bio/delete.html", {"page": page, "wrong": True}, status=400)
    return render(request, "bio/delete.html", {"page": page})


def _public_page(request, handle) -> Page:
    page = get_object_or_404(Page.objects.select_related("owner"), handle=handle.lower())
    is_owner = request.user.is_authenticated and request.user.pk == page.owner_id
    if page.is_disabled or (not page.is_live and not is_owner):
        raise Http404
    return page


def page_view(request, handle):
    if handle != handle.lower():
        return redirect("bio:page", handle.lower(), permanent=True)
    page = _public_page(request, handle)
    is_owner = request.user.is_authenticated and request.user.pk == page.owner_id
    if not is_owner and not _is_bot(request):
        Page.objects.filter(pk=page.pk).update(views=F("views") + 1)
    return render(request, "bio/page.html", {"page": page, "links": page.links.all(), "is_owner": is_owner})


def license_photo(request, handle, name):
    return _stored_image(request, handle, name, "license_photo")


def logo(request, handle, name):
    return _stored_image(request, handle, name, "logo")


def _stored_image(request, handle, name, field):
    """A page's logo or license photo, read from storage, for anyone who can see the page. The random file name
    changes on every upload, so it can be cached for a long time."""
    page = _public_page(request, handle)
    stored = getattr(page, field)
    if not stored or stored.name.rsplit("/", 1)[-1] != name:
        raise Http404("Unknown image")
    try:
        handle_ = stored.open("rb")
    except (FileNotFoundError, OSError) as exc:
        raise Http404("Photo missing") from exc
    response = FileResponse(handle_, content_type="image/png" if name.endswith(".png") else "image/jpeg")
    response["Cache-Control"] = "public, max-age=2592000, immutable" if page.is_public else "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def go(request, link_id):
    """Counts a click, then sends the visitor to the link. Only goes to addresses saved on a public page."""
    link = get_object_or_404(Link.objects.select_related("page"), pk=link_id)
    if not link.page.is_public:
        raise Http404
    if not _is_bot(request) and not (request.user.is_authenticated and request.user.pk == link.page.owner_id):
        Link.objects.filter(pk=link.pk).update(clicks=F("clicks") + 1)
    response = redirect(link.url)
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex"
    return response


def _vcard_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _vcard_photo(page) -> str:
    """The logo inside the contact card, so it shows next to their name in the phone's contacts. Folded into
    75-character lines, as vCard 3.0 asks."""
    if not page.logo:
        return ""
    try:
        with page.logo.open("rb") as f:
            data = base64.b64encode(f.read()).decode()
    except OSError:
        log.warning("couldn't read the logo of %s for its contact card", page.handle, exc_info=True)
        return ""
    kind = "PNG" if page.logo.name.endswith(".png") else "JPEG"
    line = f"PHOTO;ENCODING=b;TYPE={kind}:{data}"
    return "\r\n ".join(line[i : i + 74] for i in range(0, len(line), 74))


@cache_control(max_age=300)
def vcard(request, handle):
    page = _public_page(request, handle)
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{_vcard_escape(page.title)}", f"ORG:{_vcard_escape(page.title)}"]
    if page.trade:
        lines.append(f"TITLE:{_vcard_escape(page.trade)}")
    if page.phone_digits:
        lines.append(f"TEL;TYPE=WORK,VOICE:{page.phone_digits}")
    if page.email:
        lines.append(f"EMAIL;TYPE=WORK:{page.email}")
    lines.append(f"URL:{page.public_url}")
    note = " · ".join(
        v
        for v in [
            f"Works in {page.states_text}" if page.states else "",
            page.service_area,
            f"License {page.license}" if page.license else "",
            f"Insured: {page.insurance}" if page.insurance else "",
        ]
        if v
    )
    if note:
        lines.append(f"NOTE:{_vcard_escape(note)}")
    photo = _vcard_photo(page)
    if photo:
        lines.append(photo)
    lines.append("END:VCARD")
    response = HttpResponse("\r\n".join(lines) + "\r\n", content_type="text/vcard; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{page.handle}.vcf"'
    return response


@cache_control(max_age=3600)
def qr(request, handle, fmt):
    page = _public_page(request, handle)
    code = segno.make(page.public_url, error="m")
    out = io.BytesIO()
    if fmt == "svg":
        code.save(out, kind="svg", scale=10, border=2, dark="#111827", xmldecl=False)
        response = HttpResponse(out.getvalue(), content_type="image/svg+xml")
    else:
        code.save(out, kind="png", scale=20, border=2, dark="#111827")
        response = HttpResponse(out.getvalue(), content_type="image/png")
    if request.GET.get("download"):
        response["Content-Disposition"] = f'attachment; filename="{page.handle}-qr.{fmt}"'
    return response


def about(request):
    return render(request, "bio/about.html")


def terms(request):
    return render(request, "bio/terms.html")


def privacy(request):
    return redirect(reverse("bio:about") + "#privacy", permanent=True)


def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /go/\nDisallow: /edit\nDisallow: /login\n", content_type="text/plain")


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")
