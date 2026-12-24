"""Process ownership for interactive sessions. Call while holding the context lock."""

from collections import defaultdict

from .sessions import AgentSession


def termination_order(roots: list[AgentSession], children: list[AgentSession]) -> list[AgentSession]:
    """Visit each descendant once, even with overlapping stop requests."""
    by_parent = defaultdict(list)
    for child in children:
        by_parent[child.metadata.get("parent_session_id")].append(child)
    seen = set()
    order = []
    stack = [(root, False) for root in roots]
    while stack:
        session, visited = stack.pop()
        if visited:
            order.append(session)
        elif id(session) not in seen:
            seen.add(id(session))
            if isinstance(session, AgentSession):
                session.stopping = True
            stack.append((session, True))
            stack.extend((child, False) for child in by_parent[getattr(session, "session_id", "")])
    return order
