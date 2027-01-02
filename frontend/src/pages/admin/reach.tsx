import { useTranslation } from "react-i18next";
import type { Reach } from "../../api/hooks/sysadmin";
import { DataTable, useNumbers } from "./parts";

const SPANS = ["visitors", "new_accounts", "active_accounts", "returning_accounts", "sign_ins"] as const;
const SPAN = ["total", "month", "week"] as const;
const FAMILY = ["people", "members", "active_members", "shared_percent", "visited_percent", "days_per_person"] as const;

/** Visitors, new accounts and how many people come back. */
export function ReachTable({ reach }: { reach: Reach }) {
  const { t } = useTranslation();
  const { number } = useNumbers();
  const cell = (row: (typeof SPANS)[number], span: (typeof SPAN)[number]) => {
    const n = reach[row][span];
    if (n !== null) return number(n);
    const why = row === "visitors" ? (reach.visitors_counted ? "unknown" : "reach.off") : "reach.notKept";
    return <span className="text-ink-muted">{t(`sysadmin.${why}`)}</span>;
  };
  return (
    <>
      <DataTable
        label={t("sysadmin.reach.title")}
        rows={[...SPANS]}
        rowKey={(row) => row}
        columns={[
          {
            id: "what",
            label: t("sysadmin.reach.head.what"),
            plain: true,
            cell: (row) => (
              <>
                <span className="font-medium">{t(`sysadmin.reach.rows.${row}`)}</span>
                <span className="block text-sm text-ink-muted">{t(`sysadmin.reach.hints.${row}`)}</span>
              </>
            ),
          },
          ...SPAN.map((span) => ({ id: span, label: t(`sysadmin.reach.head.${span}`), numeric: true, inline: true, cell: (row: (typeof SPANS)[number]) => cell(row, span) })),
        ]}
      />
      {!reach.visitors_counted && <p className="mt-3 max-w-3xl text-sm text-ink-muted">{t("sysadmin.reach.offNote")}</p>}
    </>
  );
}

/** Averages over all families; no family can be picked out. */
export function FamilyUse({ reach }: { reach: Reach }) {
  const { t } = useTranslation();
  const show = useNumbers();
  const value = (row: (typeof FAMILY)[number]) => {
    const n = row === "days_per_person" ? reach.days_per_person : reach.families[row];
    if (n === null) return <span className="text-ink-muted">{t("sysadmin.unknown")}</span>;
    return row.endsWith("percent") ? t("sysadmin.reach.percent", { n: show.number(n) }) : show.number(n);
  };
  return (
    <>
      <DataTable
        label={t("sysadmin.reach.families")}
        rows={[...FAMILY]}
        rowKey={(row) => row}
        columns={[
          { id: "what", label: t("sysadmin.reach.familyHead.what"), plain: true, cell: (row) => <span className="font-medium">{t(`sysadmin.reach.familyRows.${row}`)}</span> },
          { id: "value", label: t("sysadmin.reach.familyHead.value"), numeric: true, cell: value },
        ]}
      />
      <p className="mt-3 max-w-3xl text-sm text-ink-muted">
        {reach.families_counted_on ? t("sysadmin.counted", { date: show.day(reach.families_counted_on) }) : t("sysadmin.notCounted")} {t("sysadmin.reach.familyNote")}
      </p>
    </>
  );
}
