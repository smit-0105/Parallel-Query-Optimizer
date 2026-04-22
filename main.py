"""
Parallel Database Query Optimizer — HPC Mini Project

Main entry point for CLI and web server.

Usage:
  python main.py                     Start web dashboard (default)
  python main.py --web               Start web dashboard
  python main.py --benchmark         Run benchmark suite
  python main.py --query "SELECT…"   Execute a single query
  python main.py --scalability       Run scalability test
"""

import argparse
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(
        description="Parallel Database Query Optimizer — HPC Project",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            '  python main.py --web                    Start web dashboard\n'
            '  python main.py --benchmark              Run benchmark suite\n'
            '  python main.py --benchmark --scale 5    Run with larger dataset\n'
            '  python main.py --query "SELECT ..."     Execute a single query\n'
        ),
    )

    parser.add_argument("--web", action="store_true", help="Start web dashboard server")
    parser.add_argument("--benchmark", action="store_true", help="Run benchmark suite")
    parser.add_argument("--query", type=str, help="Execute a single SQL query")
    parser.add_argument("--scale", type=int, default=1, help="Data scale factor (default: 1)")
    parser.add_argument("--workers", type=int, default=None, help="Number of parallel workers")
    parser.add_argument("--port", type=int, default=5000, help="Web server port (default: 5000)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Web server host")
    parser.add_argument("--scalability", action="store_true", help="Run scalability test")

    args = parser.parse_args()

    if args.web:
        run_web_server(args)
    elif args.benchmark:
        run_benchmark(args)
    elif args.scalability:
        run_scalability(args)
    elif args.query:
        run_single_query(args)
    else:
        # Default: run web server
        print("No mode specified. Starting web dashboard...")
        print("Use --help for more options.\n")
        run_web_server(args)


def run_web_server(args):
    """Start the web dashboard server."""
    from src.server import create_app

    app = create_app(scale_factor=args.scale)

    print(
        f"\n"
        f"================================================================\n"
        f"|       Parallel Database Query Optimizer Dashboard            |\n"
        f"|                     HPC Mini Project                         |\n"
        f"================================================================\n"
        f"|  Server:  http://{args.host}:{args.port}                        |\n"
        f"|  Scale:   {args.scale}                                            |\n"
        f"|  Press Ctrl+C to stop                                        |\n"
        f"================================================================\n"
    )

    app.run(host=args.host, port=args.port, debug=False)


def run_benchmark(args):
    """Run the benchmark suite."""
    from src.benchmark import BenchmarkSuite

    print(
        f"\n"
        f"================================================================\n"
        f"|         Parallel Query Optimizer - Benchmark Suite           |\n"
        f"================================================================\n"
        f"|  Scale Factor: {args.scale}                                       |\n"
        f"|  Workers:      {args.workers or 'auto':>4}                                    |\n"
        f"================================================================\n"
    )

    bench = BenchmarkSuite(args.scale)
    bench.setup()
    results = bench.run_all(args.workers)

    print(f"\n  Benchmark Complete.")
    print(f"  Average speedup: {results['summary']['avg_speedup']:.2f}x")


def run_scalability(args):
    """Run scalability test."""
    from src.benchmark import BenchmarkSuite

    print("  Running Scalability Test...")
    bench = BenchmarkSuite(args.scale)
    bench.setup()
    results = bench.run_scalability_test()

    print(f"\n  {'Workers':<10} {'Time (ms)':<15} {'Speedup':<10} {'Efficiency':<10}")
    print("  " + "-" * 45)
    for r in results["scalability"]:
        print(
            f"  {r['workers']:<10} {r['time_ms']:<15.2f} "
            f"{r['speedup']:<10.2f} {r['efficiency']:<10.4f}"
        )


def run_single_query(args):
    """Execute a single query."""
    from src.database import Database
    from src.query_parser import QueryParser
    from src.query_planner import QueryPlanner
    from src.sequential_executor import SequentialExecutor
    from src.parallel_executor import ParallelExecutor
    from multiprocessing import cpu_count

    print(f"  Initializing database (scale={args.scale})...")
    db = Database()
    db.generate_data(args.scale)

    num_workers = args.workers or min(cpu_count(), 8)

    qparser = QueryParser()
    parsed = qparser.parse(args.query)
    planner = QueryPlanner(db)

    # Sequential
    print("\n  [Sequential Execution]")
    seq_plan = planner.create_sequential_plan(parsed)
    seq_executor = SequentialExecutor(db)
    seq_result = seq_executor.execute(seq_plan)
    print(f"    Time: {seq_result['execution_time_ms']:.2f} ms")
    print(f"    Rows: {seq_result['total_rows']:,}")

    # Parallel
    print(f"\n  [Parallel Execution ({num_workers} workers)]")
    par_plan = planner.create_parallel_plan(parsed, num_workers)
    par_executor = ParallelExecutor(db, num_workers)
    par_result = par_executor.execute(par_plan)
    print(f"    Time: {par_result['execution_time_ms']:.2f} ms")
    print(f"    Rows: {par_result['total_rows']:,}")

    speedup = (
        seq_result["execution_time_ms"] / par_result["execution_time_ms"]
        if par_result["execution_time_ms"] > 0
        else 1.0
    )
    print(f"\n  Speedup: {speedup:.2f}x")

    # Sample results
    print(f"\n  Sample Results (first 5 rows):")
    for i, row in enumerate(seq_result["results"][:5]):
        clean = {k: v for k, v in row.items() if "." not in k}
        print(f"    {i + 1}. {clean}")


if __name__ == "__main__":
    main()
