#!/usr/bin/env python3
"""
Использование: python driver.py <module.py> <tests.json> [report.json]
"""
import importlib.util
import inspect
import json
import math
import sys
import time
import traceback
from pathlib import Path


# ----------------------------------------------------------- сравнение

def _is_num(x):
    return isinstance(x, (int, float, complex)) and not isinstance(x, bool)


def values_equal(a, e, tol=1e-9):
    if a is None or e is None:
        return a is e
    if isinstance(a, bool) or isinstance(e, bool):
        return a is e
    if _is_num(a) and _is_num(e):
        try:
            return math.isclose(float(a), float(e), abs_tol=tol)
        except (TypeError, ValueError):
            return False
    if isinstance(a, (str, bytes)) or isinstance(e, (str, bytes)):
        return a == e
    if isinstance(a, dict) and isinstance(e, dict):
        return a.keys() == e.keys() and all(values_equal(a[k], e[k], tol) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(e, (list, tuple)):
        return len(a) == len(e) and all(values_equal(x, y, tol) for x, y in zip(a, e))
    try:
        return bool(a == e)
    except Exception:
        return False


def fmt(v):
    if isinstance(v, str):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(fmt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k!r}: {fmt(x)}" for k, x in v.items()) + "}"
    return repr(v)


# ----------------------------------------------------------- загрузка модуля

def load_module(path):
    p = Path(path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Модуль не найден: {p}")
    name = f"_tested_{abs(hash(str(p)))}"
    spec = importlib.util.spec_from_file_location(name, str(p))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    sys.path.insert(0, str(p.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        try:
            sys.path.remove(str(p.parent))
        except ValueError:
            pass
    return module


# ----------------------------------------------------------- поиск функции

def resolve(module, func_name, class_name=None):
    if class_name:
        cls = getattr(module, class_name, None)
        if cls is None:
            raise LookupError(f"Класс '{class_name}' не найден")
        raw = cls.__dict__.get(func_name)
        if raw is None:
            raise LookupError(f"Метод '{class_name}.{func_name}' не найден")
        if isinstance(raw, (staticmethod, classmethod)):
            return getattr(cls, func_name)
        return getattr(cls(), func_name)

    func = getattr(module, func_name, None)
    if func is None:
        raise LookupError(f"Функция '{func_name}' не найдена")
    return func


# ----------------------------------------------------------- прогон одного теста

def run_test(module, test, default_class):
    name = test.get("name") or test["function"]
    func_name = test["function"]
    params = test.get("params") or []
    expected = test.get("expected")
    tol = float(test.get("tolerance", 1e-9))
    exp_exc = test.get("expected_exception")

    start = time.perf_counter()
    res = {"name": name, "function": func_name, "status": "error"}

    try:
        func = resolve(module, func_name, test.get("class") or default_class)
    except LookupError as e:
        res["error_message"] = str(e)
        res["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
        return res

    try:
        actual = func(*params)
    except Exception as e:
        if exp_exc and type(e).__name__ == exp_exc:
            res["status"] = "passed"
            res["expected"] = f"<raises {exp_exc}>"
            res["actual"] = f"<raised {type(e).__name__}>"
        elif exp_exc:
            res["status"] = "failed"
            res["expected"] = f"<raises {exp_exc}>"
            res["actual"] = f"<raised {type(e).__name__}: {e}>"
        else:
            res["error_message"] = f"{type(e).__name__}: {e}"
        res["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
        return res

    if exp_exc:
        res["status"] = "failed"
        res["expected"] = f"<raises {exp_exc}>"
        res["actual"] = fmt(actual)
        res["error_message"] = "Ожидалось исключение, но его не было"
    else:
        res["expected"] = fmt(expected)
        res["actual"] = fmt(actual)
        res["status"] = "passed" if values_equal(actual, expected, tol) else "failed"

    res["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return res


# ----------------------------------------------------------- главное

ICONS = {"passed": "✔", "failed": "✘", "error": "!"}


def main():
    if len(sys.argv) < 3:
        print("Использование: driver.py <module.py> <tests.json> [report.json]", file=sys.stderr)
        return 2

    src_path, tests_path = sys.argv[1], sys.argv[2]
    report_path = sys.argv[3] if len(sys.argv) > 3 else None

    data = json.loads(Path(tests_path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        default_class, tests = None, data
    else:
        default_class, tests = data.get("class"), data.get("tests", [])

    try:
        module = load_module(src_path)
    except Exception as e:
        print(f"Ошибка загрузки модуля: {e}", file=sys.stderr)
        return 3

    started = time.time()
    results = [run_test(module, t, default_class) for t in tests]
    elapsed = time.time() - started

    passed = sum(r["status"] == "passed" for r in results)
    failed = sum(r["status"] == "failed" for r in results)
    errors = sum(r["status"] == "error" for r in results)

    # --- консольный отчёт
    line = "═" * 60
    print(line)
    print(f"  Модуль: {Path(src_path).resolve()}")
    print(f"  Тесты:  {Path(tests_path).resolve()}")
    print(f"  Время:  {elapsed * 1000:.0f} мс")
    print(line)
    for r in results:
        print(f"[{ICONS[r['status']]}] {r['name']}  ({r['function']})  {r['elapsed_ms']} мс")
        if r["status"] != "passed":
            print(f"    ожидалось: {r.get('expected')}")
            print(f"    получено:  {r.get('actual')}")
            if r.get("error_message"):
                print(f"    причина:   {r['error_message']}")
    print("─" * 60)
    print(f"  Всего: {len(results)} | Пройдено: {passed} | "
          f"Провалено: {failed} | Ошибок: {errors}")
    print(line)

    # --- JSON-отчёт
    if report_path:
        report = {
            "source_file": str(Path(src_path).resolve()),
            "test_file": str(Path(tests_path).resolve()),
            "elapsed_ms": round(elapsed * 1000, 2),
            "summary": {"total": len(results), "passed": passed,
                        "failed": failed, "errors": errors},
            "results": results,
        }
        Path(report_path).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Отчёт сохранён: {Path(report_path).resolve()}")

    return 0 if (failed + errors) == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:
        traceback.print_exc()
        sys.exit(4)




