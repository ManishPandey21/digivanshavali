"""Platform-wide numbers for the system administration area (ADR-0057). Counts only, never a row."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import DDL, BigInteger, Date, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TableCount(Base):
    """How many rows one table had on one day. Written only by ``platform_count_tables()``."""

    __tablename__ = "platform_table_count"

    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    table_name: Mapped[str] = mapped_column(String(63), primary_key=True)
    row_count: Mapped[int] = mapped_column(BigInteger)


# Row-level security hides every family's rows from the application role, so the counting runs as the
# schema owner. The function takes no argument and returns only how many tables it counted: a caller
# can neither choose a table nor read a row. Its search_path is pinned and names are quoted.
# No "%" here: the text also goes through DDL and the driver, where "%" starts a placeholder.
COUNT_TABLES_SQL = """
CREATE OR REPLACE FUNCTION public.platform_count_tables() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  t text;
  n bigint;
  done integer := 0;
  today date := (now() AT TIME ZONE 'UTC')::date;
BEGIN
  FOR t IN
    SELECT tablename FROM pg_tables
    WHERE schemaname = 'public' AND tablename <> 'alembic_version' ORDER BY tablename
  LOOP
    EXECUTE 'SELECT count(*) FROM public.' || quote_ident(t) INTO n;
    INSERT INTO public.platform_table_count (day, table_name, row_count) VALUES (today, t, n)
      ON CONFLICT (day, table_name) DO UPDATE SET row_count = EXCLUDED.row_count;
    done := done + 1;
  END LOOP;
  DELETE FROM public.platform_table_count WHERE day < today - 400;
  RETURN done;
END;
$$
"""
COUNT_TABLES_PRIVATE_SQL = "REVOKE ALL ON FUNCTION public.platform_count_tables() FROM PUBLIC"

# Keep create_all() (used by fast tests) equivalent to the migration.
event.listen(TableCount.__table__, "after_create", DDL(COUNT_TABLES_SQL))
event.listen(TableCount.__table__, "after_create", DDL(COUNT_TABLES_PRIVATE_SQL))


class UsageCount(Base):
    """One platform-wide number about use on one day, such as how many people families have together.
    Written only by ``platform_count_usage()``; never about one family or one person."""

    __tablename__ = "platform_usage_count"

    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    measure: Mapped[str] = mapped_column(String(40), primary_key=True)
    amount: Mapped[int] = mapped_column(BigInteger)


# The same rules as above: no argument, a pinned search_path, and only sums over all families leave it.
# A family counts when it is not deleted and has at least one person. A member is an open account that
# belongs to it; "active" means the account was used in the last 30 days.
COUNT_USAGE_SQL = """
CREATE OR REPLACE FUNCTION public.platform_count_usage() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  today date := (now() AT TIME ZONE 'UTC')::date;
  done integer;
BEGIN
  WITH seen AS (
    SELECT user_id, max(last_seen_at) AS at FROM public.user_session GROUP BY user_id
  ), family AS (
    SELECT t.id,
      (SELECT count(*) FROM public.person p
        WHERE p.tree_id = t.id AND p.deleted_at IS NULL AND p.erased_at IS NULL) AS people,
      (SELECT count(*) FROM public.tree_membership m JOIN public.app_user u ON u.id = m.user_id
        WHERE m.tree_id = t.id AND u.is_active) AS members,
      (SELECT count(*) FROM public.tree_membership m JOIN public.app_user u ON u.id = m.user_id
        JOIN seen s ON s.user_id = u.id
        WHERE m.tree_id = t.id AND u.is_active AND s.at >= now() - interval '30 days') AS active
    FROM public.tree t WHERE t.deleted_at IS NULL
  ), total AS (
    SELECT count(*) AS families, coalesce(sum(people), 0) AS people, coalesce(sum(members), 0) AS members,
      coalesce(sum(active), 0) AS active, count(*) FILTER (WHERE members >= 2) AS shared,
      count(*) FILTER (WHERE active >= 1) AS visited
    FROM family WHERE people > 0
  )
  INSERT INTO public.platform_usage_count (day, measure, amount)
    SELECT today, v.measure, v.amount FROM total, LATERAL (VALUES
      ('families', total.families), ('people', total.people), ('members', total.members),
      ('active_members', total.active), ('shared_families', total.shared),
      ('visited_families', total.visited),
      ('accounts_in_a_day', (SELECT count(*) FROM seen WHERE at >= now() - interval '1 day'))
    ) AS v (measure, amount)
    ON CONFLICT (day, measure) DO UPDATE SET amount = EXCLUDED.amount;
  GET DIAGNOSTICS done = ROW_COUNT;
  DELETE FROM public.platform_usage_count WHERE day < today - 400;
  RETURN done;
END;
$$
"""
COUNT_USAGE_PRIVATE_SQL = "REVOKE ALL ON FUNCTION public.platform_count_usage() FROM PUBLIC"
event.listen(UsageCount.__table__, "after_create", DDL(COUNT_USAGE_SQL))
event.listen(UsageCount.__table__, "after_create", DDL(COUNT_USAGE_PRIVATE_SQL))
