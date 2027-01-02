import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { CheckCircle2 } from "lucide-react";
import { useDataTables, useReach, useSystemHealth } from "../../api/hooks/sysadmin";
import { ListSkeleton, PageHeader } from "../../components/ui/feedback";
import { AdminError } from "./AdminShell";
import { FamilyUse, ReachTable } from "./reach";
import { DataTable, StateIcon, useIssue, useMoment, useNumbers } from "./parts";

const TOTALS = ["tree", "person", "document", "render_usage"] as const;
const link = "inline-flex min-h-11 items-center text-kumkum-800 underline underline-offset-3";

function Problems() {
  const { t } = useTranslation();
  const health = useSystemHealth();
  const moment = useMoment();
  const issue = useIssue();
  if (health.error) return <AdminError error={health.error} />;
  if (!health.data) return <ListSkeleton rows={2} />;
  const name = (part: string) => t(`sysadmin.health.parts.${part}`);
  const wrong = health.data.parts.filter((p) => p.issue);
  const unknown = health.data.parts.filter((p) => p.state === "not_measured");
  return (
    <>
      {wrong.length ? (
        <ul className="max-w-3xl divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white px-4">
          {wrong.map((p) => (
            <li key={p.part} className="flex gap-3 py-3">
              <span className="mt-0.5">
                <StateIcon state={p.state} />
              </span>
              <div>
                <p className="font-semibold">{t("sysadmin.health.stateOf", { part: name(p.part), state: t(`sysadmin.health.states.${p.state}`) })}</p>
                <p>{issue(p)}</p>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="flex items-center gap-2 text-lg font-semibold text-leaf-700">
          <CheckCircle2 className="size-6 shrink-0" aria-hidden />
          {t("sysadmin.overview.clear")}
        </p>
      )}
      <p className="mt-2 max-w-3xl text-sm text-ink-muted">
        <span>{t("sysadmin.overview.checked", { time: moment(health.data.checked_at) })}</span>
        {unknown.length > 0 && <span> {t("sysadmin.overview.clearHint", { parts: unknown.map((p) => name(p.part)).join(", ") })}</span>}
      </p>
      <Link to="/admin/health" className={link}>
        {t("sysadmin.overview.see")}
      </Link>
    </>
  );
}

function Totals() {
  const { t } = useTranslation();
  const tables = useDataTables();
  const show = useNumbers();
  if (tables.error) return <AdminError error={tables.error} />;
  if (!tables.data) return <ListSkeleton rows={5} />;
  const found = tables.data.items;
  return (
    <>
      <DataTable
        label={t("sysadmin.overview.totals")}
        rows={TOTALS.flatMap((name) => found.find((x) => x.name === name) ?? [])}
        rowKey={(x) => x.name}
        columns={[
          { id: "what", label: t("sysadmin.overview.what"), plain: true, cell: (x) => <span className="font-medium">{t(`sysadmin.overview.${x.name}`)}</span> },
          { id: "total", label: t("sysadmin.overview.total"), numeric: true, inline: true, cell: (x) => show.rows(x) },
          { id: "change", label: t("sysadmin.head.change"), numeric: true, inline: true, cell: (x) => show.change(x) },
        ]}
      />
      <p className="mt-3 text-sm text-ink-muted">
        {tables.data.counted_on ? t("sysadmin.counted", { date: show.day(tables.data.counted_on) }) : t("sysadmin.notCounted")} {t("sysadmin.overview.note")}
      </p>
    </>
  );
}

function ReachSections() {
  const { t } = useTranslation();
  const reach = useReach();
  return (
    <>
      <section className="mt-8 max-w-4xl">
        <h2 className="mb-3 font-display text-xl font-semibold">{t("sysadmin.reach.title")}</h2>
        {reach.error ? <AdminError error={reach.error} /> : reach.data ? <ReachTable reach={reach.data} /> : <ListSkeleton rows={5} />}
      </section>
      {reach.data && (
        <section className="mt-8 max-w-4xl">
          <h2 className="mb-3 font-display text-xl font-semibold">{t("sysadmin.reach.families")}</h2>
          <FamilyUse reach={reach.data} />
        </section>
      )}
    </>
  );
}

/** Is anything wrong, and how much is there? The first page of the area (ADR-0057). */
export function OverviewPage() {
  const { t } = useTranslation();
  return (
    <>
      <PageHeader title={t("sysadmin.overview.title")} />
      <section>
        <h2 className="mb-3 font-display text-xl font-semibold">{t("sysadmin.overview.problems")}</h2>
        <Problems />
      </section>
      <ReachSections />
      <section className="mt-8 max-w-4xl">
        <h2 className="mb-3 font-display text-xl font-semibold">{t("sysadmin.overview.totals")}</h2>
        <Totals />
      </section>
    </>
  );
}
