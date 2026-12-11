"""NetworkX material transformation graph: Waste -> processing stages -> secondary raw material."""
import networkx as nx


class MaterialGraph:
    def __init__(self, rules: list[dict]):
        self.G = nx.DiGraph()
        for r in rules:
            self.G.add_edge(
                r["from_material"], r["to_material"],
                rule_id=r["rule_id"], process=r["process"], facility_type=r["facility_type"],
                yield_frac=float(r["yield_pct"]) / 100.0, cost=float(r["processing_cost_inr_per_t"]),
                evidence=r.get("evidence", "simulated"),
            )

    def sources_for(self, target: str) -> set[str]:
        if target not in self.G:
            return {target}
        return nx.ancestors(self.G, target) | {target}

    def pathways(self, source: str, target: str, max_stages: int = 4) -> list[dict]:
        """All valid pathways from source material to target with cumulative yield and
        processing cost expressed per tonne of *input* material."""
        if source == target:
            return [{"stages": [], "yield": 1.0, "processing_cost_per_input_t": 0.0, "evidence": "direct"}]
        if source not in self.G or target not in self.G:
            return []
        out = []
        for path in nx.all_simple_paths(self.G, source, target, cutoff=max_stages):
            stages, y, cost = [], 1.0, 0.0
            for a, b in zip(path, path[1:]):
                e = self.G[a][b]
                cost += e["cost"] * y  # cost is per tonne entering this stage
                y *= e["yield_frac"]
                stages.append({"from": a, "to": b, "rule_id": e["rule_id"], "process": e["process"],
                               "facility_type": e["facility_type"], "yield_pct": round(e["yield_frac"] * 100, 1),
                               "cost_inr_per_t": e["cost"], "evidence": e["evidence"]})
            evidence = "documented" if all(s["evidence"] == "documented" for s in stages) else "partly simulated"
            out.append({"stages": stages, "yield": y, "processing_cost_per_input_t": cost, "evidence": evidence})
        out.sort(key=lambda p: (len(p["stages"]), -p["yield"]))
        return out

    def to_json(self) -> dict:
        return {
            "nodes": [{"id": n, "in": self.G.in_degree(n), "out": self.G.out_degree(n)} for n in self.G.nodes],
            "edges": [{"from": a, "to": b, **d} for a, b, d in self.G.edges(data=True)],
        }
