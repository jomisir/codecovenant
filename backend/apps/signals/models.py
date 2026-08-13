"""
Community signal — non-allocative by construction.

One row per person per startup. No weight column, no amount column, no tier
column, and nothing that could be summed into an allocation. Signal is a
ranking input to discovery and nothing else.

  "Signal affects how often a startup is seen. It does not decide who gets
   funded."

That sentence is rendered wherever the count appears, and this model is shaped
so the UI could not contradict it even if someone wanted it to.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class Signal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    startup = models.ForeignKey(
        "startups.Startup", on_delete=models.CASCADE, related_name="signals"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="signals"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "signals_signal"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["startup", "user"], name="uniq_signal_per_user")
        ]
        indexes = [models.Index(fields=["startup", "created_at"])]

    def __str__(self) -> str:
        return f"signal {self.user_id} -> {self.startup_id}"
