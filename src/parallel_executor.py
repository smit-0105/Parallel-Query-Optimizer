"""
Parallel Query Executor

Executes query plans using multiple workers for true CPU parallelism.

Parallelization strategies:
  1. Intra-operator (data parallelism):
     - Parallel scan: partition rows across workers
     - Parallel hash join: partition-probe across workers
     - Parallel aggregation: partial aggregates merged
     - Parallel filter: distribute predicate evaluation

  2. Inter-operator (pipeline parallelism):
     - Independent subtrees executed concurrently
     - Subqueries and join branches run in parallel
"""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from multiprocessing import cpu_count
from typing import Dict, List, Any, Tuple

from .query_planner import PlanNode, OperationType


# ══════════════════════════════════════════════════════════════════
# Module-Level Worker Functions (required for parallel dispatch)
# ══════════════════════════════════════════════════════════════════


def _resolve_col(row: Dict, col_ref: str) -> Any:
    """Resolve column reference in a row."""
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


def _make_hashable(val):
    """Make a value hashable for use as dict key."""
    if isinstance(val, dict):
        return str(val)
    return val


def _evaluate_conditions_static(row: Dict, conditions_data: List[Dict]) -> bool:
    """Evaluate serialized conditions against a row."""
    result = True
    for cond in conditions_data:
        left_val = _resolve_col(row, cond["left"])
        if left_val is None:
            cond_result = False
        else:
            right_val = cond["right"]
            op = cond["operator"]
            try:
                if op == "=":
                    cond_result = str(left_val) == str(right_val)
                elif op == "!=":
                    cond_result = str(left_val) != str(right_val)
                elif op == ">":
                    cond_result = float(left_val) > float(right_val)
                elif op == "<":
                    cond_result = float(left_val) < float(right_val)
                elif op == ">=":
                    cond_result = float(left_val) >= float(right_val)
                elif op == "<=":
                    cond_result = float(left_val) <= float(right_val)
                else:
                    cond_result = str(left_val) == str(right_val)
            except (ValueError, TypeError):
                cond_result = str(left_val) == str(right_val)

        if cond.get("connector") == "OR":
            result = result or cond_result
        else:
            result = result and cond_result

    return result


def _scan_worker(args: Tuple) -> List[Dict]:
    """Worker: scan a chunk of rows and prefix columns with alias."""
    chunk, alias = args
    results = []
    for row in chunk:
        prefixed = {}
        for key, value in row.items():
            prefixed[f"{alias}.{key}"] = value
            prefixed[key] = value
        results.append(prefixed)
    return results


def _filter_worker(args: Tuple) -> List[Dict]:
    """Worker: filter a chunk of rows against conditions."""
    chunk, conditions_data = args
    results = []
    for row in chunk:
        if _evaluate_conditions_static(row, conditions_data):
            results.append(row)
    return results


def _hash_join_worker(args: Tuple) -> List[Dict]:
    """Worker: probe a left-chunk against a replicated hash table."""
    left_chunk, right_data, left_key, right_key = args

    # Build hash table from right data
    hash_table: Dict[Any, List[Dict]] = {}
    for row in right_data:
        key = _resolve_col(row, right_key)
        if key is not None:
            k = _make_hashable(key)
            if k not in hash_table:
                hash_table[k] = []
            hash_table[k].append(row)

    results = []
    for left_row in left_chunk:
        key = _resolve_col(left_row, left_key)
        if key is not None:
            k = _make_hashable(key)
            if k in hash_table:
                for right_row in hash_table[k]:
                    merged = {**left_row, **right_row}
                    results.append(merged)

    return results


def _aggregate_worker(args: Tuple) -> Dict:
    """Worker: compute partial aggregates on a data chunk."""
    chunk, aggregates, group_by = args

    if not group_by:
        partial = {}
        for agg in aggregates:
            vals = [_resolve_col(row, agg["column"]) for row in chunk]
            vals = [v for v in vals if v is not None]
            partial[agg["alias"]] = {
                "function": agg["function"],
                "sum": sum(float(v) for v in vals) if vals else 0,
                "count": len(vals),
                "min": min(vals) if vals else None,
                "max": max(vals) if vals else None,
            }
        return {"__no_group__": partial}

    groups: Dict[str, Dict] = {}
    for row in chunk:
        key_parts = []
        key_vals = {}
        for gb_col in group_by:
            val = _resolve_col(row, gb_col)
            key_parts.append(str(val))
            key_vals[gb_col] = val
        group_key = "|".join(key_parts)

        if group_key not in groups:
            groups[group_key] = {"key_values": key_vals, "rows": []}
        groups[group_key]["rows"].append(row)

    result = {}
    for gk, gd in groups.items():
        partials = {}
        for agg in aggregates:
            vals = [_resolve_col(row, agg["column"]) for row in gd["rows"]]
            vals = [v for v in vals if v is not None]
            partials[agg["alias"]] = {
                "function": agg["function"],
                "sum": sum(float(v) for v in vals) if vals else 0,
                "count": len(vals),
                "min": min(vals) if vals else None,
                "max": max(vals) if vals else None,
            }
        result[gk] = {"key_values": gd["key_values"], "partials": partials}

    return result


# ══════════════════════════════════════════════════════════════════
# Parallel Executor Class
# ══════════════════════════════════════════════════════════════════


class ParallelExecutor:
    """Executes query plans using parallel workers for speedup."""

    def __init__(self, database, num_workers: int = None):
        self.db = database
        self.num_workers = num_workers or min(cpu_count(), 8)
        self.execution_log: List[Dict] = []

    def execute(self, plan: PlanNode) -> Dict[str, Any]:
        """Execute a query plan in parallel and return results with timing."""
        self.execution_log = []
        start_time = time.perf_counter()

        results = self._execute_node(plan)

        total_time = (time.perf_counter() - start_time) * 1000

        return {
            "results": results[:1000],
            "total_rows": len(results),
            "execution_time_ms": round(total_time, 3),
            "execution_log": self.execution_log,
            "plan": plan.to_dict(),
            "num_workers": self.num_workers,
        }

    def _execute_node(self, node: PlanNode) -> List[Dict[str, Any]]:
        """Execute a plan node, dispatching to parallel where possible."""
        start_time = time.perf_counter()

        op = node.operation

        if op in (OperationType.TABLE_SCAN, OperationType.PARALLEL_SCAN):
            result = self._parallel_scan(node)

        elif op == OperationType.FILTER:
            child_result = self._execute_node(node.children[0])
            result = self._parallel_filter(child_result, node)

        elif op in (
            OperationType.HASH_JOIN,
            OperationType.PARALLEL_HASH_JOIN,
            OperationType.NESTED_LOOP_JOIN,
        ):
            # Inter-operator parallelism: execute both children concurrently
            left_result, right_result = self._execute_children_parallel(node)
            result = self._parallel_hash_join(left_result, right_result, node)

        elif op == OperationType.PROJECTION:
            child_result = self._execute_node(node.children[0])
            result = self._projection(child_result, node)

        elif op in (OperationType.AGGREGATION, OperationType.PARALLEL_AGGREGATION):
            child_result = self._execute_node(node.children[0])
            result = self._parallel_aggregation(child_result, node)

        elif op == OperationType.SORT:
            child_result = self._execute_node(node.children[0])
            result = self._parallel_sort(child_result, node)

        elif op == OperationType.LIMIT:
            child_result = self._execute_node(node.children[0])
            result = child_result[: node.limit_count]

        elif op == OperationType.SUBQUERY_SCAN:
            # Inter-operator parallelism: main + subquery in parallel
            main_result, subquery_result = self._execute_children_parallel(node)
            result = self._subquery_filter(main_result, subquery_result, node)

        elif op == OperationType.GATHER:
            result = self._execute_node(node.children[0])

        else:
            result = self._execute_node(node.children[0]) if node.children else []

        elapsed = (time.perf_counter() - start_time) * 1000
        node.actual_time_ms = round(elapsed, 3)
        node.actual_rows = len(result)

        self.execution_log.append(
            {
                "operation": node.operation.value,
                "table": node.table_name,
                "rows_produced": len(result),
                "time_ms": round(elapsed, 3),
                "workers": node.num_workers if node.is_parallel else 1,
            }
        )

        return result

    # ── Utility ──────────────────────────────────────────────────

    def _execute_children_parallel(
        self, node: PlanNode
    ) -> Tuple[List[Dict], List[Dict]]:
        """Execute two child subtrees concurrently (inter-operator parallelism)."""
        if len(node.children) < 2:
            return (
                self._execute_node(node.children[0]) if node.children else [],
                [],
            )

        results = [None, None]

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(self._execute_node, node.children[0]): 0,
                executor.submit(self._execute_node, node.children[1]): 1,
            }
            for future in as_completed(futures):
                idx = futures[future]
                results[idx] = future.result()

        return results[0], results[1]

    def _partition_data(
        self, data: List[Dict], num_partitions: int
    ) -> List[List[Dict]]:
        """Partition data into roughly equal chunks."""
        if not data:
            return [[] for _ in range(num_partitions)]

        chunk_size = max(1, len(data) // num_partitions)
        partitions = []
        for i in range(0, len(data), chunk_size):
            partitions.append(data[i : i + chunk_size])

        while len(partitions) < num_partitions:
            partitions.append([])
        while len(partitions) > num_partitions:
            partitions[-2].extend(partitions[-1])
            partitions.pop()

        return partitions

    # ── Parallel Operations ──────────────────────────────────────

    def _parallel_scan(self, node: PlanNode) -> List[Dict[str, Any]]:
        """Parallel table scan: partition rows across workers."""
        table = self.db.get_table(node.table_name)
        if table is None:
            return []

        alias = node.alias or node.table_name
        num_workers = min(self.num_workers, max(1, len(table.rows) // 100))

        if num_workers <= 1 or len(table.rows) < 500:
            # Sequential fallback for small tables
            results = []
            for row in table.rows:
                prefixed = {}
                for key, value in row.items():
                    prefixed[f"{alias}.{key}"] = value
                    prefixed[key] = value
                results.append(prefixed)
            return results

        chunks = self._partition_data(table.rows, num_workers)
        args = [(chunk, alias) for chunk in chunks]

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(_scan_worker, arg) for arg in args]
            results = []
            for future in as_completed(futures):
                results.extend(future.result())

        return results

    def _parallel_filter(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Parallel filter: distribute predicate evaluation across workers."""
        if not data or not node.conditions:
            return data

        num_workers = min(self.num_workers, max(1, len(data) // 500))

        # Serialize conditions for workers
        conditions_data = []
        for cond in node.conditions:
            if not cond.is_subquery:
                conditions_data.append(
                    {
                        "left": cond.left,
                        "operator": cond.operator,
                        "right": cond.right,
                        "connector": cond.connector,
                    }
                )

        if num_workers <= 1 or len(data) < 1000:
            return _filter_worker((data, conditions_data))

        chunks = self._partition_data(data, num_workers)
        args = [(chunk, conditions_data) for chunk in chunks]

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(_filter_worker, arg) for arg in args]
            results = []
            for future in as_completed(futures):
                results.extend(future.result())

        return results

    def _parallel_hash_join(
        self, left: List[Dict], right: List[Dict], node: PlanNode
    ) -> List[Dict]:
        """Parallel hash join: partition left, replicate right hash table."""
        left_key = node.join_key_left
        right_key = node.join_key_right

        num_workers = min(self.num_workers, max(1, len(left) // 500))

        if num_workers <= 1 or len(left) < 500:
            return self._sequential_hash_join(left, right, left_key, right_key)

        left_chunks = self._partition_data(left, num_workers)
        args = [(chunk, right, left_key, right_key) for chunk in left_chunks]

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(_hash_join_worker, arg) for arg in args]
            results = []
            for future in as_completed(futures):
                results.extend(future.result())

        return results

    def _sequential_hash_join(self, left, right, left_key, right_key):
        """Sequential hash join fallback."""
        hash_table: Dict[Any, List[Dict]] = {}
        for row in right:
            key = _resolve_col(row, right_key)
            if key is not None:
                k = _make_hashable(key)
                if k not in hash_table:
                    hash_table[k] = []
                hash_table[k].append(row)

        results = []
        for left_row in left:
            key = _resolve_col(left_row, left_key)
            if key is not None:
                k = _make_hashable(key)
                if k in hash_table:
                    for right_row in hash_table[k]:
                        merged = {**left_row, **right_row}
                        results.append(merged)

        return results

    def _parallel_aggregation(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Parallel aggregation: partial aggregates computed + merged."""
        if not data:
            return []

        num_workers = min(self.num_workers, max(1, len(data) // 500))
        aggregates = node.aggregates
        group_by = node.group_by

        if num_workers <= 1 or len(data) < 1000:
            return self._sequential_aggregation(data, aggregates, group_by)

        chunks = self._partition_data(data, num_workers)
        args = [(chunk, aggregates, group_by) for chunk in chunks]

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [executor.submit(_aggregate_worker, arg) for arg in args]
            partial_results = []
            for future in as_completed(futures):
                partial_results.append(future.result())

        return self._merge_aggregates(partial_results, aggregates, group_by)

    def _sequential_aggregation(self, data, aggregates, group_by):
        """Sequential aggregation fallback."""
        if not group_by:
            result = {}
            for agg in aggregates:
                vals = [_resolve_col(row, agg["column"]) for row in data]
                vals = [v for v in vals if v is not None]
                result[agg["alias"]] = self._compute_agg(agg["function"], vals)
            return [result]

        groups: Dict[str, Dict] = {}
        for row in data:
            key_parts = []
            key_vals = {}
            for gb_col in group_by:
                val = _resolve_col(row, gb_col)
                key_parts.append(str(val))
                key_vals[gb_col] = val
            gk = "|".join(key_parts)
            if gk not in groups:
                groups[gk] = {"key_values": key_vals, "rows": []}
            groups[gk]["rows"].append(row)

        results = []
        for gk, gd in groups.items():
            result = dict(gd["key_values"])
            for agg in aggregates:
                vals = [_resolve_col(row, agg["column"]) for row in gd["rows"]]
                vals = [v for v in vals if v is not None]
                result[agg["alias"]] = self._compute_agg(agg["function"], vals)
            results.append(result)

        return results

    def _merge_aggregates(self, partial_results, aggregates, group_by):
        """Merge partial aggregate results from multiple workers."""
        if not group_by:
            merged = {}
            for agg in aggregates:
                total_sum = 0
                total_count = 0
                min_val = None
                max_val = None

                for pr in partial_results:
                    if "__no_group__" in pr:
                        partial = pr["__no_group__"].get(agg["alias"], {})
                        total_sum += partial.get("sum", 0)
                        total_count += partial.get("count", 0)
                        pmin = partial.get("min")
                        pmax = partial.get("max")
                        if pmin is not None:
                            min_val = (
                                min(min_val, pmin) if min_val is not None else pmin
                            )
                        if pmax is not None:
                            max_val = (
                                max(max_val, pmax) if max_val is not None else pmax
                            )

                if agg["function"] == "COUNT":
                    merged[agg["alias"]] = total_count
                elif agg["function"] == "SUM":
                    merged[agg["alias"]] = round(total_sum, 2)
                elif agg["function"] == "AVG":
                    merged[agg["alias"]] = (
                        round(total_sum / total_count, 2) if total_count > 0 else 0
                    )
                elif agg["function"] == "MIN":
                    merged[agg["alias"]] = min_val
                elif agg["function"] == "MAX":
                    merged[agg["alias"]] = max_val

            return [merged]

        # Merge grouped results
        all_groups: Dict[str, Dict] = {}
        for pr in partial_results:
            for gk, gd in pr.items():
                if gk not in all_groups:
                    all_groups[gk] = {"key_values": gd["key_values"], "partials": {}}

                for alias, partial in gd.get("partials", {}).items():
                    if alias not in all_groups[gk]["partials"]:
                        all_groups[gk]["partials"][alias] = {
                            "function": partial["function"],
                            "sum": 0,
                            "count": 0,
                            "min": None,
                            "max": None,
                        }

                    m = all_groups[gk]["partials"][alias]
                    m["sum"] += partial.get("sum", 0)
                    m["count"] += partial.get("count", 0)
                    pmin = partial.get("min")
                    pmax = partial.get("max")
                    if pmin is not None:
                        m["min"] = min(m["min"], pmin) if m["min"] is not None else pmin
                    if pmax is not None:
                        m["max"] = max(m["max"], pmax) if m["max"] is not None else pmax

        results = []
        for gk, gd in all_groups.items():
            result = dict(gd["key_values"])
            for alias, partial in gd["partials"].items():
                func = partial["function"]
                if func == "COUNT":
                    result[alias] = partial["count"]
                elif func == "SUM":
                    result[alias] = round(partial["sum"], 2)
                elif func == "AVG":
                    result[alias] = (
                        round(partial["sum"] / partial["count"], 2)
                        if partial["count"] > 0
                        else 0
                    )
                elif func == "MIN":
                    result[alias] = partial["min"]
                elif func == "MAX":
                    result[alias] = partial["max"]
            results.append(result)

        return results

    def _compute_agg(self, func, values):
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

    def _parallel_sort(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Parallel sort: sort chunks in parallel, then merge."""
        if not node.order_by or len(data) < 1000:
            return self._sequential_sort(data, node.order_by)

        num_workers = min(self.num_workers, max(1, len(data) // 1000))
        chunks = self._partition_data(data, num_workers)

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [
                executor.submit(self._sequential_sort, chunk, node.order_by)
                for chunk in chunks
            ]
            sorted_chunks = [f.result() for f in futures]

        return self._merge_sorted(sorted_chunks, node.order_by)

    def _sequential_sort(self, data, order_by):
        """Sequential sort."""
        if not order_by:
            return data
        for col, direction in reversed(order_by):
            reverse = direction == "DESC"
            data.sort(
                key=lambda row: _resolve_col(row, col) or "", reverse=reverse
            )
        return data

    def _merge_sorted(self, sorted_chunks, order_by):
        """Merge multiple sorted chunks into a single sorted list."""
        if not sorted_chunks:
            return []
        if len(sorted_chunks) == 1:
            return sorted_chunks[0]

        result = []
        for chunk in sorted_chunks:
            result.extend(chunk)

        for col, direction in reversed(order_by):
            reverse = direction == "DESC"
            result.sort(
                key=lambda row: _resolve_col(row, col) or "", reverse=reverse
            )

        return result

    def _projection(self, data: List[Dict], node: PlanNode) -> List[Dict]:
        """Project only specified columns."""
        if not node.columns or "*" in node.columns:
            return data

        results = []
        for row in data:
            projected = {}
            for col in node.columns:
                val = _resolve_col(row, col)
                projected[col] = val
            results.append(projected)
        return results

    def _subquery_filter(
        self,
        main_data: List[Dict],
        subquery_data: List[Dict],
        node: PlanNode,
    ) -> List[Dict]:
        """Filter data using subquery results, with parallel dispatch."""
        if not node.conditions:
            return main_data

        condition = node.conditions[0]

        # Collect subquery values
        sub_values = set()
        if subquery_data:
            sub_key = list(subquery_data[0].keys())[0]
            for row in subquery_data:
                val = row.get(sub_key)
                if val is not None:
                    sub_values.add(val)

        num_workers = min(self.num_workers, max(1, len(main_data) // 500))

        if num_workers <= 1:
            return self._subquery_filter_seq(main_data, condition, sub_values)

        chunks = self._partition_data(main_data, num_workers)

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            futures = [
                executor.submit(self._subquery_filter_seq, chunk, condition, sub_values)
                for chunk in chunks
            ]
            results = []
            for f in as_completed(futures):
                results.extend(f.result())

        return results

    def _subquery_filter_seq(self, data, condition, sub_values):
        """Sequential subquery filter on a chunk."""
        results = []
        for row in data:
            left_val = _resolve_col(row, condition.left)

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
