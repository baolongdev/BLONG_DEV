"use client";

import React from "react";
import en from "@/core/i18n/messages/en";
import vi from "@/core/i18n/messages/vi";
import { stateService } from "@/core/state/stateService";

function localeMessages() {
  try {
    return stateService.get("locale", "vi") === "en" ? en : vi;
  } catch {
    /* ignore */
  }
  return vi;
}

/**
 * ErrorBoundary — catches 3D view errors (class component; locale from stateService cache).
 */
export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    // eslint-disable-next-line no-console
    console.error("[ErrorBoundary]", error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      const m = localeMessages();
      return (
        <div className="flex h-full w-full flex-col items-center justify-center bg-background p-6 text-center text-sm">
          <div className="mb-2 font-medium text-destructive">{m.errorBoundary.title}</div>
          <div className="max-w-md text-muted-foreground">{m.errorBoundary.hint}</div>
          {this.props.fallback}
        </div>
      );
    }
    return this.props.children;
  }
}
