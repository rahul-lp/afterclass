export type Citation = {
  passage: string;
  claim?: string;
  source_title: string;
  attribution: string;
  locator: string | null;
  illustrative: boolean;
};

export function SourceEvidence({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null;
  return (
    <details>
      <summary>{citations.length === 1 ? "Workshop source" : "Workshop sources"}</summary>
      <div className="page-stack">
        {citations.map((citation, index) => (
          <figure className="answer-excerpt" key={`${citation.source_title}:${index}`}>
            {citation.claim && <p><strong>Supports</strong> {citation.claim}</p>}
            <blockquote>{citation.passage}</blockquote>
            <figcaption className="source-label">
              {citation.illustrative ? "Illustrative source · " : ""}
              {citation.source_title} · {citation.attribution}
              {citation.locator ? ` · ${citation.locator}` : ""}
            </figcaption>
          </figure>
        ))}
      </div>
    </details>
  );
}
