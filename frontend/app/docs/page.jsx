"use client";

import { Download } from "lucide-react";
import { useEffect, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Button, Card, ErrorNote, Loading, PageHeader } from "@/components/ui";
import { useApi } from "@/lib/api";

export default function DocsPage() {
  const { data, error } = useApi("/api/docs/brd");
  if (error) return <ErrorNote message={error} />;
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
      <Card className="prose-doc mx-auto max-w-4xl !p-10">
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

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const mermaid = (await import("mermaid")).default;
      mermaid.initialize({ startOnLoad: false, theme: "neutral", securityLevel: "strict" });
      const { svg } = await mermaid.render(`m${Math.random().toString(36).slice(2)}`, chart);
      if (!cancelled && ref.current) ref.current.innerHTML = svg;
    })();
    return () => {
      cancelled = true;
    };
  }, [chart]);

  return <div ref={ref} className="my-4 overflow-x-auto rounded-lg border border-line p-4" />;
}
