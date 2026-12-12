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


def with_prep(recipe: dict, jobs: list[dict]) -> dict:
    """The recipe with getting the ingredients ready (plan.plan) as steps of their own, each
    before the first step that uses its ingredients; a job for no ingredients (tools into the
    sink) waits for all the others."""
    prep = [
        {
            "text": f"get {', '.join(j['ingredients'])} ready" if j["ingredients"] else "clear up",
            "hands_min": round(j["seconds"][1] / 60, 2),
            "needs": [] if j["ingredients"] else list(range(i)),
        }
        for i, j in enumerate(jobs)
    ]
    k, ready = len(prep), {n: i for i, j in enumerate(jobs) for n in j["ingredients"]}
    steps = [
        s
        | {
            "needs": [j + k for j in s.get("needs", [])]
            + sorted({ready[u] for u in s.get("uses", []) if u in ready})
        }
        for s in recipe["steps"]
    ]
    return recipe | {"steps": prep + steps}
