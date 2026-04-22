"""
Flask Web Server for the Parallel Query Optimizer Dashboard.

Serves the web UI and provides REST API endpoints for
query execution, plan explanation, and benchmarking.
"""

import os
import traceback
from multiprocessing import cpu_count

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

from .database import Database
from .query_parser import QueryParser, DEMO_QUERIES
from .query_planner import QueryPlanner
from .sequential_executor import SequentialExecutor
from .parallel_executor import ParallelExecutor
from .optimizer import QueryOptimizer
from .benchmark import BenchmarkSuite


def create_app(scale_factor: int = 1):
    """Create and configure the Flask application."""

    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    app = Flask(__name__, static_folder=static_dir, static_url_path="")
    CORS(app)

    # Initialize database
    db = Database()
    print(f"  Initializing database (scale factor = {scale_factor})...")
    db.generate_data(scale_factor)
    print("  Database ready.")

    parser = QueryParser()

    # ── Static Routes ────────────────────────────────────────────

    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.route("/<path:path>")
    def serve_static(path):
        return send_from_directory(app.static_folder, path)

    # ── API Routes ───────────────────────────────────────────────

    @app.route("/api/schema")
    def get_schema():
        return jsonify(db.get_schema())

    @app.route("/api/queries")
    def get_demo_queries():
        return jsonify(DEMO_QUERIES)

    @app.route("/api/table/<table_name>")
    def get_table_info(table_name):
        table = db.get_table(table_name)
        if not table:
            return jsonify({"error": f"Table '{table_name}' not found"}), 404
        return jsonify(
            {
                "schema": table.schema_info(),
                "sample": table.sample(10),
                "total_rows": len(table),
            }
        )

    @app.route("/api/execute", methods=["POST"])
    def execute_query():
        """Execute a query using both sequential and parallel strategies."""
        data = request.json
        sql = data.get("sql", "")
        num_workers = data.get("num_workers", min(cpu_count(), 8))

        try:
            parsed = parser.parse(sql)
            planner = QueryPlanner(db)

            # Sequential execution
            seq_plan = planner.create_sequential_plan(parsed)
            seq_executor = SequentialExecutor(db)
            seq_result = seq_executor.execute(seq_plan)

            # Parallel execution
            par_plan = planner.create_parallel_plan(parsed, num_workers)
            par_executor = ParallelExecutor(db, num_workers)
            par_result = par_executor.execute(par_plan)

            # Optimizer analysis
            optimizer = QueryOptimizer(db)
            optimization = optimizer.optimize(parsed, num_workers)

            speedup = (
                seq_result["execution_time_ms"] / par_result["execution_time_ms"]
                if par_result["execution_time_ms"] > 0
                else 1.0
            )

            return jsonify(
                {
                    "success": True,
                    "sequential": {
                        "results": seq_result["results"][:100],
                        "total_rows": seq_result["total_rows"],
                        "execution_time_ms": seq_result["execution_time_ms"],
                        "plan": seq_result["plan"],
                        "execution_log": seq_result["execution_log"],
                    },
                    "parallel": {
                        "results": par_result["results"][:100],
                        "total_rows": par_result["total_rows"],
                        "execution_time_ms": par_result["execution_time_ms"],
                        "plan": par_result["plan"],
                        "execution_log": par_result["execution_log"],
                        "num_workers": num_workers,
                    },
                    "speedup": round(speedup, 2),
                    "optimization": {
                        "recommended": optimization["recommended"],
                        "estimated_speedup": optimization["estimated_speedup"],
                        "cost_breakdown": optimization["cost_breakdown"],
                        "join_analysis": optimization.get("join_analysis"),
                    },
                    "query_info": parsed.to_dict(),
                }
            )

        except Exception as e:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": str(e),
                        "traceback": traceback.format_exc(),
                    }
                ),
                400,
            )

    @app.route("/api/explain", methods=["POST"])
    def explain_query():
        """Get execution plans without running the query."""
        data = request.json
        sql = data.get("sql", "")
        num_workers = data.get("num_workers", min(cpu_count(), 8))

        try:
            parsed = parser.parse(sql)
            planner = QueryPlanner(db)
            optimizer = QueryOptimizer(db)

            seq_plan = planner.create_sequential_plan(parsed)
            par_plan = planner.create_parallel_plan(parsed, num_workers)
            optimization = optimizer.optimize(parsed, num_workers)

            return jsonify(
                {
                    "success": True,
                    "sequential_plan": seq_plan.to_dict(),
                    "parallel_plan": par_plan.to_dict(),
                    "optimization": {
                        "recommended": optimization["recommended"],
                        "estimated_speedup": optimization["estimated_speedup"],
                        "cost_breakdown": optimization["cost_breakdown"],
                        "join_analysis": optimization.get("join_analysis"),
                    },
                    "query_info": parsed.to_dict(),
                }
            )

        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 400

    @app.route("/api/benchmark", methods=["POST"])
    def run_benchmark():
        """Run the full benchmark suite."""
        data = request.json or {}
        num_workers = data.get("num_workers", min(cpu_count(), 8))

        try:
            bench = BenchmarkSuite(scale_factor)
            bench.db = db  # Reuse existing database
            results = bench.run_all(num_workers)

            return jsonify({"success": True, **results})

        except Exception as e:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": str(e),
                        "traceback": traceback.format_exc(),
                    }
                ),
                400,
            )

    @app.route("/api/scalability", methods=["POST"])
    def run_scalability():
        """Run worker-count scalability test."""
        data = request.json or {}
        query_id = data.get("query_id", "multi_join")

        try:
            bench = BenchmarkSuite(scale_factor)
            bench.db = db
            results = bench.run_scalability_test(query_id)

            return jsonify({"success": True, **results})

        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 400

    @app.route("/api/system")
    def system_info():
        """Return system and database information."""
        import platform

        try:
            import psutil

            memory = psutil.virtual_memory()
            mem_info = {
                "total_gb": round(memory.total / (1024 ** 3), 2),
                "available_gb": round(memory.available / (1024 ** 3), 2),
                "used_percent": memory.percent,
            }
        except ImportError:
            mem_info = {"note": "psutil not installed"}

        return jsonify(
            {
                "cpu_count": cpu_count(),
                "platform": platform.platform(),
                "python_version": platform.python_version(),
                "memory": mem_info,
                "scale_factor": scale_factor,
                "db_stats": {
                    name: {
                        "rows": len(table),
                        "indexes": list(table.indexes.keys()),
                    }
                    for name, table in db.tables.items()
                },
            }
        )

    return app
