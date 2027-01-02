import { useTranslation } from "react-i18next";
import { RefreshCw } from "lucide-react";
import { useSystemHealth } from "../../api/hooks/sysadmin";
import { Button } from "../../components/ui/Button";
import { ListSkeleton, PageHeader } from "../../components/ui/feedback";
import { AdminError } from "./AdminShell";
import { DataTable, StateLabel, useIssue, useMoment, useNumbers } from "./parts";

/** Whether each part of the system works, and why it failed. Never whose work it was (ADR-0057). */
export function HealthPage() {
  const { t } = useTranslation();
  const health = useSystemHealth();
  const moment = useMoment();
  const issue = useIssue();
  const { number } = useNumbers();
  const parts = health.data?.parts ?? [];
  const nothing = (
    <span className="text-ink-muted">
      <span aria-hidden>–</span>
      <span className="sr-only">{t("sysadmin.health.unknown")}</span>
    </span>
  );
  const count = (n: number | null) => (n === null ? nothing : number(n));
  return (
    <>
      <PageHeader
        title={t("sysadmin.health.title")}
        subtitle={health.data && <span role="status">{t("sysadmin.health.checked", { time: moment(health.data.checked_at) })}</span>}
        actions={
          <Button variant="secondary" icon={<RefreshCw className="size-4" aria-hidden />} loading={health.isFetching && !health.isPending} onClick={() => void health.refetch()}>
            {t("sysadmin.health.again")}
          </Button>
        }
      />
      {health.error ? (
        <AdminError error={health.error} />
      ) : !health.data ? (
        <ListSkeleton />
      ) : (
        <>
          <DataTable
            label={t("sysadmin.health.title")}
            rows={parts}
            rowKey={(p) => p.part}
            columns={[
              {
                id: "part",
                label: t("sysadmin.health.head.part"),
                plain: true,
                cell: (p) => (
                  <>
                    <span className="font-medium">{t(`sysadmin.health.parts.${p.part}`)}</span>
                    {p.issue && <span className="block max-w-md text-sm text-ink-muted">{issue(p)}</span>}
                  </>
                ),
              },
              { id: "state", label: t("sysadmin.health.head.state"), plain: true, cell: (p) => <StateLabel state={p.state} /> },
              {
                id: "last",
                label: t("sysadmin.health.head.last"),
                cell: (p) => (p.last_success ? <time dateTime={p.last_success}>{moment(p.last_success)}</time> : p.failed === null ? nothing : <span className="text-ink-muted">{t("sysadmin.health.none")}</span>),
              },
              { id: "waiting", label: t("sysadmin.health.head.waiting"), numeric: true, inline: true, cell: (p) => count(p.waiting) },
              { id: "failed", label: t("sysadmin.health.head.failed"), numeric: true, inline: true, cell: (p) => count(p.failed) },
            ]}
          />
          <p className="mt-3 max-w-3xl text-sm text-ink-muted">{t("sysadmin.health.backupNote")}</p>
          {parts
            .filter((p) => p.failures.length > 0)
            .map((p) => {
              const title = t("sysadmin.health.why", { part: t(`sysadmin.health.parts.${p.part}`) });
              return (
                <section key={p.part} className="mt-8">
                  <h2 className="mb-3 font-display text-xl font-semibold">{title}</h2>
                  <DataTable
                    label={title}
                    rows={p.failures}
                    rowKey={(f) => `${f.reason}-${f.task ?? ""}`}
                    columns={[
                      {
                        id: "reason",
                        label: t("sysadmin.health.whyHead.reason"),
                        plain: true,
                        cell: (f) => (
                          <>
                            {t(`sysadmin.health.reasons.${f.reason}`)}
                            {f.task && <span className="block text-sm text-ink-muted [overflow-wrap:anywhere]">{t("sysadmin.health.task", { name: f.task })}</span>}
                          </>
                        ),
                      },
                      { id: "count", label: t("sysadmin.health.whyHead.count"), numeric: true, cell: (f) => number(f.count) },
                      { id: "todo", label: t("sysadmin.health.whyHead.todo"), plain: true, cell: (f) => t(`sysadmin.health.todo.${f.reason}`) },
                    ]}
                  />
                </section>
              );
            })}
          {parts.some((p) => p.failures.length > 0) && <p className="mt-3 max-w-3xl text-sm text-ink-muted">{t("sysadmin.health.private")}</p>}
        </>
      )}
    </>
  );
}
