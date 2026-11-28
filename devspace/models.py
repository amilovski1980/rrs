"""Espace développeurs « Aminia Dev » : tâches, messagerie interne, canvas."""
from django.conf import settings
from django.db import models


class DevMember(models.Model):
    """Développeur autorisé à entrer dans l'espace Aminia Dev."""

    ROLES = [("lead", "Lead / Admin"), ("dev", "Développeur")]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="dev_member"
    )
    role = models.CharField(max_length=10, choices=ROLES, default="dev")
    active = models.BooleanField(default=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Développeur"
        verbose_name_plural = "Développeurs"

    def __str__(self):
        return f"{self.user.email} ({self.get_role_display()})"


class DevTask(models.Model):
    """Ticket de développement assigné à un développeur."""

    STATUS = [
        ("todo", "À faire"),
        ("doing", "En cours"),
        ("review", "À valider"),
        ("done", "Terminé"),
    ]
    PRIORITY = [
        ("low", "Basse"),
        ("normal", "Normale"),
        ("high", "Haute"),
        ("urgent", "Urgente"),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="todo")
    priority = models.CharField(max_length=10, choices=PRIORITY, default="normal")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dev_tasks",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dev_tasks_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Tâche développeur"
        verbose_name_plural = "Tâches développeur"

    def __str__(self):
        return self.title


class DevMessage(models.Model):
    """Message interne (fil général ou discussion d'une tâche)."""

    task = models.ForeignKey(
        DevTask, on_delete=models.CASCADE, null=True, blank=True, related_name="messages"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    body = models.TextField(blank=True, default="")
    file_name = models.CharField(max_length=255, blank=True, default="")
    content_type = models.CharField(max_length=120, blank=True, default="")
    file_size = models.PositiveIntegerField(default=0)
    file_data = models.BinaryField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Message interne"
        verbose_name_plural = "Messages internes"

    def __str__(self):
        return (self.body or self.file_name or "")[:60]


class DevDocument(models.Model):
    """Document partagé de l'équipe (PDF, image) stocké en base."""

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    file_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=120, blank=True, default="")
    file_size = models.PositiveIntegerField(default=0)
    file_data = models.BinaryField()
    task = models.ForeignKey(
        DevTask, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents"
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Document partagé"
        verbose_name_plural = "Documents partagés"

    def __str__(self):
        return self.title


class DevCanvas(models.Model):
    """Tableau blanc partagé (image PNG encodée en data URL)."""

    board = models.CharField(max_length=20, default="main", unique=True)
    image = models.TextField(default="", blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Canvas développeur"
        verbose_name_plural = "Canvas développeur"

    def __str__(self):
        return self.board
