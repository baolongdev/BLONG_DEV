"use client"

import { GripVertical } from "lucide-react"
/**
 * resizable.tsx
 * shadcn Resizable panels.
 */
import * as ResizablePrimitive from "react-resizable-panels"

import { cn } from "@/lib/utils"

// react-resizable-panels v4+ exports:
//   Group (== PanelGroup)
//   Panel
//   Separator (== PanelResizeHandle)
// We provide the familiar shadcn names and map "direction" -> "orientation"

type ResizablePanelGroupProps = React.ComponentProps<typeof ResizablePrimitive.Group> & {
  direction?: "horizontal" | "vertical"
}

const ResizablePanelGroup = ({
  className,
  direction = "horizontal",
  ...props
}: ResizablePanelGroupProps) => (
  <ResizablePrimitive.Group
    // Map the common "direction" prop to the library's "orientation".
    // We also expose `data-orientation` on the group element so descendant
    // handles can react to it via the `group/resizable` marker below — the
    // library itself only sets `aria-orientation`, not `data-orientation`.
    orientation={direction}
    data-orientation={direction}
    className={cn(
      "group/resizable flex h-full w-full data-[orientation=vertical]:flex-col",
      className
    )}
    {...props}
  />
)

const ResizablePanel = ResizablePrimitive.Panel

type ResizableHandleProps = React.ComponentProps<typeof ResizablePrimitive.Separator> & {
  withHandle?: boolean
}

const ResizableHandle = ({
  withHandle,
  className,
  ...props
}: ResizableHandleProps) => (
  <ResizablePrimitive.Separator
    className={cn(
      "group/handle relative flex items-center justify-center bg-transparent transition-colors",
      // Default (horizontal group): a vertical hit target spanning full height.
      // We can't key off the handle's own `data-orientation` (the library does
      // not set it), so we read the parent group's via `group-data-*/resizable`.
      "h-full w-2 cursor-col-resize",
      "group-data-[orientation=vertical]/resizable:h-2 group-data-[orientation=vertical]/resizable:w-full group-data-[orientation=vertical]/resizable:cursor-row-resize",
      className
    )}
    {...props}
  >
    {/* Thin visible divider line */}
    <div
      className={cn(
        "absolute bg-border transition-colors group-hover/handle:bg-accent",
        "h-full w-px",
        "group-data-[orientation=vertical]/resizable:h-px group-data-[orientation=vertical]/resizable:w-full"
      )}
    />

    {/* Grip / visual handle */}
    {withHandle && (
      <div className="relative z-10 flex h-5 w-4 items-center justify-center rounded border bg-background shadow-sm ring-1 ring-border/40 transition-all group-hover/handle:bg-accent group-hover/handle:ring-accent group-hover/handle:scale-105">
        <GripVertical className="h-3 w-3 text-muted-foreground transition-colors group-hover/handle:text-foreground group-data-[orientation=vertical]/resizable:rotate-90" />
      </div>
    )}
  </ResizablePrimitive.Separator>
)

export { ResizablePanelGroup, ResizablePanel, ResizableHandle }