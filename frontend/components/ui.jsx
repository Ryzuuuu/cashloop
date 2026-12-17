// Small, reusable building blocks shared by every page.

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4 border-b border-ink pb-5">
      <div>
        <h1 className="font-serif text-4xl leading-none tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-2 text-sm text-muted">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Card({ title, hint, children, className = "" }) {
  return (
    <section className={`rounded-md border border-line bg-surface p-5 ${className}`}>
      {title && (
        <header className="mb-4 flex items-baseline justify-between gap-3">
          <h2 className="font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-ink">
            {title}
          </h2>
          {hint && <span className="text-xs italic text-muted">{hint}</span>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, note, tone = "neutral" }) {
  const noteColor = tone === "good" ? "text-good" : tone === "bad" ? "text-bad" : "text-muted";
  return (
    <div className="rounded-md border border-line bg-surface px-5 py-4">
      <div className="font-mono text-[10.5px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className="mt-2.5 text-[1.75rem] font-semibold leading-none tracking-tight tabular-nums text-ink">
        {value}
      </div>
      {note && <div className={`mt-2 text-xs ${noteColor}`}>{note}</div>}
    </div>
  );
}

// Badges look like rubber stamps: mono, uppercase, square corners.
const stamp =
  "inline-flex items-center rounded-[3px] border px-1.5 py-px font-mono text-[10px] font-medium uppercase tracking-wider";

const SEVERITY_STYLES = {
  critical: "border-ink bg-accent text-ink",
  high: "border-accent text-bad",
  medium: "border-ink/40 text-ink",
  low: "border-line text-muted",
};

export function SeverityBadge({ severity }) {
  return <span className={`${stamp} ${SEVERITY_STYLES[severity]}`}>{severity}</span>;
}

const STATUS_STYLES = {
  open: "border-ink/40 text-ink",
  triaged: "border-transparent bg-marker text-ink",
  resolved: "border-transparent bg-mint text-good",
  dismissed: "border-line text-muted",
  auto_closed: "border-line text-muted",
};

export function StatusBadge({ status }) {
  return (
    <span className={`${stamp} ${STATUS_STYLES[status] ?? STATUS_STYLES.open}`}>
      {status.replace("_", " ")}
    </span>
  );
}

export function Loading({ label = "Loading" }) {
  return (
    <div className="flex h-48 items-center justify-center gap-3 text-sm italic text-muted">
      <Logo size={22} spin />
      {label}…
    </div>
  );
}

// `error` is what useApi/api threw: an ApiError (the API answered) or a network error.
export function ErrorNote({ error, onRetry }) {
  const missing = error?.status === 404;
  return (
    <div className="rounded-md border border-accent bg-surface p-4 text-sm">
      <div className="font-medium text-bad">{missing ? "Not found" : "Something went wrong"}</div>
      <p className="mt-1 text-muted">{error?.message ?? String(error)}</p>
      {onRetry && !missing && (
        <button onClick={onRetry} className="mt-2 text-sm font-medium underline underline-offset-2">
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ children }) {
  return <p className="px-4 py-12 text-center text-sm italic text-muted">{children}</p>;
}

export function Button({ children, onClick, variant = "primary", disabled, type = "button" }) {
  const styles = {
    primary: "border-ink bg-ink text-surface hover:bg-ink/85",
    secondary: "border-ink bg-surface text-ink hover:bg-canvas",
    danger: "border-accent bg-surface text-bad hover:bg-accent/10",
  }[variant];
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm font-medium shadow-[2px_2px_0_0_var(--color-ink)] transition active:translate-x-[2px] active:translate-y-[2px] active:shadow-none disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none ${styles}`}
    >
      {children}
    </button>
  );
}

const TRACK =
  "M4 49 C 17 49.5, 28 47.5, 36.5 38 C 45 28, 44.5 12.5, 33.5 12 C 22.5 11.5, 19.5 25.5, 27 34 C 35 43, 47 48.5, 60 47.5";

// The Cashloop mark: a loop-the-loop track with a coin flying over the top.
// While loading, the coin instead rides the track from one end, round the loop,
// to the other, easing in and out like a car on a real loop.
export function Logo({ size = 32, spin = false }) {
  const coin = {
    r: 5.6,
    fill: "var(--color-accent)",
    stroke: "var(--color-ink)",
    strokeWidth: 2.2,
  };
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <path
        d={TRACK}
        fill="none"
        stroke="var(--color-ink)"
        strokeWidth="5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {spin ? (
        <circle {...coin}>
          <animateMotion
            path={TRACK}
            dur="1.6s"
            repeatCount="indefinite"
            calcMode="spline"
            keyPoints="0;1"
            keyTimes="0;1"
            keySplines="0.45 0 0.55 1"
          />
        </circle>
      ) : (
        <>
          <circle cx="44.5" cy="15.5" {...coin} />
          <path
            d="M51.5 20.5 L55 23 M53.5 15.5 L57.5 16.5"
            stroke="var(--color-ink)"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </>
      )}
    </svg>
  );
}
