"""
In-Memory Database Engine for Parallel Query Optimization Demo.

Supports tables, rows, basic hash indexing, and synthetic data generation
with configurable scale factors for benchmarking.
"""

import random
from typing import Dict, List, Any, Optional


# Seed for reproducibility
random.seed(42)

FIRST_NAMES = [
    "James", "Mary", "John", "Patricia", "Robert", "Jennifer", "Michael", "Linda",
    "William", "Elizabeth", "David", "Barbara", "Richard", "Susan", "Joseph", "Jessica",
    "Thomas", "Sarah", "Charles", "Karen", "Christopher", "Lisa", "Daniel", "Nancy",
    "Matthew", "Betty", "Anthony", "Margaret", "Mark", "Sandra", "Donald", "Ashley",
    "Steven", "Kimberly", "Paul", "Emily", "Andrew", "Donna", "Joshua", "Michelle",
    "Kenneth", "Carol", "Kevin", "Amanda", "Brian", "Dorothy", "George", "Melissa",
    "Timothy", "Deborah", "Ronald", "Stephanie", "Edward", "Rebecca", "Jason", "Sharon",
]

LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson",
    "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson",
    "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson", "Walker",
    "Young", "Allen", "King", "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores",
]

DEPARTMENTS = [
    "Engineering", "Marketing", "Sales", "Human Resources", "Finance",
    "Research & Development", "Operations", "Customer Support", "Legal",
    "Product Management", "Data Science", "IT Infrastructure", "Quality Assurance",
    "Business Development", "Administration", "Supply Chain", "Public Relations",
    "Training & Development", "Compliance", "Strategic Planning",
]

LOCATIONS = [
    "New York", "San Francisco", "Chicago", "Seattle", "Austin", "Boston",
    "Denver", "Atlanta", "Portland", "Miami", "Dallas", "Phoenix",
    "Philadelphia", "San Diego", "Minneapolis", "Detroit", "Nashville", "Raleigh",
]

PROJECT_PREFIXES = [
    "Apollo", "Phoenix", "Titan", "Atlas", "Orion", "Mercury", "Neptune",
    "Jupiter", "Saturn", "Mars", "Venus", "Pluto", "Cosmos", "Stellar",
    "Quantum", "Nebula", "Galaxy", "Pulsar", "Horizon", "Zenith",
]

PROJECT_SUFFIXES = [
    "Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Omega",
    "Prime", "Core", "Edge", "Flow", "Wave", "Spark", "Pulse", "Nova",
]

ROLES = [
    "Lead", "Developer", "Analyst", "Designer", "Tester",
    "Architect", "Coordinator", "Consultant", "Manager", "Specialist",
]


class Column:
    """Represents a table column with name and type."""

    def __init__(self, name: str, col_type: str, primary_key: bool = False):
        self.name = name
        self.col_type = col_type  # 'INT', 'VARCHAR', 'FLOAT'
        self.primary_key = primary_key

    def to_dict(self):
        return {
            "name": self.name,
            "type": self.col_type,
            "primary_key": self.primary_key,
        }


class Table:
    """Represents an in-memory database table with optional hash indexes."""

    def __init__(self, name: str, columns: List[Column]):
        self.name = name
        self.columns = columns
        self.rows: List[Dict[str, Any]] = []
        self.indexes: Dict[str, Dict[Any, List[int]]] = {}
        self.column_names = [c.name for c in columns]

    def insert(self, row: Dict[str, Any]):
        self.rows.append(row)

    def bulk_insert(self, rows: List[Dict[str, Any]]):
        self.rows.extend(rows)

    def build_index(self, column_name: str):
        """Build a hash index on a column for fast lookups."""
        index: Dict[Any, List[int]] = {}
        for i, row in enumerate(self.rows):
            key = row.get(column_name)
            if key not in index:
                index[key] = []
            index[key].append(i)
        self.indexes[column_name] = index

    def get_rows_by_index(self, column_name: str, value: Any) -> List[Dict[str, Any]]:
        """Retrieve rows using an index if available."""
        if column_name in self.indexes:
            indices = self.indexes[column_name].get(value, [])
            return [self.rows[i] for i in indices]
        return [row for row in self.rows if row.get(column_name) == value]

    def schema_info(self) -> Dict:
        return {
            "name": self.name,
            "columns": [c.to_dict() for c in self.columns],
            "row_count": len(self.rows),
            "indexes": list(self.indexes.keys()),
        }

    def sample(self, n: int = 5) -> List[Dict[str, Any]]:
        return self.rows[:n]

    def __len__(self):
        return len(self.rows)


class Database:
    """In-memory database with synthetic data generation for benchmarking."""

    def __init__(self):
        self.tables: Dict[str, Table] = {}

    def create_table(self, name: str, columns: List[Column]) -> Table:
        table = Table(name, columns)
        self.tables[name] = table
        return table

    def get_table(self, name: str) -> Optional[Table]:
        return self.tables.get(name)

    def list_tables(self) -> List[str]:
        return list(self.tables.keys())

    def get_schema(self) -> Dict:
        return {name: table.schema_info() for name, table in self.tables.items()}

    def generate_data(self, scale_factor: int = 1):
        """
        Generate synthetic data for all tables.

        Scale factor controls data size:
        - scale=1:  ~10K employees, ~5K projects, ~50K assignments
        - scale=5:  ~50K employees, ~25K projects, ~250K assignments
        - scale=10: ~100K employees, ~50K projects, ~500K assignments
        """
        random.seed(42)  # Reproducibility

        num_departments = 20
        num_employees = 10_000 * scale_factor
        num_projects = 5_000 * scale_factor
        num_assignments = 50_000 * scale_factor
        num_salary_records = 30_000 * scale_factor

        # ── Departments ──────────────────────────────────────────
        dept_table = self.create_table(
            "departments",
            [
                Column("id", "INT", primary_key=True),
                Column("name", "VARCHAR"),
                Column("budget", "FLOAT"),
                Column("location", "VARCHAR"),
                Column("employee_count", "INT"),
            ],
        )

        departments = []
        for i in range(num_departments):
            dept = {
                "id": i + 1,
                "name": DEPARTMENTS[i % len(DEPARTMENTS)],
                "budget": round(random.uniform(500_000, 5_000_000), 2),
                "location": random.choice(LOCATIONS),
                "employee_count": 0,
            }
            departments.append(dept)
        dept_table.bulk_insert(departments)

        # ── Employees ────────────────────────────────────────────
        emp_table = self.create_table(
            "employees",
            [
                Column("id", "INT", primary_key=True),
                Column("first_name", "VARCHAR"),
                Column("last_name", "VARCHAR"),
                Column("department_id", "INT"),
                Column("salary", "FLOAT"),
                Column("age", "INT"),
                Column("years_experience", "INT"),
            ],
        )

        employees = []
        dept_counts: Dict[int, int] = {i + 1: 0 for i in range(num_departments)}
        for i in range(num_employees):
            dept_id = random.randint(1, num_departments)
            dept_counts[dept_id] += 1
            emp = {
                "id": i + 1,
                "first_name": random.choice(FIRST_NAMES),
                "last_name": random.choice(LAST_NAMES),
                "department_id": dept_id,
                "salary": round(random.uniform(35_000, 180_000), 2),
                "age": random.randint(22, 65),
                "years_experience": random.randint(0, 40),
            }
            employees.append(emp)
        emp_table.bulk_insert(employees)

        # Update department employee counts
        for dept in dept_table.rows:
            dept["employee_count"] = dept_counts.get(dept["id"], 0)

        # ── Projects ─────────────────────────────────────────────
        proj_table = self.create_table(
            "projects",
            [
                Column("id", "INT", primary_key=True),
                Column("name", "VARCHAR"),
                Column("department_id", "INT"),
                Column("budget", "FLOAT"),
                Column("status", "VARCHAR"),
                Column("priority", "INT"),
            ],
        )

        projects = []
        statuses = ["Active", "Completed", "On Hold", "Planning", "Cancelled"]
        for i in range(num_projects):
            proj = {
                "id": i + 1,
                "name": f"{random.choice(PROJECT_PREFIXES)} {random.choice(PROJECT_SUFFIXES)}",
                "department_id": random.randint(1, num_departments),
                "budget": round(random.uniform(10_000, 2_000_000), 2),
                "status": random.choice(statuses),
                "priority": random.randint(1, 5),
            }
            projects.append(proj)
        proj_table.bulk_insert(projects)

        # ── Assignments ──────────────────────────────────────────
        assign_table = self.create_table(
            "assignments",
            [
                Column("id", "INT", primary_key=True),
                Column("employee_id", "INT"),
                Column("project_id", "INT"),
                Column("hours_allocated", "FLOAT"),
                Column("role", "VARCHAR"),
            ],
        )

        assignments = []
        for i in range(num_assignments):
            assignment = {
                "id": i + 1,
                "employee_id": random.randint(1, num_employees),
                "project_id": random.randint(1, num_projects),
                "hours_allocated": round(random.uniform(10, 500), 1),
                "role": random.choice(ROLES),
            }
            assignments.append(assignment)
        assign_table.bulk_insert(assignments)

        # ── Salary History ───────────────────────────────────────
        sal_table = self.create_table(
            "salary_history",
            [
                Column("id", "INT", primary_key=True),
                Column("employee_id", "INT"),
                Column("old_salary", "FLOAT"),
                Column("new_salary", "FLOAT"),
                Column("change_year", "INT"),
            ],
        )

        salary_records = []
        for i in range(num_salary_records):
            emp_id = random.randint(1, num_employees)
            old_sal = round(random.uniform(30_000, 150_000), 2)
            change = round(random.uniform(-5_000, 20_000), 2)
            record = {
                "id": i + 1,
                "employee_id": emp_id,
                "old_salary": old_sal,
                "new_salary": round(old_sal + change, 2),
                "change_year": random.randint(2015, 2025),
            }
            salary_records.append(record)
        sal_table.bulk_insert(salary_records)

        # ── Build Indexes on Join Keys ───────────────────────────
        emp_table.build_index("id")
        emp_table.build_index("department_id")
        dept_table.build_index("id")
        proj_table.build_index("id")
        proj_table.build_index("department_id")
        assign_table.build_index("employee_id")
        assign_table.build_index("project_id")
        sal_table.build_index("employee_id")

        return self.get_schema()
