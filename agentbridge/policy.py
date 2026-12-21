"""Resolve time and scope independently from model-generated arguments."""

import calendar
import re
import unicodedata
from datetime import date, datetime, timedelta


def fold(text):
    return "".join(
        c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c)
    )


class Clarify(Exception):
    """Safe Portuguese message for the operator."""


def validate(question):
    q = fold(question.strip())
    if not q or len(q) > 2000 or not question.isprintable():
        raise Clarify("Digite uma pergunta de até 2.000 caracteres.")
    if re.search(
        r"\b(cancelar|cancele|cancela|marque|marcar|agende|agendar|remarcar|alter\w*|exclu\w*|apag\w*|crie|cadastre|delete|post|ignore\w*|cliente\w*|paciente\w*|telefone\w*|email|dispon\w*|livres?)\b",
        q,
    ):
        raise Clarify(
            "Só posso listar profissionais e contar agendamentos. Não realizo alterações."
        )
    if re.search(r"cancelamentos|foram cancelad|cancelad[oa]s? em\b", q) and not re.search(
        r"marcad|agendad", q
    ):
        raise Clarify(
            "Só posso filtrar pela data da consulta. Para qual período ela estava marcada?"
        )
    return q


def period(q: str, today: date):
    if "todas as datas" in q or "todo o periodo" in q:
        return {"all_dates": True}
    relative = {
        "depois de amanha": (2, 2),
        "amanha": (1, 1),
        "hoje": (0, 0),
        "ontem": (-1, -1),
        "semana passada": (-today.weekday() - 7, -today.weekday() - 1),
        "esta semana": (-today.weekday(), 6 - today.weekday()),
    }
    if "este mes" in q or "esse mes" in q:
        start, end = (
            today.replace(day=1),
            today.replace(day=calendar.monthrange(today.year, today.month)[1]),
        )
    else:
        dates = re.findall(r"\b(?:\d{4}-\d\d-\d\d|\d\d/\d\d/\d{4})\b", q)
        if dates:
            try:
                values = [
                    datetime.strptime(s, "%d/%m/%Y").date() if "/" in s else date.fromisoformat(s)
                    for s in dates
                ]
            except ValueError:
                raise Clarify("Verifique as datas informadas.") from None
            if len(values) > 2 or values[0] > values[-1] or values[-1] == date.max:
                raise Clarify("Informe um intervalo válido em ordem crescente.")
            start, end = values[0], values[-1]
        else:
            keys = [key for key in relative if re.search(r"\b" + key + r"\b", q)]
            if "depois de amanha" in keys:
                keys.remove("amanha")
            if len(keys) != 1:
                raise Clarify("Qual é o período? Use uma data, um intervalo ou “todas as datas”.")
            left, right = relative[keys[0]]
            start, end = today + timedelta(days=left), today + timedelta(days=right)
    return {"date_from": start.isoformat(), "date_to": end.isoformat()}


def status(q, previous=None):
    if "todos os status" in q or "todas as situacoes" in q:
        return "all"
    if "cancelad" in q:
        return "cancelled"
    if "concluid" in q or "finalizad" in q:
        return "completed"
    return previous or "scheduled"
