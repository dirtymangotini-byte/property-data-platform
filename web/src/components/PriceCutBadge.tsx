export function priceCutLabel(count: number | null | undefined): string {
  const cuts = count ?? 0;
  if (cuts <= 0) return "";
  return `${cuts} ${cuts === 1 ? "cut" : "cuts"}`;
}

export function PriceCutBadge({ count }: { count: number | null | undefined }) {
  const label = priceCutLabel(count);
  if (!label) return <span className="no-cut">—</span>;
  return (
    <span className="cut-badge" title={`${label} recorded`}>
      {label}
    </span>
  );
}
