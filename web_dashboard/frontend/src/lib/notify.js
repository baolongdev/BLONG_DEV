import { toast } from "sonner";
import { apiErrorMessage, normalizeApiError } from "./apiError";

const methodForType = {
  ERROR: "error",
  WARNING: "warning",
  INFO: "info",
  SUCCESS: "success",
};

function notify(message, options) {
  return toast(message, options);
}

notify.error = (message, options) => toast.error(message, options);
notify.warning = (message, options) => toast.warning(message, options);
notify.info = (message, options) => toast.info(message, options);
notify.success = (message, options) => toast.success(message, options);
notify.fromApiError = function fromApiError(error, t, fallback) {
    const normalized = normalizeApiError(error?.payload || error, error?.httpStatus);
    const translated = normalized.messageKey && t ? t(normalized.messageKey, normalized.details) : null;
    const message = translated && translated !== normalized.messageKey
      ? translated
      : normalized.message || apiErrorMessage(error, fallback);
    const code = normalized.displayCode ? ` [${normalized.displayCode}]` : "";
    const method = methodForType[normalized.type] || "error";
    return toast[method](`${message}${code}`);
};

export { notify };
