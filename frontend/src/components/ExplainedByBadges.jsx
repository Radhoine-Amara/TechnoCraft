import { Calendar } from "lucide-react";
import { Badge } from "./ui";

export default function ExplainedByBadges({ item }) {
  if (!item) return null;
  const explained = Array.isArray(item.explained_by) ? item.explained_by.filter((e) => e?.name) : [];
  const hasOriginal =
    Boolean(item.original_criticality) && item.original_criticality !== item.criticality;

  if (explained.length === 0 && !hasOriginal) return null;

  const firstName = explained[0]?.name;
  const extraCount = explained.length - 1;
  const fullTooltip = explained.map((e) => e.name).join(", ");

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
