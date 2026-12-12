"""A robot cook following the recipe's steps, on one clock, using SimPy.

The cook has one pair of hands: a step holds them for hands_min, then cooks or rests on its
own for wait_min while the cook moves on to any step whose prerequisites are done. Like a
sensible cook, of the steps ready to start it takes the longest unattended one first.
"""

import simpy


def schedule(recipe: dict) -> list[dict]:
    env, steps, log = simpy.Environment(), recipe["steps"], []
    done = [env.event() for _ in steps]
    ready_at = {}

    def unattended(n: int, start: float):
        yield env.timeout(steps[n].get("wait_min") or 0)
        log.append(
            {
                "step": n,
                "text": steps[n]["text"],
                "ready": ready_at[n],
                "start": start,
                "hands_free": start + (steps[n].get("hands_min") or 0),
                "end": env.now,
            }
        )
        done[n].succeed()

    def cook():
        todo = set(range(len(steps)))
        while todo:
            ready = [
                n
                for n in todo
                if all(done[j].triggered for j in steps[n].get("needs", []) if j < n)
            ]
            for n in ready:
                ready_at.setdefault(n, env.now)
            if not ready:
                yield simpy.AnyOf(env, [e for e in done if not e.triggered])
                continue
            n = max(ready, key=lambda n: (steps[n].get("wait_min") or 0, -n))
            todo.remove(n)
            start = env.now
            yield env.timeout(steps[n].get("hands_min") or 0)
            env.process(unattended(n, start))

    env.process(cook())
    env.run()
    return sorted(log, key=lambda r: r["start"])


def with_prep(recipe: dict, prep_steps: list[dict]) -> dict:
    """The recipe with getting each ingredient ready (epic.prep) as steps of its own, one per
    item, before the first step that uses it; tools go in the sink once everything's ready."""
    items, by_name = {}, {i["name"]: i["item"] for i in recipe["ingredients"]}
    for p in prep_steps:
        items.setdefault(p["item"], 0.0)
        items[p["item"]] += p["timing"].median / 60 if p["timing"] else 0
    names = [k for k in items if k != "tools"]
    steps = [
        {"text": f"get the {k} ready", "hands_min": round(items[k], 2), "needs": []} for k in names
    ]
    if "tools" in items:
        steps.append(
            {
                "text": "tools into the sink",
                "hands_min": round(items["tools"], 2),
                "needs": list(range(len(names))),
            }
        )
    k = len(steps)
    for s in recipe["steps"]:
        ready = {names.index(by_name[u]) for u in s.get("uses", []) if by_name.get(u) in names}
        steps.append(s | {"needs": [j + k for j in s.get("needs", [])] + sorted(ready)})
    return recipe | {"steps": steps}
