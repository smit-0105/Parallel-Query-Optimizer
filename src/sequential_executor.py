"""
Sequential Query Executor

Executes query plans in a single thread (baseline for comparison).
All operations are performed sequentially, bottom-up through the plan tree.
"""

import re
import time
from typing import Dict, List, Any
from .query_planner import PlanNode, OperationType


class SequentialExecutor:
    """Executes query plans sequentially (single-threaded baseline)."""

    def __init__(self, database):
        self.db = database
        self.execution_log = []

    def execute(self, plan: PlanNode) -> Dict[str, Any]:
        """Execute a query plan and return results with timing info."""
        self.execution_log = []
        start_time = time.perf_counter()

        results = self._execute_node(plan)

        total_time = (time.perf_counter() - start_time) * 1000  # ms

        return {
            "results": results[:1000],  # Limit output for display
            "total_rows": len(results),
            "execution_time_ms": round(total_time, 3),
            "execution_log": self.execution_log,
            "plan": plan.to_dict(),
        }

    def _execute_node(self, node: PlanNode) -> List[Dict[str, Any]]:
        """Recursively execute a plan node."""
        start_time = time.perf_counter()

        op = node.operation

        if op == OperationType.TABLE_SCAN:
            result = self._table_scan(node)

        elif op == OperationType.FILTER:
            child_result = self._execute_node(node.children[0])
            result = self._filter(child_result, node)

        elif op == OperationType.HASH_JOIN:
            left_result = self._execute_node(node.children[0])
            right_result = self._execute_node(node.children[1])
            result = self._hash_join(left_result, right_result, node)

        elif op == OperationType.NESTED_LOOP_JOIN:
            left_result = self._execute_node(node.children[0])
            right_result = self._execute_node(node.children[1])
            result = self._nested_loop_join(left_result, right_result, node)

        elif op == OperationType.PROJECTION:
            child_result = self._execute_node(node.children[0])
            result = self._projection(child_result, node)

        elif op == OperationType.AGGREGATION:
            child_result = self._execute_node(node.children[0])
            result = self._aggregation(child_result, node)

        elif op == OperationType.SORT:
            child_result = self._execute_node(node.children[0])
            result = self._sort(child_result, node)

        elif op == OperationType.LIMIT:
            child_result = self._execute_node(node.children[0])
            result = child_result[: node.limit_count]

        elif op == OperationType.SUBQUERY_SCAN:
            main_result = self._execute_node(node.children[0])
            subquery_result = self._execute_node(node.children[1])
            result = self._subquery_filter(main_result, subquery_result, node)

        elif op == OperationType.GATHER:
            # Gather simply passes through in sequential mode
            result = self._execute_node(node.children[0])

        else:
            # Fallback for parallel operations in sequential mode
            if node.children:
                result = self._execute_node(node.children[0])
            else:
                result = []

        elapsed = (time.perf_counter() - start_time) * 1000
        node.actual_time_ms = round(elapsed, 3)
        node.actual_rows = len(result)

        self.execution_log.append(
            {
                "operation": node.operation.value,
                "table": node.table_name,
                "rows_produced": len(result),
                "time_ms": round(elapsed, 3),
            }
        )

        return result

    # ── Operation Implementations ────────────────────────────────

    def _table_scan(self, node: PlanNode) -> List[Dict[str, Any]]:
        """Full table scan — reads all rows and prefixes with alias."""
        table = self.db.get_table(node.table_name)
        if table is None:
            return []

        alias = node.alias or node.table_name
        results = []
        for row in table.rows:
            prefixed_row = {}
            for key, value in row.items():
                prefixed_row[f"{alias}.{key}"] = value
                prefixed_row[key] = value  # Keep unprefixed for compatibility
            results.append(prefixed_row)

        return results

    def _filter(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Apply filter conditions."""
        results = []
        for row in data:
            if self._evaluate_conditions(row, node.conditions):
                results.append(row)
        return results

    def _evaluate_conditions(self, row: Dict, conditions) -> bool:
        """Evaluate a list of conditions against a row."""
        if not conditions:
            return True

        result = True
        for cond in conditions:
            cond_result = self._evaluate_single_condition(row, cond)
            if cond.connector == "OR":
                result = result or cond_result
            else:
                result = result and cond_result

        return result

    def _evaluate_single_condition(self, row: Dict, condition) -> bool:
        """Evaluate a single condition."""
        left_val = self._resolve_column(row, condition.left)

        if left_val is None:
            return False

        if condition.is_subquery:
            return True  # Subquery conditions handled separately

        right_val = condition.right
        op = condition.operator

        try:
            if op == "=":
                return str(left_val) == str(right_val)
            elif op == "!=":
                return str(left_val) != str(right_val)
            elif op == ">":
                return float(left_val) > float(right_val)
            elif op == "<":
                return float(left_val) < float(right_val)
            elif op == ">=":
                return float(left_val) >= float(right_val)
            elif op == "<=":
                return float(left_val) <= float(right_val)
            elif op.upper() == "LIKE":
                pattern = str(right_val).replace("%", ".*").replace("_", ".")
                return bool(re.match(pattern, str(left_val), re.IGNORECASE))
            else:
                return str(left_val) == str(right_val)
        except (ValueError, TypeError):
            return str(left_val) == str(right_val)

    def _resolve_column(self, row: Dict, col_ref: str) -> Any:
        """Resolve a column reference in a row (handles alias prefixes)."""
        if col_ref in row:
            return row[col_ref]
        if "." in col_ref:
            _, col_name = col_ref.rsplit(".", 1)
            if col_name in row:
                return row[col_name]
        for key in row:
            if key.endswith("." + col_ref) or key == col_ref:
                return row[key]
        return None

    def _hash_join(
        self, left: List[Dict], right: List[Dict], node: PlanNode
    ) -> List[Dict]:
        """Hash join: build hash table on right, probe with left."""
        left_key = node.join_key_left
        right_key = node.join_key_right

        # Build phase
        hash_table: Dict[Any, List[Dict]] = {}
        for row in right:
            key = self._resolve_column(row, right_key)
            if key is not None:
                if key not in hash_table:
                    hash_table[key] = []
                hash_table[key].append(row)

        # Probe phase
        results = []
        for left_row in left:
            key = self._resolve_column(left_row, left_key)
            if key is not None and key in hash_table:
                for right_row in hash_table[key]:
                    merged = {**left_row, **right_row}
                    results.append(merged)

        return results

    def _nested_loop_join(
        self, left: List[Dict], right: List[Dict], node: PlanNode
    ) -> List[Dict]:
        """Nested loop join: O(n×m) — used as comparison baseline."""
        left_key = node.join_key_left
        right_key = node.join_key_right

        results = []
        for left_row in left:
            left_val = self._resolve_column(left_row, left_key)
            for right_row in right:
                right_val = self._resolve_column(right_row, right_key)
                if left_val is not None and left_val == right_val:
                    merged = {**left_row, **right_row}
                    results.append(merged)

        return results

    def _projection(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Project only the specified columns."""
        if not node.columns or "*" in node.columns:
            return data

        results = []
        for row in data:
            projected = {}
            for col in node.columns:
                val = self._resolve_column(row, col)
                projected[col] = val
            results.append(projected)
        return results

    def _aggregation(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Perform aggregation with optional GROUP BY."""
        if not node.group_by:
            # Single-group aggregation
            result = {}
            for agg in node.aggregates:
                values = [self._resolve_column(row, agg["column"]) for row in data]
                values = [v for v in values if v is not None]
                result[agg["alias"]] = self._compute_aggregate(
                    agg["function"], values
                )
            return [result]

        # GROUP BY aggregation
        groups: Dict[str, Dict] = {}
        for row in data:
            key_parts = []
            for gb_col in node.group_by:
                val = self._resolve_column(row, gb_col)
                key_parts.append(str(val))
            group_key = "|".join(key_parts)

            if group_key not in groups:
                groups[group_key] = {
                    "key_values": {
                        gb_col: self._resolve_column(row, gb_col)
                        for gb_col in node.group_by
                    },
                    "rows": [],
                }
            groups[group_key]["rows"].append(row)

        results = []
        for group_key, group_data in groups.items():
            result = dict(group_data["key_values"])
            for agg in node.aggregates:
                values = [
                    self._resolve_column(row, agg["column"])
                    for row in group_data["rows"]
                ]
                values = [v for v in values if v is not None]
                result[agg["alias"]] = self._compute_aggregate(
                    agg["function"], values
                )
            results.append(result)

        return results

    def _compute_aggregate(self, func: str, values: List) -> Any:
        """Compute a single aggregate function."""
        if not values:
            return 0
        if func == "COUNT":
            return len(values)
        elif func == "SUM":
            return round(sum(float(v) for v in values), 2)
        elif func == "AVG":
            return round(sum(float(v) for v in values) / len(values), 2)
        elif func == "MIN":
            return min(values)
        elif func == "MAX":
            return max(values)
        return 0

    def _sort(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Sort data by specified columns."""
        if not node.order_by:
            return data
        for col, direction in reversed(node.order_by):
            reverse = direction == "DESC"
            data.sort(
                key=lambda row: self._resolve_column(row, col) or "", reverse=reverse
            )
        return data

    def _subquery_filter(
        self,
        main_data: List[Dict],
        subquery_data: List[Dict],
        node: PlanNode,
    ) -> List[Dict]:
        """Filter main data using subquery results."""
        if not node.conditions:
            return main_data

        condition = node.conditions[0]

        # Collect subquery result values
        sub_values = set()
        if subquery_data:
            sub_key = list(subquery_data[0].keys())[0] if subquery_data[0] else None
            if sub_key:
                for row in subquery_data:
                    val = row.get(sub_key)
                    if val is not None:
                        sub_values.add(val)

        results = []
        for row in main_data:
            left_val = self._resolve_column(row, condition.left)

            if condition.operator.upper() == "IN":
                if left_val in sub_values:
                    results.append(row)
            elif condition.operator in (">", "<", ">=", "<="):
                threshold = next(iter(sub_values)) if sub_values else 0
                try:
                    lv = float(left_val) if left_val is not None else None
                    tv = float(threshold)
                    if lv is not None:
                        if condition.operator == ">" and lv > tv:
                            results.append(row)
                        elif condition.operator == "<" and lv < tv:
                            results.append(row)
                        elif condition.operator == ">=" and lv >= tv:
                            results.append(row)
                        elif condition.operator == "<=" and lv <= tv:
                            results.append(row)
                except (ValueError, TypeError):
                    pass

        return results
