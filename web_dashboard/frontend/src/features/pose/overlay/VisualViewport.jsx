/**
 * VisualViewport
 * Container for full visual mode.
 */
import { cn } from "@/lib/utils";

export default function VisualViewport({ children, className }) {
  return (
    <div
      className={cn(
        "visual-viewport flex h-full min-h-0 flex-col overflow-hidden",
        className,
      )}
    >
      {children}
    </div>
  );
}