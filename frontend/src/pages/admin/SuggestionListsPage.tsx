import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useSuggestionLists, type SuggestionList } from "../../api/hooks/sysadmin";
import { ListSkeleton, PageHeader } from "../../components/ui/feedback";
import { AdminError } from "./AdminShell";
import { DataTable, useNumbers } from "./parts";

/** A list that is newer than this screen is shown under its own key. */
export function useListName() {
  const { t, i18n } = useTranslation();
  return (key: string) => (i18n.exists(`sysadmin.lists.names.${key}`) ? t(`sysadmin.lists.names.${key}`) : key);
}

/** The words the app suggests to every family. To look at only; changing them needs ADR-0028. */
export function SuggestionListsPage() {
  const { t } = useTranslation();
  const lists = useSuggestionLists();
  const name = useListName();
  const { number } = useNumbers();
  if (lists.error) return <AdminError error={lists.error} />;
  const inUse = (x: SuggestionList) => x.reviewed + x.draft;
  return (
    <>
      <PageHeader title={t("sysadmin.lists.title")} subtitle={lists.data && t("sysadmin.lists.hint", { total: lists.data.items.length })} />
      {!lists.data ? (
        <ListSkeleton />
      ) : (
        <>
          {!lists.data.suggestions_on && <p className="mb-4 font-semibold">{t("sysadmin.lists.offNote")}</p>}
          <DataTable
            label={t("sysadmin.lists.title")}
            rows={lists.data.items}
            rowKey={(x) => x.key}
            columns={[
              {
                id: "list",
                label: t("sysadmin.lists.head.list"),
                plain: true,
                cell: (x) => (
                  <Link to={`/admin/master-data/${x.key}`} className="inline-block py-0.5 font-medium text-kumkum-800 underline underline-offset-3">
                    {name(x.key)}
                  </Link>
                ),
              },
              { id: "terms", label: t("sysadmin.lists.head.terms"), numeric: true, inline: true, cell: (x) => (inUse(x) ? number(inUse(x)) : t("sysadmin.lists.empty")) },
              { id: "reviewed", label: t("sysadmin.lists.head.reviewed"), numeric: true, inline: true, cell: (x) => number(x.reviewed) },
              { id: "retired", label: t("sysadmin.lists.head.retired"), numeric: true, inline: true, cell: (x) => number(x.retired) },
              { id: "own", label: t("sysadmin.lists.head.own"), inline: true, cell: (x) => t(x.allows_custom ? "sysadmin.yes" : "sysadmin.no") },
            ]}
          />
          <p className="mt-3 max-w-3xl text-sm text-ink-muted">
            {t("sysadmin.lists.draftNote")} {t("sysadmin.lists.ownNote")}
          </p>
        </>
      )}
    </>
  );
}
