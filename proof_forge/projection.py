"""Sufficient coverage check for two-address scans, including skewed grids."""
import z3 as z


def aligned(model):
    """Match both read addresses to the target pair before eliminating indices.

    Under u=i and v=j, substituting xs[i], xs[j] for xs[u], xs[v] is exact.
    The restriction to those iterations may lose valid witnesses. Never use
    SAT here as evidence of a source bug.
    """
    a, b = z.FreshInt(), z.FreshInt()
    domain, reads, hit, _ = model.visit(a, b, model.n)
    keys = list({r.get_id(): r for r in reads.values()}.values())
    if len(keys) != 2:
        return None
    u, v = keys
    i, j = model.i, model.j

    def orientation(p, q):
        guard = z.substitute(hit, (model.xs[u], model.xs[p]), (model.xs[v], model.xs[q]))
        return z.And(u == p, v == q, guard)

    cover = z.Exists([a, b], z.And(domain, z.Or(orientation(i, j), orientation(j, i))))
    claim = z.Implies(model.valid(i, j, model.n), cover)
    # Abstract the two fixed values as arbitrary integers. This is stronger
    # when i == j and keeps array theory out of the arithmetic query.
    return z.substitute(claim, (model.xs[i], z.FreshInt()), (model.xs[j], z.FreshInt()))
