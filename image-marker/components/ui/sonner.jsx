"use client"

import { Toaster as Sonner } from "sonner"

const Toaster = ({ ...props }) => {
  return (
    <Sonner
      theme="light"
      className="toaster group"
      toastOptions={{
        classNames: {
          toast:
            "group rounded-none border border-border bg-background text-foreground shadow-none",
          title: "text-sm font-medium",
          description: "text-xs text-muted-foreground",
          actionButton: "bg-foreground text-background",
          cancelButton: "bg-muted text-foreground",
        },
      }}
      {...props}
    />
  )
}

export { Toaster }
