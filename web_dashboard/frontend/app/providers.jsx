"use client";

import { useEffect } from "react";
import SensorStreamProvider from "@/core/robot/SensorStreamProvider";
import { I18nProvider } from "@/core/i18n";
import { installControlAuthFetch } from "@/lib/operatorToken";

// <Toaster /> lives ONCE in app/layout.jsx (root, sibling of this provider
// tree) — sonner's Toaster is a singleton viewport over one shared module-
// level toast queue (not React context), so mounting a SECOND one here (as
// this file used to) doesn't scope anything, it just renders every
// toast.success()/toast.error() call twice, one per mounted viewport.
export default function Providers({ children }) {
  useEffect(() => {
    installControlAuthFetch();
  }, []);
  return (
    <I18nProvider defaultLocale="vi">
      <SensorStreamProvider>{children}</SensorStreamProvider>
    </I18nProvider>
  );
}
