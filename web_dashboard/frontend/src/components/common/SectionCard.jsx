/**
 * SectionCard — section header + body.
 * Prefer text titles; avoid decorative icons on every section.
 */
import { cn } from "@/lib/utils";

export default function SectionCard({
  title,
  description,
  headerAction,
  children,
  className,
  noPadding,
}) {
  return (
    <section className={cn(className)}>
      {(title || description || headerAction) && (
        <div className="mb-4 flex items-start justify-between gap-4">
          <div className="min-w-0">
            {title && <h2 className="text-sm font-medium">{title}</h2>}
            {description && (
              <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>
            )}
          </div>
          {headerAction}
        </div>
      )}
      <div className={cn(!noPadding && "space-y-4")}>{children}</div>
    </section>
  );
}
