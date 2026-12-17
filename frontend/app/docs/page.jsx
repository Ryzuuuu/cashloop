"use client";

import { Download } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Button, Card, ErrorNote, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function DocsPage() {
  const { data, error, reload } = useApi("/api/docs/brd");
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!data) return <Loading label="Writing the requirements document" />;

  const download = () => {
    const blob = new Blob([data.markdown], { type: "text/markdown" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "o2c-business-requirements.md";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <>
      <PageHeader
        title="Business requirements"
        subtitle="Generated from live data: the process map, KPIs and controls are never out of date."
        actions={
          <Button variant="secondary" onClick={download}>
            <Download size={14} /> Download .md
          </Button>
        }
      />
      <Card className="prose-doc mx-auto max-w-5xl !p-10">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            code({ className, children }) {
              if (className === "language-mermaid") return <Mermaid chart={String(children)} />;
              return <code className={className}>{children}</code>;
            },
            pre: ({ children }) => <>{children}</>,
          }}
        >
          {data.markdown}
        </ReactMarkdown>
      </Card>
    </>
  );
}

function Mermaid({ chart }) {
  const ref = useRef(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const mermaid = (await import("mermaid")).default;
        mermaid.initialize({
          startOnLoad: false,
          theme: "neutral",
          securityLevel: "strict",
          // Draw at natural size so labels stay readable; the box scrolls if needed.
          flowchart: { useMaxWidth: false },
        });
        const { svg } = await mermaid.render(`m${Math.random().toString(36).slice(2)}`, chart);
        if (!cancelled && ref.current) ref.current.innerHTML = svg;
      } catch {
        // Show the diagram source rather than a blank box if it cannot be drawn.
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [chart]);

  if (failed)
    return <pre className="my-4 overflow-x-auto rounded-md bg-canvas p-4 text-xs">{chart}</pre>;
  return <div ref={ref} className="my-4 overflow-x-auto rounded-md border border-line p-4" />;
}
