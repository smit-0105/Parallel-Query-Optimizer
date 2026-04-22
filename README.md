# Parallel Database Query Optimizer

## HPC Mini Project — Parallelization of Database Query Optimization

A parallel database query optimizer that uses **parallel execution plans** to improve the efficiency of subqueries and joins. This project demonstrates key **High Performance Computing (HPC)** concepts including data parallelism, pipeline parallelism, cost-based optimization, and scalability analysis.

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      Web Dashboard                          │
│         (HTML / CSS / JavaScript / Chart.js)                │
├─────────────────────────────────────────────────────────────┤
│                     Flask REST API                          │
├──────────┬──────────┬───────────┬──────────┬────────────────┤
│  Query   │  Query   │Sequential │ Parallel │  Cost-Based    │
│  Parser  │ Planner  │ Executor  │ Executor │  Optimizer     │
├──────────┴──────────┴───────────┴──────────┴────────────────┤
│              In-Memory Database Engine                      │
│    (Tables, Indexes, Synthetic Data Generation)             │
└─────────────────────────────────────────────────────────────┘
```

## 🔬 Parallelization Strategies

### 1. Intra-Operator Parallelism (Data Parallelism)
- **Parallel Table Scan**: Partition rows across workers
- **Parallel Hash Join**: Partition probe-side, replicate build-side
- **Parallel Aggregation**: Compute partial aggregates, then merge
- **Parallel Filter**: Distribute predicate evaluation

### 2. Inter-Operator Parallelism (Pipeline Parallelism)
- Execute independent subtrees concurrently
- Run subqueries in parallel with main query
- Execute both sides of a join simultaneously

### 3. Cost-Based Optimization
- Cost model with configurable parameters
- Join order enumeration for multi-way joins
- Strategy comparison (sequential vs parallel)
- Estimated speedup calculation

---

## 📦 Project Structure

```
hpcmini/
├── main.py                    # CLI entry point
├── requirements.txt           # Python dependencies
├── src/
│   ├── __init__.py
│   ├── database.py            # In-memory database engine
│   ├── query_parser.py        # SQL parser + demo queries
│   ├── query_planner.py       # Execution plan generator
│   ├── sequential_executor.py # Single-threaded executor
│   ├── parallel_executor.py   # Multi-worker parallel executor
│   ├── optimizer.py           # Cost-based query optimizer
│   ├── benchmark.py           # Benchmark suite
│   └── server.py              # Flask web server
└── static/
    ├── index.html             # Dashboard UI
    ├── style.css              # Premium dark theme
    └── app.js                 # Dashboard logic
```

---

## 🚀 Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Start Web Dashboard
```bash
python main.py --web
```
Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

### 3. Run CLI Benchmark
```bash
python main.py --benchmark
```

### 4. Execute a Single Query
```bash
python main.py --query "SELECT e.first_name, e.salary, d.name FROM employees e JOIN departments d ON e.department_id = d.id WHERE e.salary > 100000"
```

---

## 🎯 CLI Options

| Flag | Description |
|---|---|
| `--web` | Start web dashboard server |
| `--benchmark` | Run full benchmark suite |
| `--scalability` | Run worker-count scalability test |
| `--query "SQL"` | Execute a single SQL query |
| `--scale N` | Data scale factor (default: 1) |
| `--workers N` | Number of parallel workers |
| `--port N` | Web server port (default: 5000) |

---

## 📊 Database Schema

| Table | Columns | Rows (scale=1) |
|---|---|---|
| `employees` | id, first_name, last_name, department_id, salary, age, years_experience | 10,000 |
| `departments` | id, name, budget, location, employee_count | 20 |
| `projects` | id, name, department_id, budget, status, priority | 5,000 |
| `assignments` | id, employee_id, project_id, hours_allocated, role | 50,000 |
| `salary_history` | id, employee_id, old_salary, new_salary, change_year | 30,000 |

---

## 🧪 Demo Queries

1. **Simple Two-Table Join** — employees ↔ departments
2. **Multi-Way Join (4 Tables)** — employees → departments → assignments → projects
3. **Subquery with IN** — employees in high-budget departments
4. **Aggregation with Join** — average salary by department
5. **Complex Multi-Join with Filters** — 4-table join with WHERE conditions
6. **Scalar Subquery** — employees earning above average
7. **Heavy Multi-Aggregation** — COUNT, AVG, SUM across 3 tables
8. **Salary History Analysis** — 3-table join with salary comparison

---

## 🔧 Technology Stack

- **Python 3.8+** — Core language
- **concurrent.futures** — ThreadPoolExecutor for parallelism
- **Flask** — Web server and REST API
- **Chart.js** — Performance visualization charts
- **HTML/CSS/JS** — Premium dark-theme dashboard

---

## 📈 Performance Metrics

The benchmark suite measures:
- **Execution Time** — Sequential vs Parallel (milliseconds)
- **Speedup** — T_sequential / T_parallel
- **Efficiency** — Speedup / Num_Workers
- **Scalability** — Performance vs worker count

---

## 👤 Authors

HPC Mini Project — Database Query Parallelization
