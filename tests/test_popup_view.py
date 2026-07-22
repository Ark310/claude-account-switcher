from usage_monitor_for_claude import popup_view

class S:
    def __init__(self, u, l): self.id=u; self.account_uuid=u; self.label=l; self.email=l+"@x"

def test_slots_to_view_marks_active():
    view = popup_view.slots_to_view([S("A","Alice"), S("B","Bob")], "A")
    assert view == [
        {"id": "A", "label": "Alice", "email": "Alice@x", "active": True},
        {"id": "B", "label": "Bob", "email": "Bob@x", "active": False},
    ]

def test_slots_to_view_empty():
    assert popup_view.slots_to_view([], None) == []
