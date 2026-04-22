"""
Query Plan Generator

Creates execution plan trees from parsed queries.
Supports both sequential and parallel execution plans with cost estimation.
"""

import math
from typing import Dict, List, Any, Optional
from enum import Enum


class OperationType(Enum):
    """Types of operations in a query execution plan."""
    TABLE_SCAN = "TableScan"
    INDEX_SCAN = "IndexScan"
    FILTER = "Filter"
    HASH_JOIN = "HashJoin"
    NESTED_LOOP_JOIN = "NestedLoopJoin"
    SORT_MERGE_JOIN = "SortMergeJoin"
    PROJECTION = "Projection"
    AGGREGATION = "Aggregation"
    SORT = "Sort"
    LIMIT = "Limit"
    SUBQUERY_SCAN = "SubqueryScan"
    PARALLEL_SCAN = "ParallelScan"
    PARALLEL_HASH_JOIN = "ParallelHashJoin"
    PARALLEL_AGGREGATION = "ParallelAggregation"
    GATHER = "Gather"
    REDISTRIBUTE = "Redistribute"


class PlanNode:
    """A node in the execution plan tree."""

    def __init__(self, operation: OperationType, **kwargs):
        self.operation = operation
        self.table_name = kwargs.get("table_name")
        self.alias = kwargs.get("alias")
        self.columns = kwargs.get("columns", [])
        self.conditions = kwargs.get("conditions", [])
        self.join_key_left = kwargs.get("join_key_left")
        self.join_key_right = kwargs.get("join_key_right")
        self.aggregates = kwargs.get("aggregates", [])
        self.group_by = kwargs.get("group_by", [])
        self.order_by = kwargs.get("order_by", [])
        self.limit_count = kwargs.get("limit_count")
        self.num_workers = kwargs.get("num_workers", 1)
        self.children: List["PlanNode"] = []
        self.estimated_rows = kwargs.get("estimated_rows", 0)
        self.estimated_cost = kwargs.get("estimated_cost", 0.0)
        self.actual_rows = 0
        self.actual_time_ms = 0.0
        self.is_parallel = kwargs.get("is_parallel", False)

    def add_child(self, child: "PlanNode"):
        self.children.append(child)

    def to_dict(self) -> Dict:
        return {
            "operation": self.operation.value,
            "table_name": self.table_name,
            "alias": self.alias,
            "columns": self.columns,
            "conditions": [str(c) for c in self.conditions] if self.conditions else [],
            "join_key_left": self.join_key_left,
            "join_key_right": self.join_key_right,
            "aggregates": self.aggregates,
            "group_by": self.group_by,
            "order_by": self.order_by,
            "limit_count": self.limit_count,
            "num_workers": self.num_workers,
            "estimated_rows": self.estimated_rows,
            "estimated_cost": round(self.estimated_cost, 2),
            "actual_rows": self.actual_rows,
            "actual_time_ms": round(self.actual_time_ms, 2),
            "is_parallel": self.is_parallel,
            "children": [child.to_dict() for child in self.children],
        }

    def __repr__(self):
        info = self.operation.value
        if self.table_name:
            info += f"({self.table_name})"
        if self.is_parallel:
            info += f" [P×{self.num_workers}]"
        return info


class QueryPlanner:
    """Generates execution plans from parsed queries."""

    def __init__(self, database):
        self.db = database

    def create_sequential_plan(self, parsed_query) -> PlanNode:
        """Create a sequential (single-threaded) execution plan."""
        root = self._build_plan_tree(parsed_query, parallel=False)
        self._estimate_costs(root)
        return root

    def create_parallel_plan(self, parsed_query, num_workers: int = 4) -> PlanNode:
        """Create a parallel (multi-worker) execution plan."""
        root = self._build_plan_tree(parsed_query, parallel=True, num_workers=num_workers)
        self._estimate_costs(root)
        return root

    def _build_plan_tree(
        self, parsed_query, parallel: bool = False, num_workers: int = 4
    ) -> PlanNode:
        """Build the execution plan tree from a parsed query."""

        # ── Base table scan ──────────────────────────────────────
        if parallel:
            base_scan = PlanNode(
                OperationType.PARALLEL_SCAN,
                table_name=parsed_query.from_table,
                alias=parsed_query.from_alias,
                num_workers=num_workers,
                is_parallel=True,
            )
        else:
            base_scan = PlanNode(
                OperationType.TABLE_SCAN,
                table_name=parsed_query.from_table,
                alias=parsed_query.from_alias,
            )

        table = self.db.get_table(parsed_query.from_table)
        if table:
            base_scan.estimated_rows = len(table)

        current = base_scan

        # ── Classify conditions ──────────────────────────────────
        base_conditions = []
        subquery_conditions = []
        join_table_conditions: Dict[str, list] = {}

        for cond in parsed_query.conditions:
            if cond.is_subquery:
                subquery_conditions.append(cond)
            else:
                col = cond.left
                if "." in col:
                    table_alias = col.split(".")[0]
                    if table_alias in (
                        parsed_query.from_alias,
                        parsed_query.from_table,
                    ):
                        base_conditions.append(cond)
                    else:
                        # Condition for a joined table
                        join_table_conditions.setdefault(table_alias, []).append(cond)
                else:
                    base_conditions.append(cond)

        # ── Filter on base table ─────────────────────────────────
        if base_conditions:
            filter_node = PlanNode(
                OperationType.FILTER, conditions=base_conditions
            )
            filter_node.add_child(current)
            filter_node.estimated_rows = int(current.estimated_rows * 0.3)
            current = filter_node

        # ── Subquery conditions ──────────────────────────────────
        for sq_cond in subquery_conditions:
            if sq_cond.is_subquery and hasattr(sq_cond.right, "from_table"):
                sub_plan = self._build_plan_tree(
                    sq_cond.right, parallel=parallel, num_workers=num_workers
                )
                subquery_node = PlanNode(
                    OperationType.SUBQUERY_SCAN,
                    conditions=[sq_cond],
                    is_parallel=parallel,
                )
                subquery_node.add_child(current)
                subquery_node.add_child(sub_plan)
                subquery_node.estimated_rows = int(current.estimated_rows * 0.5)
                current = subquery_node

        # ── JOIN clauses ─────────────────────────────────────────
        for join in parsed_query.joins:
            join_table = self.db.get_table(join.table)
            join_rows = len(join_table) if join_table else 0

            if parallel:
                right_scan = PlanNode(
                    OperationType.PARALLEL_SCAN,
                    table_name=join.table,
                    alias=join.alias,
                    num_workers=num_workers,
                    is_parallel=True,
                    estimated_rows=join_rows,
                )
                join_node = PlanNode(
                    OperationType.PARALLEL_HASH_JOIN,
                    join_key_left=join.left_key,
                    join_key_right=join.right_key,
                    num_workers=num_workers,
                    is_parallel=True,
                )
            else:
                right_scan = PlanNode(
                    OperationType.TABLE_SCAN,
                    table_name=join.table,
                    alias=join.alias,
                    estimated_rows=join_rows,
                )
                join_node = PlanNode(
                    OperationType.HASH_JOIN,
                    join_key_left=join.left_key,
                    join_key_right=join.right_key,
                )

            # Post-join filters on the right table
            join_filters = join_table_conditions.get(
                join.alias, join_table_conditions.get(join.table, [])
            )
            if join_filters:
                filter_right = PlanNode(
                    OperationType.FILTER,
                    conditions=join_filters,
                    estimated_rows=int(join_rows * 0.3),
                )
                filter_right.add_child(right_scan)
                right_scan = filter_right

            join_node.add_child(current)
            join_node.add_child(right_scan)
            join_node.estimated_rows = int(
                max(current.estimated_rows, join_rows) * 1.2
            )
            current = join_node

        # ── Aggregation ──────────────────────────────────────────
        if parsed_query.aggregates:
            agg_dicts = [
                {"function": a.function, "column": a.column, "alias": a.alias}
                for a in parsed_query.aggregates
            ]
            if parallel:
                agg_node = PlanNode(
                    OperationType.PARALLEL_AGGREGATION,
                    aggregates=agg_dicts,
                    group_by=parsed_query.group_by,
                    num_workers=num_workers,
                    is_parallel=True,
                )
            else:
                agg_node = PlanNode(
                    OperationType.AGGREGATION,
                    aggregates=agg_dicts,
                    group_by=parsed_query.group_by,
                )
            agg_node.add_child(current)
            agg_node.estimated_rows = max(1, len(parsed_query.group_by) * 5)
            current = agg_node

        # ── ORDER BY ─────────────────────────────────────────────
        if parsed_query.order_by:
            sort_node = PlanNode(OperationType.SORT, order_by=parsed_query.order_by)
            sort_node.add_child(current)
            sort_node.estimated_rows = current.estimated_rows
            current = sort_node

        # ── Projection ───────────────────────────────────────────
        if parsed_query.select_columns and parsed_query.select_columns != ["*"]:
            proj_node = PlanNode(
                OperationType.PROJECTION, columns=parsed_query.select_columns
            )
            proj_node.add_child(current)
            proj_node.estimated_rows = current.estimated_rows
            current = proj_node

        # ── LIMIT ────────────────────────────────────────────────
        if parsed_query.limit:
            limit_node = PlanNode(OperationType.LIMIT, limit_count=parsed_query.limit)
            limit_node.add_child(current)
            limit_node.estimated_rows = min(
                parsed_query.limit, current.estimated_rows
            )
            current = limit_node

        # ── Gather for parallel plans ────────────────────────────
        if parallel:
            gather = PlanNode(
                OperationType.GATHER, num_workers=num_workers, is_parallel=True
            )
            gather.add_child(current)
            gather.estimated_rows = current.estimated_rows
            current = gather

        return current

    def _estimate_costs(self, node: PlanNode):
        """Bottom-up cost estimation for each plan node."""
        for child in node.children:
            self._estimate_costs(child)

        child_cost = sum(c.estimated_cost for c in node.children)

        if node.operation in (OperationType.TABLE_SCAN, OperationType.PARALLEL_SCAN):
            node.estimated_cost = node.estimated_rows * 0.01
            if node.is_parallel and node.num_workers > 1:
                node.estimated_cost /= node.num_workers

        elif node.operation == OperationType.FILTER:
            node.estimated_cost = child_cost + node.estimated_rows * 0.005

        elif node.operation in (
            OperationType.HASH_JOIN,
            OperationType.PARALLEL_HASH_JOIN,
        ):
            left_rows = node.children[0].estimated_rows if node.children else 0
            right_rows = node.children[1].estimated_rows if len(node.children) > 1 else 0
            build_cost = right_rows * 0.02
            probe_cost = left_rows * 0.01
            if node.is_parallel and node.num_workers > 1:
                node.estimated_cost = (
                    child_cost + (build_cost + probe_cost) / node.num_workers
                )
            else:
                node.estimated_cost = child_cost + build_cost + probe_cost

        elif node.operation in (
            OperationType.AGGREGATION,
            OperationType.PARALLEL_AGGREGATION,
        ):
            base = node.estimated_rows * 0.02
            if node.is_parallel and node.num_workers > 1:
                node.estimated_cost = child_cost + base / node.num_workers
            else:
                node.estimated_cost = child_cost + base

        elif node.operation == OperationType.SORT:
            n = max(node.estimated_rows, 1)
            node.estimated_cost = child_cost + n * math.log2(n) * 0.005

        elif node.operation == OperationType.SUBQUERY_SCAN:
            node.estimated_cost = child_cost + node.estimated_rows * 0.01

        elif node.operation == OperationType.GATHER:
            node.estimated_cost = child_cost + node.num_workers * 0.5

        else:
            node.estimated_cost = child_cost + node.estimated_rows * 0.001
