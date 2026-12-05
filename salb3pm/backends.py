"""PySAT oracles with conflict-budget deadline polling."""

import time

CADICAL = "cadical195"
SAT_BACKENDS = (CADICAL, "glucose3")


class SATBackend:
    def __init__(self, clauses, name=CADICAL):
        from pysat.solvers import Solver

        self.solver = Solver(name=name, bootstrap_with=clauses)
        self.name = "pysat:" + name

    def solve(self, deadline):
        # Keep learned state across budget slices for both oracles.
        # A slice is not a hard wall-clock limit; benchmarks use subprocesses.
        try:
            while time.monotonic() < deadline:
                self.solver.conf_budget(1000)
                answer = self.solver.solve_limited()
                if answer is not None:
                    return answer
            return None
        finally:
            self.solver.conf_budget(-1)

    def get_model(self):
        return self.solver.get_model()

    def add_clauses(self, clauses):
        self.solver.append_formula(clauses)

    def close(self):
        self.solver.delete()
