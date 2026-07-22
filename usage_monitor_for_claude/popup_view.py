"""Pure view model for the popup's account section."""
from __future__ import annotations


def slots_to_view(slots, active_uuid) -> list[dict]:
    return [
        {"id": s.account_uuid, "label": s.label, "email": s.email,
         "active": s.account_uuid == active_uuid}
        for s in slots
    ]
