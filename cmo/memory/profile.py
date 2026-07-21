from cmo.memory.store import MemoryStore


class ProfileAccumulator:
    """Extracts and stores user profile facts from conversations."""

    def __init__(self, store: MemoryStore):
        self.store = store

    def get_profile_summary(self, user_id: str) -> str:
        facts = self.store.get_profile_facts(user_id)
        if not facts:
            return "No profile information yet."
        return "User profile:\n" + "\n".join(f"- {fact}" for fact in facts)
