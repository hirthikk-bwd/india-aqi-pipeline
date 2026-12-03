"""Structure checks on dags/aqi_daily.py via ast (Airflow is not needed or run)."""
import ast
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "dags" / "aqi_daily.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def _dag_kwargs() -> dict:
    for node in ast.walk(TREE):
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and getattr(dec.func, "id", None) == "dag":
                    return {k.arg: ast.literal_eval(k.value) for k in dec.keywords
                            if isinstance(k.value, ast.Constant)}
    raise AssertionError("no @dag(...) found")


def test_dag_settings():
    kw = _dag_kwargs()
    assert kw["dag_id"] == "aqi_daily"
    assert kw["schedule"] == "@daily"
    assert kw["catchup"] is True
    assert kw["max_active_runs"] == 1


def test_tasks_and_flag_present():
    funcs = {n.name for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)}
    assert {"extract_and_load", "dbt_build"} <= funcs
    assert "AIRFLOW_AVAILABLE" in SRC
