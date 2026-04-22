"""
Benchmark Suite for Parallel vs Sequential Query Execution

Supports:
  - Full benchmark across all demo queries
  - Worker-count scalability testing
  - Data-size scalability testing
"""

import time
from typing import Dict, List, Any
from multiprocessing import cpu_count

from .database import Database
from .query_parser import QueryParser, DEMO_QUERIES
from .query_planner import QueryPlanner
from .sequential_executor import SequentialExecutor
from .parallel_executor import ParallelExecutor
from .optimizer import QueryOptimizer


class BenchmarkSuite:
    """Runs benchmarks comparing sequential vs parallel execution."""

    def __init__(self, scale_factor: int = 1):
        self.scale_factor = scale_factor
        self.db = Database()
        self.parser = QueryParser()
        self.results: List[Dict] = []

    def setup(self):
        """Initialize database with test data."""
        print(f"  Generating data with scale factor {self.scale_factor}...")
        schema = self.db.generate_data(self.scale_factor)
        print(f"  Database ready. Tables:")
        for name, info in schema.items():
            print(f"    - {name}: {info['row_count']:,} rows")
        return schema

    def run_all(self, num_workers: int = None) -> Dict[str, Any]:
        """Run all benchmark queries and return comparison data."""
        if num_workers is None:
            num_workers = min(cpu_count(), 8)

        print(f"\n  Running benchmarks with {num_workers} workers...")
        print("  " + "=" * 60)

        self.results = []

        for query_id, query_info in DEMO_QUERIES.items():
            result = self.run_single(query_id, query_info, num_workers)
            self.results.append(result)

            print(f"\n    Query: {query_info['name']}")
            print(f"    Complexity: {query_info['complexity']}")
            print(f"    Sequential: {result['sequential_time_ms']:.2f} ms")
            print(f"    Parallel:   {result['parallel_time_ms']:.2f} ms")
            print(f"    Speedup:    {result['speedup']:.2f}x")
            print(f"    Rows:       {result['sequential_rows']:,}")
            print("    " + "-" * 40)

        summary = self._compute_summary(num_workers)
        print(f"\n  {'=' * 60}")
        print(f"  SUMMARY")
        print(f"    Average Speedup:  {summary['avg_speedup']:.2f}x")
        print(f"    Max Speedup:      {summary['max_speedup']:.2f}x")
        print(f"    Total Sequential: {summary['total_sequential_ms']:.2f} ms")
        print(f"    Total Parallel:   {summary['total_parallel_ms']:.2f} ms")

        return {
            "results": self.results,
            "summary": summary,
            "config": {
                "scale_factor": self.scale_factor,
                "num_workers": num_workers,
                "cpu_count": cpu_count(),
            },
        }

    def run_single(self, query_id: str, query_info: Dict, num_workers: int) -> Dict:
        """Run a single benchmark query (3 runs, take median)."""
        sql = query_info["sql"]
        parsed = self.parser.parse(sql)

        planner = QueryPlanner(self.db)
        seq_executor = SequentialExecutor(self.db)
        par_executor = ParallelExecutor(self.db, num_workers)

        # 3 sequential runs
        seq_times = []
        seq_rows = 0
        for _ in range(3):
            seq_plan = planner.create_sequential_plan(parsed)
            result = seq_executor.execute(seq_plan)
            seq_times.append(result["execution_time_ms"])
            seq_rows = result["total_rows"]

        # 3 parallel runs
        par_times = []
        par_rows = 0
        for _ in range(3):
            par_plan = planner.create_parallel_plan(parsed, num_workers)
            result = par_executor.execute(par_plan)
            par_times.append(result["execution_time_ms"])
            par_rows = result["total_rows"]

        seq_time = sorted(seq_times)[1]  # Median
        par_time = sorted(par_times)[1]

        speedup = seq_time / par_time if par_time > 0 else 1.0
        efficiency = speedup / num_workers

        return {
            "query_id": query_id,
            "query_name": query_info["name"],
            "query_sql": sql,
            "complexity": query_info["complexity"],
            "sequential_time_ms": round(seq_time, 3),
            "parallel_time_ms": round(par_time, 3),
            "speedup": round(speedup, 2),
            "efficiency": round(efficiency, 4),
            "sequential_rows": seq_rows,
            "parallel_rows": par_rows,
            "seq_times": [round(t, 3) for t in seq_times],
            "par_times": [round(t, 3) for t in par_times],
            "num_workers": num_workers,
        }

    def run_scalability_test(self, query_id: str = "multi_join") -> Dict:
        """Test performance while varying the number of parallel workers."""
        query_info = DEMO_QUERIES.get(query_id)
        if not query_info:
            query_info = list(DEMO_QUERIES.values())[1]
        sql = query_info["sql"]
        parsed = self.parser.parse(sql)

        max_workers = min(cpu_count(), 8)
        worker_counts = list(range(1, max_workers + 1))

        # Sequential baseline
        planner = QueryPlanner(self.db)
        seq_exec = SequentialExecutor(self.db)
        seq_plan = planner.create_sequential_plan(parsed)
        seq_result = seq_exec.execute(seq_plan)
        baseline_ms = seq_result["execution_time_ms"]

        results = []
        for nw in worker_counts:
            par_exec = ParallelExecutor(self.db, nw)
            par_plan = planner.create_parallel_plan(parsed, nw)
            par_result = par_exec.execute(par_plan)

            speedup = (
                baseline_ms / par_result["execution_time_ms"]
                if par_result["execution_time_ms"] > 0
                else 1
            )
            results.append(
                {
                    "workers": nw,
                    "time_ms": round(par_result["execution_time_ms"], 3),
                    "speedup": round(speedup, 2),
                    "efficiency": round(speedup / nw, 4),
                }
            )

        return {
            "query_id": query_id,
            "baseline_ms": round(baseline_ms, 3),
            "scalability": results,
        }

    def run_data_scale_test(self, query_id: str = "simple_join") -> Dict:
        """Test performance with varying data sizes."""
        query_info = DEMO_QUERIES.get(query_id)
        sql = query_info["sql"]
        num_workers = min(cpu_count(), 4)

        results = []
        for scale in [1, 2, 3, 5]:
            db = Database()
            db.generate_data(scale)
            parsed = self.parser.parse(sql)
            planner = QueryPlanner(db)

            # Sequential
            seq_exec = SequentialExecutor(db)
            seq_plan = planner.create_sequential_plan(parsed)
            seq_result = seq_exec.execute(seq_plan)

            # Parallel
            par_exec = ParallelExecutor(db, num_workers)
            par_plan = planner.create_parallel_plan(parsed, num_workers)
            par_result = par_exec.execute(par_plan)

            speedup = (
                seq_result["execution_time_ms"] / par_result["execution_time_ms"]
                if par_result["execution_time_ms"] > 0
                else 1
            )
            total_rows = sum(len(t.rows) for t in db.tables.values())
            results.append(
                {
                    "scale_factor": scale,
                    "total_rows": total_rows,
                    "sequential_ms": round(seq_result["execution_time_ms"], 3),
                    "parallel_ms": round(par_result["execution_time_ms"], 3),
                    "speedup": round(speedup, 2),
                }
            )

        return {
            "query_id": query_id,
            "num_workers": num_workers,
            "data_scaling": results,
        }

    def _compute_summary(self, num_workers: int) -> Dict:
        if not self.results:
            return {}

        speedups = [r["speedup"] for r in self.results]
        seq_times = [r["sequential_time_ms"] for r in self.results]
        par_times = [r["parallel_time_ms"] for r in self.results]

        return {
            "avg_speedup": round(sum(speedups) / len(speedups), 2),
            "max_speedup": round(max(speedups), 2),
            "min_speedup": round(min(speedups), 2),
            "total_sequential_ms": round(sum(seq_times), 2),
            "total_parallel_ms": round(sum(par_times), 2),
            "num_workers": num_workers,
            "num_queries": len(self.results),
        }
