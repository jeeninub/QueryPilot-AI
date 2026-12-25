import pytest

from querypilot.sql_guard import UnsafeQuery, check_sql

TABLES = ["t_shirts", "discounts"]


@pytest.mark.parametrize("dialect", ["mysql", "sqlite"])
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(stock_quantity) FROM t_shirts",
        "SELECT * FROM T_Shirts;",
        "SELECT brand FROM t_shirts UNION SELECT color FROM t_shirts",
        "WITH x AS (SELECT brand FROM t_shirts), y AS (SELECT * FROM x) SELECT * FROM y",
        "SELECT * FROM (WITH x AS (SELECT 1 AS n) SELECT n FROM x) q",
        "WITH RECURSIVE n AS (SELECT 1 AS i UNION ALL SELECT i + 1 FROM n WHERE i < 3) SELECT i FROM n",
        "SELECT brand, ROUND(AVG(price), 2) FROM t_shirts GROUP BY brand HAVING COUNT(*) > 1",
        "SELECT brand, RANK() OVER (ORDER BY SUM(price) DESC) FROM t_shirts GROUP BY brand",
        "SELECT COALESCE(SUM(price), 0), IFNULL(MAX(price), 0) FROM t_shirts WHERE brand LIKE '%i%'",
    ],
)
def test_allows_read_queries(sql, dialect):
    check_sql(sql, dialect, TABLES)


@pytest.mark.parametrize("dialect", ["mysql", "sqlite"])
@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM t_shirts",
        "UPDATE t_shirts SET price = 0",
        "INSERT INTO t_shirts (brand) VALUES ('x')",
        "DROP TABLE t_shirts",
        "CREATE TABLE x AS SELECT * FROM t_shirts",
        "SELECT 1; DROP TABLE t_shirts",
        "",
        "not sql at all",
        "SELECT * FROM users",
        "SELECT * FROM other.t_shirts",
        "SELECT price FROM t_shirts WHERE price > (SELECT MAX(pay) FROM salaries)",
        # a CTE must not be usable to smuggle in the real table of the same name
        "WITH users AS (SELECT * FROM users) SELECT * FROM users",
        "SELECT * FROM (WITH users AS (SELECT 1 AS n) SELECT n FROM users) q, users",
        "WITH a AS (SELECT * FROM b), b AS (SELECT 1 AS n) SELECT * FROM a",
    ],
)
def test_refuses_everything_else(sql, dialect):
    with pytest.raises(UnsafeQuery):
        check_sql(sql, dialect, TABLES)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SLEEP(100)",
        "SELECT BENCHMARK(1000000000, MD5('a'))",
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT GET_LOCK('a', 100)",
        "SELECT @@datadir",
        "SELECT @x := 1",
        "SELECT * FROM t_shirts INTO OUTFILE '/tmp/x'",
        "SELECT * FROM t_shirts FOR UPDATE",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM mysql.user",
        "SHOW TABLES",
        "SET GLOBAL max_connections = 1",
        "CALL do_things()",
    ],
)
def test_refuses_mysql_tricks(sql):
    with pytest.raises(UnsafeQuery):
        check_sql(sql, "mysql", TABLES)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT load_extension('evil')",
        "SELECT * FROM pragma_table_info('t_shirts')",
        "SELECT * FROM sqlite_master",
        "PRAGMA query_only = OFF",
        "ATTACH DATABASE 'x.db' AS x",
    ],
)
def test_refuses_sqlite_tricks(sql):
    with pytest.raises(UnsafeQuery):
        check_sql(sql, "sqlite", TABLES)


@pytest.mark.parametrize(
    ("sql", "dialect"),
    [
        (
            "SELECT YEAR(NOW()), DATE_FORMAT(CURDATE(), '%Y'), TRUNCATE(price, 1) FROM t_shirts",
            "mysql",
        ),
        ("SELECT datetime('now'), strftime('%Y', 'now'), total(price) FROM t_shirts", "sqlite"),
    ],
)
def test_allows_ordinary_functions(sql, dialect):
    check_sql(sql, dialect, TABLES)


def test_executable_comments_do_not_survive():
    checked = check_sql("SELECT 1 /*!50000 , SLEEP(5) */", "mysql", TABLES)
    assert "SLEEP" not in checked.upper()
