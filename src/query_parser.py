"""
SQL Query Parser for the Parallel Database Query Optimizer.

Supports a simplified SQL subset:
  SELECT ... FROM ... JOIN ... ON ... WHERE ... GROUP BY ... ORDER BY ... LIMIT ...
  Subqueries in WHERE clause (IN, scalar comparisons)
"""

import re
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field


@dataclass
class Condition:
    """Represents a WHERE condition."""
    left: str
    operator: str          # '=', '>', '<', '>=', '<=', '!=', 'IN', 'LIKE'
    right: Any             # value, column reference, or ParsedQuery (subquery)
    is_subquery: bool = False
    connector: str = None  # 'AND', 'OR' for chaining


@dataclass
class JoinClause:
    """Represents a JOIN clause."""
    table: str
    alias: str
    join_type: str  # 'INNER', 'LEFT', 'RIGHT'
    left_key: str
    right_key: str


@dataclass
class AggregateFunction:
    """Represents an aggregate function call."""
    function: str   # 'COUNT', 'SUM', 'AVG', 'MIN', 'MAX'
    column: str
    alias: str = None


@dataclass
class ParsedQuery:
    """Represents a fully parsed SQL query."""
    select_columns: List[str] = field(default_factory=list)
    aggregates: List[AggregateFunction] = field(default_factory=list)
    from_table: str = None
    from_alias: str = None
    joins: List[JoinClause] = field(default_factory=list)
    conditions: List[Condition] = field(default_factory=list)
    group_by: List[str] = field(default_factory=list)
    order_by: List[Tuple[str, str]] = field(default_factory=list)
    subqueries: Dict[str, "ParsedQuery"] = field(default_factory=dict)
    limit: int = None

    def to_dict(self) -> Dict:
        return {
            "select_columns": self.select_columns,
            "aggregates": [
                {"function": a.function, "column": a.column, "alias": a.alias}
                for a in self.aggregates
            ],
            "from_table": self.from_table,
            "from_alias": self.from_alias,
            "joins": [
                {
                    "table": j.table,
                    "alias": j.alias,
                    "join_type": j.join_type,
                    "left_key": j.left_key,
                    "right_key": j.right_key,
                }
                for j in self.joins
            ],
            "conditions": [
                {
                    "left": c.left,
                    "operator": c.operator,
                    "right": str(c.right) if not c.is_subquery else "(subquery)",
                    "is_subquery": c.is_subquery,
                    "connector": c.connector,
                }
                for c in self.conditions
            ],
            "group_by": self.group_by,
            "order_by": self.order_by,
            "limit": self.limit,
        }


class QueryParser:
    """Simple SQL parser for the query optimizer demo."""

    def parse(self, sql: str) -> ParsedQuery:
        """Parse a SQL string into a ParsedQuery object."""
        sql = sql.strip().rstrip(";")
        sql = " ".join(sql.split())  # Normalize whitespace

        query = ParsedQuery()

        # Extract and replace subqueries first
        sql, subqueries = self._extract_subqueries(sql)

        # Parse SELECT clause
        select_match = re.match(r"SELECT\s+(.*?)\s+FROM\s+", sql, re.IGNORECASE)
        if select_match:
            self._parse_select(select_match.group(1), query)

        # Parse FROM clause
        from_match = re.search(
            r"FROM\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?", sql, re.IGNORECASE
        )
        if from_match:
            query.from_table = from_match.group(1)
            query.from_alias = from_match.group(2) or from_match.group(1)

        # Parse JOIN clauses
        join_pattern = (
            r"(?:(INNER|LEFT|RIGHT|CROSS)\s+)?JOIN\s+(\w+)"
            r"(?:\s+(?:AS\s+)?(\w+))?\s+ON\s+"
            r"(\w+(?:\.\w+)?)\s*=\s*(\w+(?:\.\w+)?)"
        )
        for match in re.finditer(join_pattern, sql, re.IGNORECASE):
            join_type = (match.group(1) or "INNER").upper()
            table = match.group(2)
            alias = match.group(3) or table
            left_key = match.group(4)
            right_key = match.group(5)
            query.joins.append(
                JoinClause(table, alias, join_type, left_key, right_key)
            )

        # Parse WHERE clause
        where_match = re.search(
            r"WHERE\s+(.*?)(?:\s+GROUP\s+BY|\s+ORDER\s+BY|\s+LIMIT\s+|$)",
            sql,
            re.IGNORECASE,
        )
        if where_match:
            self._parse_where(where_match.group(1).strip(), query, subqueries)

        # Parse GROUP BY clause
        group_match = re.search(
            r"GROUP\s+BY\s+(.*?)(?:\s+HAVING|\s+ORDER\s+BY|\s+LIMIT\s+|$)",
            sql,
            re.IGNORECASE,
        )
        if group_match:
            query.group_by = [col.strip() for col in group_match.group(1).split(",")]

        # Parse ORDER BY clause
        order_match = re.search(
            r"ORDER\s+BY\s+(.*?)(?:\s+LIMIT\s+|$)", sql, re.IGNORECASE
        )
        if order_match:
            for part in order_match.group(1).split(","):
                parts = part.strip().split()
                col = parts[0]
                direction = parts[1].upper() if len(parts) > 1 else "ASC"
                query.order_by.append((col, direction))

        # Parse LIMIT clause
        limit_match = re.search(r"LIMIT\s+(\d+)", sql, re.IGNORECASE)
        if limit_match:
            query.limit = int(limit_match.group(1))

        return query

    # ── Private Helpers ──────────────────────────────────────────

    def _extract_subqueries(self, sql: str) -> Tuple[str, Dict[str, str]]:
        """Extract subqueries and replace them with placeholders."""
        subqueries: Dict[str, str] = {}
        counter = 0

        while True:
            match = re.search(r"\(\s*(SELECT\s+[^()]+)\s*\)", sql, re.IGNORECASE)
            if not match:
                break

            placeholder = f"__SUBQUERY_{counter}__"
            subqueries[placeholder] = match.group(1)
            sql = sql[: match.start()] + placeholder + sql[match.end() :]
            counter += 1

        return sql, subqueries

    def _parse_select(self, select_str: str, query: ParsedQuery):
        """Parse SELECT clause columns and aggregates."""
        parts = self._split_columns(select_str)

        for part in parts:
            part = part.strip()

            # Check for aggregate functions
            agg_match = re.match(
                r"(COUNT|SUM|AVG|MIN|MAX)\s*\(\s*([\w.*]+)\s*\)"
                r"(?:\s+(?:AS\s+)?(\w+))?",
                part,
                re.IGNORECASE,
            )
            if agg_match:
                func = agg_match.group(1).upper()
                col = agg_match.group(2)
                alias = agg_match.group(3) or f'{func.lower()}_{col.replace(".", "_").replace("*", "all")}'
                query.aggregates.append(AggregateFunction(func, col, alias))
                query.select_columns.append(alias)
            else:
                query.select_columns.append(part)

    def _split_columns(self, s: str) -> List[str]:
        """Split column list respecting parentheses."""
        parts = []
        depth = 0
        current = ""
        for char in s:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == "," and depth == 0:
                parts.append(current)
                current = ""
                continue
            current += char
        if current.strip():
            parts.append(current)
        return parts

    def _parse_where(
        self, where_str: str, query: ParsedQuery, subqueries: Dict[str, str]
    ):
        """Parse WHERE clause conditions."""
        parts = re.split(r"\s+(AND|OR)\s+", where_str, flags=re.IGNORECASE)

        connector = None
        for part in parts:
            part = part.strip()
            if part.upper() in ("AND", "OR"):
                connector = part.upper()
                continue

            # Check for subquery reference
            subquery_match = re.search(r"__SUBQUERY_(\d+)__", part)
            if subquery_match:
                placeholder = f"__SUBQUERY_{subquery_match.group(1)}__"
                subquery_sql = subqueries.get(placeholder, "")

                # IN subquery
                in_match = re.match(
                    r"([\w.]+)\s+(IN|NOT\s+IN)\s+" + re.escape(placeholder),
                    part,
                    re.IGNORECASE,
                )
                # Comparison subquery
                comp_match = re.match(
                    r"([\w.]+)\s*([><=!]+)\s*" + re.escape(placeholder), part
                )

                if in_match:
                    sub_query = QueryParser().parse(subquery_sql)
                    condition = Condition(
                        left=in_match.group(1),
                        operator=in_match.group(2).upper(),
                        right=sub_query,
                        is_subquery=True,
                        connector=connector,
                    )
                    query.conditions.append(condition)
                    query.subqueries[placeholder] = sub_query
                elif comp_match:
                    sub_query = QueryParser().parse(subquery_sql)
                    condition = Condition(
                        left=comp_match.group(1),
                        operator=comp_match.group(2),
                        right=sub_query,
                        is_subquery=True,
                        connector=connector,
                    )
                    query.conditions.append(condition)
                    query.subqueries[placeholder] = sub_query
            else:
                # Regular condition
                match = re.match(
                    r"([\w.]+)\s*([><=!]+|LIKE|BETWEEN)\s*(.*)",
                    part,
                    re.IGNORECASE,
                )
                if match:
                    left = match.group(1)
                    op = match.group(2)
                    right_val = match.group(3).strip().strip("'\"")

                    # Try to convert to number
                    try:
                        right_val = float(right_val)
                        if right_val == int(right_val):
                            right_val = int(right_val)
                    except ValueError:
                        pass

                    condition = Condition(
                        left=left,
                        operator=op,
                        right=right_val,
                        connector=connector,
                    )
                    query.conditions.append(condition)

            connector = None


# ══════════════════════════════════════════════════════════════════
# Predefined Demo Queries for Benchmarking
# ══════════════════════════════════════════════════════════════════

DEMO_QUERIES = {
    "simple_join": {
        "name": "Simple Two-Table Join",
        "description": "Join employees with their departments",
        "sql": (
            "SELECT e.first_name, e.last_name, e.salary, d.name, d.location "
            "FROM employees e "
            "JOIN departments d ON e.department_id = d.id"
        ),
        "complexity": "Low",
    },
    "multi_join": {
        "name": "Multi-Way Join (4 Tables)",
        "description": "Join employees → departments → assignments → projects",
        "sql": (
            "SELECT e.first_name, e.last_name, d.name, p.name, a.role, a.hours_allocated "
            "FROM employees e "
            "JOIN departments d ON e.department_id = d.id "
            "JOIN assignments a ON e.id = a.employee_id "
            "JOIN projects p ON a.project_id = p.id"
        ),
        "complexity": "Medium",
    },
    "subquery_in": {
        "name": "Subquery with IN Clause",
        "description": "Find employees in high-budget departments using subquery",
        "sql": (
            "SELECT e.first_name, e.last_name, e.salary "
            "FROM employees e "
            "WHERE e.department_id IN "
            "(SELECT d.id FROM departments d WHERE d.budget > 2000000)"
        ),
        "complexity": "Medium",
    },
    "aggregation_join": {
        "name": "Aggregation with Join",
        "description": "Average salary and count by department",
        "sql": (
            "SELECT d.name, AVG(e.salary) AS avg_salary, COUNT(*) AS emp_count "
            "FROM employees e "
            "JOIN departments d ON e.department_id = d.id "
            "GROUP BY d.name"
        ),
        "complexity": "Medium",
    },
    "complex_multi_join": {
        "name": "Complex Multi-Join with Filters",
        "description": "4-table join with multiple WHERE conditions",
        "sql": (
            "SELECT e.first_name, e.last_name, d.name, p.name, a.hours_allocated "
            "FROM employees e "
            "JOIN departments d ON e.department_id = d.id "
            "JOIN assignments a ON e.id = a.employee_id "
            "JOIN projects p ON a.project_id = p.id "
            "WHERE e.salary > 80000 AND p.status = 'Active' AND a.hours_allocated > 100"
        ),
        "complexity": "High",
    },
    "subquery_scalar": {
        "name": "Scalar Subquery Comparison",
        "description": "Find employees earning more than the company average",
        "sql": (
            "SELECT e.first_name, e.last_name, e.salary, d.name "
            "FROM employees e "
            "JOIN departments d ON e.department_id = d.id "
            "WHERE e.salary > (SELECT AVG(e2.salary) FROM employees e2)"
        ),
        "complexity": "High",
    },
    "heavy_aggregation": {
        "name": "Heavy Multi-Aggregation",
        "description": "Multiple aggregations across 3-table join",
        "sql": (
            "SELECT d.name, d.location, COUNT(*) AS total_assignments, "
            "AVG(a.hours_allocated) AS avg_hours, SUM(a.hours_allocated) AS total_hours "
            "FROM departments d "
            "JOIN employees e ON d.id = e.department_id "
            "JOIN assignments a ON e.id = a.employee_id "
            "GROUP BY d.name, d.location"
        ),
        "complexity": "High",
    },
    "salary_analysis": {
        "name": "Salary History Analysis",
        "description": "3-table join with salary history and budget filter",
        "sql": (
            "SELECT e.first_name, e.last_name, d.name, sh.old_salary, sh.new_salary, sh.change_year "
            "FROM employees e "
            "JOIN departments d ON e.department_id = d.id "
            "JOIN salary_history sh ON e.id = sh.employee_id "
            "WHERE sh.new_salary > sh.old_salary AND d.budget > 1500000"
        ),
        "complexity": "High",
    },
}
