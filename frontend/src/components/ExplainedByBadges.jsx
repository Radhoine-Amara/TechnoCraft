import { Calendar } from "lucide-react";
import { Badge } from "./ui";

export default function ExplainedByBadges({ item, light = false }) {
  if (!item) return null;
  const explained = Array.isArray(item.explained_by) ? item.explained_by.filter((e) => e?.name) : [];
  const hasOriginal =
    Boolean(item.original_criticality) && item.original_criticality !== item.criticality;

  if (explained.length === 0 && !hasOriginal) return null;

  const firstName = explained[0]?.name;
  const extraCount = explained.length - 1;
  const fullTooltip = explained.map((e) => e.name).join(", ");

  if (light) {
    return (
      <>
        {explained.length > 0 && (
          <span
            title={fullTooltip}
            className="inline-flex items-center gap-1 rounded-md border border-sky-300 bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-900"
          >
            <Calendar className="h-3 w-3" aria-hidden />
            Explained by event: {firstName}
            {extraCount > 0 ? ` (+${extraCount})` : ""}
          </span>
        )}
        {hasOriginal && (
          <span className="inline-flex items-center rounded-md border border-slate-300 bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
            was {item.original_criticality}
          </span>
        )}
      </>
    );
  }

  return (
    <>
      {explained.length > 0 && (
        <span title={fullTooltip}>
          <Badge tone="blue">
            <Calendar className="h-3 w-3" aria-hidden />
            Explained by event: {firstName}
            {extraCount > 0 ? ` (+${extraCount})` : ""}
          </Badge>
        </span>
      )}
      {hasOriginal && <Badge tone="slate">was {item.original_criticality}</Badge>}
    </>
  );
}
