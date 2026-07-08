DETAILED_ANSWER_HINTS = (
    "详细",
    "系统",
    "全面",
    "展开",
    "一步步",
    "讲解",
    "介绍一下",
    "完整",
)


def wants_detailed_answer(query: str) -> bool:
    lowered = query.lower()
    return any(hint in query for hint in DETAILED_ANSWER_HINTS) or "detail" in lowered
