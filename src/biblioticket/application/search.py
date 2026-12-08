"""Búsqueda FTS5, filtros combinables y métricas del dashboard."""

import re
from datetime import date

from sqlalchemy import text

OPEN_STATES = ("Pendiente", "En proceso", "En espera", "Por corregir", "Por consultar")
STATE_ORDER = (*OPEN_STATES, "Resuelto", "Cancelado")
DURATION_SQL = """
    CASE WHEN date(substr(t.fecha_registro, 1, 10), '+0 days') = substr(t.fecha_registro, 1, 10)
        AND date(substr(t.fecha_resolucion, 1, 10), '+0 days') = substr(t.fecha_resolucion, 1, 10)
        AND substr(t.fecha_resolucion, 1, 10) >= substr(t.fecha_registro, 1, 10)
    THEN julianday(substr(t.fecha_resolucion, 1, 10))
        - julianday(substr(t.fecha_registro, 1, 10)) END
"""


def query_tokens(value):
    """Convierte texto libre en una expresión FTS5 segura (sin operadores)."""
    tokens = re.findall(r"[^\s\"()*:^\-]+", value or "")
    return " AND ".join('"' + token.replace('"', "") + '"*' for token in tokens)


class Search:
    def __init__(self, store):
        self.store = store

    def rows(self, sql, params=None):
        with self.store.engine.connect() as c:
            return [dict(r) for r in c.execute(text(sql), params or {}).mappings()]

    @staticmethod
    def _ticket_where(
        text_value="",
        *,
        states=None,
        priorities=None,
        principal=None,
        tipo=None,
        subtipo=None,
        solicitante=None,
        tag=None,
        date_from=None,
        date_to=None,
        include_trash=False,
        trash_only=False,
        restored_only=False,
        unknown_date=False,
        valid_duration=False,
        pending_review=None,
        has_evidence=None,
        favorite=None,
    ):
        match = query_tokens(text_value)
        where = ["1=1"]
        params = {}
        if match:
            where.append(
                "t.id IN (SELECT rowid FROM tickets_fts WHERE tickets_fts MATCH :match)"
            )
            params["match"] = match
        if unknown_date:
            where.append("t.fecha_registro IS NULL")
        if valid_duration:
            where.append(f"({DURATION_SQL}) IS NOT NULL")
        if trash_only:
            where.append("t.eliminado_en IS NOT NULL")
        elif not include_trash:
            where.append("t.eliminado_en IS NULL")
        if restored_only:
            where.append(
                "EXISTS(SELECT 1 FROM historial_tickets h WHERE h.ticket_id=t.id "
                "AND h.accion='Restauración')"
            )
        if states:
            names = []
            for number, value in enumerate(states):
                names.append(f":state_{number}")
                params[f"state_{number}"] = value
            where.append(f"t.estado IN ({', '.join(names)})")
        if priorities:
            names = []
            for number, value in enumerate(priorities):
                names.append(f":priority_{number}")
                params[f"priority_{number}"] = value
            where.append(f"t.prioridad IN ({', '.join(names)})")
        for column, value in (
            ("principal", principal),
            ("tipo", tipo),
            ("subtipo", subtipo),
            ("solicitante_id", solicitante),
        ):
            if value == -1 and column in ("principal", "tipo"):
                where.append(f"t.{column} IS NULL")
            elif value:
                where.append(f"t.{column} = :{column}")
                params[column] = value
        if tag:
            where.append(
                "t.id IN (SELECT te.ticket_id FROM ticket_etiquetas te "
                "JOIN etiquetas e ON e.id=te.etiqueta_id WHERE e.normalizado=:tag)"
            )
            params["tag"] = tag.strip().casefold()
        if date_from:
            where.append("substr(t.fecha_registro, 1, 10) >= :date_from")
            params["date_from"] = date_from
        if date_to:
            where.append("substr(t.fecha_registro, 1, 10) <= :date_to")
            params["date_to"] = date_to
        if pending_review is not None:
            where.append("t.revision_pendiente = :pending_review")
            params["pending_review"] = int(pending_review)
        if has_evidence is not None:
            exists = (
                "EXISTS(SELECT 1 FROM evidencias e WHERE e.ticket_id=t.id "
                "AND e.eliminado_en IS NULL)"
            )
            where.append(exists if has_evidence else "NOT " + exists)
        if favorite is not None:
            exists = "EXISTS(SELECT 1 FROM favoritos f WHERE f.ticket_id=t.id)"
            where.append(exists if favorite else "NOT " + exists)
        return " AND ".join(where), params

    def tickets(
        self, text_value="", *, limit=500, offset=0, order="actualizado",
        descending=True, **filters
    ):
        where, params = self._ticket_where(text_value, **filters)
        params.update(limit=int(limit), offset=int(offset))
        direction = "DESC" if descending else "ASC"
        order_sql = {
            "nombre": f"t.nombre COLLATE NOCASE {direction}",
            "asunto": f"COALESCE(NULLIF(t.asunto,''), t.solicitud) {direction}",
            "categoria": f"cp.nombre {direction}, ct.nombre {direction}, cs.nombre {direction}",
            "estado": f"t.estado {direction}",
            "evidencias": f"evidencias {direction}",
            "revision": f"t.revision_pendiente {direction}",
            "codigo": f"t.codigo {direction}",
            "fecha": f"t.fecha_registro IS NULL, t.fecha_registro {direction}",
            "prioridad": (
                "CASE t.prioridad WHEN 'Urgente' THEN 3 WHEN 'Alta' THEN 2 "
                f"WHEN 'Media' THEN 1 ELSE 0 END {direction}, "
                "t.actualizado_en DESC"
            ),
            "actualizado": f"t.actualizado_en {direction}",
        }.get(order, f"t.actualizado_en {direction}")
        sql = f"""
            SELECT t.*, s.nombre AS solicitante_nombre,
                cp.nombre AS principal_nombre, ct.nombre AS tipo_nombre,
                cs.nombre AS subtipo_nombre,
                (SELECT COUNT(*) FROM evidencias e
                    WHERE e.ticket_id=t.id AND e.eliminado_en IS NULL) AS evidencias,
                EXISTS(SELECT 1 FROM favoritos f WHERE f.ticket_id=t.id) AS favorito,
                EXISTS(SELECT 1 FROM recordatorios r
                    WHERE r.ticket_id=t.id AND r.estado='Pendiente') AS recordatorio
            FROM tickets t
            LEFT JOIN solicitantes s ON s.id=t.solicitante_id
            LEFT JOIN categorias_principales cp ON cp.id=t.principal
            LEFT JOIN categorias_tipo ct ON ct.id=t.tipo
            LEFT JOIN categorias_subtipo cs ON cs.id=t.subtipo
            WHERE {where}
            ORDER BY {order_sql}, t.id
            LIMIT :limit OFFSET :offset
        """
        return self.rows(sql, params)

    def similar(self, ticket, limit=5):
        source = " ".join(
            ticket.get(field) or "" for field in ("asunto", "solicitud", "diagnostico")
        )
        tokens = list(dict.fromkeys(re.findall(r"\w{3,}", source.casefold())))[:40]
        if not tokens:
            return []
        match = " OR ".join(f'"{word}"*' for word in tokens)
        return self.rows(
            """
            SELECT t.* FROM tickets_fts JOIN tickets t ON t.id=tickets_fts.rowid
            WHERE tickets_fts MATCH :match AND t.eliminado_en IS NULL AND t.id<>:id
            ORDER BY rank LIMIT :limit
        """,
            {"match": match, "id": ticket.get("id") or -1, "limit": limit},
        )

    def stats(self, date_from=None, date_to=None, **filters):
        """Resume el universo filtrado sin materializar el contenido de los tickets."""
        where, params = self._ticket_where(
            date_from=date_from,
            date_to=date_to,
            **filters,
        )
        groups = self.rows(
            f"""
            WITH summary_rows AS (
                SELECT t.estado, t.prioridad, t.revision_pendiente, t.principal,
                    t.tipo, cp.nombre AS principal_nombre, ct.nombre AS tipo_nombre,
                    t.eliminado_en IS NOT NULL AS trashed,
                    NULLIF(t.fecha_registro, '') IS NOT NULL AS dated,
                    CASE WHEN t.estado = 'Resuelto' THEN ({DURATION_SQL}) END AS duration
                FROM tickets t
                LEFT JOIN categorias_principales cp ON cp.id=t.principal
                LEFT JOIN categorias_tipo ct ON ct.id=t.tipo
                WHERE {where}
            )
            SELECT estado, principal, tipo, principal_nombre, tipo_nombre, trashed,
                COUNT(*) AS quantity,
                COUNT(*) FILTER (WHERE revision_pendiente = 0) AS classified,
                COUNT(*) FILTER (WHERE revision_pendiente != 0) AS review,
                COUNT(*) FILTER (WHERE prioridad = 'Urgente'
                    AND estado NOT IN ('Resuelto', 'Cancelado')) AS urgent,
                SUM(dated) AS dated, SUM(duration) AS duration_total,
                COUNT(duration) AS duration_count
            FROM summary_rows
            GROUP BY estado, principal, tipo, principal_nombre, tipo_nombre, trashed
            ORDER BY principal, tipo, estado
            """,
            params,
        )
        counts = dict.fromkeys(STATE_ORDER, 0)
        principals = {}
        breakdown = {}
        row_count = total = review = urgent = dated = classified_open = classified_resolved = 0
        duration_total = duration_count = 0
        for group in groups:
            quantity = group["quantity"]
            row_count += quantity
            if group["trashed"]:
                continue
            state = group["estado"]
            counts[state] = counts.get(state, 0) + quantity
            name = group["principal_nombre"] or "Sin clasificar"
            category = (group["principal"], name, group["tipo"], group["tipo_nombre"] or "Sin tipo")
            breakdown[category] = breakdown.get(category, 0) + quantity
            principals[name] = principals.get(name, 0) + quantity
            total += quantity
            review += group["review"]
            urgent += group["urgent"]
            dated += group["dated"]
            duration_total += group["duration_total"] or 0
            duration_count += group["duration_count"]
            if state in OPEN_STATES:
                classified_open += group["classified"]
            elif state == "Resuelto":
                classified_resolved += group["classified"]
        denominator = classified_open + classified_resolved
        return {
            "row_count": row_count,
            "total": total,
            "counts": counts,
            "open": sum(counts[state] for state in OPEN_STATES),
            "resolved": counts["Resuelto"],
            "cancelled": counts["Cancelado"],
            "review": review,
            "urgent": urgent,
            "resolution_rate": classified_resolved / denominator if denominator else None,
            "average_days": duration_total / duration_count if duration_count else None,
            "dated": dated,
            "undated": total - dated,
            "principals": principals,
            "breakdown": breakdown,
        }

    @staticmethod
    def summarize(rows):
        active = [r for r in rows if not r["eliminado_en"]]
        counts = {state: 0 for state in STATE_ORDER}
        for row in active:
            counts[row["estado"]] = counts.get(row["estado"], 0) + 1
        open_count = sum(counts[s] for s in OPEN_STATES)
        resolved = counts["Resuelto"]
        classified_open = sum(
            1
            for r in active
            if r["estado"] in OPEN_STATES and not r["revision_pendiente"]
        )
        classified_resolved = sum(
            r["estado"] == "Resuelto" and not r["revision_pendiente"] for r in active
        )
        denominator = classified_resolved + classified_open
        urgent = sum(
            1 for r in active
            if r["prioridad"] == "Urgente"
            and r["estado"] not in ("Resuelto", "Cancelado")
        )
        review = sum(1 for r in active if r["revision_pendiente"])
        dated = [r for r in active if r["fecha_registro"]]
        undated = len(active) - len(dated)
        days = []
        for row in active:
            if (
                row["estado"] == "Resuelto"
                and row["fecha_registro"]
                and row["fecha_resolucion"]
            ):
                try:
                    start = date.fromisoformat(row["fecha_registro"][:10])
                    end = date.fromisoformat(row["fecha_resolucion"][:10])
                except ValueError:
                    continue
                if end >= start:
                    days.append((end - start).days)
        breakdown = {}
        principals = {}
        for row in active:
            name = row["principal_nombre"] or "Sin clasificar"
            group = (
                row["principal"],
                name,
                row["tipo"],
                row["tipo_nombre"] or "Sin tipo",
            )
            breakdown[group] = breakdown.get(group, 0) + 1
            principals[name] = principals.get(name, 0) + 1
        return {
            "row_count": len(rows),
            "total": len(active),
            "counts": counts,
            "open": open_count,
            "resolved": resolved,
            "cancelled": counts["Cancelado"],
            "review": review,
            "urgent": urgent,
            "resolution_rate": (classified_resolved / denominator)
            if denominator
            else None,
            "average_days": (sum(days) / len(days)) if days else None,
            "dated": len(dated),
            "undated": undated,
            "principals": principals,
            "breakdown": breakdown,
        }

    def recent(self, limit=8):
        return self.tickets(limit=limit)

    def categories(self, level):
        if level not in ("principales", "tipo", "subtipo"):
            raise ValueError("Nivel de categoría inválido.")
        return self.rows(f"SELECT * FROM categorias_{level} ORDER BY nombre")

    def diagnostics(self):
        result = {}
        with self.store.engine.connect() as c:
            result["integrity"] = c.exec_driver_sql("PRAGMA integrity_check").scalar()
            result["foreign_keys"] = len(
                c.exec_driver_sql("PRAGMA foreign_key_check").all()
            )
            result["revision"] = c.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar()
            result["fts"] = c.exec_driver_sql(
                "SELECT COUNT(*) FROM tickets_fts"
            ).scalar()
            result["tickets"] = c.exec_driver_sql(
                "SELECT COUNT(*) FROM tickets"
            ).scalar()
            result["pending"] = c.exec_driver_sql(
                "SELECT COUNT(*) FROM operaciones_archivos"
            ).scalar()
        return result
