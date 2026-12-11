import { Suspense, useEffect } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { IS_STATIC } from "../api/client";
import { LoadingPage } from "./States";

const links = [
  { to: "/", label: "Overview", end: true },
  { to: "/search", label: "Search" },
  { to: "/deal", label: "Deal calculator" },
  { to: "/report", label: "Report" },
];

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, left: 0 });
  }, [pathname]);
  return null;
}

export function AppShell() {
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="site-header">
        <div className="shell header-inner">
          <NavLink className="brand" to="/" aria-label="Meridian home">
            <span className="brand-mark" aria-hidden="true">
              M
            </span>
            <span>
              <span className="brand-word">Meridian</span>
              <span className="brand-sub">Property data</span>
            </span>
          </NavLink>

          <nav className="main-nav" aria-label="Primary">
            {links.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                {link.label}
              </NavLink>
            ))}
          </nav>

          <span className="source-pill" title={IS_STATIC ? "Static JSON demo" : "Live FastAPI data"}>
            <span className={`source-dot${IS_STATIC ? " is-static" : ""}`} aria-hidden="true" />
            {IS_STATIC ? "Static demo" : "Live API"}
          </span>
        </div>
      </header>

      <main className="site-main" id="main">
        <ScrollToTop />
        <Suspense fallback={<LoadingPage label="Loading the page" />}>
          <Outlet />
        </Suspense>
      </main>

      <footer className="site-footer">
        <div className="shell footer-inner">
          <p>
            Fictional demo data · December 2026. Not market data. No real listings or people.
          </p>
          <p className="footer-meta">Read-only · No auth · South London</p>
        </div>
      </footer>
    </>
  );
}
