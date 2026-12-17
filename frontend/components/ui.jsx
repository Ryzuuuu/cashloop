// Small, reusable building blocks shared by every page.

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Card({ title, hint, children, className = "" }) {
  return (
    <section className={`rounded-xl border border-line bg-surface p-5 ${className}`}>
      {title && (
        <header className="mb-4 flex items-baseline justify-between gap-3">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          {hint && <span className="text-xs text-muted">{hint}</span>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, note, tone = "neutral" }) {
  const noteColor = tone === "good" ? "text-good" : tone === "bad" ? "text-bad" : "text-muted";
  return (
    <div className="rounded-xl border border-line bg-surface px-5 py-4">
      <div className="text-xs font-medium text-muted">{label}</div>
      <div className="mt-1.5 text-2xl font-semibold tabular-nums tracking-tight text-ink">
        {value}
      </div>
      {note && <div className={`mt-1 text-xs ${noteColor}`}>{note}</div>}
    </div>
  );
}

const SEVERITY_STYLES = {
  critical: "bg-red-50 text-red-700 ring-red-600/20",
  high: "bg-orange-50 text-orange-700 ring-orange-600/20",
  medium: "bg-amber-50 text-amber-800 ring-amber-600/20",
  low: "bg-slate-50 text-slate-600 ring-slate-500/20",
};

export function SeverityBadge({ severity }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium capitalize ring-1 ring-inset ${SEVERITY_STYLES[severity]}`}
    >
      {severity}
    </span>
  );
}

const STATUS_STYLES = {
  open: "bg-sky-50 text-sky-700 ring-sky-600/20",
  triaged: "bg-violet-50 text-violet-700 ring-violet-600/20",
  resolved: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  dismissed: "bg-slate-50 text-slate-600 ring-slate-500/20",
  auto_closed: "bg-slate-50 text-slate-600 ring-slate-500/20",
};

export function StatusBadge({ status }) {
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium capitalize ring-1 ring-inset ${STATUS_STYLES[status] ?? STATUS_STYLES.open}`}
    >
      {status.replace("_", " ")}
    </span>
  );
}

export function Loading({ label = "Loading" }) {
  return (
    <div className="flex h-48 items-center justify-center text-sm text-muted">
      <span className="mr-2 h-2 w-2 animate-pulse rounded-full bg-accent" />
      {label}…
    </div>
  );
}

export function ErrorNote({ message }) {
  return (
    <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
      Could not reach the API: {message}. Is the backend running on port 8000?
    </div>
  );
}

export function Button({ children, onClick, variant = "primary", disabled, type = "button" }) {
  const styles = {
    primary: "bg-ink text-white hover:bg-ink/90",
    secondary: "bg-surface text-ink ring-1 ring-inset ring-line hover:bg-canvas",
    danger: "bg-surface text-red-700 ring-1 ring-inset ring-red-200 hover:bg-red-50",
  }[variant];
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}
    >
      {children}
    </button>
  );
}

// The Cashloop mark: a loop through order, ship and bill that closes on cash.
export function Logo({ size = 32 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id="cl-bg" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#312e81" />
          <stop offset="0.55" stopColor="#6d28d9" />
          <stop offset="1" stopColor="#0891b2" />
        </linearGradient>
        <radialGradient id="cl-coin" cx="30" cy="30" r="8" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fef9c3" />
          <stop offset="0.6" stopColor="#facc15" />
          <stop offset="1" stopColor="#d97706" />
        </radialGradient>
        <radialGradient id="cl-glow" cx="32" cy="32" r="12" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fde68a" stopOpacity="0.55" />
          <stop offset="1" stopColor="#fde68a" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect width="64" height="64" rx="15" fill="url(#cl-bg)" />
      <path
        d="M43.49 22.36 A15 15 0 1 1 22.36 20.51"
        fill="none"
        stroke="#fff"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
      <path
        d="M27.2 16.4 L19.2 16.6 L24.4 24.5 Z"
        fill="#fff"
        stroke="#fff"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      {[
        [43.49, 22.36],
        [43.49, 41.64],
        [22.36, 43.49],
      ].map(([x, y]) => (
        <g key={x + y}>
          <circle cx={x} cy={y} r="3.6" fill="#fff" />
          <circle cx={x} cy={y} r="1.5" fill="#6d28d9" />
        </g>
      ))}
      <circle cx="32" cy="32" r="12" fill="url(#cl-glow)" />
      <circle cx="32" cy="32" r="5.6" fill="url(#cl-coin)" />
      <circle
        cx="32"
        cy="32"
        r="3.4"
        fill="none"
        stroke="#b45309"
        strokeOpacity="0.45"
        strokeWidth="0.9"
      />
    </svg>
  );
}
