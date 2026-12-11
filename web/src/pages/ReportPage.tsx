import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { reportUrl } from "../api/client";
import { useReport } from "../api/hooks";
import { ErrorState, LoadingPage } from "../components/States";

export function ReportPage() {
  const reportQuery = useReport();

  if (reportQuery.isLoading) return <LoadingPage label="Loading the report" />;

  if (reportQuery.isError || !reportQuery.data) {
    return (
      <div className="page shell">
        <ErrorState
          message={reportQuery.error?.message ?? "The report could not be loaded."}
          onRetry={() => void reportQuery.refetch()}
        />
      </div>
    );
  }

  return (
    <div className="page shell">
      <div className="report-page">
        <header className="report-header">
          <div>
            <p className="eyebrow">Report · Demo database</p>
            <h1 className="display">The written read.</h1>
            <p className="lede">
              The Markdown report the analysis layer builds. Every number comes from
              the fictional demo database.
            </p>
          </div>
          <a className="button button-secondary" href={reportUrl()} download="demo-analysis.md">
            Download Markdown
          </a>
        </header>

        <article className="report">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              a: ({ href, children }) => (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              ),
              table: ({ children }) => (
                <div className="report-table-wrap">
                  <table>{children}</table>
                </div>
              ),
            }}
          >
            {reportQuery.data}
          </ReactMarkdown>
        </article>
      </div>
    </div>
  );
}
