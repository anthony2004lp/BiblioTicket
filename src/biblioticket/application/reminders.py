"""Recordatorios locales vinculados a tickets."""

from datetime import date

from sqlalchemy import select

from .tickets import now, serialized


class Reminders:
    def __init__(self, store):
        self.store = store
        self.s = store.tickets
        self.table = self.s.tables["recordatorios"]

    @serialized
    def add(self, ticket_id, target, note=""):
        try:
            target = date.fromisoformat(str(target).strip()).isoformat()
        except ValueError as exc:
            raise ValueError("Indique la fecha como AAAA-MM-DD.") from exc
        with self.store.engine.begin() as c:
            if not c.scalar(select(self.s.t.c.id).filter_by(id=ticket_id)):
                raise ValueError("Seleccione un ticket existente.")
            key = c.execute(
                self.table.insert().values(
                    ticket_id=ticket_id,
                    fecha_objetivo=target,
                    nota=(note or "").strip(),
                    creado_en=now(),
                )
            ).lastrowid
            self.s.audit(c, ticket_id, "Recordatorio", target)
        return key

    @serialized
    def done(self, key):
        with self.store.engine.begin() as c:
            result = c.execute(
                self.table.update()
                .where(self.table.c.id == key)
                .where(self.table.c.estado == "Pendiente")
                .values(estado="Atendido", fecha_atendido=now())
            )
            if result.rowcount != 1:
                raise ValueError("Recordatorio no disponible.")

    @serialized
    def remove(self, key):
        with self.store.engine.begin() as c:
            result = c.execute(self.table.delete().where(self.table.c.id == key))
            if result.rowcount != 1:
                raise ValueError("Recordatorio no disponible.")

    def rows(self, include_done=False, ticket_id=None):
        query = (
            select(
                self.table,
                self.s.t.c.codigo,
                self.s.t.c.nombre,
                self.s.t.c.asunto,
                self.s.t.c.eliminado_en,
            )
            .join(self.s.t, self.s.t.c.id == self.table.c.ticket_id)
        )
        if not include_done:
            query = query.where(self.table.c.estado == "Pendiente")
        if ticket_id:
            query = query.where(self.table.c.ticket_id == ticket_id)
        query = query.order_by(self.table.c.fecha_objetivo, self.table.c.id)
        with self.store.engine.connect() as c:
            return [dict(row) for row in c.execute(query).mappings()]

    def overdue(self, today=None):
        today = today or date.today().isoformat()
        return [
            row
            for row in self.rows()
            if row["fecha_objetivo"] <= today and not row["eliminado_en"]
        ]
