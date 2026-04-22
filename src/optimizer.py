"""
Cost-Based Query Optimizer

Estimates costs for different execution strategies and chooses optimal plans.
Includes join order enumeration for multi-way joins.
"""

import math
import itertools
from typing import Dict, List, Any, Tuple

from .query_planner import PlanNode, OperationType, QueryPlanner


class CostModel:
    """Cost estimation model for query operations (arbitrary units)."""

    SEQ_SCAN_COST_PER_ROW = 1.0
    RANDOM_IO_COST = 4.0
    CPU_COST_PER_ROW = 0.01
    HASH_BUILD_COST = 0.02
    HASH_PROBE_COST = 0.01
    SORT_COST_FACTOR = 0.05
    NETWORK_COST_PER_ROW = 0.005  # Parallel data redistribution
    PARALLEL_STARTUP_COST = 10.0  # Fixed cost for starting workers

    @staticmethod
    def estimate_scan_cost(
        num_rows: int, parallel: bool = False, num_workers: int = 1
    ) -> float:
        base_cost = num_rows * CostModel.SEQ_SCAN_COST_PER_ROW
        if parallel and num_workers > 1:
            return base_cost / num_workers + CostModel.PARALLEL_STARTUP_COST
        return base_cost

    @staticmethod
    def estimate_filter_cost(
        input_rows: int, selectivity: float = 0.3
    ) -> Tuple[float, int]:
        cost = input_rows * CostModel.CPU_COST_PER_ROW
        output_rows = int(input_rows * selectivity)
        return cost, output_rows

    @staticmethod
    def estimate_hash_join_cost(
        left_rows: int,
        right_rows: int,
        parallel: bool = False,
        num_workers: int = 1,
    ) -> Tuple[float, int]:
        build_cost = right_rows * CostModel.HASH_BUILD_COST
        probe_cost = left_rows * CostModel.HASH_PROBE_COST
        base_cost = build_cost + probe_cost

        output_rows = int(
            min(left_rows, right_rows) * 0.1 + max(left_rows, right_rows)
        )

        if parallel and num_workers > 1:
            parallel_cost = base_cost / num_workers + CostModel.PARALLEL_STARTUP_COST
            parallel_cost += (left_rows + right_rows) * CostModel.NETWORK_COST_PER_ROW
            return parallel_cost, output_rows

        return base_cost, output_rows

    @staticmethod
    def estimate_nested_loop_cost(
        left_rows: int, right_rows: int
    ) -> Tuple[float, int]:
        cost = left_rows * right_rows * CostModel.CPU_COST_PER_ROW
        output_rows = int(left_rows * right_rows * 0.01)
        return cost, output_rows

    @staticmethod
    def estimate_sort_merge_join_cost(
        left_rows: int, right_rows: int
    ) -> Tuple[float, int]:
        sort_left = left_rows * math.log2(max(left_rows, 2)) * CostModel.SORT_COST_FACTOR
        sort_right = right_rows * math.log2(max(right_rows, 2)) * CostModel.SORT_COST_FACTOR
        merge_cost = (left_rows + right_rows) * CostModel.CPU_COST_PER_ROW
        cost = sort_left + sort_right + merge_cost
        output_rows = max(left_rows, right_rows)
        return cost, output_rows

    @staticmethod
    def estimate_aggregation_cost(
        input_rows: int,
        num_groups: int,
        parallel: bool = False,
        num_workers: int = 1,
    ) -> float:
        base_cost = input_rows * CostModel.CPU_COST_PER_ROW * 2
        if parallel and num_workers > 1:
            return base_cost / num_workers + num_groups * CostModel.NETWORK_COST_PER_ROW
        return base_cost

    @staticmethod
    def estimate_sort_cost(input_rows: int) -> float:
        if input_rows <= 1:
            return 0
        return input_rows * math.log2(input_rows) * CostModel.SORT_COST_FACTOR


class QueryOptimizer:
    """Optimizes query execution plans using cost-based optimization."""

    def __init__(self, database):
        self.db = database
        self.planner = QueryPlanner(database)
        self.cost_model = CostModel()

    def optimize(self, parsed_query, num_workers: int = 4) -> Dict[str, Any]:
        """Analyze and compare sequential vs parallel strategies."""

        # Generate plans
        seq_plan = self.planner.create_sequential_plan(parsed_query)
        seq_cost = self._calculate_total_cost(seq_plan)

        par_plan = self.planner.create_parallel_plan(parsed_query, num_workers)
        par_cost = self._calculate_total_cost(par_plan)

        # Analyze join ordering for multi-way joins
        join_analysis = None
        if len(parsed_query.joins) >= 2:
            join_analysis = self._analyze_join_orders(parsed_query)

        strategies = {
            "sequential": {
                "plan": seq_plan,
                "estimated_cost": round(seq_cost, 2),
                "plan_tree": seq_plan.to_dict(),
            },
            "parallel": {
                "plan": par_plan,
                "estimated_cost": round(par_cost, 2),
                "num_workers": num_workers,
                "plan_tree": par_plan.to_dict(),
            },
        }

        recommended = "parallel" if par_cost < seq_cost else "sequential"
        estimated_speedup = seq_cost / par_cost if par_cost > 0 else 1.0

        return {
            "strategies": strategies,
            "recommended": recommended,
            "estimated_speedup": round(estimated_speedup, 2),
            "join_analysis": join_analysis,
            "cost_breakdown": {
                "sequential": self._cost_breakdown(seq_plan),
                "parallel": self._cost_breakdown(par_plan),
            },
        }

    def _calculate_total_cost(self, plan: PlanNode) -> float:
        total = plan.estimated_cost
        for child in plan.children:
            total += self._calculate_total_cost(child)
        return total

    def _cost_breakdown(self, plan: PlanNode, depth: int = 0) -> List[Dict]:
        breakdown = [
            {
                "depth": depth,
                "operation": plan.operation.value,
                "table": plan.table_name,
                "estimated_cost": round(plan.estimated_cost, 2),
                "estimated_rows": plan.estimated_rows,
                "is_parallel": plan.is_parallel,
                "workers": plan.num_workers,
            }
        ]
        for child in plan.children:
            breakdown.extend(self._cost_breakdown(child, depth + 1))
        return breakdown

    def _analyze_join_orders(self, parsed_query) -> Dict:
        """Enumerate join orderings and compare estimated costs."""
        tables = [parsed_query.from_table] + [j.table for j in parsed_query.joins]

        if len(tables) > 6:
            return {"note": "Too many tables for exhaustive join order analysis"}

        table_sizes = {}
        for t in tables:
            table = self.db.get_table(t)
            table_sizes[t] = len(table) if table else 0

        orderings = []
        join_perms = list(itertools.permutations(parsed_query.joins))[:10]

        for i, perm in enumerate(join_perms):
            cost = self._estimate_join_order_cost(
                parsed_query.from_table, list(perm), table_sizes
            )
            orderings.append(
                {
                    "order": [parsed_query.from_table] + [j.table for j in perm],
                    "estimated_cost": round(cost, 2),
                    "is_original": (i == 0),
                }
            )

        orderings.sort(key=lambda x: x["estimated_cost"])
        best = orderings[0]
        worst = orderings[-1]

        return {
            "num_orderings_evaluated": len(orderings),
            "best_order": best,
            "worst_order": worst,
            "improvement_ratio": (
                round(worst["estimated_cost"] / best["estimated_cost"], 2)
                if best["estimated_cost"] > 0
                else 1.0
            ),
            "all_orderings": orderings[:5],
        }

    def _estimate_join_order_cost(self, base_table, joins, table_sizes):
        current_rows = table_sizes.get(base_table, 0)
        total_cost = current_rows * 0.01

        for join in joins:
            right_rows = table_sizes.get(join.table, 0)
            join_cost, output_rows = self.cost_model.estimate_hash_join_cost(
                current_rows, right_rows
            )
            total_cost += join_cost
            current_rows = output_rows

        return total_cost
