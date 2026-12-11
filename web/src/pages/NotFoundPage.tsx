import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="page shell">
      <div className="empty-state">
        <p className="eyebrow">404 · No route</p>
        <h2>That page is not part of the demo.</h2>
        <p>The dashboard has five screens: overview, search, listing detail, deal calculator and report.</p>
        <Link className="button" to="/">
          Back to overview
        </Link>
      </div>
    </div>
  );
}
