import type { ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Ban, CheckCircle2, CircleDashed } from "lucide-react";
import { ApiError } from "../../api/client";
import { useSuggestionList, type SuggestionTerm } from "../../api/hooks/sysadmin";
import { Button } from "../../components/ui/Button";
import { EmptyState, ListSkeleton, PageHeader } from "../../components/ui/feedback";
import { Field, Select, TextInput } from "../../components/ui/form";
import { useSearchParamInput } from "../../lib/useSearchParamInput";
import { AdminError } from "./AdminShell";
import { DataTable, useNumbers } from "./parts";
import { useListName } from "./SuggestionListsPage";

const STATES = ["reviewed", "draft", "retired"] as const;
const LOOK = {
  reviewed: { icon: CheckCircle2, tone: "text-leaf-700" },
  draft: { icon: CircleDashed, tone: "text-haldi-700" },
  retired: { icon: Ban, tone: "text-ink-muted" },
} as const;

function TermState({ status }: { status: SuggestionTerm["status"] }) {
  const { t } = useTranslation();
  const { icon: Icon, tone } = LOOK[status];
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-sm font-medium ${tone}`}>
      <Icon className="size-4 shrink-0" aria-hidden />
      {t(`sysadmin.lists.states.${status}`)}
    </span>
  );
}

const fold = (s: string) => s.normalize("NFC").toLowerCase();
const has = (term: SuggestionTerm, q: string) => [term.code.replaceAll("_", " "), ...Object.values(term.labels), ...term.aliases].some((s) => fold(s).includes(q));

/** One suggestion list: its words in both languages, other spellings, source and status. */
export function SuggestionListPage() {
  const { t } = useTranslation();
  const { key = "" } = useParams();
  const list = useSuggestionList(key);
  const name = useListName();
  const show = useNumbers();
  const [params, setParams] = useSearchParams();
  const search = useSearchParamInput();
  const status = params.get("status") ?? "";
  const q = fold(search.debounced.trim());
  const missing = list.error instanceof ApiError && list.error.status === 404;
  const back = (
    <Link to="/admin/master-data" className="mb-2 inline-flex min-h-11 items-center gap-1 text-kumkum-800 underline underline-offset-3">
      <ArrowLeft className="size-4" aria-hidden />
      {t("sysadmin.lists.back")}
    </Link>
  );
  if (missing)
    return (
      <>
        {back}
        <PageHeader title={t("sysadmin.lists.unknown")} />
      </>
    );
  if (list.error) return <AdminError error={list.error} />;
  if (!list.data)
    return (
      <>
        {back}
        <ListSkeleton />
      </>
    );

  const { terms } = list.data;
  const found = terms.filter((x) => (!status || x.status === status) && (!q || has(x, q)));
  const missingWord = <span className="text-ink-muted">{t("sysadmin.lists.term.missing")}</span>;
  // the source is recorded in English in both languages of the app
  const facts: [string, ReactNode][] = [
    [t("sysadmin.lists.source"), list.data.source && <span lang="en">{list.data.source}</span>],
    [t("sysadmin.lists.licence"), list.data.licence && <span lang="en">{list.data.licence}</span>],
    [t("sysadmin.lists.version"), t("sysadmin.lists.versionOf", { n: show.number(list.data.version), date: show.day(list.data.updated_at.slice(0, 10)) })],
    [t("sysadmin.lists.own"), t(list.data.allows_custom ? "sysadmin.yes" : "sysadmin.no")],
    [t("sysadmin.lists.change"), t("sysadmin.lists.changeText")],
  ];
  const clear = () => {
    search.setValue("");
    setParams({}, { replace: true });
  };
  return (
    <>
      {back}
      <PageHeader title={name(key)} subtitle={!list.data.suggestions_on && t("sysadmin.lists.offNote")} />
      <section>
        <h2 className="mb-3 font-display text-xl font-semibold">{t("sysadmin.lists.about")}</h2>
        <dl className="max-w-4xl divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white px-4">
          {facts
            .filter(([, value]) => value)
            .map(([label, value]) => (
              <div key={label} className="py-2.5 sm:grid sm:grid-cols-[15rem_minmax(0,1fr)] sm:gap-4">
                <dt className="text-ink-muted">{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
        </dl>
      </section>
      <section className="mt-8">
        <h2 className="mb-3 font-display text-xl font-semibold">{t("sysadmin.lists.words")}</h2>
        {terms.length === 0 ? (
          <EmptyState title={t("sysadmin.lists.noWords")}>{t("sysadmin.lists.noWordsHint")}</EmptyState>
        ) : (
          <>
            <div className="mb-4 flex flex-wrap gap-3 sm:gap-4">
              <Field label={t("sysadmin.lists.search")} hint={t("sysadmin.lists.searchHint")} className="w-full sm:max-w-sm sm:flex-1">
                {(p) => <TextInput {...p} type="search" autoComplete="off" value={search.value} onChange={(e) => search.setValue(e.target.value)} />}
              </Field>
              <Field label={t("sysadmin.lists.status")} className="min-w-36 max-sm:flex-1">
                {(p) => (
                  <Select
                    {...p}
                    value={status}
                    onChange={(e) =>
                      setParams(
                        (prev) => {
                          const next = new URLSearchParams(prev);
                          if (e.target.value) next.set("status", e.target.value);
                          else next.delete("status");
                          return next;
                        },
                        { replace: true },
                      )
                    }
                  >
                    <option value="">{t("sysadmin.any")}</option>
                    {STATES.map((s) => (
                      <option key={s} value={s}>
                        {t(`sysadmin.lists.states.${s}`)}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            </div>
            <p role="status" className="mb-2 text-sm text-ink-muted">
              {t("sysadmin.lists.found", { n: show.number(found.length), total: show.number(terms.length) })}
            </p>
            {found.length ? (
              <DataTable
                label={t("sysadmin.lists.words")}
                rows={found}
                rowKey={(x) => x.code}
                columns={[
                  { id: "en", label: t("sysadmin.lists.term.en"), cell: (x) => (x.labels.en ? <span lang="en" className="font-medium">{x.labels.en}</span> : missingWord) },
                  { id: "hi", label: t("sysadmin.lists.term.hi"), cell: (x) => (x.labels.hi ? <span lang="hi">{x.labels.hi}</span> : missingWord) },
                  { id: "aliases", label: t("sysadmin.lists.term.aliases"), cell: (x) => x.aliases.join(", ") || <span className="text-ink-muted">–</span> },
                  ...(terms.some((x) => x.parent) ? [{ id: "parent", label: t("sysadmin.lists.term.parent"), cell: (x: SuggestionTerm) => <span className="whitespace-nowrap">{x.parent?.replaceAll("_", " ") ?? "–"}</span> }] : []),
                  ...(terms.some((x) => x.source_url)
                    ? [
                        {
                          id: "source",
                          label: t("sysadmin.lists.term.source"),
                          cell: (x: SuggestionTerm) =>
                            x.source_url?.startsWith("https://") ? (
                              <a href={x.source_url} target="_blank" rel="noopener noreferrer" className="text-kumkum-800 underline underline-offset-3">
                                {t("sysadmin.lists.term.open")}
                              </a>
                            ) : (
                              (x.source_url ?? "–")
                            ),
                        },
                      ]
                    : []),
                  { id: "status", label: t("sysadmin.lists.status"), plain: true, cell: (x) => <TermState status={x.status} /> },
                ]}
              />
            ) : (
              <EmptyState title={t("sysadmin.lists.none")} action={<Button variant="secondary" onClick={clear}>{t("sysadmin.lists.showAll")}</Button>}>
                {t("sysadmin.lists.noneHint")}
              </EmptyState>
            )}
            <p className="mt-3 max-w-3xl text-sm text-ink-muted">
              {t("sysadmin.lists.draftNote")} {t("sysadmin.lists.ownNote")}
            </p>
          </>
        )}
      </section>
    </>
  );
}
