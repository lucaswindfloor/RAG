from __future__ import annotations

import ast
import math
import operator
from typing import Any

from rag.tool_result import tool_error, tool_success


ALLOWED_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

ALLOWED_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

ALLOWED_FUNCTIONS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "ceil": math.ceil,
    "floor": math.floor,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
}

ALLOWED_CONSTANTS = {
    "pi": math.pi,
    "e": math.e,
}


def _evaluate(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)

    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value

    if isinstance(node, ast.Name):
        if node.id in ALLOWED_CONSTANTS:
            return ALLOWED_CONSTANTS[node.id]
        raise ValueError(f"不允许的常量：{node.id}")

    if isinstance(node, ast.BinOp) and type(node.op) in ALLOWED_BIN_OPS:
        left = _evaluate(node.left)
        right = _evaluate(node.right)
        return ALLOWED_BIN_OPS[type(node.op)](left, right)

    if isinstance(node, ast.UnaryOp) and type(node.op) in ALLOWED_UNARY_OPS:
        operand = _evaluate(node.operand)
        return ALLOWED_UNARY_OPS[type(node.op)](operand)

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func_name = node.func.id
        if func_name not in ALLOWED_FUNCTIONS:
            raise ValueError(f"不允许的函数：{func_name}")
        args = [_evaluate(arg) for arg in node.args]
        return ALLOWED_FUNCTIONS[func_name](*args)

    raise ValueError(f"不支持的表达式：{ast.dump(node, include_attributes=False)}")


class CalculatorTool:
    def calculate(self, expression: str) -> dict[str, Any]:
        input_data = {"expression": expression}
        expression = expression.strip()

        if not expression:
            return tool_error("calculate", input_data, "表达式不能为空")

        try:
            parsed = ast.parse(expression, mode="eval")
            result = _evaluate(parsed)
            return tool_success(
                "calculate",
                input_data,
                data={
                    "expression": expression,
                    "result": result,
                },
                raw=result,
            )
        except Exception as exc:
            return tool_error("calculate", input_data, str(exc))

