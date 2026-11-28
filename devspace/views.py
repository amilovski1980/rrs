"""Vues de l'espace développeurs Aminia Dev."""
from __future__ import annotations

from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import DevCanvas, DevMember, DevMessage, DevTask

ONLINE_WINDOW = timedelta(seconds=90)


def dev_member(user):
    if not user or not user.is_authenticated:
        return None
    return DevMember.objects.filter(user=user, active=True).first()


def _allowed(user):
    return bool(
        user
        and user.is_authenticated
        and (
            getattr(user, "is_staff", False)
            or DevMember.objects.filter(user=user, active=True).exists()
        )
    )


def dev_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not _allowed(request.user):
            raise PermissionDenied("Espace réservé aux développeurs Aminia Dev.")
        return view(request, *args, **kwargs)

    return wrapper


def _touch(request):
    """Met à jour la présence du développeur courant."""
    if not _allowed(request.user):
        return
    member = DevMember.objects.filter(user=request.user, active=True).first()
    if member is None and getattr(request.user, "is_staff", False):
        member = DevMember.objects.create(user=request.user, role="lead", active=True)
    if member is not None:
        DevMember.objects.filter(pk=member.pk).update(last_seen=timezone.now())


def _online(member):
    return bool(member.last_seen and timezone.now() - member.last_seen <= ONLINE_WINDOW)


def _members():
    rows = []
    for member in DevMember.objects.filter(active=True).select_related("user").order_by("created_at"):
        rows.append({"member": member, "online": _online(member)})
    return rows


def _members_plain():
    return DevMember.objects.filter(active=True).select_related("user").order_by("created_at")



@dev_required
def home(request):
    _touch(request)
    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        if action == "new_task" and (
            request.user.is_staff
            or DevMember.objects.filter(user=request.user, role="lead", active=True).exists()
        ):
            title = (request.POST.get("title") or "").strip()
            if title:
                assignee = None
                member = get_object_or_404(DevMember, pk=request.POST.get("assignee"), active=True) if request.POST.get("assignee") else None
                if member:
                    assignee = member.user
                DevTask.objects.create(
                    title=title[:200],
                    description=(request.POST.get("description") or "").strip(),
                    priority=(request.POST.get("priority") or "normal"),
                    assignee=assignee,
                    created_by=request.user,
                )
                messages.success(request, "Tâche créée.")
        elif action == "add_dev" and request.user.is_staff:
            email = (request.POST.get("email") or "").strip().lower()
            from accounts.models import User

            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                messages.warning(request, f"Aucun compte Road Runner pour {email}.")
            else:
                DevMember.objects.get_or_create(
                    user=user, defaults={"role": "dev", "active": True}
                )
                DevMember.objects.filter(user=user).update(active=True)
                messages.success(request, f"{email} ajouté aux développeurs.")
        return redirect("devspace:home")

    columns = []
    for code, label in DevTask.STATUS:
        tasks = (
            DevTask.objects.filter(status=code)
            .select_related("assignee", "created_by")
            .order_by("-created_at")
        )
        columns.append({"code": code, "label": label, "tasks": tasks})

    general = list(
        DevMessage.objects.filter(task__isnull=True)
        .select_related("author")
        .order_by("-created_at")[:40]
    )[::-1]

    return render(request, "dev/home.html", {
        "columns": columns,
        "members": _members_plain(),
        "team": _members(),
        "general_messages": general,
        "is_lead": request.user.is_staff
        or DevMember.objects.filter(user=request.user, role="lead", active=True).exists(),
        "counts": {
            code: DevTask.objects.filter(status=code).count()
            for code, _label in DevTask.STATUS
        },
        "total": DevTask.objects.count(),
    })


@dev_required
def task_detail(request, pk):
    _touch(request)
    task = get_object_or_404(
        DevTask.objects.select_related("assignee", "created_by"), pk=pk
    )
    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        if action == "status":
            status = request.POST.get("status")
            if status in dict(DevTask.STATUS):
                task.status = status
                task.save(update_fields=["status", "updated_at"])
                messages.success(request, f"Statut : {task.get_status_display()}.")
        elif action == "assign" and request.user.is_staff:
            member = DevMember.objects.filter(pk=request.POST.get("assignee"), active=True).select_related("user").first()
            task.assignee = member.user if member else None
            task.save(update_fields=["assignee", "updated_at"])
        elif action == "message":
            body = (request.POST.get("body") or "").strip()
            if body:
                DevMessage.objects.create(task=task, author=request.user, body=body[:4000])
        return redirect("devspace:task", pk=task.pk)

    return render(request, "dev/task.html", {
        "task": task,
        "thread": task.messages.select_related("author").order_by("created_at"),
        "members": _members_plain(),
    })


@dev_required
def canvas(request):
    _touch(request)
    board = DevCanvas.objects.filter(board="main").first()
    return render(request, "dev/canvas.html", {"board": board})


@dev_required
def messages_page(request):
    _touch(request)
    general = list(
        DevMessage.objects.filter(task__isnull=True)
        .select_related("author")
        .order_by("-created_at")[:100]
    )[::-1]
    return render(request, "dev/messages.html", {
        "general_messages": general,
        "team": _members(),
    })


@dev_required
def team(request):
    _touch(request)
    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        if not request.user.is_staff:
            raise PermissionDenied("Seul l'admin gère les développeurs.")
        from accounts.models import User

        if action == "add_dev":
            user = None
            if request.POST.get("user_id"):
                user = User.objects.filter(pk=request.POST.get("user_id")).first()
            elif (request.POST.get("email") or "").strip():
                user = User.objects.filter(
                    email__iexact=(request.POST.get("email") or "").strip()
                ).first()
            if user is None:
                messages.warning(request, "Aucun compte Road Runner trouvé pour cet email.")
            else:
                member, created = DevMember.objects.get_or_create(
                    user=user, defaults={"role": "dev", "active": True}
                )
                if not created and not member.active:
                    member.active = True
                    member.save(update_fields=["active"])
                messages.success(request, f"{user.email} est développeur.")
        elif action == "remove_dev":
            member = DevMember.objects.filter(pk=request.POST.get("member")).first()
            if member:
                member.active = False
                member.save(update_fields=["active"])
                messages.success(request, f"{member.user.email} retiré des développeurs.")
        elif action == "role":
            member = DevMember.objects.filter(pk=request.POST.get("member")).first()
            role = request.POST.get("role")
            if member and role in dict(DevMember.ROLES):
                member.role = role
                member.save(update_fields=["role"])
        return redirect("devspace:team")

    from accounts.models import User

    existing = set(
        DevMember.objects.filter(active=True).values_list("user_id", flat=True)
    )
    candidates = (
        User.objects.filter(is_active=True).exclude(pk__in=existing).order_by("email")[:200]
    )
    return render(request, "dev/team.html", {
        "team": _members(),
        "candidates": candidates,
        "is_staff": request.user.is_staff,
    })


@dev_required
def visio(request):
    _touch(request)
    room = getattr(settings, "AMINIA_DEV_JITSI_ROOM", "") or "AminiaDevRoadRunnerSolutions"
    return render(request, "dev/visio.html", {"room": room, "team": _members()})


@dev_required
def api_presence(request):
    _touch(request)
    return JsonResponse({
        "members": [
            {
                "email": row["member"].user.email,
                "role": row["member"].get_role_display(),
                "online": row["online"],
                "last_seen": row["member"].last_seen.strftime("%d/%m %H:%M") if row["member"].last_seen else "",
            }
            for row in _members()
        ]
    })


@dev_required
def api_messages(request):
    task_id = (request.GET.get("task") or "").strip()
    after = (request.GET.get("after") or "").strip()
    qs = DevMessage.objects.select_related("author").order_by("created_at")
    if task_id:
        qs = qs.filter(task_id=task_id)
    else:
        qs = qs.filter(task__isnull=True)
    rows = []
    for msg in qs:
        rows.append({
            "id": msg.pk,
            "author": (msg.author.email if msg.author else "Système"),
            "body": msg.body,
            "at": msg.created_at.strftime("%d/%m %H:%M"),
        })
    return JsonResponse({"messages": rows, "count": len(rows)})


@dev_required
@require_POST
def api_message_create(request):
    import json

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return JsonResponse({"ok": False, "error": "JSON invalide."}, status=400)
    body = (payload.get("body") or "").strip()
    if not body:
        return JsonResponse({"ok": False, "error": "Message vide."}, status=400)
    task = None
    if payload.get("task"):
        task = DevTask.objects.filter(pk=payload["task"]).first()
    msg = DevMessage.objects.create(task=task, author=request.user, body=body[:4000])
    return JsonResponse({
        "ok": True,
        "message": {
            "id": msg.pk,
            "author": request.user.email,
            "body": msg.body,
            "at": msg.created_at.strftime("%d/%m %H:%M"),
        },
    })


@dev_required
def api_canvas(request):
    board = DevCanvas.objects.filter(board="main").first()
    if request.method == "POST":
        import json

        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            return JsonResponse({"ok": False, "error": "JSON invalide."}, status=400)
        image = payload.get("image") or ""
        if len(image) > 3_000_000:
            return JsonResponse({"ok": False, "error": "Image trop lourde."}, status=413)
        if board is None:
            board = DevCanvas(board="main")
        board.image = image
        board.updated_by = request.user
        board.save()
        return JsonResponse({"ok": True, "updated_at": board.updated_at.isoformat()})
    return JsonResponse({
        "image": board.image if board else "",
        "updated_at": board.updated_at.isoformat() if board else "",
    })
